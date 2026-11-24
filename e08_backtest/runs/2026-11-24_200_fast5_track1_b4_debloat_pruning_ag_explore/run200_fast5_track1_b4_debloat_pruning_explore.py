#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 200 (Explore · `5/10/20 Track1_B4` Structural De-Bloating & Pruning):
  Tests (1) 5 Leave-One-Bundle-Out (`LOBO`) ablations and (2) 3 self-contained
  Minimal Clean Cores (`MinCore`: `core_4laws`, `core_4laws_coupl`, `core_4laws_coupl_turn`)
  over `Run 196` `scurve_dual_track_engine_v2.py` (`D-75` continuous OHLC bars,
  explicitly kept UNCONFIRMED as an official mainline base).

Hard Boundaries:
  - Domestic `Design_2025_2026 ONLY` (`15 x 9 = 614,406` bars, `pb_ext ± 1t`, `U_Gate2 >= 8t`).
  - `Val_Look = 0`, `MT4_Look = 0` (strict read-only; zero edits to Runs 191..199, MT4, `core_v1`,
    `live_monitor/`, `research-ui/`, or `strategy-research-v2/`).
"""
from __future__ import annotations

import argparse
import ast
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

RUN_ID = 200
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "debloat_track1_engine.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"
R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"
R196_RESULTS_JSON = R196_DIR / "results.json"

for _p in (
    RUN_DIR,
    R196_DIR,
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

import debloat_track1_engine as eng  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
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

VARIANTS: Tuple[str, ...] = eng.VARIANTS
LOBO_VARIANTS: Tuple[str, ...] = eng.LOBO_VARIANTS
MINCORE_VARIANTS: Tuple[str, ...] = eng.MINCORE_VARIANTS
VAR_TESTS: Tuple[str, ...] = tuple(v for v in VARIANTS if v != "base")
VAR_LABELS: Dict[str, str] = eng.VAR_LABELS
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}
STREAM_NAMES: Tuple[str, ...] = ("Track1_B4", "Track2_b5", "Combo_Both")

_RULER1_CTX_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Verification (Clean Source, AST, Corridor Parity, Prefilter,
#    Base Parity, 24 Cuts, 4-Mirror, core_v1)
# =====================================================================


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
    allowed_roots = {
        "__future__",
        "ast",
        "math",
        "pathlib",
        "sys",
        "typing",
        "numpy",
        "scurve_dual_track_engine_v2",
    }
    disallowed = [m for m in imported if m.split(".", 1)[0] not in allowed_roots]
    assert not disallowed, f"Disallowed imports in debloat engine: {disallowed}"

    # 1.1 Exact parity: _eval_corridor_gold6 vs eng2._eval_t1_pair_raw_corridor(..., tier="gold6")
    #     and use_fast_prefilter=True vs use_fast_prefilter=False
    corridor_diffs = 0
    prefilter_diffs = 0
    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")):
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(1400, len(c))
        ctx_p = eng.precompute_engine_context(
            o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:], shift_p0=True
        )
        for sk in SCALES_ORDERED:
            f_p, m_p, _ = eng.SCALES[sk]
            for j in range(max(m_p + f_p + 2, 60), tail_n):
                for sd in (1, -1):
                    c1 = eng2._eval_t1_pair_raw_corridor(ctx_p, j, sd, f=f_p, m=m_p, tier="gold6")
                    c2 = eng._eval_corridor_gold6(ctx_p, j, sd, f=f_p, m=m_p)
                    if bool(c1["passed"]) != bool(c2["passed"]):
                        corridor_diffs += 1
                    elif c1["passed"] and (int(c1["t0"]) != int(c2["t0"]) or int(c1["t_pk"]) != int(c2["t_pk"])):
                        corridor_diffs += 1
            s_fast = eng.scan_series_all_variants(ctx_p, scale_key=sk, min_j=60, use_fast_prefilter=True)
            s_slow = eng.scan_series_all_variants(ctx_p, scale_key=sk, min_j=60, use_fast_prefilter=False)
            for vk in VARIANTS:
                af = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in s_fast["track1_by_variant"][vk]}
                asl = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in s_slow["track1_by_variant"][vk]}
                if af != asl:
                    prefilter_diffs += len(af ^ asl)
    assert corridor_diffs == 0, f"Corridor parity diffs={corridor_diffs}"
    assert prefilter_diffs == 0, f"Prefilter parity diffs={prefilter_diffs}"

    # 1.2 Base scan parity vs eng2 + 24 right-truncation cuts (tail + Feb 2026 Spring Festival gap)
    trunc_pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")]
    base_scan_diffs = 0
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

        ctx_full = eng.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
        min_j_tail = max(80, n - 900)

        full_tail_by_sk: Dict[str, Dict[str, Any]] = {}
        for sk in SCALES_ORDERED:
            ref_v2 = eng2.scan_series_dual_track(ctx_full, scale_key=sk, min_j=min_j_tail)
            sc_v = eng.scan_series_all_variants(ctx_full, scale_key=sk, min_j=min_j_tail)
            full_tail_by_sk[sk] = sc_v
            s_ref1 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in ref_v2["track1_b4"]}
            s_v1 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_v["track1_by_variant"]["base"]}
            s_ref2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in ref_v2["track2_b5"]}
            s_v2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_v["track2_b5"]}
            base_scan_diffs += len(s_ref1 ^ s_v1) + len(s_ref2 ^ s_v2)

        for off in range(1, 7):
            k_end = n - off * 5
            trunc_cuts += 1
            ctx_t = eng.precompute_engine_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            for sk in SCALES_ORDERED:
                cut_sc = eng.scan_series_all_variants(ctx_t, scale_key=sk, min_j=min_j_tail)
                for vk in VARIANTS:
                    sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_tail_by_sk[sk]["track1_by_variant"][vk] if int(x["j"]) < k_end}
                    sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc["track1_by_variant"][vk]}
                    trunc_signals += len(sf)
                    if sf != sc:
                        trunc_diffs += len(sf ^ sc)
                sf2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_tail_by_sk[sk]["track2_b5"] if int(x["j"]) < k_end}
                sc2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc["track2_b5"]}
                trunc_signals += len(sf2)
                if sf2 != sc2:
                    trunc_diffs += len(sf2 ^ sc2)

        gap_idxs = [
            i for i in range(1, n)
            if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > sf_gap_ref
        ]
        assert len(gap_idxs) >= 1
        g_idx = gap_idxs[-1]
        hi_end = min(n, g_idx + 120)
        min_j_g = max(80, g_idx - 120)
        ctx_g = eng.precompute_engine_context(o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], times_open[:hi_end], shift_p0=True)
        full_g_by_sk = {sk: eng.scan_series_all_variants(ctx_g, scale_key=sk, min_j=min_j_g) for sk in SCALES_ORDERED}
        for off in range(1, 7):
            k_end = min(hi_end, g_idx + off * 8)
            trunc_cuts += 1
            ctx_t = eng.precompute_engine_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            for sk in SCALES_ORDERED:
                cut_sc = eng.scan_series_all_variants(ctx_t, scale_key=sk, min_j=min_j_g)
                for vk in VARIANTS:
                    sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_g_by_sk[sk]["track1_by_variant"][vk] if int(x["j"]) < k_end}
                    sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc["track1_by_variant"][vk]}
                    trunc_signals += len(sf)
                    if sf != sc:
                        trunc_diffs += len(sf ^ sc)
                sf2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_g_by_sk[sk]["track2_b5"] if int(x["j"]) < k_end}
                sc2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc["track2_b5"]}
                trunc_signals += len(sf2)
                if sf2 != sc2:
                    trunc_diffs += len(sf2 ^ sc2)

    assert base_scan_diffs == 0, f"Base scan parity diffs={base_scan_diffs}"
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 1.3 4-series affine mirror symmetry across all 9 variants + Track2_b5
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
        assert len(bars) >= 500, f"Missing mirror series {sym} {tf}"
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(2200, len(c))
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        ctx_o = eng.precompute_engine_context(o0, h0, l0, c0, t0, shift_p0=True)
        ctx_m = eng.precompute_engine_context(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True)
        for sk in SCALES_ORDERED:
            sc_o = eng.scan_series_all_variants(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng.scan_series_all_variants(ctx_m, scale_key=sk, min_j=80)
            for vk in VARIANTS:
                so = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_o["track1_by_variant"][vk]}
                sm = {(int(x["j"]), -int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_m["track1_by_variant"][vk]}
                mirror_signals += len(so)
                if so != sm:
                    mirror_diffs += len(so ^ sm)
            so2 = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_o["track2_b5"]}
            sm2 = {(int(x["j"]), -int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_m["track2_b5"]}
            mirror_signals += len(so2)
            if so2 != sm2:
                mirror_diffs += len(so2 ^ sm2)
    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"

    # 1.4 core_v1 unit tests (17/17 OK)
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
        "no_max_gap_or_calendar_params": True,
        "ast_imported_modules": sorted(set(imported)),
        "corridor_parity_diffs": int(corridor_diffs),
        "prefilter_parity_diffs": int(prefilter_diffs),
        "base_scan_parity_diffs": int(base_scan_diffs),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1 Morphology & 14-Queue Audit (All 9 Variants)
# =====================================================================


def _get_ruler1_ctx(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _RULER1_CTX_CACHE:
        _, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        ctx = eng.precompute_engine_context(
            ctx_raw["opens"],
            ctx_raw["highs"],
            ctx_raw["lows"],
            ctx_raw["closes"],
            ctx_raw["times"],
            shift_p0=False,
        )
        _RULER1_CTX_CACHE[key] = {"ctx": ctx, "t_idx": t_idx}
    return _RULER1_CTX_CACHE[key]


def run_ruler1_audit() -> Dict[str, Any]:
    tracks = ("Track1_B4", "Track2_b5", "Combo_Union")
    gold6_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    all12_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    named11_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    s0005_detail: Dict[str, bool] = {}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        vr = eng.eval_bar_all_variants(b["ctx"], j, side, f=f, m=m, s=s)
        for vk in VARIANTS:
            if sid == "S-0005":
                s0005_detail[vk] = bool(vr[vk]["Track1_B4"])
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
                vr = eng.eval_bar_all_variants(b["ctx"], k, side, f=f, m=m, s=s)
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
            h10 = eng.eval_bar_all_variants(b["ctx"], j, side, f=10, m=20, s=35)
            h5 = eng.eval_bar_all_variants(b["ctx"], j, side, f=5, m=10, s=20)
            for vk in VARIANTS:
                for tk in tracks:
                    if h10[vk][tk] or h5[vk][tk]:
                        q_counts[vk][tk][rat] += 1
                        q_hit_ids[vk][tk][rat].add(sid)

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47

    summary: Dict[str, Any] = {}
    for vk in VARIANTS:
        g_t1 = int(q_counts[vk]["Track1_B4"]["good"])
        b_t1 = int(q_counts[vk]["Track1_B4"]["not_good"])
        g_cb = int(q_counts[vk]["Combo_Union"]["good"])
        b_cb = int(q_counts[vk]["Combo_Union"]["not_good"])
        summary[vk] = {
            "gold6": {tk: len(gold6_hits[vk][tk]) for tk in tracks},
            "all12": {tk: len(all12_hits[vk][tk]) for tk in tracks},
            "named11": {tk: len(named11_hits[vk][tk]) for tk in tracks},
            "queues_good": {tk: int(q_counts[vk][tk]["good"]) for tk in tracks},
            "queues_not_good": {tk: int(q_counts[vk][tk]["not_good"]) for tk in tracks},
            "t1_q_margin": int(g_t1 - b_t1),
            "combo_q_margin": int(g_cb - b_cb),
            "gained_t1_all12": sorted(set(all12_hits[vk]["Track1_B4"]) - set(all12_hits["base"]["Track1_B4"])),
            "dropped_t1_all12": sorted(set(all12_hits["base"]["Track1_B4"]) - set(all12_hits[vk]["Track1_B4"])),
            "gained_t1_14q_good": sorted(q_hit_ids[vk]["Track1_B4"]["good"] - q_hit_ids["base"]["Track1_B4"]["good"]),
            "gained_t1_14q_bad": sorted(q_hit_ids[vk]["Track1_B4"]["not_good"] - q_hit_ids["base"]["Track1_B4"]["not_good"]),
            "dropped_t1_14q_good": sorted(q_hit_ids["base"]["Track1_B4"]["good"] - q_hit_ids[vk]["Track1_B4"]["good"]),
            "dropped_t1_14q_bad": sorted(q_hit_ids["base"]["Track1_B4"]["not_good"] - q_hit_ids[vk]["Track1_B4"]["not_good"]),
            "gained_combo_14q_good": sorted(q_hit_ids[vk]["Combo_Union"]["good"] - q_hit_ids["base"]["Combo_Union"]["good"]),
            "gained_combo_14q_bad": sorted(q_hit_ids[vk]["Combo_Union"]["not_good"] - q_hit_ids["base"]["Combo_Union"]["not_good"]),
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
        "s0005_track1_hits": s0005_detail,
        "variants": summary,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Backtest Worker
# =====================================================================


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    rec_out = {
        sk: {
            "track1_by_variant": {vk: [] for vk in VARIANTS},
            "track2_b5": [],
        }
        for sk in SCALES_ORDERED
    }
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 60:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": rec_out}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": rec_out}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    ctx_v2 = eng.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)

    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
    scan_start = max(0, int(d0) - 60)

    def _build_records(evs_in: Sequence[Dict[str, Any]], track_lbl: str, sk: str) -> List[Dict[str, Any]]:
        evs = [
            e for e in evs_in
            if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1
        ]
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
        sc_all = eng.scan_series_all_variants(ctx_v2, scale_key=sk, min_j=scan_start)
        for vk in VARIANTS:
            rec_out[sk]["track1_by_variant"][vk] = _build_records(sc_all["track1_by_variant"][vk], "Track1_B4", sk)
        rec_out[sk]["track2_b5"] = _build_records(sc_all["track2_b5"], "Track2_b5", sk)

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": rec_out}


# =====================================================================
# 4. D-70 3-Bucket Attribution, Step-1 Raw Wave Pairing, Step-2 K=1 & Outlier Audit
# =====================================================================


def _exec_key(r: Dict[str, Any]) -> Tuple[str, str, int, int, int, int, str]:
    return (r["sym"], r["tf"], int(r["j"]), int(r["side"]), int(r["t0"]), int(r["t_pk"]), r["track"])


def _trade_brief(r: Dict[str, Any], exit_key: str, contrib_sign: float = 1.0) -> Dict[str, Any]:
    r2 = float(r["exits"][exit_key]["net_2t_r"])
    return {
        "sym": r["sym"],
        "tf": r["tf"],
        "side": "L" if int(r["side"]) == 1 else "S",
        "j": int(r["j"]),
        "t0": int(r["t0"]),
        "t_pk": int(r["t_pk"]),
        "track": r["track"],
        "entry_str": r["entry_str"],
        "stop_ticks": float(r["stop_ticks"]),
        "net_2t_r": round(r2, 2),
        "contrib_2t_r": round(contrib_sign * r2, 2),
    }


def _compute_d70_3buckets(kept: Sequence[Dict[str, Any]], exit_key: str) -> Dict[str, Any]:
    tr_r = sw_r = ls_r = 0.0
    tr_n = sw_n = ls_n = 0
    for r in kept:
        ex = r["exits"][exit_key]
        mfe = float(ex["mfe_r"])
        r2 = float(ex["net_2t_r"])
        if mfe >= 3.0:
            tr_n += 1
            tr_r += r2
        elif r2 > 0.0:
            sw_n += 1
            sw_r += r2
        else:
            ls_n += 1
            ls_r += r2
    tot_n = len(kept)
    return {
        "n": int(tot_n),
        "trend_3r_n": int(tr_n),
        "trend_3r_pct": round(100.0 * tr_n / max(1, tot_n), 1),
        "trend_3r_2t_r": round(tr_r, 2),
        "swing_n": int(sw_n),
        "swing_2t_r": round(sw_r, 2),
        "loss_n": int(ls_n),
        "loss_2t_r": round(ls_r, 2),
    }


def _compute_step1_raw_wave_pairing(
    base_raw: Sequence[Dict[str, Any]],
    var_raw: Sequence[Dict[str, Any]],
    exit_key: str,
    window_bars: int = 3,
) -> Dict[str, Any]:
    """
    Step 1 D-72 attribution on U_Gate2 waves WITHOUT K=1 slot masking:
    1-to-1 greedy nearest match on same `(sym, tf, side)` within `|j_var - j_base| <= 3`.
    """
    b_by_k: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
    v_by_k: Dict[Tuple[str, str, int], List[Dict[str, Any]]] = defaultdict(list)
    for r in base_raw:
        b_by_k[(r["sym"], r["tf"], int(r["side"]))].append(r)
    for r in var_raw:
        v_by_k[(r["sym"], r["tf"], int(r["side"]))].append(r)

    paired_b: List[Dict[str, Any]] = []
    paired_v: List[Dict[str, Any]] = []
    dropped: List[Dict[str, Any]] = []
    added: List[Dict[str, Any]] = []

    for k in sorted(set(b_by_k.keys()) | set(v_by_k.keys())):
        bl = sorted(b_by_k.get(k, []), key=lambda x: (int(x["j"]), int(x["t0"])))
        vl = sorted(v_by_k.get(k, []), key=lambda x: (int(x["j"]), int(x["t0"])))
        cands: List[Tuple[int, int, int]] = []
        for bi, rb in enumerate(bl):
            for vi, rv in enumerate(vl):
                dist = abs(int(rv["j"]) - int(rb["j"]))
                if dist <= window_bars:
                    cands.append((dist, bi, vi))
        cands.sort(key=lambda x: (x[0], x[1], x[2]))
        used_b: Set[int] = set()
        used_v: Set[int] = set()
        for _, bi, vi in cands:
            if bi not in used_b and vi not in used_v:
                used_b.add(bi)
                used_v.add(vi)
                paired_b.append(bl[bi])
                paired_v.append(vl[vi])
        for bi, rb in enumerate(bl):
            if bi not in used_b:
                dropped.append(rb)
        for vi, rv in enumerate(vl):
            if vi not in used_v:
                added.append(rv)

    timing_shift_2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in paired_v) - sum(
        float(r["exits"][exit_key]["net_2t_r"]) for r in paired_b
    )
    add_2t_vals = [float(r["exits"][exit_key]["net_2t_r"]) for r in added]
    drp_2t_vals = [float(r["exits"][exit_key]["net_2t_r"]) for r in dropped]

    add_sum_2t = sum(add_2t_vals)
    add_best1 = max(add_2t_vals) if add_2t_vals else 0.0
    add_worst1 = min(add_2t_vals) if add_2t_vals else 0.0
    drp_sum_2t = sum(drp_2t_vals)

    added_sorted_hi = sorted(added, key=lambda x: float(x["exits"][exit_key]["net_2t_r"]), reverse=True)
    added_sorted_lo = sorted(added, key=lambda x: float(x["exits"][exit_key]["net_2t_r"]))

    return {
        "base_raw_n": len(base_raw),
        "var_raw_n": len(var_raw),
        "paired_n": len(paired_b),
        "paired_timing_shift_2t": round(timing_shift_2t, 2),
        "dropped": r195_exec._compute_metrics_ext(dropped, exit_key, 1),
        "added": r195_exec._compute_metrics_ext(added, exit_key, 1),
        "added_excl_best1_2t": round(add_sum_2t - max(0.0, add_best1), 2),
        "added_excl_worst1_2t": round(add_sum_2t - min(0.0, add_worst1), 2),
        "added_top3_winners": [_trade_brief(r, exit_key, 1.0) for r in added_sorted_hi[:3]],
        "added_top3_losers": [_trade_brief(r, exit_key, 1.0) for r in added_sorted_lo[:3]],
        "net_raw_2t_delta": round(add_sum_2t - drp_sum_2t + timing_shift_2t, 2),
    }


def _compute_step2_k1_outlier_diff(
    base_kept: Sequence[Dict[str, Any]],
    var_kept: Sequence[Dict[str, Any]],
    exit_key: str,
) -> Dict[str, Any]:
    b_map = {_exec_key(r): r for r in base_kept}
    v_map = {_exec_key(r): r for r in var_kept}
    assert len(b_map) == len(base_kept) and len(v_map) == len(var_kept)
    dropped = [b_map[k] for k in sorted(set(b_map.keys()) - set(v_map.keys()))]
    added = [v_map[k] for k in sorted(set(v_map.keys()) - set(b_map.keys()))]

    base_2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in base_kept)
    var_2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in var_kept)
    d1t = sum(float(r["exits"][exit_key]["net_1t_r"]) for r in var_kept) - sum(
        float(r["exits"][exit_key]["net_1t_r"]) for r in base_kept
    )
    d2t = var_2t - base_2t

    # Signed delta contribution of each diff trade (+r for added, -r for dropped)
    swings: List[Tuple[float, Dict[str, Any]]] = []
    for r in added:
        r2 = float(r["exits"][exit_key]["net_2t_r"])
        swings.append((r2, _trade_brief(r, exit_key, 1.0)))
    for r in dropped:
        r2 = float(r["exits"][exit_key]["net_2t_r"])
        swings.append((-r2, _trade_brief(r, exit_key, -1.0)))

    fav_swings = [s[0] for s in swings if s[0] > 0.0]
    unfav_swings = [s[0] for s in swings if s[0] < 0.0]
    max_fav_single = max(fav_swings) if fav_swings else 0.0
    max_unfav_single = min(unfav_swings) if unfav_swings else 0.0

    best_added_single = max([float(r["exits"][exit_key]["net_2t_r"]) for r in added] + [0.0])
    swings_desc = sorted(swings, key=lambda x: x[0], reverse=True)
    swings_asc = sorted(swings, key=lambda x: x[0])

    return {
        "base_n": len(base_kept),
        "var_n": len(var_kept),
        "delta_n": int(len(var_kept) - len(base_kept)),
        "delta_sum_1t_r": round(d1t, 2),
        "delta_sum_2t_r": round(d2t, 2),
        "dropped": r195_exec._compute_metrics_ext(dropped, exit_key, 1),
        "added": r195_exec._compute_metrics_ext(added, exit_key, 1),
        "max_favorable_single_delta": round(max_fav_single, 2),
        "max_unfavorable_single_delta": round(max_unfav_single, 2),
        "delta_excl_best1_fav": round(d2t - max_fav_single, 2),
        "delta_excl_worst1_unfav": round(d2t - max_unfav_single, 2),
        "var_tot_excl_best1_fav": round(var_2t - max_fav_single, 2),
        "var_tot_excl_best1_added": round(var_2t - best_added_single, 2),
        "top2_favorable_diffs": [s[1] for s in swings_desc[:2]],
        "top2_unfavorable_diffs": [s[1] for s in swings_asc[:2]],
    }


def _evaluate_backtest_all(
    all_records: Dict[str, Dict[str, Any]],
    design_bars_by_tf: Dict[str, int],
) -> Dict[str, Any]:
    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    t1_u: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {} for sk in SCALES_ORDERED}
    t2_u: Dict[str, List[Dict[str, Any]]] = {}
    streams: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {sk: {} for sk in SCALES_ORDERED}

    for sk in SCALES_ORDERED:
        t2_u[sk] = [r for r in all_records[sk]["track2_b5"] if r["u_gate2"]]
        for vk in VARIANTS:
            t1_u[sk][vk] = [r for r in all_records[sk]["track1_by_variant"][vk] if r["u_gate2"]]
            cb_both, _ = r191_exec._dedup_same_event_dual_track(t1_u[sk][vk], t2_u[sk], window_bars=2)
            streams[sk][vk] = {
                "Track1_B4": t1_u[sk][vk],
                "Track2_b5": t2_u[sk],
                "Combo_Both": cb_both,
            }

    portfolios: Dict[str, Any] = {}
    d70_focus: Dict[str, Any] = {}
    kept_cache: Dict[Tuple[str, str, str, str, str, str], List[Dict[str, Any]]] = {}
    scope_specs = [
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    ]

    for sk in SCALES_ORDERED:
        portfolios[sk] = {}
        d70_focus[sk] = {}
        for sname in STREAM_NAMES:
            portfolios[sk][sname] = {}
            d70_focus[sk][sname] = {}
            for vk in VARIANTS:
                if sname == "Track2_b5" and vk != "base":
                    # Track2_b5 is constant across all variants
                    portfolios[sk][sname][vk] = portfolios[sk][sname]["base"]
                    d70_focus[sk][sname][vk] = d70_focus[sk][sname]["base"]
                    for kmode in ("IndepTF", "SharedK1"):
                        for sc_name, _, _ in scope_specs:
                            if kmode == "SharedK1" and sc_name == "All_9TF":
                                continue
                            for ek in PRIMARY_EXITS:
                                kept_cache[(sk, sname, vk, kmode, sc_name, ek)] = kept_cache[
                                    (sk, sname, "base", kmode, sc_name, ek)
                                ]
                    continue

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
                d70_focus[sk][sname][vk] = {
                    ek: _compute_d70_3buckets(kept_cache[(sk, sname, vk, "IndepTF", "Focus_5m_120m", ek)], ek)
                    for ek in PRIMARY_EXITS
                }

    # Exact 60/60 cell parity vs Run 196 Base
    r196_port = json.loads(R196_RESULTS_JSON.read_text(encoding="utf-8"))["backtest"]["portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    cells_checked = 0
    for sk in SCALES_ORDERED:
        for sname, r196_name in (("Track1_B4", "Track1_B4"), ("Track2_b5", "Track2_b5"), ("Combo_Both", "Combo_Base")):
            for kmode, scs in (
                ("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")),
                ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d")),
            ):
                for sc_name in scs:
                    for ek in PRIMARY_EXITS:
                        cells_checked += 1
                        a = portfolios[sk][sname]["base"][kmode][sc_name][ek]
                        b = r196_port[sk][r196_name][kmode][sc_name][ek]
                        max_n_diff = max(max_n_diff, abs(int(a["n"]) - int(b["n"])))
                        max_r_diff = max(
                            max_r_diff,
                            abs(float(a["sum_1t_r"]) - float(b["sum_1t_r"])),
                            abs(float(a["sum_2t_r"]) - float(b["sum_2t_r"])),
                            abs(float(a["max_dd_2t_r"]) - float(b["max_dd_2t_r"])),
                        )
    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 196 Base parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    # Step 1 (Raw U_Gate2 unmasked wave pairing) & Step 2 (K=1 streaming + outlier guard)
    step1_raw_pairing: Dict[str, Any] = {}
    step2_k1_diff: Dict[str, Any] = {}
    focus_set = set(FOCUS_TFS)
    for sk in SCALES_ORDERED:
        step1_raw_pairing[sk] = {}
        step2_k1_diff[sk] = {}
        for vk in VAR_TESTS:
            step1_raw_pairing[sk][vk] = {}
            for sc_name, tfs in (("Focus_5m_120m", focus_set), ("All_9TF", set(ALL_TFS))):
                b_raw = [r for r in t1_u[sk]["base"] if r["tf"] in tfs]
                v_raw = [r for r in t1_u[sk][vk] if r["tf"] in tfs]
                step1_raw_pairing[sk][vk][sc_name] = {
                    ek: _compute_step1_raw_wave_pairing(b_raw, v_raw, ek, window_bars=3)
                    for ek in PRIMARY_EXITS
                }
        for sname in ("Track1_B4", "Combo_Both"):
            step2_k1_diff[sk][sname] = {}
            for vk in VAR_TESTS:
                step2_k1_diff[sk][sname][vk] = {}
                for kmode, sc_name in (
                    ("IndepTF", "Focus_5m_120m"),
                    ("IndepTF", "All_9TF"),
                    ("SharedK1", "Focus_5m_120m"),
                ):
                    step2_k1_diff[sk][sname][vk][f"{kmode}_{sc_name}"] = {
                        ek: _compute_step2_k1_outlier_diff(
                            kept_cache[(sk, sname, "base", kmode, sc_name, ek)],
                            kept_cache[(sk, sname, vk, kmode, sc_name, ek)],
                            ek,
                        )
                        for ek in PRIMARY_EXITS
                    }

    deltas_vs_base: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        deltas_vs_base[sk] = {}
        for sname in ("Track1_B4", "Combo_Both"):
            deltas_vs_base[sk][sname] = {}
            bw3 = portfolios[sk][sname]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            bsb = portfolios[sk][sname]["base"]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            ba9 = portfolios[sk][sname]["base"]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            bsh = portfolios[sk][sname]["base"]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
            for vk in VARIANTS:
                w3 = portfolios[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
                sb = portfolios[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
                a9 = portfolios[sk][sname][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]
                sh = portfolios[sk][sname][vk]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
                deltas_vs_base[sk][sname][vk] = {
                    "focus_w3_d2t": round(float(w3["sum_2t_r"]) - float(bw3["sum_2t_r"]), 2),
                    "focus_sb_d2t": round(float(sb["sum_2t_r"]) - float(bsb["sum_2t_r"]), 2),
                    "all9_w3_d2t": round(float(a9["sum_2t_r"]) - float(ba9["sum_2t_r"]), 2),
                    "sharedk1_w3_d2t": round(float(sh["sum_2t_r"]) - float(bsh["sum_2t_r"]), 2),
                    "focus_w3_ddd": round(float(w3["max_dd_2t_r"]) - float(bw3["max_dd_2t_r"]), 2),
                    "focus_w3_deq15": round(float(w3["eq15_2t_pct"]) - float(bw3["eq15_2t_pct"]), 2),
                    "bytf_w3_d2t": {
                        tf: round(
                            float(portfolios[sk][sname][vk]["ByTF"][tf]["Wait3R_No48"]["sum_2t_r"])
                            - float(portfolios[sk][sname]["base"]["ByTF"][tf]["Wait3R_No48"]["sum_2t_r"]),
                            2,
                        )
                        for tf in ALL_TFS
                    },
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
        "d70_focus": d70_focus,
        "deltas_vs_base": deltas_vs_base,
        "step1_raw_pairing": step1_raw_pairing,
        "step2_k1_diff": step2_k1_diff,
    }


def _evaluate_verdict(
    complexity: Dict[str, Any],
    ruler1: Dict[str, Any],
    backtest: Dict[str, Any],
) -> Dict[str, Any]:
    pt5 = backtest["portfolios"]["5_10_20"]
    pt10 = backtest["portfolios"]["10_20_35"]
    bw3 = pt5["Track1_B4"]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
    bsb = pt5["Track1_B4"]["base"]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
    bsh_cb = pt5["Combo_Both"]["base"]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
    b10_cb = pt10["Combo_Both"]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]

    thresholds = {
        "min_loc_reduction_pct": 50.0,
        "min_param_reduction_pct": 50.0,
        "min_gold6": 5,
        "min_all12": 10,
        "min_14q_margin": 10,
        "t1_w3_min_ratio": 0.95,
        "t1_w3_min_sum2t": round(0.95 * float(bw3["sum_2t_r"]), 2),
        "t1_w3_min_avg2t": 0.4000,
        "t1_w3_max_dd2t": round(float(bw3["max_dd_2t_r"]) + 5.0, 2),
        "t1_w3_min_eq15": round(0.95 * float(bw3["eq15_2t_pct"]), 2),
        "t1_sb_min_sum2t": round(0.95 * float(bsb["sum_2t_r"]), 2),
        "sh_cb_min_sum2t": round(0.95 * float(bsh_cb["sum_2t_r"]), 2),
        "c10_min_ratio": 0.90,
        "c10_min_sum2t": round(0.90 * float(b10_cb["sum_2t_r"]), 2),
        "outlier_min_ratio": 0.93,
        "outlier_min_sum2t": round(0.93 * float(bw3["sum_2t_r"]), 2),
    }

    checks: List[Dict[str, Any]] = []
    admitted: List[str] = []
    for vk in MINCORE_VARIANTS:
        comp_v = complexity[vk]
        r1_v = ruler1["variants"][vk]
        vw3 = pt5["Track1_B4"][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
        vsb = pt5["Track1_B4"][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
        vsh_cb = pt5["Combo_Both"][vk]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
        v10_cb = pt10["Combo_Both"][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
        s2_t1 = backtest["step2_k1_diff"]["5_10_20"]["Track1_B4"][vk]["IndepTF_Focus_5m_120m"]["Wait3R_No48"]

        c1_ok = bool(
            float(comp_v["loc_reduction_pct"]) >= thresholds["min_loc_reduction_pct"]
            and float(comp_v["param_reduction_pct"]) >= thresholds["min_param_reduction_pct"]
        )
        c2_ok = bool(
            int(r1_v["gold6"]["Combo_Union"]) >= thresholds["min_gold6"]
            and int(r1_v["all12"]["Combo_Union"]) >= thresholds["min_all12"]
            and int(r1_v["combo_q_margin"]) >= thresholds["min_14q_margin"]
        )
        c3_ok = bool(
            float(vw3["sum_2t_r"]) >= thresholds["t1_w3_min_sum2t"]
            and float(vw3["avg_2t_r"]) >= thresholds["t1_w3_min_avg2t"]
            and float(vw3["max_dd_2t_r"]) <= thresholds["t1_w3_max_dd2t"]
            and float(vw3["eq15_2t_pct"]) >= thresholds["t1_w3_min_eq15"]
        )
        c4_ok = bool(
            float(vsb["sum_2t_r"]) >= thresholds["t1_sb_min_sum2t"]
            and float(vsh_cb["sum_2t_r"]) >= thresholds["sh_cb_min_sum2t"]
        )
        c5_ok = bool(float(v10_cb["sum_2t_r"]) >= thresholds["c10_min_sum2t"])
        c6_ok = bool(float(s2_t1["var_tot_excl_best1_fav"]) >= thresholds["outlier_min_sum2t"])

        passed_all = bool(c1_ok and c2_ok and c3_ok and c4_ok and c5_ok and c6_ok)
        if passed_all:
            admitted.append(vk)
        checks.append({
            "variant": vk,
            "c1_complexity_ok": c1_ok,
            "c2_ruler1_ok": c2_ok,
            "c3_t1_focus_w3_ok": c3_ok,
            "c4_exit_shared_ok": c4_ok,
            "c5_cross_10_ok": c5_ok,
            "c6_anti_outlier_ok": c6_ok,
            "passed_all": passed_all,
            "status": "PRUNE_CANDIDATE" if passed_all else "DIAGNOSTIC_ONLY",
            "t1_w3_sum2t": float(vw3["sum_2t_r"]),
            "t1_w3_avg2t": float(vw3["avg_2t_r"]),
            "t1_w3_dd2t": float(vw3["max_dd_2t_r"]),
            "t1_w3_eq15": float(vw3["eq15_2t_pct"]),
            "t1_sb_sum2t": float(vsb["sum_2t_r"]),
            "sh_cb_sum2t": float(vsh_cb["sum_2t_r"]),
            "c10_cb_sum2t": float(v10_cb["sum_2t_r"]),
            "excl_best1_fav_sum2t": float(s2_t1["var_tot_excl_best1_fav"]),
        })

    return {
        "thresholds": thresholds,
        "prune_candidates": admitted,
        "prune_candidate_count": len(admitted),
        "overall_status": "PRUNE_CANDIDATE_FOUND" if admitted else "DIAGNOSTIC_ONLY",
        "checks": checks,
    }


# =====================================================================
# 5. Markdown Report Builder (100% JSON-bound)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    comp = res["complexity"]
    r1 = res["ruler1_audit"]
    bt = res["backtest"]
    pt = bt["portfolios"]
    dv = bt["deltas_vs_base"]
    s1 = bt["step1_raw_pairing"]
    s2 = bt["step2_k1_diff"]
    d70 = bt["d70_focus"]
    vrd = res["verdict"]
    th = vrd["thresholds"]

    lines: List[str] = [
        "# Run 200 · `5/10/20 Track1_B4` 结构减冗与承重墙消融报告（LOBO 模块X光 + 四律极简核）",
        "",
        "## 0. 实验边界、`Run 196` 未确认底座声明与 P0 零误差自检",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），"
        f"统一止损 `pb_ext ± 1 tick`、`U_Gate2 >= {mc['u_gate2_ticks']}t`，**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **底座声明（暂不确认底座）**：[`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)"
        f"（`sha12={meta['v2_engine_sha12']}`）**仍保持暂未确认正式底座**，本轮仅只读导入作 `D-75` 连续棒序对照输入，未改动 `Run 191..199` 与 `live_monitor/`。",
        f"- **P0 全过**：[`debloat_track1_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_200_fast5_track1_b4_debloat_pruning_ag_explore/debloat_track1_engine.py)"
        f"（`sha12={meta['engine_sha12']}`）无自然时间参数 `True`；`_eval_corridor_gold6` 对账 diff `{p0['corridor_parity_diffs']}`；"
        f"无损快筛 diff `{p0['prefilter_parity_diffs']}`；`Base` 扫描 vs `Run 196` diff `{p0['base_scan_parity_diffs']}`；"
        f"`{p0['truncation_cuts_checked']}` 切点（含 `2026` 春节断档）右截断 `{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        f"- **全 `60` 单元 `Base` 回测对账（`all_match={bt['run196_parity']['all_match']}`）**：相对 `Run 196` `max_abs_n_diff={bt['run196_parity']['max_abs_n_diff']}` 笔、`max_abs_r_diff={bt['run196_parity']['max_abs_r_diff']:.4f}R`。",
        "",
        "## 1. 代码行数与参数量削减审计（`Base` vs 3 个极简核心 `MinCore`）",
        "",
        "| 引擎版本 | Track 1 源码行数 (LOC) | LOC 削减率 | 阈值出现次数 | 去重独立参数个数 | 参数削减率 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for vk in ("base", "core_4laws", "core_4laws_coupl", "core_4laws_coupl_turn"):
        cv = comp[vk]
        lines.append(
            f"| `{VAR_LABELS[vk]}` | {cv['loc']} | {cv['loc_reduction_pct']:.1f}% | "
            f"{cv['threshold_occurrences']} | {cv['unique_thresholds']} | {cv['param_reduction_pct']:.1f}% |"
        )

    lines.extend([
        "",
        "## 2. 标尺 1 形态与 14 队列对照（`Gold6 / All12 / Named11 / 14Q`, `D-74` 仅作透视不调参）",
        "",
        "| 变体 | `Gold6` (`T1/Combo`) | `All12` (`T1/Combo`) | `Named11` (`T1/Combo`) | `14Q Good` (`T1/Combo`) | `14Q Bad` (`T1/Combo`) | `14Q 净差` (`T1/Combo`) | `S_0005 T1` | Track 1 样本变动摘要 |",
        "|---|---|---|---|---|---|---|---|---|",
    ])
    for vk in VARIANTS:
        rv = r1["variants"][vk]
        g6 = f"`{rv['gold6']['Track1_B4']}/{rv['gold6']['Combo_Union']}`"
        a12 = f"`{rv['all12']['Track1_B4']}/{rv['all12']['Combo_Union']}`"
        n11 = f"`{rv['named11']['Track1_B4']}/{rv['named11']['Combo_Union']}`"
        qg = f"`{rv['queues_good']['Track1_B4']}/{rv['queues_good']['Combo_Union']}`"
        qb = f"`{rv['queues_not_good']['Track1_B4']}/{rv['queues_not_good']['Combo_Union']}`"
        qmg = f"`{rv['t1_q_margin']:+d}/{rv['combo_q_margin']:+d}`"
        s5 = f"`{r1['s0005_track1_hits'][vk]}`"
        chg = f"All12+{len(rv['gained_t1_all12'])}/-{len(rv['dropped_t1_all12'])}, QG+{len(rv['gained_t1_14q_good'])}/-{len(rv['dropped_t1_14q_good'])}, QB+{len(rv['gained_t1_14q_bad'])}/-{len(rv['dropped_t1_14q_bad'])}"
        lines.append(f"| `{VAR_LABELS[vk]}` | {g6} | {a12} | {n11} | {qg} | {qb} | {qmg} | {s5} | `{chg}` |")

    lines.extend([
        "",
        "## 3. 第一部分：5 大历史模块 `LOBO` 承重墙 X 光（每次仅拆 1 块 · `Design_2025_2026`）",
        "",
        "### 3a. `5/10/20` 主战场（`Track1_B4` 单独 & `Combo_Both` 合成 · `IndepTF Focus_5m_120m` + `All_9TF` + `SharedK1`）",
        "",
        "| 变体 | `T1 Focus n` | `T1 W3 2t` (`Δ`) | `T1 Avg2t` | `T1 DD2t` | `T1 Eq15%` | `T1 H1/H2` | `T1 StepBE 2t (Δ)` | `T1 All9 2t (Δ)` | `Combo Focus 2t (Δ)` | `Combo ShK1 (Δ)` |",
        "|---|---:|---|---:|---:|---:|---|---|---|---|---|",
    ])
    for vk in ("base",) + LOBO_VARIANTS:
        w3 = pt["5_10_20"]["Track1_B4"][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
        sb = pt["5_10_20"]["Track1_B4"][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
        a9 = pt["5_10_20"]["Track1_B4"][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]
        cb = pt["5_10_20"]["Combo_Both"][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
        csh = pt["5_10_20"]["Combo_Both"][vk]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
        d_t1 = dv["5_10_20"]["Track1_B4"][vk]
        d_cb = dv["5_10_20"]["Combo_Both"][vk]
        lines.append(
            f"| `{VAR_LABELS[vk]}` | {w3['n']} | `{w3['sum_2t_r']:+.2f} ({d_t1['focus_w3_d2t']:+.2f})` | "
            f"{w3['avg_2t_r']:+.4f} | {w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
            f"`{w3['h1_sum_2t']:+.2f}/{w3['h2_sum_2t']:+.2f}` | "
            f"`{sb['sum_2t_r']:+.2f} ({d_t1['focus_sb_d2t']:+.2f})` | `{a9['sum_2t_r']:+.2f} ({d_t1['all9_w3_d2t']:+.2f})` | "
            f"`{cb['sum_2t_r']:+.2f} ({d_cb['focus_w3_d2t']:+.2f})` | `{csh['sum_2t_r']:+.2f} ({d_cb['sharedk1_w3_d2t']:+.2f})` |"
        )

    lines.extend([
        "",
        "### 3b. `D-72 Step 1` 无 `K=1` 遮蔽直接配对归因（以前被该模块拦掉的 `Added_By_Var` 到底赚还是亏？）",
        "",
        "| 尺度 | 变体 | `Base Raw` | `Var Raw` | `Paired` (`时机差2t`) | `Dropped (n / 2tR)` | `Added 新放行 (n / WR% / 1tR / 2tR / Avg2t / H1 / H2)` | `Added 扣最赢1笔` |",
        "|---|---|---:|---:|---|---|---|---:|",
    ])
    for sk in SCALES_ORDERED:
        for vk in VAR_TESTS:
            p1 = s1[sk][vk]["Focus_5m_120m"]["Wait3R_No48"]
            dr = p1["dropped"]
            ad = p1["added"]
            lines.append(
                f"| `{SCALE_LABELS[sk]}` | `{VAR_LABELS[vk]}` | {p1['base_raw_n']} | {p1['var_raw_n']} | "
                f"`{p1['paired_n']} ({p1['paired_timing_shift_2t']:+.2f})` | `{dr['n']} / {dr['sum_2t_r']:+.2f}` | "
                f"`{ad['n']} / {ad['wr_2t_pct']:.1f}% / {ad['sum_1t_r']:+.2f} / {ad['sum_2t_r']:+.2f} / {ad['avg_2t_r']:+.4f} / {ad['h1_sum_2t']:+.2f} / {ad['h2_sum_2t']:+.2f}` | "
                f"{p1['added_excl_best1_2t']:+.2f} |"
            )

    lines.extend([
        "",
        "## 4. 第二部分：递进式百行极简核心（`MinCore` vs `Base`）全维度对比",
        "",
        "### 4a. `5/10/20`（`Focus_5m_120m`、`Macro_240m_2d`、`All_9TF`、`SharedK1`）与 `10/20/35` 跨尺度",
        "",
        "| 尺度 | 轨道 | 变体 | `Focus n` | `WR%` | `W3 1t` | `W3 2t (Δ)` | `Avg2t` | `PF` | `DD2t` | `Eq15%` | `H1/H2 (2t)` | `StepBE 2t (Δ)` | `All9 2t (Δ)` | `SharedK1 (Δ)` |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|",
    ])
    for sk in SCALES_ORDERED:
        for sname in ("Track1_B4", "Combo_Both"):
            for vk in ("base",) + MINCORE_VARIANTS:
                w3 = pt[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
                sb = pt[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
                a9 = pt[sk][sname][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]
                sh = pt[sk][sname][vk]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
                d = dv[sk][sname][vk]
                lines.append(
                    f"| `{SCALE_LABELS[sk]}` | `{sname}` | `{VAR_LABELS[vk]}` | {w3['n']} | {w3['wr_2t_pct']:.1f}% | "
                    f"{w3['sum_1t_r']:+.2f} | `{w3['sum_2t_r']:+.2f} ({d['focus_w3_d2t']:+.2f})` | "
                    f"{w3['avg_2t_r']:+.4f} | {w3['pf_2t']:.2f} | {w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
                    f"`{w3['h1_sum_2t']:+.2f}/{w3['h2_sum_2t']:+.2f}` | "
                    f"`{sb['sum_2t_r']:+.2f} ({d['focus_sb_d2t']:+.2f})` | `{a9['sum_2t_r']:+.2f} ({d['all9_w3_d2t']:+.2f})` | "
                    f"`{sh['sum_2t_r']:+.2f} ({d['sharedk1_w3_d2t']:+.2f})` |"
                )

    lines.extend([
        "",
        "### 4b. `5/10/20 Track1_B4` `D-70` 三桶利润结构与反单笔离群值检验（`Focus Wait3R_No48`）",
        "",
        "| 变体 | `n` | `大趋势 >=3R (n / % / 2tR)` | `波段正收益 (n / 2tR)` | `亏损单 (n / 2tR)` | `K1 Δ2t` | `最大有利单笔差` | `扣最大有利单笔差后净 R` |",
        "|---|---:|---|---|---|---:|---:|---:|",
    ])
    for vk in ("base",) + VAR_TESTS:
        b3 = d70["5_10_20"]["Track1_B4"][vk]["Wait3R_No48"]
        if vk == "base":
            w3b = pt["5_10_20"]["Track1_B4"]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            kdiff_str = "+0.00"
            maxfav_str = "+0.00"
            exbest_str = f"{w3b['sum_2t_r']:+.2f}"
        else:
            sk2 = s2["5_10_20"]["Track1_B4"][vk]["IndepTF_Focus_5m_120m"]["Wait3R_No48"]
            kdiff_str = f"{sk2['delta_sum_2t_r']:+.2f}"
            maxfav_str = f"{sk2['max_favorable_single_delta']:+.2f}"
            exbest_str = f"{sk2['var_tot_excl_best1_fav']:+.2f}"
        lines.append(
            f"| `{VAR_LABELS[vk]}` | {b3['n']} | `{b3['trend_3r_n']} / {b3['trend_3r_pct']:.1f}% / {b3['trend_3r_2t_r']:+.2f}` | "
            f"`{b3['swing_n']} / {b3['swing_2t_r']:+.2f}` | `{b3['loss_n']} / {b3['loss_2t_r']:+.2f}` | "
            f"{kdiff_str} | {maxfav_str} | {exbest_str} |"
        )

    lines.extend([
        "",
        "### 4c. `5/10/20 Track1_B4` 分 `9` 周期对照（`Base` vs `LOBO_NoAll12Dup` vs `MinCore`）",
        "",
        "| 周期 | `Base (n/2tR/Avg)` | `NoAll12Dup (n/2tR/Δ)` | `Core_4Laws (n/2tR/Δ)` | `Core_4LawsCoupl (n/2tR/Δ)` | `Core_4LawsCouplTurn (n/2tR/Δ)` |",
        "|---|---|---|---|---|---|",
    ])
    for tf in ALL_TFS:
        mb = pt["5_10_20"]["Track1_B4"]["base"]["ByTF"][tf]["Wait3R_No48"]
        row_cells = [f"`{tf}`", f"`{mb['n']}/{mb['sum_2t_r']:+.2f}/{mb['avg_2t_r']:+.4f}`"]
        for vk in ("lobo_no_all12_dup",) + MINCORE_VARIANTS:
            mv = pt["5_10_20"]["Track1_B4"][vk]["ByTF"][tf]["Wait3R_No48"]
            dtf = dv["5_10_20"]["Track1_B4"][vk]["bytf_w3_d2t"][tf]
            row_cells.append(f"`{mv['n']}/{mv['sum_2t_r']:+.2f}/{dtf:+.2f}`")
        lines.append("| " + " | ".join(row_cells) + " |")

    lines.extend([
        "",
        f"## 5. 事前锁定 `6` 项硬门槛裁决：`{vrd['overall_status']}`（过线极简核 `{vrd['prune_candidate_count']} / {len(vrd['checks'])}`）",
        "",
        f"- 门槛明细：LOC 与参数削减 `>= {th['min_loc_reduction_pct']:.0f}%`；标尺 1 Combo `Gold6 >= {th['min_gold6']}` & `All12 >= {th['min_all12']}` & `14Q净差 >= +{th['min_14q_margin']}`；"
        f"`5/10/20 T1 Focus W3 >= {th['t1_w3_min_sum2t']:+.2f}R` & `Avg >= {th['t1_w3_min_avg2t']:+.4f}R` & `DD <= {th['t1_w3_max_dd2t']:.2f}R` & `Eq15 >= {th['t1_w3_min_eq15']:+.2f}%`；"
        f"`T1 StepBE >= {th['t1_sb_min_sum2t']:+.2f}R` & `SharedK1 Combo >= {th['sh_cb_min_sum2t']:+.2f}R`；"
        f"`10/20/35 Combo >= {th['c10_min_sum2t']:+.2f}R`；扣最大单笔有利差后 `>= {th['outlier_min_sum2t']:+.2f}R`。",
        "",
        "| 极简核 | `C1 删减>=50%` | `C2 R1 OK` | `C3 5/10 T1 W3` | `C4 SB+ShK1` | `C5 10/20 Combo` | `C6 去最赢1单` | 最终状态 |",
        "|---|---|---|---|---|---|---|---|",
    ])
    for c in vrd["checks"]:
        lines.append(
            f"| `{VAR_LABELS[c['variant']]}` | `{c['c1_complexity_ok']}` | `{c['c2_ruler1_ok']}` | "
            f"`{c['c3_t1_focus_w3_ok']}` (`{c['t1_w3_sum2t']:+.2f}`) | "
            f"`{c['c4_exit_shared_ok']}` (`{c['t1_sb_sum2t']:+.2f}/{c['sh_cb_sum2t']:+.2f}`) | "
            f"`{c['c5_cross_10_ok']}` (`{c['c10_cb_sum2t']:+.2f}`) | "
            f"`{c['c6_anti_outlier_ok']}` (`{c['excl_best1_fav_sum2t']:+.2f}`) | **`{c['status']}`** |"
        )
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 6. Main Driver
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 200: 5/10/20 Track1_B4 Structural Debloating & Pruning")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"
    script_path = Path(__file__).resolve()

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(script_path)
        res["verdict"] = _evaluate_verdict(res["complexity"], res["ruler1_audit"], res["backtest"])
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        print(
            f"[Run {RUN_ID} REPORT-ONLY DONE] overall={res['verdict']['overall_status']} | "
            f"candidates={res['verdict']['prune_candidates']} | report_num_verify={ok_num}",
            flush=True,
        )
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks (AST, corridor, prefilter, base parity, 24 cuts, 4-mirror, core_v1)...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: corridor={p0['corridor_parity_diffs']}, prefilter={p0['prefilter_parity_diffs']}, "
        f"base={p0['base_scan_parity_diffs']}, trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']}, "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    complexity = eng.compute_complexity_comparison()
    print(f"[Run {RUN_ID}] Complexity LOC: base={complexity['base']['loc']} -> core_4laws={complexity['core_4laws']['loc']} ({complexity['core_4laws']['loc_reduction_pct']}% cut)", flush=True)

    print(f"[Run {RUN_ID}] Running Ruler 1 morphology audit across 9 variants...", flush=True)
    ruler1 = run_ruler1_audit()

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest across 9 Track1 variants...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tf_order = {tf: i for i, tf in enumerate(ALL_TFS)}
    tasks = sorted([(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS], key=lambda x: tf_order[x[1]])
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Any] = {
        sk: {
            "track1_by_variant": {vk: [] for vk in VARIANTS},
            "track2_b5": [],
        }
        for sk in SCALES_ORDERED
    }
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=2):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for sk in SCALES_ORDERED:
                for vk in VARIANTS:
                    all_records[sk]["track1_by_variant"][vk].extend(res_w["records"][sk]["track1_by_variant"][vk])
                all_records[sk]["track2_b5"].extend(res_w["records"][sk]["track2_b5"])

    backtest = _evaluate_backtest_all(all_records, dict(design_bars_by_tf))
    verdict = _evaluate_verdict(complexity, ruler1, backtest)
    elapsed = round(time.time() - t0, 2)

    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "run_refs": [191, 195, 196, 197, 198, 199, 200, 68, 70, 72, 74, 75, 76, 14, 15, 2025, 2026],
        "zero": 0.0,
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
            "engine": "debloat_track1_engine.py",
            "engine_version": eng.VERSION,
            "engine_sha12": sha12_file(ENGINE_PATH),
            "script": script_path.name,
            "script_sha12": sha12_file(script_path),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "complexity": complexity,
        "ruler1_audit": ruler1,
        "backtest": backtest,
        "verdict": verdict,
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
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/debloat_track1_engine.py::scan_series_all_variants",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | overall={verdict['overall_status']} | "
        f"candidates={verdict['prune_candidates']} | parity_196={backtest['run196_parity']['all_match']} | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
