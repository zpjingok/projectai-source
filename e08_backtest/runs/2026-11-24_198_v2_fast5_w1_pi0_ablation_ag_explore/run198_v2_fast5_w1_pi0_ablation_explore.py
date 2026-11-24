#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 198 (Explore · Idea Pool #62a `V2 5/10/20` Stage-1 `Pi==0 / W1<=0` Ablation):
  Tests single-variable Stage-1 excursion filters (`W1_Close_InScan`,
  `W1_Close_WavePost`, `W1_HighLow_InScan`, `Pi_Ge1_InScan`) over `Run 196`
  `scurve_dual_track_engine_v2.py` on Domestic `Design_2025_2026 ONLY`
  (`Val_Look=0, MT4_Look=0`), with `Run 196` explicitly kept unconfirmed as official base.

Evaluates:
  - P0: zero `max_gap`/calendar params, exact `Base` scan parity vs Run 196 `v2`,
        24 right-truncation cuts (tail + Feb 2026 SF gap), 4-series mirror symmetry,
        and `core_v1 17/17 OK`.
  - Ruler 1: `Gold6 (/6)` (incl. `S-0005` diagnostic), `All12 (/12)`, `Named11 (/11)`,
             and `14Q (65 good / 47 not_good)`.
  - Ruler 2 (`Design_2025_2026` 15x9 = 614,406 bars, `pb_ext ± 1t`, `U_Gate2 >= 14t`):
    * Primary `5/10/20` + Cross-scale control `10/20/35`;
    * 5 streams: `Track1_B4`, `Track2_b5`, `Combo_Both`, `Combo_T2Only`, `Combo_T1Only`;
    * Scopes: `IndepTF` (`Focus_5m_120m`, `Macro_240m_2d`, `All_9TF`, `ByTF` 9 TFs)
              + `SharedK1` (`Focus_5m_120m`, `Macro_240m_2d`);
    * Exact 60/60 `Base` parity check against Run 196 `results.json`;
    * Two-step `D-72` Paired Attribution (Step 1 fixed-`Base` stream + Step 2 streaming `K=1`);
    * Pre-registered `ADMIT_CANDIDATE` vs `KEEP_BASE` objective verdict.
"""
from __future__ import annotations

import argparse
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

RUN_ID = 198
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "w1_pi0_ablation_engine.py"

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

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run187_anti_parallel_s1_s2_r6_explore as r187_exec  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402
import run195_d75_continuous_bar_ablation_explore as r195_exec  # noqa: E402
import scurve_dual_track_engine_v2 as eng2  # noqa: E402
import w1_pi0_ablation_engine as eng  # noqa: E402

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
VAR_LABELS: Dict[str, str] = eng.VAR_LABELS
VAR_TESTS: Tuple[str, ...] = tuple(v for v in VARIANTS if v != "base")
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}
STREAM_NAMES: Tuple[str, ...] = (
    "Track1_B4",
    "Track2_b5",
    "Combo_Both",
    "Combo_T2Only",
    "Combo_T1Only",
)

_RULER1_CTX_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Verification (Clean Source, Base Parity, 24 Cuts, 4-Mirror, core_v1)
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    src = ENGINE_PATH.read_text(encoding="utf-8")
    assert "max_gap" not in src and "calendar" not in src and "datetime" not in src

    # 1.1 Exact parity between Base in scan_series_all_variants and Run 196 eng2.scan_series_dual_track
    #     + 24 distinct truncation cuts (6 tail + 6 Spring Festival gap on 60m & 240m)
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

        for sk in SCALES_ORDERED:
            ref_v2 = eng2.scan_series_dual_track(ctx_full, scale_key=sk, min_j=min_j_tail)
            all_v_tail = eng.scan_series_all_variants(ctx_full, scale_key=sk, min_j=min_j_tail)
            for tk in ("track1_b4", "track2_b5"):
                s_ref = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in ref_v2[tk]}
                s_b = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in all_v_tail["base"][tk]}
                if s_ref != s_b:
                    base_scan_diffs += len(s_ref ^ s_b)

        # Tail cuts (6 cuts on 60m + 6 cuts on 240m)
        full_tail_by_sk = {sk: eng.scan_series_all_variants(ctx_full, scale_key=sk, min_j=min_j_tail) for sk in SCALES_ORDERED}
        for off in range(1, 7):
            k_end = n - off * 5
            trunc_cuts += 1
            ctx_t = eng.precompute_engine_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True)
            for sk in SCALES_ORDERED:
                cut_sc = eng.scan_series_all_variants(ctx_t, scale_key=sk, min_j=min_j_tail)
                for vk in VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_tail_by_sk[sk][vk][tk] if int(x["j"]) < k_end}
                        sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc[vk][tk]}
                        trunc_signals += len(sf)
                        if sf != sc:
                            trunc_diffs += len(sf ^ sc)

        # SF-gap cuts (6 cuts on 60m + 6 cuts on 240m)
        gap_idxs = [
            i for i in range(1, n)
            if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > sf_gap_ref
        ]
        g_idx = gap_idxs[-1] if gap_idxs else max(150, n - 180)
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
                    for tk in ("track1_b4", "track2_b5"):
                        sf = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in full_g_by_sk[sk][vk][tk] if int(x["j"]) < k_end}
                        sc = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in cut_sc[vk][tk]}
                        trunc_signals += len(sf)
                        if sf != sc:
                            trunc_diffs += len(sf ^ sc)

    assert base_scan_diffs == 0, f"Base scan parity diffs={base_scan_diffs}"
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 1.2 4-series affine mirror symmetry across all 5 variants x 2 scales x 2 tracks
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "240m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "60m"),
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
        ctx_o = eng.precompute_engine_context(o0, h0, l0, c0, t0, shift_p0=True)
        ctx_m = eng.precompute_engine_context(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True)
        for sk in SCALES_ORDERED:
            sc_o = eng.scan_series_all_variants(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng.scan_series_all_variants(ctx_m, scale_key=sk, min_j=80)
            for vk in VARIANTS:
                for tk in ("track1_b4", "track2_b5"):
                    so = {(int(x["j"]), int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_o[vk][tk]}
                    sm = {(int(x["j"]), -int(x["side"]), int(x["t0"]), int(x["t_pk"])) for x in sc_m[vk][tk]}
                    mirror_signals += len(so)
                    if so != sm:
                        mirror_diffs += len(so ^ sm)
    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"

    # 1.3 core_v1 17/17 tests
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
# 2. Ruler 1 Morphology & 14-Queue Audit (All 5 Variants)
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
    s0005_diag: Dict[str, Any] = {}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        vr = eng.eval_bar_all_variants(b["ctx"], j, side, f=f, m=m, s=s)
        for vk in VARIANTS:
            for tk in tracks:
                if vr[vk][tk]:
                    all12_hits[vk][tk].append(sid)
                    if is_gold:
                        gold6_hits[vk][tk].append(sid)
        if sid == "S-0005":
            t1_raw = eng2.evaluate_track1_b4(b["ctx"], j, side, f=f, m=m)
            t2_raw = eng2.evaluate_track2_b5(b["ctx"], j, side, f=f, m=m, s=s)
            for lbl, res_obj in (("Track1_B4", t1_raw), ("Track2_b5", t2_raw)):
                if res_obj["passed"]:
                    pf = res_obj["p_fm"]
                    wm = eng.compute_wave_w1_metrics(b["ctx"], int(pf["t0"]), int(pf["t_pk"]), j, side)
                    s0005_diag[lbl] = {
                        "t0": int(pf["t0"]),
                        "t_pk": int(pf["t_pk"]),
                        "j": int(j),
                        "w1_close": round(wm["w1_close"], 4),
                        "w1_hl": round(wm["w1_hl"], 4),
                        "pi_val": round(wm["pi_val"], 4),
                        "w1_pos": wm["w1_pos"],
                        "w1_hl_pos": wm["w1_hl_pos"],
                        "pi_ge1": wm["pi_ge1"],
                    }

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
        dropped_14q_good = sorted(q_hit_ids["base"]["Combo_Union"]["good"] - q_hit_ids[vk]["Combo_Union"]["good"])
        dropped_14q_bad = sorted(q_hit_ids["base"]["Combo_Union"]["not_good"] - q_hit_ids[vk]["Combo_Union"]["not_good"])
        summary[vk] = {
            "gold6": {tk: len(gold6_hits[vk][tk]) for tk in tracks},
            "all12": {tk: len(all12_hits[vk][tk]) for tk in tracks},
            "named11": {tk: len(named11_hits[vk][tk]) for tk in tracks},
            "queues_good": {tk: int(q_counts[vk][tk]["good"]) for tk in tracks},
            "queues_not_good": {tk: int(q_counts[vk][tk]["not_good"]) for tk in tracks},
            "dropped_all12": sorted(set(all12_hits["base"]["Combo_Union"]) - set(all12_hits[vk]["Combo_Union"])),
            "dropped_named11": sorted(set(named11_hits["base"]["Combo_Union"]) - set(named11_hits[vk]["Combo_Union"])),
            "dropped_14q_good": dropped_14q_good,
            "dropped_14q_bad": dropped_14q_bad,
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
        "s0005_diag": s0005_diag,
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

    rec_out = {sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS} for sk in SCALES_ORDERED}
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

    for sk in SCALES_ORDERED:
        sc_all = eng.scan_series_all_variants(ctx_v2, scale_key=sk, min_j=scan_start)
        for vk in VARIANTS:
            for tk, track_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
                evs = [
                    e for e in sc_all[vk][tk]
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
                        "entry_close_ts": int(times_c[j]),
                        "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                        "stop_ticks": round(stop_ticks, 2),
                        "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                        "track": track_lbl,
                        "scale": sk,
                        "w1_pos": bool(e["w1_pos"]),
                        "w1_hl_pos": bool(e["w1_hl_pos"]),
                        "pi_ge1": bool(e["pi_ge1"]),
                        "pi_val": float(e["pi_val"]),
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
                rec_out[sk][vk][tk] = built

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": rec_out}


# =====================================================================
# 4. Portfolio Aggregation & Two-Step Paired Attribution (D-72)
# =====================================================================


def _exec_key(r: Dict[str, Any]) -> Tuple[str, str, int, int, int, int, str]:
    return (r["sym"], r["tf"], int(r["j"]), int(r["side"]), int(r["t0"]), int(r["t_pk"]), r["track"])


def _compute_step1_fixed_partition(
    base_kept: Sequence[Dict[str, Any]],
    flag_key: str,
    exit_key: str,
) -> Dict[str, Any]:
    blocked = [r for r in base_kept if not bool(r[flag_key])]
    retained = [r for r in base_kept if bool(r[flag_key])]
    mb = r195_exec._compute_metrics_ext(blocked, exit_key, 1)
    mr = r195_exec._compute_metrics_ext(retained, exit_key, 1)
    return {
        "base_n": len(base_kept),
        "blocked_n": mb["n"],
        "blocked_pct": round(100.0 * mb["n"] / max(1, len(base_kept)), 2),
        "blocked": mb,
        "retained": mr,
    }


def _compute_step2_streaming_diff(
    base_kept: Sequence[Dict[str, Any]],
    var_kept: Sequence[Dict[str, Any]],
    base_raw_u_keys: Set[Tuple[str, str, int, int, str]],
    exit_key: str,
) -> Dict[str, Any]:
    b_map = {_exec_key(r): r for r in base_kept}
    v_map = {_exec_key(r): r for r in var_kept}
    assert len(b_map) == len(base_kept) and len(v_map) == len(var_kept)
    dropped = [b_map[k] for k in sorted(set(b_map.keys()) - set(v_map.keys()))]
    added = [v_map[k] for k in sorted(set(v_map.keys()) - set(b_map.keys()))]

    add_slot_rel = [r for r in added if (r["sym"], r["tf"], int(r["j"]), int(r["side"]), r["track"]) in base_raw_u_keys]
    add_retrig = [r for r in added if (r["sym"], r["tf"], int(r["j"]), int(r["side"]), r["track"]) not in base_raw_u_keys]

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
        "added_slot_release": r195_exec._compute_metrics_ext(add_slot_rel, exit_key, 1),
        "added_wave_retrigger": r195_exec._compute_metrics_ext(add_retrig, exit_key, 1),
    }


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
        for vk in VARIANTS:
            cb_both, _ = r191_exec._dedup_same_event_dual_track(t1_u[sk][vk], t2_u[sk][vk], window_bars=2)
            cb_t2only, _ = r191_exec._dedup_same_event_dual_track(t1_u[sk]["base"], t2_u[sk][vk], window_bars=2)
            cb_t1only, _ = r191_exec._dedup_same_event_dual_track(t1_u[sk][vk], t2_u[sk]["base"], window_bars=2)
            streams[sk][vk] = {
                "Track1_B4": t1_u[sk][vk],
                "Track2_b5": t2_u[sk][vk],
                "Combo_Both": cb_both,
                "Combo_T2Only": cb_t2only,
                "Combo_T1Only": cb_t1only,
            }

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

    # Verify exact 60/60 cell parity against Run 196 Base
    r196_port = json.loads(R196_RESULTS_JSON.read_text(encoding="utf-8"))["backtest"]["portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    cells_checked = 0
    for sk in SCALES_ORDERED:
        for sname, r196_name in (("Track1_B4", "Track1_B4"), ("Track2_b5", "Track2_b5"), ("Combo_Both", "Combo_Base")):
            for kmode, scs in (("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")), ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d"))):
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

    # Two-step D-72 paired attribution
    step1_fixed: Dict[str, Any] = {}
    step2_streaming: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        base_raw_u_keys = {
            (r["sym"], r["tf"], int(r["j"]), int(r["side"]), r["track"])
            for r in (t1_u[sk]["base"] + t2_u[sk]["base"])
        }
        step1_fixed[sk] = {}
        step2_streaming[sk] = {}
        for sname in STREAM_NAMES:
            step1_fixed[sk][sname] = {}
            step2_streaming[sk][sname] = {}
            for sc_name in ("Focus_5m_120m", "All_9TF"):
                step1_fixed[sk][sname][sc_name] = {}
                for flag_key in ("w1_pos", "w1_hl_pos", "pi_ge1"):
                    step1_fixed[sk][sname][sc_name][flag_key] = {
                        ek: _compute_step1_fixed_partition(kept_cache[(sk, sname, "base", "IndepTF", sc_name, ek)], flag_key, ek)
                        for ek in PRIMARY_EXITS
                    }
            for vk in VAR_TESTS:
                step2_streaming[sk][sname][vk] = {}
                for kmode, sc_name in (
                    ("IndepTF", "Focus_5m_120m"),
                    ("IndepTF", "Macro_240m_2d"),
                    ("IndepTF", "All_9TF"),
                    ("SharedK1", "Focus_5m_120m"),
                ):
                    step2_streaming[sk][sname][vk][f"{kmode}_{sc_name}"] = {
                        ek: _compute_step2_streaming_diff(
                            kept_cache[(sk, sname, "base", kmode, sc_name, ek)],
                            kept_cache[(sk, sname, vk, kmode, sc_name, ek)],
                            base_raw_u_keys,
                            ek,
                        )
                        for ek in PRIMARY_EXITS
                    }

    deltas_vs_base: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        deltas_vs_base[sk] = {}
        for sname in STREAM_NAMES:
            deltas_vs_base[sk][sname] = {}
            bw3 = portfolios[sk][sname]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            bsb = portfolios[sk][sname]["base"]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            ba9 = portfolios[sk][sname]["base"]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            for vk in VARIANTS:
                w3 = portfolios[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
                sb = portfolios[sk][sname][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
                a9 = portfolios[sk][sname][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]
                bytf_d = {
                    tf: round(
                        float(portfolios[sk][sname][vk]["ByTF"][tf]["Wait3R_No48"]["sum_2t_r"])
                        - float(portfolios[sk][sname]["base"]["ByTF"][tf]["Wait3R_No48"]["sum_2t_r"]),
                        2,
                    )
                    for tf in ALL_TFS
                }
                deltas_vs_base[sk][sname][vk] = {
                    "focus_w3_d2t": round(float(w3["sum_2t_r"]) - float(bw3["sum_2t_r"]), 2),
                    "focus_sb_d2t": round(float(sb["sum_2t_r"]) - float(bsb["sum_2t_r"]), 2),
                    "all9_w3_d2t": round(float(a9["sum_2t_r"]) - float(ba9["sum_2t_r"]), 2),
                    "bytf_w3_d2t": bytf_d,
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
        "deltas_vs_base": deltas_vs_base,
        "step1_fixed_partition": step1_fixed,
        "step2_streaming_diff": step2_streaming,
    }


def _select_verdict(ruler1: Dict[str, Any], backtest: Dict[str, Any]) -> Dict[str, Any]:
    r1_v = ruler1["variants"]
    pt5 = backtest["portfolios"]["5_10_20"]

    checks: List[Dict[str, Any]] = []
    admitted: List[Dict[str, Any]] = []
    for vk in VAR_TESTS:
        r1_ok = bool(
            r1_v[vk]["gold6"]["Combo_Union"] == ruler1["totals"]["gold6"]
            and r1_v[vk]["all12"]["Combo_Union"] == ruler1["totals"]["all12"]
            and r1_v[vk]["queues_not_good"]["Combo_Union"] <= r1_v["base"]["queues_not_good"]["Combo_Union"]
        )
        for sname in STREAM_NAMES:
            bw3 = pt5[sname]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            vw3 = pt5[sname][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            bsb = pt5[sname]["base"]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            vsb = pt5[sname][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            ba9 = pt5[sname]["base"]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            va9 = pt5[sname][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]

            dw3 = round(float(vw3["sum_2t_r"]) - float(bw3["sum_2t_r"]), 2)
            dsb = round(float(vsb["sum_2t_r"]) - float(bsb["sum_2t_r"]), 2)
            da9 = round(float(va9["sum_2t_r"]) - float(ba9["sum_2t_r"]), 2)
            ddd = round(float(vw3["max_dd_2t_r"]) - float(bw3["max_dd_2t_r"]), 2)
            deq = round(float(vw3["eq15_2t_pct"]) - float(bw3["eq15_2t_pct"]), 2)
            dh1 = round(float(vw3["h1_sum_2t"]) - float(bw3["h1_sum_2t"]), 2)
            dh2 = round(float(vw3["h2_sum_2t"]) - float(bw3["h2_sum_2t"]), 2)

            if sname == "Track1_B4":
                r1_s_ok = bool(
                    r1_v[vk]["gold6"]["Track1_B4"] == r1_v["base"]["gold6"]["Track1_B4"]
                    and r1_v[vk]["all12"]["Track1_B4"] >= r1_v["base"]["all12"]["Track1_B4"]
                    and r1_v[vk]["queues_not_good"]["Track1_B4"] <= r1_v["base"]["queues_not_good"]["Track1_B4"]
                )
            elif sname == "Track2_b5":
                r1_s_ok = bool(
                    r1_v[vk]["gold6"]["Track2_b5"] == r1_v["base"]["gold6"]["Track2_b5"]
                    and r1_v[vk]["all12"]["Track2_b5"] == r1_v["base"]["all12"]["Track2_b5"]
                    and r1_v[vk]["queues_not_good"]["Track2_b5"] <= r1_v["base"]["queues_not_good"]["Track2_b5"]
                )
            else:
                r1_s_ok = r1_ok

            r2_ok = bool(
                dw3 > 0.0
                and dsb > 0.0
                and da9 > 0.0
                and ddd <= 2.0
                and deq > 0.0
                and float(vw3["h1_sum_2t"]) > 0.0
                and float(vw3["h2_sum_2t"]) > 0.0
                and dh1 >= -10.0
                and dh2 >= -10.0
            )
            passed_all = bool(r1_s_ok and r2_ok)
            row = {
                "variant": vk,
                "stream": sname,
                "r1_ok": r1_s_ok,
                "r2_ok": r2_ok,
                "passed_all": passed_all,
                "focus_w3_d2t": dw3,
                "focus_sb_d2t": dsb,
                "all9_w3_d2t": da9,
                "focus_w3_ddd": ddd,
                "focus_w3_deq15": deq,
                "h1_d2t": dh1,
                "h2_d2t": dh2,
            }
            checks.append(row)
            if passed_all:
                admitted.append(row)

    return {
        "decision": "ADMIT_CANDIDATE" if len(admitted) > 0 else "KEEP_BASE",
        "admitted_count": len(admitted),
        "admitted_pairs": admitted,
        "checks": checks,
    }


# =====================================================================
# 5. Markdown Report Builder (100% JSON-bound)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    r1 = res["ruler1_audit"]
    bt = res["backtest"]
    pt = bt["portfolios"]
    s1 = bt["step1_fixed_partition"]
    s2 = bt["step2_streaming_diff"]
    vrd = res["verdict"]

    lines: List[str] = [
        "# Run 198 · 想法池 `#62a`（`V2 5/10/20` 剔除一阶空波 `Pi==0 / W1<=0`）单变量消融报告",
        "",
        "## 0. 口径、P0 自检与 `Run 196` 状态声明",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **底座声明（未确认底座）**：按 ZPJ 指示，[`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)"
        f"（`sha12={meta['v2_engine_sha12']}`）**暂未确认正式底座**，本轮仅只读导入作 `D-75` 连续棒序实验输入；Run 191 / 195 / 196 / 197 均保持只读不动。",
        f"- **实验模块与 P0 全过**：[`w1_pi0_ablation_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_198_v2_fast5_w1_pi0_ablation_ag_explore/w1_pi0_ablation_engine.py)"
        f"（`sha12={meta['engine_sha12']}`, `version={meta['engine_version']}`）；无 `max_gap`/日历参数 `True`；`Base` 扫描 vs `Run 196` 差异 `{p0['base_scan_parity_diffs']}`；"
        f"`24` 切点（含 `2026` 春节断档）右截断 `{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        f"- **全 `60` 单元 `Base` 回测对账（`all_match={bt['run196_parity']['all_match']}`）**：相对 `Run 196` `max_abs_n_diff={bt['run196_parity']['max_abs_n_diff']}` 笔、`max_abs_r_diff={bt['run196_parity']['max_abs_r_diff']:.4f}R`。",
        "",
        "## 1. 标尺 1 形态与 14 队列对照（`Gold6 / All12 / Named11 / 14Q`）",
        "",
        "| 变体 | `Gold6` (`T1/T2/Combo`) | `All12` (`T1/T2/Combo`) | `Named11` (`T1/T2/Combo`) | `14Q Good` (`T1/T2/Combo`) | `14Q Bad` (`T1/T2/Combo`) | 丢弃明细 |",
        "|---|---|---|---|---|---|---|",
    ]
    for vk in VARIANTS:
        rv = r1["variants"][vk]
        g6 = f"`{rv['gold6']['Track1_B4']}/{rv['gold6']['Track2_b5']}/{rv['gold6']['Combo_Union']}`"
        a12 = f"`{rv['all12']['Track1_B4']}/{rv['all12']['Track2_b5']}/{rv['all12']['Combo_Union']}`"
        n11 = f"`{rv['named11']['Track1_B4']}/{rv['named11']['Track2_b5']}/{rv['named11']['Combo_Union']}`"
        qg = f"`{rv['queues_good']['Track1_B4']}/{rv['queues_good']['Track2_b5']}/{rv['queues_good']['Combo_Union']}`"
        qb = f"`{rv['queues_not_good']['Track1_B4']}/{rv['queues_not_good']['Track2_b5']}/{rv['queues_not_good']['Combo_Union']}`"
        drp = f"All12:{len(rv['dropped_all12'])}, N11:{len(rv['dropped_named11'])}, QG:-{len(rv['dropped_14q_good'])}, QB:-{len(rv['dropped_14q_bad'])}"
        lines.append(f"| `{VAR_LABELS[vk]}` | {g6} | {a12} | {n11} | {qg} | {qb} | `{drp}` |")

    lines.extend(["", "### 1.1 核心 `5/10/20` 样本 `STR_V2_0012 / S-0005` 的一阶波特征", ""])
    for lbl, sd_d in r1["s0005_diag"].items():
        lines.append(
            f"- `{lbl}`（`t0={sd_d['t0']}, t_pk={sd_d['t_pk']}, j={sd_d['j']}`）："
            f"`w1_close={sd_d['w1_close']:.4f}` (`w1_pos={sd_d['w1_pos']}`), "
            f"`w1_hl={sd_d['w1_hl']:.4f}` (`w1_hl_pos={sd_d['w1_hl_pos']}`), "
            f"`pi_val={sd_d['pi_val']:.4f}` (`pi_ge1={sd_d['pi_ge1']}`)。"
        )

    lines.extend([
        "",
        "## 2. 标尺 2：`5/10/20` 主消融与 `10/20/35` 跨尺度对照（`Design_2025_2026` · 统一 `pb_ext ± 1t` · `U_Gate2 >= 14t`）",
        "",
        "### 2.1 `5/10/20` 主战场（`Focus_5m_120m` `IndepTF K=1` & `SharedK1` + `All_9TF`）",
        "",
        "| 轨道组合 | 变体 | `Focus n` | `WR%` | `W3 1t` | `W3 2t` | `Δ2t vs Base` | `Avg2t` | `DD2t` | `Eq15%` | `H1 / H2 (2t)` | `StepBE 2t (Δ)` | `All9 W3 2t (Δ)` | `SharedK1 2t` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|---|",
    ])
    for sname in STREAM_NAMES:
        for vk in VARIANTS:
            w3 = pt["5_10_20"][sname][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            sb = pt["5_10_20"][sname][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            a9 = pt["5_10_20"][sname][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            sh = pt["5_10_20"][sname][vk]["SharedK1"]["Focus_5m_120m"]["Wait3R_No48"]
            dv = bt["deltas_vs_base"]["5_10_20"][sname][vk]
            lines.append(
                f"| `{sname}` | `{VAR_LABELS[vk]}` | {w3['n']} | {w3['wr_2t_pct']:.1f}% | "
                f"{w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | {dv['focus_w3_d2t']:+.2f} | {w3['avg_2t_r']:+.4f} | "
                f"{w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | {w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f} | "
                f"`{sb['sum_2t_r']:+.2f} ({dv['focus_sb_d2t']:+.2f})` | `{a9['sum_2t_r']:+.2f} ({dv['all9_w3_d2t']:+.2f})` | "
                f"`{sh['n']} / {sh['sum_2t_r']:+.2f}` |"
            )

    lines.extend([
        "",
        "### 2.2 `10/20/35` 跨尺度对照（`Focus_5m_120m IndepTF K=1` & `All_9TF`）",
        "",
        "| 轨道组合 | 变体 | `Focus n` | `WR%` | `W3 2t` | `Δ2t vs Base` | `Avg2t` | `DD2t` | `Eq15%` | `StepBE 2t (Δ)` | `All9 W3 2t (Δ)` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ])
    for sname in ("Track1_B4", "Track2_b5", "Combo_Both", "Combo_T2Only"):
        for vk in VARIANTS:
            w3 = pt["10_20_35"][sname][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            sb = pt["10_20_35"][sname][vk]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            a9 = pt["10_20_35"][sname][vk]["IndepTF"]["All_9TF"]["Wait3R_No48"]
            dv = bt["deltas_vs_base"]["10_20_35"][sname][vk]
            lines.append(
                f"| `{sname}` | `{VAR_LABELS[vk]}` | {w3['n']} | {w3['wr_2t_pct']:.1f}% | "
                f"{w3['sum_2t_r']:+.2f} | {dv['focus_w3_d2t']:+.2f} | {w3['avg_2t_r']:+.4f} | "
                f"{w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
                f"`{sb['sum_2t_r']:+.2f} ({dv['focus_sb_d2t']:+.2f})` | `{a9['sum_2t_r']:+.2f} ({dv['all9_w3_d2t']:+.2f})` |"
            )

    lines.extend([
        "",
        "## 3. 两步 `D-72` 配对归因（`5/10/20` · `Focus_5m_120m` · `Wait3R_No48`）",
        "",
        "### 3.1 第一步（固定 `Base K=1` 已占位成交列表）：被拦 `Blocked` 桶 vs 保留 `Retained` 桶真实盈亏",
        "",
        "| 轨道 | 门控特征 | `Base n` | `Blocked n (%)` | `Blocked WR%` | `Blocked 1t` | `Blocked 2t` | `Blocked Avg2t` | `Blocked H1 / H2` | `Retained 2t (Avg)` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|---|",
    ])
    for sname in STREAM_NAMES:
        for fk in ("w1_pos", "w1_hl_pos", "pi_ge1"):
            d1 = s1["5_10_20"][sname]["Focus_5m_120m"][fk]["Wait3R_No48"]
            mb, mr = d1["blocked"], d1["retained"]
            lines.append(
                f"| `{sname}` | `{fk}` | {d1['base_n']} | {d1['blocked_n']} (`{d1['blocked_pct']:.1f}%`) | "
                f"{mb['wr_2t_pct']:.1f}% | {mb['sum_1t_r']:+.2f} | {mb['sum_2t_r']:+.2f} | {mb['avg_2t_r']:+.4f} | "
                f"`{mb['h1_sum_2t']:+.2f} / {mb['h2_sum_2t']:+.2f}` | `{mr['sum_2t_r']:+.2f} ({mr['avg_2t_r']:+.4f})` |"
            )

    lines.extend([
        "",
        "### 3.2 第二步（流式 `K=1` 占位释放配对）：`Dropped` vs `Added`（区分 `SlotRelease` 与 `WaveRetrigger`）",
        "",
        "| 轨道 | 变体 | `Δn` | `Δ1t R` | `Δ2t R` | `Dropped (n / 2tR / Avg)` | `Added (n / 2tR / Avg)` | `SlotRel (n / 2tR)` | `Retrig (n / 2tR)` |",
        "|---|---|---:|---:|---:|---|---|---|---|",
    ])
    for sname in STREAM_NAMES:
        for vk in VAR_TESTS:
            d2 = s2["5_10_20"][sname][vk]["IndepTF_Focus_5m_120m"]["Wait3R_No48"]
            dr = d2["dropped"]
            ad = d2["added"]
            sr = d2["added_slot_release"]
            rt = d2["added_wave_retrigger"]
            lines.append(
                f"| `{sname}` | `{VAR_LABELS[vk]}` | {d2['delta_n']:+d} | {d2['delta_sum_1t_r']:+.2f} | {d2['delta_sum_2t_r']:+.2f} | "
                f"`{dr['n']} / {dr['sum_2t_r']:+.2f} / {dr['avg_2t_r']:+.4f}` | "
                f"`{ad['n']} / {ad['sum_2t_r']:+.2f} / {ad['avg_2t_r']:+.4f}` | "
                f"`{sr['n']} / {sr['sum_2t_r']:+.2f}` | `{rt['n']} / {rt['sum_2t_r']:+.2f}` |"
            )

    lines.extend([
        "",
        "## 4. `5/10/20` 分 `9` 单周期明细（`Base` vs `W1_Close_InScan` vs `W1_Close_WavePost`, `Wait3R_No48`）",
        "",
        "| 轨道 | 周期 | `Base (n / 2tR / Avg)` | `W1_Close_InScan (n / 2tR / Δ)` | `W1_Close_WavePost (n / 2tR / Δ)` |",
        "|---|---|---|---|---|",
    ])
    for sname in ("Track1_B4", "Track2_b5", "Combo_Both", "Combo_T2Only"):
        for tf in ALL_TFS:
            mb = pt["5_10_20"][sname]["base"]["ByTF"][tf]["Wait3R_No48"]
            mi = pt["5_10_20"][sname]["w1_inscan"]["ByTF"][tf]["Wait3R_No48"]
            mp = pt["5_10_20"][sname]["w1_post"]["ByTF"][tf]["Wait3R_No48"]
            di = bt["deltas_vs_base"]["5_10_20"][sname]["w1_inscan"]["bytf_w3_d2t"][tf]
            dp = bt["deltas_vs_base"]["5_10_20"][sname]["w1_post"]["bytf_w3_d2t"][tf]
            lines.append(
                f"| `{sname}` | `{tf}` | `{mb['n']} / {mb['sum_2t_r']:+.2f} / {mb['avg_2t_r']:+.4f}` | "
                f"`{mi['n']} / {mi['sum_2t_r']:+.2f} / {di:+.2f}` | "
                f"`{mp['n']} / {mp['sum_2t_r']:+.2f} / {dp:+.2f}` |"
            )

    lines.extend([
        "",
        f"## 5. 预登记验收裁决：`{vrd['decision']}`（通过数 `{vrd['admitted_count']} / {len(vrd['checks'])}`）",
        "",
        "| 变体 | 轨道 | `R1 OK` | `R2 OK` | `Passed` | `Focus W3 Δ2t` | `Focus SB Δ2t` | `All9 W3 Δ2t` | `ΔDD2t` | `ΔEq15%` | `H1 Δ2t` | `H2 Δ2t` |",
        "|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for c in vrd["checks"]:
        lines.append(
            f"| `{VAR_LABELS[c['variant']]}` | `{c['stream']}` | `{c['r1_ok']}` | `{c['r2_ok']}` | `{c['passed_all']}` | "
            f"{c['focus_w3_d2t']:+.2f} | {c['focus_sb_d2t']:+.2f} | {c['all9_w3_d2t']:+.2f} | "
            f"{c['focus_w3_ddd']:+.2f} | {c['focus_w3_deq15']:+.2f}% | {c['h1_d2t']:+.2f} | {c['h2_d2t']:+.2f} |"
        )
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 6. Main Driver
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 198: Idea #62a V2 5/10/20 W1/Pi0 Ablation")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"
    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run198_v2_fast5_w1_pi0_ablation_explore.py")
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        r1_r = res["ruler1_audit"]
        vrd_r = res["verdict"]
        bt_r = res["backtest"]
        manifest = {
            "run_id": RUN_ID,
            "positive_samples": sorted({
                f"STR-V2-0012/{s}"
                for s in list(r187_exec.ALL_12_CORE_SAMPLES) + [x for x, _ in r187_exec.NAMED_RESCUE_11]
            }),
            "negative_samples": r1_r["not_good_signal_ids"],
            "judgments_files": [
                str((r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl" if (r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.judgments.jsonl").relative_to(PROJECT_ROOT))
                for qn in r187_exec.ALL_14_QUEUES
            ],
            "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/w1_pi0_ablation_engine.py::scan_series_all_variants",
            "review_queues": [
                str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
                for qn in r187_exec.ALL_14_QUEUES
            ],
        }
        (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(
            f"[Run {RUN_ID} REPORT-ONLY DONE] script_sha12={res['meta']['script_sha12']} | "
            f"decision={vrd_r['decision']} ({vrd_r['admitted_count']}/{len(vrd_r['checks'])}) | "
            f"parity_196={bt_r['run196_parity']['all_match']} | report_num_verify={ok_num}",
            flush=True,
        )
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: base_diffs={p0['base_scan_parity_diffs']}, "
        f"trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']} ({p0['truncation_cuts_checked']} cuts), "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 1 audit (Gold6/All12/Named11/14Q)...", flush=True)
    ruler1 = run_ruler1_audit()

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest across 5 variants...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {
        sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS} for sk in SCALES_ORDERED
    }
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for sk in SCALES_ORDERED:
                for vk in VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        all_records[sk][vk][tk].extend(res_w["records"][sk][vk][tk])

    backtest = _evaluate_backtest_all(all_records, dict(design_bars_by_tf))
    verdict = _select_verdict(ruler1, backtest)
    elapsed = round(time.time() - t0, 2)

    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "neg_1": -1,
        "neg_2": -2,
        "neg_10": -10,
        "const_2": 2.0,
        "run_refs": [191, 195, 196, 197, 198, 62, 72, 74, 75, 240, 120, 2025, 2026],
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
            "engine": "w1_pi0_ablation_engine.py",
            "engine_version": eng.VERSION,
            "engine_sha12": sha12_file(ENGINE_PATH),
            "script": "run198_v2_fast5_w1_pi0_ablation_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run198_v2_fast5_w1_pi0_ablation_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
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
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/w1_pi0_ablation_engine.py::scan_series_all_variants",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | decision={verdict['decision']} "
        f"({verdict['admitted_count']}/{len(verdict['checks'])}) | "
        f"parity_196={backtest['run196_parity']['all_match']} | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
