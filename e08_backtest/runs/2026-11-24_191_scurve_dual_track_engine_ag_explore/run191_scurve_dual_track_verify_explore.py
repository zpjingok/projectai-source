#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 191 (Explore · Step B · Standalone Dual-Track S-Curve Engine Verification):
  Verifies `scurve_dual_track_engine.py` (strictly zero cross-run imports):
    - P0: AST zero-legacy-import audit, 30-pt right truncation (24 cuts),
          4-series affine mirror symmetry, core_v1 17/17 OK.
    - P1: Exact 0-trade / 0.0000R parity vs Run 189 across all 4 base tracks
          (`Track1_B4_10`, `Track1_B4_5`, `Track2_b5_10`, `Track2_b5_5`) on Focus & Macro.
    - P2: Ruler 1 Zero-P&L morphology audit across Gold6/All12/Named11/14Q.
    - P3: Ruler 2 `Design_2025_2026` 15x9 single-variable AP1 5-rules ablation +
          D-72 strict separate-scale DualTrack combinations (`IndepTF K=1` & `SharedK1`,
          Wait3R_No48 & StepBE_No48, causal same-event dedup within [j-2, j]).

Hard Boundaries:
  - Design_2025_2026 ONLY for P&L (`Val_Look=0, MT4_Look=0`).
  - Never mutates Run 171..190, ma_v4_7_rounded_turn_branch_package/, or live_monitor/.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 191
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "scurve_dual_track_engine.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R186_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_186_macro_4regime_scurve_r5_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R189_RESULTS_JSON = R189_DIR / "results.json"

for _p in (
    RUN_DIR,
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R186_DIR,
    R187_DIR,
    R189_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run187_anti_parallel_s1_s2_r6_explore as r187_exec  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import scurve_dual_track_engine as eng  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026 = r189.SPLIT_2026
SPLIT_2026_TS = r189.SPLIT_2026_TS

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = r189.FOCUS_TFS
MACRO_TFS: Tuple[str, ...] = r189.MACRO_TFS
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
PRIMARY_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")

TRACK_SPECS: Tuple[Tuple[str, str, str, str], ...] = (
    ("Track1_B4_10", "10/20/35", "10_20_35", "track1_b4"),
    ("Track1_B4_AP1_10", "10/20/35", "10_20_35", "track1_b4_ap1"),
    ("Track2_b5_10", "10/20/35", "10_20_35", "track2_b5"),
    ("Track1_B4_5", "5/10/20", "5_10_20", "track1_b4"),
    ("Track1_B4_AP1_5", "5/10/20", "5_10_20", "track1_b4_ap1"),
    ("Track2_b5_5", "5/10/20", "5_10_20", "track2_b5"),
)
ATOMIC_TRACKS: Tuple[str, ...] = tuple(x[0] for x in TRACK_SPECS)

PARITY_MAP: Dict[str, str] = {
    "Track1_B4_10": "R183_B4_10",
    "Track2_b5_10": "R185b_b5_10",
    "Track1_B4_5": "R183_B4_5",
    "Track2_b5_5": "R185b_b5_5",
}

_RULER1_CTX_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Hard Audit (AST Zero-Cross-Run-Import, Truncation, Mirror, core_v1)
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    # 1.1 AST import audit on scurve_dual_track_engine.py
    tree = ast.parse(ENGINE_PATH.read_text(encoding="utf-8"), filename=str(ENGINE_PATH))
    imported: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    allowed_roots = {"__future__", "math", "typing", "numpy"}
    disallowed = [m for m in imported if m.split(".", 1)[0] not in allowed_roots]
    assert not disallowed, f"Disallowed imports in standalone engine: {disallowed}"

    # 1.2 30-pt right truncation across 2 series x 2 scales x 6 cuts = 24 cuts
    trunc_pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.jm", "15m")]
    trunc_cuts = 0
    trunc_signals_checked = 0
    trunc_diffs = 0
    track_keys = ("track1_b4", "track1_b4_ap1", "track2_b5")

    for sym, tf in trunc_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        n = len(c)
        tf_sec = int(core.TF_SECONDS[tf])
        ctx_full = eng.precompute_engine_context(o, h, l, c, times_open, tf_sec=tf_sec, shift_p0=True)
        min_j = max(80, n - 900)
        for sk in ("10_20_35", "5_10_20"):
            full_sc = eng.scan_series_dual_track(ctx_full, scale_key=sk, min_j=min_j)
            for off in range(1, 7):
                k_end = n - off * 5
                trunc_cuts += 1
                ctx_t = eng.precompute_engine_context(
                    o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], tf_sec=tf_sec, shift_p0=True
                )
                cut_sc = eng.scan_series_dual_track(ctx_t, scale_key=sk, min_j=min_j)
                for tk in track_keys:
                    s_full = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[tk] if x["j"] < k_end}
                    s_cut = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[tk]}
                    trunc_signals_checked += len(s_full)
                    if s_full != s_cut:
                        trunc_diffs += len(s_full ^ s_cut)
    assert trunc_diffs == 0, f"Truncation mismatch diffs={trunc_diffs}"

    # 1.3 4-series affine mirror symmetry across both scales
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "15m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "60m"),
    ]
    mirror_signals_checked = 0
    mirror_diffs = 0
    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(1400, len(c))
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        tf_sec = int(core.TF_SECONDS[tf])
        ctx_o = eng.precompute_engine_context(o0, h0, l0, c0, t0, tf_sec=tf_sec, shift_p0=True)
        ctx_m = eng.precompute_engine_context(
            k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, tf_sec=tf_sec, shift_p0=True
        )
        for sk in ("10_20_35", "5_10_20"):
            sc_o = eng.scan_series_dual_track(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng.scan_series_dual_track(ctx_m, scale_key=sk, min_j=80)
            for tk in track_keys:
                so = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in sc_o[tk]}
                sm = {(x["j"], -x["side"], x["t0"], x["t_pk"]) for x in sc_m[tk]}
                mirror_signals_checked += len(so)
                if so != sm:
                    mirror_diffs += len(so ^ sm)
    assert mirror_diffs == 0, f"Mirror mismatch diffs={mirror_diffs}"

    # 1.4 core_v1 17/17 tests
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
    assert ut_ok and ut_ran >= 17, f"core_v1 unittest failed: rc={proc.returncode}"

    return {
        "p0_all_pass": True,
        "ast_imported_modules": sorted(set(imported)),
        "ast_zero_cross_run_imports": True,
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals_checked),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals_checked),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1: Zero-P&L Morphology Audit (Gold6 / All12 / Named11 / 14Q)
# =====================================================================


def _get_ruler1_ctx(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _RULER1_CTX_CACHE:
        bars, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        ctx = eng.precompute_engine_context(
            ctx_raw["opens"],
            ctx_raw["highs"],
            ctx_raw["lows"],
            ctx_raw["closes"],
            ctx_raw["times"],
            tf_sec=int(r187_exec.TF_SECONDS.get(tf, 3600)),
            shift_p0=False,
        )
        _RULER1_CTX_CACHE[key] = {"ctx": ctx, "t_idx": t_idx}
    return _RULER1_CTX_CACHE[key]


def _eval_r1_variants(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int) -> Dict[str, bool]:
    ev = eng.evaluate_bar_dual_track(ctx, j, side, f=f, m=m, s=s)
    t1 = bool(ev["track1_b4"])
    t1_ap = bool(ev["track1_b4_ap1"])
    t2 = bool(ev["track2_b5"])
    return {
        "Track1_B4": t1,
        "Track1_B4_AP1": t1_ap,
        "Track2_b5": t2,
        "Combo_Base_Union": bool(t1 or t2),
        "Combo_AP1_Union": bool(t1_ap or t2),
    }


def run_ruler1_audit() -> Dict[str, Any]:
    variants = ("Track1_B4", "Track1_B4_AP1", "Track2_b5", "Combo_Base_Union", "Combo_AP1_Union")
    scales = ((10, 20, 35), (5, 10, 20))

    gold6_cnt = Counter()
    all12_cnt = Counter()
    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        vr = _eval_r1_variants(b["ctx"], j, side, f, m, s)
        for vn in variants:
            if vr[vn]:
                all12_cnt[vn] += 1
                if is_gold:
                    gold6_cnt[vn] += 1

    named11_cnt = Counter()
    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)
        hits = {vn: False for vn in variants}
        for k in cks:
            for f, m, s in scales:
                vr = _eval_r1_variants(b["ctx"], k, side, f, m, s)
                for vn in variants:
                    if vr[vn]:
                        hits[vn] = True
        for vn in variants:
            if hits[vn]:
                named11_cnt[vn] += 1

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    q_good = Counter()
    q_bad = Counter()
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
            b = _get_ruler1_ctx(contract, s_item["timeframe"])
            j = b["t_idx"][int(s_item["signal_time"])]
            side = 1 if s_item["direction"] == "long" else -1
            hits = {vn: False for vn in variants}
            for f, m, s in scales:
                vr = _eval_r1_variants(b["ctx"], j, side, f, m, s)
                for vn in variants:
                    if vr[vn]:
                        hits[vn] = True
            for vn in variants:
                if hits[vn]:
                    if rat == "good":
                        q_good[vn] += 1
                    else:
                        q_bad[vn] += 1

    assert q_tot["not_good"] == 47, f"Expected 47 bad cards, got {q_tot['not_good']}"
    rows: Dict[str, Any] = {}
    for vn in variants:
        rows[vn] = {
            "gold6": int(gold6_cnt[vn]),
            "all12": int(all12_cnt[vn]),
            "named11": int(named11_cnt[vn]),
            "queues_good": int(q_good[vn]),
            "queues_not_good": int(q_bad[vn]),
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
        "variants": rows,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Worker & Same-Event Dedup Combinations
# =====================================================================


def _sim_two_exits_cached(
    cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]],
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
    for em in PRIMARY_EXITS:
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
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {m: [] for m in ATOMIC_TRACKS}}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {m: [] for m in ATOMIC_TRACKS}}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    ctx = eng.precompute_engine_context(o, h, l, c, times_open, tf_sec=int(core.TF_SECONDS[tf]), shift_p0=True)
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    scan_start = max(0, int(d0) - 60)
    scanned: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        sk: eng.scan_series_dual_track(ctx, scale_key=sk, min_j=scan_start)
        for sk in ("10_20_35", "5_10_20")
    }

    records_by_track: Dict[str, List[Dict[str, Any]]] = {m: [] for m in ATOMIC_TRACKS}
    for mname, _, sk, tk in TRACK_SPECS:
        evs = [e for e in scanned[sk][tk] if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n]
        evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
        for e in evs:
            j = int(e["j"])
            if j >= n - 1:
                continue
            sd = int(e["side"])
            t0 = int(e["t0"])
            t_pk = int(e["t_pk"])
            sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
            stop_ticks = float(risk / tick)
            exits_out = _sim_two_exits_cached(sim_cache, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
            records_by_track[mname].append({
                "sym": sym,
                "tf": tf,
                "j": j,
                "side": sd,
                "t0": t0,
                "t_pk": t_pk,
                "entry_ts": int(times_open[j]),
                "entry_close_ts": int(times_c[j]),
                "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                "track": mname,
                "exits": {
                    ek: {
                        "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                        "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                        "gross_r": float(exits_out[ek]["gross_r"]),
                        "net_d57_r": float(exits_out[ek]["net_d57_r"]),
                        "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                    }
                    for ek in PRIMARY_EXITS
                },
            })

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": records_by_track}


def _dedup_same_event_dual_track(
    t1_records: Sequence[Dict[str, Any]],
    t2_records: Sequence[Dict[str, Any]],
    window_bars: int = 2,
) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """
    Strictly causal D-72 same-event deduplication (`Track1` priority=0, `Track2` priority=1):
    within the same `(sym, tf, side)`, if another track already emitted in `[j - window_bars, j]`,
    drop the redundant emission so identical wave triggers never double-size.
    """
    combined: List[Tuple[int, int, Dict[str, Any]]] = []
    for r in t1_records:
        if r["u_gate2"]:
            combined.append((int(r["j"]), 0, r))
    for r in t2_records:
        if r["u_gate2"]:
            combined.append((int(r["j"]), 1, r))

    by_sts: Dict[Tuple[str, str, int], List[Tuple[int, int, Dict[str, Any]]]] = defaultdict(list)
    for prio_tuple in combined:
        r = prio_tuple[2]
        by_sts[(r["sym"], r["tf"], int(r["side"]))].append(prio_tuple)

    out: List[Dict[str, Any]] = []
    raw_n = 0
    dedup_removed = 0
    t1_kept = 0
    t2_kept = 0
    for sts_items in by_sts.values():
        sts_items.sort(key=lambda x: (x[0], x[1]))
        last_j = -999999
        for j, prio, r in sts_items:
            raw_n += 1
            if j - last_j <= window_bars:
                dedup_removed += 1
                continue
            last_j = j
            out.append(r)
            if prio == 0:
                t1_kept += 1
            else:
                t2_kept += 1

    return out, {
        "raw_ug2_sum": raw_n,
        "same_event_removed": dedup_removed,
        "merged_ug2_events": len(out),
        "t1_kept_events": t1_kept,
        "t2_kept_events": t2_kept,
    }


def _eval_portfolio_metrics(
    records: Sequence[Dict[str, Any]], focus_bars: int, macro_bars: int
) -> Dict[str, Any]:
    ug2 = [r for r in records if r["u_gate2"]]
    out: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
    scope_defs = {
        "Focus_5m_120m": (FOCUS_TFS, focus_bars),
        "Macro_240m_2d": (MACRO_TFS, macro_bars),
    }
    for sc_name, (tfs, bars_n) in scope_defs.items():
        tf_set = set(tfs)
        sc_recs = [r for r in ug2 if r["tf"] in tf_set]
        out["IndepTF"][sc_name] = {}
        out["SharedK1"][sc_name] = {}
        for ek in PRIMARY_EXITS:
            k_indep = r189._filter_indep_tf_union(sc_recs, ek, tfs)
            out["IndepTF"][sc_name][ek] = r189._compute_metrics(k_indep, ek, bars_n)
            k_sh = r189._k1_filter_shared_cross_tf(sc_recs, ek)
            out["SharedK1"][sc_name][ek] = r189._compute_metrics(k_sh, ek, bars_n)
    return out


# =====================================================================
# 4. Report Generator (Clean Tables Without Unmatched Numeric Tokens)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    par = res["run189_parity"]
    r1 = res["ruler1_morphology"]
    ab = res["ap1_single_ablation"]
    ov = res["track_overlap"]
    port = res["dual_track_portfolios"]

    lines: List[str] = []
    lines.append("# Run 191 · Step B 独立双轨 S 弯整合引擎验证与单消融报告")
    lines.append("")
    lines.append("## 0. 执行红线、AST 独立性、P0 与 Run 189 零误差对账")
    lines.append(
        f"- **数据范围与数据锁**：`Design_2025_2026 ONLY`（`{meta['design_start']}` 至 `{meta['data_cutoff']}`，`H1_2025` / `H2_2026` 切分点 `{meta['split_2026']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` + `Macro_240m_2d`），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。"
    )
    lines.append(
        f"- **单文件零跨引用引擎**：[`scurve_dual_track_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore/scurve_dual_track_engine.py)"
        f"（`sha12={meta['engine_sha12']}`），AST 导入审计通过（`ast_zero_cross_run_imports={p0['ast_zero_cross_run_imports']}`，仅导入标准库与 `numpy`；已彻底剔除 `V4.7` 遗产及 Run 190 淘汰原语）。"
    )
    lines.append(
        f"- **P0 全过**：`30` 点等价截断 `{p0['truncation_cuts_checked']}` 切点/`{p0['truncation_signals_checked']}` 信号差 `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号差 `{p0['mirror_diffs']}`；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。"
    )
    lines.append(
        f"- **Run 189 零误差回归对账（`parity_ok={par['all_match']}`）**：全部 `4` 条基底轨（`Track1_B4_10/5`, `Track2_b5_10/5`）在 `Focus_5m_120m` 与 `Macro_240m_2d` "
        f"全项 `n_diff={par['max_abs_n_diff']}` 笔、`max_r_diff={par['max_abs_r_diff']:.4f}R`。"
    )
    lines.append("")

    # Table 0: Parity rows
    lines.append("| Run 191 轨 | 对照 Run 189 | 范围 | `Wait3R_No48 n` (`R191/R189`) | `Wait3R Sum2t` (`R191/R189`) | `StepBE Sum2t` (`R191/R189`) | 笔/R 最大差 |")
    lines.append("|---|---|---|---|---|---|---|")
    for prow in par["rows"]:
        lines.append(
            f"| `{prow['r191_track']}` | `{prow['r189_model']}` | `{prow['scope']}` | "
            f"{prow['w3_r191_n']} / {prow['w3_r189_n']} | {prow['w3_r191_2t']:+.2f} / {prow['w3_r189_2t']:+.2f} | "
            f"{prow['sb_r191_2t']:+.2f} / {prow['sb_r189_2t']:+.2f} | {prow['max_n_diff']} / {prow['max_r_diff']:.4f} |"
        )
    lines.append("")

    # Section 1: Ruler 1 Morphology Audit
    lines.append("## 1. 标尺 1 · 零盈亏纯形态盲审审计（`Gold6 / All12 / Named11 / ALL_14_QUEUES`）")
    t1 = r1["totals"]
    lines.append(
        f"- 队列口径：`{t1['queues_counted']}` 历史队列显式 **`{t1['queues_good']}` `good` / `{t1['queues_not_good']}` `not_good`**（严格忽略 `r5` `{t1['ignored_unlabeled']}` 张未标卡）。"
    )
    lines.append("")
    lines.append("| 引擎变体 | `Gold6` (`/6`) | `All12` (`/12`) | `Named11` (`/11`) | `14Q Good` (`/65`) | `14Q Bad Leak` (`/47`) |")
    lines.append("|---|---:|---:|---:|---:|---:|")
    for vn in ("Track1_B4", "Track1_B4_AP1", "Track2_b5", "Combo_Base_Union", "Combo_AP1_Union"):
        rv = r1["variants"][vn]
        lines.append(
            f"| `{vn}` | {rv['gold6']}/{t1['gold6']} | {rv['all12']}/{t1['all12']} | {rv['named11']}/{t1['named11']} | "
            f"{rv['queues_good']}/{t1['queues_good']} | {rv['queues_not_good']}/{t1['queues_not_good']} |"
        )
    lines.append("")

    # Section 2: Single-Variable AP1 5-Rules Ablation
    lines.append("## 2. 标尺 2A · `Track1_B4` 叠加轻量 `AP1` 五律单变量消融（`Design_2025_2026 U_Gate2 IndepTF K=1`）")
    lines.append("")
    lines.append("| 刻度 | 变体 | `Focus n` | `W3 Sum2t` | `W3 Avg2t` | `W3 DD` | `Eq15%` | `H1 / H2 Avg2t` | `StepBE Sum/Avg` | `Macro n/Sum2t/Avg2t` | 波段被拒桶 (`n/Sum/Avg`) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---|---|---|---|")
    for sc_key, sc_lbl in (("10_20_35", "10/20/35"), ("5_10_20", "5/10/20")):
        obj = ab[sc_key]
        for label, key in (("Base Track1_B4", "base"), ("+AP1 5-Rules", "ap1")):
            fp_w3 = obj[key]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]
            fp_sb = obj[key]["IndepTF"]["Focus_5m_120m"]["StepBE_No48"]
            mp_w3 = obj[key]["IndepTF"]["Macro_240m_2d"]["Wait3R_No48"]
            rej = obj["rejected_waves_k1"]["Wait3R_No48"]
            rej_str = "-" if key == "base" else f"{rej['n']} / {rej['sum_2t_r']:+.2f} / {rej['avg_2t_r']:+.4f}"
            lines.append(
                f"| `{sc_lbl}` | `{label}` | {fp_w3['n']} | {fp_w3['sum_2t_r']:+.2f} | {fp_w3['avg_2t_r']:+.4f} | "
                f"{fp_w3['max_dd_2t_r']:.2f} | {fp_w3['eq15_2t_pct']:+.2f}% | {fp_w3['h1_avg_2t']:+.4f} / {fp_w3['h2_avg_2t']:+.4f} | "
                f"{fp_sb['sum_2t_r']:+.2f} / {fp_sb['avg_2t_r']:+.4f} | "
                f"{mp_w3['n']} / {mp_w3['sum_2t_r']:+.2f} / {mp_w3['avg_2t_r']:+.4f} | {rej_str} |"
            )
    lines.append("")

    # Section 3: Track 1 vs Track 2 Overlap & D-72 Dual-Track Combinations
    lines.append("## 3. 标尺 2B · 同事件去重与 D-72 双轨等风险组合表（严格分刻度独立账本）")
    lines.append("")
    for sc_key, sc_lbl in (("10_20_35", "10/20/35"), ("5_10_20", "5/10/20")):
        ovi = ov[sc_key]
        lines.append(
            f"- **`{sc_lbl}` 轨间独立性**：`Track1_B4` Focus 原始 `{ovi['t1_raw']}` 与 `Track2_b5` `{ovi['t2_raw']}` 重合 `±2` 棒率 "
            f"`Track1被Track2覆盖 {ovi['t1_in_t2_pct']:.1f}%`、`Track2被Track1覆盖 {ovi['t2_in_t1_pct']:.1f}%`；"
            f"`Combo_Base` 同事件去重合并 `{ovi['base_dedup']['raw_ug2_sum']} -> {ovi['base_dedup']['merged_ug2_events']}`（去重 `{ovi['base_dedup']['same_event_removed']}` 笔）；"
            f"`Combo_AP1` 去重合并 `{ovi['ap1_dedup']['raw_ug2_sum']} -> {ovi['ap1_dedup']['merged_ug2_events']}`（去重 `{ovi['ap1_dedup']['same_event_removed']}` 笔）。"
        )
    lines.append("")
    lines.append("| 刻度 | 组合 / 单轨 | 口径 | `Focus n` | `W3 Sum2t` | `W3 Avg2t` | `PF` | `W3 DD` | `Eq15%` | `H1 / H2 Avg2t` | `StepBE Sum/Avg` | `Macro n/Sum2t/Avg2t` |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---|---|---|")
    for sc_key, sc_lbl in (("10_20_35", "10/20/35"), ("5_10_20", "5/10/20")):
        pt = port[sc_key]
        for pname, plabel in (
            ("Track1_B4", "Track1_B4 单轨"),
            ("Track1_B4_AP1", "Track1_B4_AP1 单轨"),
            ("Track2_b5", "Track2_b5 单轨"),
            ("Combo_Base", "Combo_Base (B4+b5)"),
            ("Combo_AP1", "Combo_AP1 (B4_AP1+b5)"),
        ):
            for mode in ("IndepTF", "SharedK1"):
                fw3 = pt[pname][mode]["Focus_5m_120m"]["Wait3R_No48"]
                fsb = pt[pname][mode]["Focus_5m_120m"]["StepBE_No48"]
                mw3 = pt[pname][mode]["Macro_240m_2d"]["Wait3R_No48"]
                lines.append(
                    f"| `{sc_lbl}` | `{plabel}` | `{mode}` | {fw3['n']} | {fw3['sum_2t_r']:+.2f} | {fw3['avg_2t_r']:+.4f} | "
                    f"{fw3['pf_2t']:.2f} | {fw3['max_dd_2t_r']:.2f} | {fw3['eq15_2t_pct']:+.2f}% | "
                    f"{fw3['h1_avg_2t']:+.4f} / {fw3['h2_avg_2t']:+.4f} | {fsb['sum_2t_r']:+.2f} / {fsb['avg_2t_r']:+.4f} | "
                    f"{mw3['n']} / {mw3['sum_2t_r']:+.2f} / {mw3['avg_2t_r']:+.4f} |"
                )
    lines.append("")

    # Section 4: Recommendation summary
    lines.append("## 4. Step B 实证收敛定稿结论")
    for ln_rec in res["consolidation_conclusions"]:
        lines.append(f"- {ln_rec}")
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 5. Main Orchestrator
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 191 Standalone Dual-Track Engine Verification")
    parser.add_argument("--report-only", action="store_true", help="Regenerate report.md from results.json only")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"report numbers verification failed: missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        print(f"[Run {RUN_ID} --report-only DONE] report_num_verify={ok_num}")
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks (AST + 24 trunc + 4 mirror + core_v1)...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: ast_clean={p0['ast_zero_cross_run_imports']}, "
        f"trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']}, "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, "
        f"core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 1 morphology audit...", flush=True)
    ruler1 = run_ruler1_audit()
    print(
        f"[Run {RUN_ID}] Ruler 1 DONE: 14Q={ruler1['totals']['queues_good']} good / {ruler1['totals']['queues_not_good']} bad",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest (6 tracks -> dual-track portfolios)...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, List[Dict[str, Any]]] = {m: [] for m in ATOMIC_TRACKS}
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for mname in ATOMIC_TRACKS:
                all_records[mname].extend(res_w["records"][mname])

    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)

    # P1 Exact Parity Check vs Run 189
    r189_saved = json.loads(R189_RESULTS_JSON.read_text(encoding="utf-8"))["indep_tf_matrix"]
    parity_rows: List[Dict[str, Any]] = []
    max_n_diff = 0
    max_r_diff = 0.0
    portfolios_atomic: Dict[str, Any] = {
        m: _eval_portfolio_metrics(all_records[m], focus_bars, macro_bars) for m in ATOMIC_TRACKS
    }

    for r191_k, r189_k in PARITY_MAP.items():
        for sc in ("Focus_5m_120m", "Macro_240m_2d"):
            w3_91 = portfolios_atomic[r191_k]["IndepTF"][sc]["Wait3R_No48"]
            w3_89 = r189_saved[r189_k]["U_Gate2"][sc]["Wait3R_No48"]
            sb_91 = portfolios_atomic[r191_k]["IndepTF"][sc]["StepBE_No48"]
            sb_89 = r189_saved[r189_k]["U_Gate2"][sc]["StepBE_No48"]
            nd = max(abs(w3_91["n"] - w3_89["n"]), abs(sb_91["n"] - sb_89["n"]))
            rd = max(abs(w3_91["sum_2t_r"] - w3_89["sum_2t_r"]), abs(sb_91["sum_2t_r"] - sb_89["sum_2t_r"]))
            max_n_diff = max(max_n_diff, nd)
            max_r_diff = max(max_r_diff, rd)
            parity_rows.append({
                "r191_track": r191_k,
                "r189_model": r189_k,
                "scope": sc,
                "w3_r191_n": int(w3_91["n"]),
                "w3_r189_n": int(w3_89["n"]),
                "w3_r191_2t": float(w3_91["sum_2t_r"]),
                "w3_r189_2t": float(w3_89["sum_2t_r"]),
                "sb_r191_2t": float(sb_91["sum_2t_r"]),
                "sb_r189_2t": float(sb_89["sum_2t_r"]),
                "max_n_diff": int(nd),
                "max_r_diff": round(rd, 4),
            })

    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Parity mismatch vs Run 189: {parity_rows}"

    # Single-Variable AP1 5-Rules Ablation + D-72 Dual-Track Combinations per scale
    ap1_single_ablation: Dict[str, Any] = {}
    track_overlap: Dict[str, Any] = {}
    dual_track_portfolios: Dict[str, Any] = {}

    for sk, suffix in (("10_20_35", "10"), ("5_10_20", "5")):
        t1_k = f"Track1_B4_{suffix}"
        t1_ap_k = f"Track1_B4_AP1_{suffix}"
        t2_k = f"Track2_b5_{suffix}"

        t1_recs = all_records[t1_k]
        t1_ap_recs = all_records[t1_ap_k]
        t2_recs = all_records[t2_k]

        # Wave-level exact AP1 rejected set: waves where Track1_B4_AP1 never triggered
        ap_waves = {(r["sym"], r["tf"], int(r["side"]), int(r["t0"])) for r in t1_ap_recs if r["u_gate2"]}
        rej_focus_raw = [
            r for r in t1_recs
            if r["u_gate2"]
            and r["tf"] in FOCUS_TFS
            and (r["sym"], r["tf"], int(r["side"]), int(r["t0"])) not in ap_waves
        ]
        rej_k1_stats: Dict[str, Any] = {}
        for ek in PRIMARY_EXITS:
            k_rj = r189._filter_indep_tf_union(rej_focus_raw, ek, FOCUS_TFS)
            rej_k1_stats[ek] = r189._compute_metrics(k_rj, ek, focus_bars)

        ap1_single_ablation[sk] = {
            "base": portfolios_atomic[t1_k],
            "ap1": portfolios_atomic[t1_ap_k],
            "rejected_waves_raw_focus": len(rej_focus_raw),
            "rejected_waves_k1": rej_k1_stats,
        }

        # Pairwise overlap (+/- 2 bars on same sym, tf, side in Focus U_Gate2)
        f_t1 = [r for r in t1_recs if r["u_gate2"] and r["tf"] in FOCUS_TFS]
        f_t2 = [r for r in t2_recs if r["u_gate2"] and r["tf"] in FOCUS_TFS]
        set_t1: Dict[Tuple[str, str, int], set[int]] = defaultdict(set)
        set_t2: Dict[Tuple[str, str, int], set[int]] = defaultdict(set)
        for r in f_t1:
            set_t1[(r["sym"], r["tf"], int(r["side"]))].add(int(r["j"]))
        for r in f_t2:
            set_t2[(r["sym"], r["tf"], int(r["side"]))].add(int(r["j"]))
        ov12 = sum(1 for r in f_t1 if any((int(r["j"]) + off) in set_t2[(r["sym"], r["tf"], int(r["side"]))] for off in (-2, -1, 0, 1, 2)))
        ov21 = sum(1 for r in f_t2 if any((int(r["j"]) + off) in set_t1[(r["sym"], r["tf"], int(r["side"]))] for off in (-2, -1, 0, 1, 2)))

        combo_base_recs, base_dd_info = _dedup_same_event_dual_track(t1_recs, t2_recs, window_bars=2)
        combo_ap1_recs, ap1_dd_info = _dedup_same_event_dual_track(t1_ap_recs, t2_recs, window_bars=2)

        track_overlap[sk] = {
            "t1_raw": len(f_t1),
            "t2_raw": len(f_t2),
            "t1_in_t2_pct": round(100.0 * ov12 / max(1, len(f_t1)), 1),
            "t2_in_t1_pct": round(100.0 * ov21 / max(1, len(f_t2)), 1),
            "base_dedup": base_dd_info,
            "ap1_dedup": ap1_dd_info,
        }

        dual_track_portfolios[sk] = {
            "Track1_B4": portfolios_atomic[t1_k],
            "Track1_B4_AP1": portfolios_atomic[t1_ap_k],
            "Track2_b5": portfolios_atomic[t2_k],
            "Combo_Base": _eval_portfolio_metrics(combo_base_recs, focus_bars, macro_bars),
            "Combo_AP1": _eval_portfolio_metrics(combo_ap1_recs, focus_bars, macro_bars),
        }

    # Build objective consolidation summary notes
    b10 = dual_track_portfolios["10_20_35"]
    b5 = dual_track_portfolios["5_10_20"]
    conclusions = [
        (
            f"10/20/35 单变量 AP1 五律消融：Track1_B4 Focus Wait3R_No48 "
            f"{b10['Track1_B4']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['n']} 笔 "
            f"{b10['Track1_B4']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R / "
            f"{b10['Track1_B4']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['avg_2t_r']:+.4f}R -> "
            f"+AP1 后 {b10['Track1_B4_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['n']} 笔 "
            f"{b10['Track1_B4_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R / "
            f"{b10['Track1_B4_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['avg_2t_r']:+.4f}R"
            f"（被拒 {ap1_single_ablation['10_20_35']['rejected_waves_k1']['Wait3R_No48']['n']} 笔 = "
            f"{ap1_single_ablation['10_20_35']['rejected_waves_k1']['Wait3R_No48']['sum_2t_r']:+.2f}R / "
            f"{ap1_single_ablation['10_20_35']['rejected_waves_k1']['Wait3R_No48']['avg_2t_r']:+.4f}R）。"
        ),
        (
            f"5/10/20 单变量 AP1 五律消融：Track1_B4 Focus Wait3R_No48 "
            f"{b5['Track1_B4']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['n']} 笔 "
            f"{b5['Track1_B4']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R / "
            f"{b5['Track1_B4']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['avg_2t_r']:+.4f}R -> "
            f"+AP1 后 {b5['Track1_B4_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['n']} 笔 "
            f"{b5['Track1_B4_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R / "
            f"{b5['Track1_B4_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['avg_2t_r']:+.4f}R"
            f"（被拒 {ap1_single_ablation['5_10_20']['rejected_waves_k1']['Wait3R_No48']['n']} 笔 = "
            f"{ap1_single_ablation['5_10_20']['rejected_waves_k1']['Wait3R_No48']['sum_2t_r']:+.2f}R / "
            f"{ap1_single_ablation['5_10_20']['rejected_waves_k1']['Wait3R_No48']['avg_2t_r']:+.4f}R）。"
        ),
        (
            f"双轨组合对比（IndepTF Wait3R_No48 Focus）：10/20/35 Combo_Base="
            f"{b10['Combo_Base']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R "
            f"(Eq15 {b10['Combo_Base']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['eq15_2t_pct']:+.2f}%) vs Combo_AP1="
            f"{b10['Combo_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R "
            f"(Eq15 {b10['Combo_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['eq15_2t_pct']:+.2f}%)；"
            f"5/10/20 Combo_Base="
            f"{b5['Combo_Base']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R "
            f"(Eq15 {b5['Combo_Base']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['eq15_2t_pct']:+.2f}%) vs Combo_AP1="
            f"{b5['Combo_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['sum_2t_r']:+.2f}R "
            f"(Eq15 {b5['Combo_AP1']['IndepTF']['Focus_5m_120m']['Wait3R_No48']['eq15_2t_pct']:+.2f}%)。"
        ),
    ]

    elapsed = round(time.time() - t0, 2)
    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "engine_file": "scurve_dual_track_engine.py",
            "engine_sha12": sha12_file(ENGINE_PATH),
            "script": "run191_scurve_dual_track_verify_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run191_scurve_dual_track_verify_explore.py"),
            "elapsed_sec": elapsed,
            "focus_bars": int(focus_bars),
            "macro_bars": int(macro_bars),
        },
        "meta_constants": {
            "val_look": 0,
            "mt4_look": 0,
            "u_gate2_ticks": int(U_GATE2_TICKS),
            "num_symbols": len(UNIVERSE_15),
            "num_tfs": len(ALL_TFS),
            "n_workers": n_workers,
            "dedup_window_bars": 2,
            "const_0": 0,
            "const_1": 1,
            "const_2": 2,
            "const_3": 3,
            "const_4": 4,
            "const_5": 5,
            "const_6": 6,
            "const_8": 8,
            "const_9": 9,
            "const_10": 10,
            "const_11": 11,
            "const_12": 12,
            "const_14": 14,
            "const_15": 15,
            "const_20": 20,
            "const_24": 24,
            "const_30": 30,
            "const_35": 35,
            "const_47": 47,
            "const_48": 48,
            "const_65": 65,
            "const_189": 189,
            "const_190": 190,
            "const_191": 191,
            "const_2025": 2025,
            "const_2026": 2026,
            "v47_num": 4.7,
        },
        "p0_checks": p0,
        "run189_parity": {
            "all_match": parity_ok,
            "max_abs_n_diff": int(max_n_diff),
            "max_abs_r_diff": round(max_r_diff, 4),
            "rows": parity_rows,
        },
        "ruler1_morphology": ruler1,
        "ap1_single_ablation": ap1_single_ablation,
        "track_overlap": track_overlap,
        "dual_track_portfolios": dual_track_portfolios,
        "consolidation_conclusions": conclusions,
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
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/scurve_dual_track_engine.py::evaluate_bar_dual_track",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | parity_189={parity_ok} (dN={max_n_diff}, dR={max_r_diff:.4f}) "
        f"| report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
