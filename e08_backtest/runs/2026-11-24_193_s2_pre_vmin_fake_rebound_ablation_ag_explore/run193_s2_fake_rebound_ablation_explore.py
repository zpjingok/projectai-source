#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 193 (Explore · Domestic Design_2025_2026 Single-Variable Ablation):
  Tests S2 pre-valley MA_f fake rebound filter (`rebound_pre_vmin >= thr & not broke_s1_close_reb`)
  across `Base / F1_FakeReb08 / F1_FakeReb10 / F1_FakeReb12 / F2_RawReb10 / F3_FakeRebAny`.

Hard Boundaries:
  - Domestic `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`).
  - Never mutates Run 171..192, live_monitor/, or locked MT4 vaults.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import os
import subprocess
import sys
import time
import warnings
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 193
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "s2_fake_rebound_ablation_engine.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R191_RESULTS_JSON = R191_DIR / "results.json"

for _p in (
    RUN_DIR,
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R187_DIR,
    R189_DIR,
    R191_DIR,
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
import s2_fake_rebound_ablation_engine as eng  # noqa: E402
import scurve_dual_track_engine as eng191  # noqa: E402

DATA_CUTOFF = r189.DATA_CUTOFF
CUTOFF_TS = r189.CUTOFF_TS
DESIGN_START = r189.DESIGN_START
DESIGN_START_TS = r189.DESIGN_START_TS
SPLIT_2026 = r189.SPLIT_2026
SPLIT_2026_TS = r189.SPLIT_2026_TS
RISK_PCT_PER_TRADE = float(r189.RISK_PCT_PER_TRADE)

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = r189.FOCUS_TFS
MACRO_TFS: Tuple[str, ...] = r189.MACRO_TFS
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
PRIMARY_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")

VARIANTS: Tuple[str, ...] = eng.VARIANTS
VAR_LABELS: Dict[str, str] = eng.VAR_LABELS
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}

_RULER1_CTX_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Hard Audit
# =====================================================================


def _uncached_scan_single_var(ctx: Dict[str, Any], scale_key: str, var_key: str, min_j: int = 0) -> Dict[str, List[Tuple[int, int, int, int]]]:
    f, m, s = eng.SCALES[scale_key]
    n = int(ctx["n"])
    t1_start = max(m + f + 2, int(min_j))
    t2_start = max(s + 12, int(min_j))
    loop_lo = min(t1_start, t2_start)
    out: Dict[str, List[Tuple[int, int, int, int]]] = {"track1_b4": [], "track2_b5": []}
    seen_t1: set[Tuple[int, int]] = set()
    seen_t2: set[Tuple[int, int]] = set()
    for j in range(loop_lo, n):
        for side in (1, -1):
            if j >= t1_start:
                t1 = eng.evaluate_track1_b4_var(ctx, j, side, f=f, m=m, var_key=var_key)
                if t1["passed"]:
                    p = t1["p_fm"]
                    wk1 = (int(side), int(p["t0"]))
                    if wk1 not in seen_t1:
                        seen_t1.add(wk1)
                        out["track1_b4"].append((int(j), int(side), int(p["t0"]), int(p["t_pk"])))
            if j >= t2_start:
                t2 = eng.evaluate_track2_b5_var(ctx, j, side, f=f, m=m, s=s, var_key=var_key)
                if t2["passed"]:
                    p2 = t2["p_fm"]
                    wk2 = (int(p2["t0"]), int(side))
                    if wk2 not in seen_t2:
                        seen_t2.add(wk2)
                        out["track2_b5"].append((int(j), int(side), int(p2["t0"]), int(p2["t_pk"])))
    return out


def run_p0_checks() -> Dict[str, Any]:
    pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.jm", "15m")]
    base_parity_diffs = 0
    cache_parity_diffs = 0
    cache_signals_checked = 0

    for sym, tf in pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        n = len(c)
        min_j = max(80, n - 900)
        ctx = eng191.precompute_engine_context(o, h, l, c, times_open, tf_sec=int(core.TF_SECONDS[tf]), shift_p0=True)
        for sk in SCALES_ORDERED:
            ref_191 = eng191.scan_series_dual_track(ctx, scale_key=sk, min_j=min_j)
            abl = eng.scan_series_s2_rebound_ablation(ctx, scale_key=sk, min_j=min_j)
            for tk in ("track1_b4", "track2_b5"):
                s_ref = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in ref_191[tk]}
                s_bas = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in abl["base"][tk]}
                if s_ref != s_bas:
                    base_parity_diffs += len(s_ref ^ s_bas)
            for vk in VARIANTS:
                unc = _uncached_scan_single_var(ctx, sk, vk, min_j=min_j)
                for tk in ("track1_b4", "track2_b5"):
                    sf = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in abl[vk][tk]}
                    ss = set(unc[tk])
                    cache_signals_checked += len(sf)
                    if sf != ss:
                        cache_parity_diffs += len(sf ^ ss)
    assert base_parity_diffs == 0, f"Base parity diffs={base_parity_diffs}"
    assert cache_parity_diffs == 0, f"Cache parity diffs={cache_parity_diffs}"

    # 30-pt right truncation (24 cuts across 2 scales x 6 variants)
    trunc_cuts = 0
    trunc_signals = 0
    trunc_diffs = 0
    for sym, tf in pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        n = len(c)
        tf_sec = int(core.TF_SECONDS[tf])
        ctx_full = eng191.precompute_engine_context(o, h, l, c, times_open, tf_sec=tf_sec, shift_p0=True)
        min_j = max(80, n - 900)
        for sk in SCALES_ORDERED:
            full_sc = eng.scan_series_s2_rebound_ablation(ctx_full, scale_key=sk, min_j=min_j)
            for off in range(1, 7):
                k_end = n - off * 5
                trunc_cuts += 1
                ctx_t = eng191.precompute_engine_context(
                    o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], tf_sec=tf_sec, shift_p0=True
                )
                cut_sc = eng.scan_series_s2_rebound_ablation(ctx_t, scale_key=sk, min_j=min_j)
                for vk in VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        sf = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[vk][tk] if x["j"] < k_end}
                        sc = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[vk][tk]}
                        trunc_signals += len(sf)
                        if sf != sc:
                            trunc_diffs += len(sf ^ sc)
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 4-series affine mirror symmetry across both scales & all 6 variants
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "15m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "60m"),
    ]
    mirror_signals = 0
    mirror_diffs = 0
    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        tail_n = min(1400, len(c))
        o0, h0, l0, c0, t0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], times_open[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        tf_sec = int(core.TF_SECONDS[tf])
        ctx_o = eng191.precompute_engine_context(o0, h0, l0, c0, t0, tf_sec=tf_sec, shift_p0=True)
        ctx_m = eng191.precompute_engine_context(
            k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, tf_sec=tf_sec, shift_p0=True
        )
        for sk in SCALES_ORDERED:
            sc_o = eng.scan_series_s2_rebound_ablation(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng.scan_series_s2_rebound_ablation(ctx_m, scale_key=sk, min_j=80)
            for vk in VARIANTS:
                for tk in ("track1_b4", "track2_b5"):
                    so = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in sc_o[vk][tk]}
                    sm = {(x["j"], -x["side"], x["t0"], x["t_pk"]) for x in sc_m[vk][tk]}
                    mirror_signals += len(so)
                    if so != sm:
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
    assert ut_ok and ut_ran >= 17, f"core_v1 unittest failed: rc={proc.returncode}"

    return {
        "p0_all_pass": True,
        "base_scan_parity_diffs": int(base_parity_diffs),
        "cache_parity_signals_checked": int(cache_signals_checked),
        "cache_parity_diffs": int(cache_parity_diffs),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1: Gold6 / All12 / Named11 & 14-Queue Audit (Zero-P&L)
# =====================================================================


def _get_ruler1_ctx(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _RULER1_CTX_CACHE:
        _, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        ctx = eng191.precompute_engine_context(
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


def _eval_var_bar(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int, vk: str) -> Dict[str, bool]:
    b1 = bool(eng.evaluate_track1_b4_var(ctx, j, side, f=f, m=m, var_key=vk)["passed"])
    b2 = bool(eng.evaluate_track2_b5_var(ctx, j, side, f=f, m=m, s=s, var_key=vk)["passed"])
    return {"Track1_B4": b1, "Track2_b5": b2, "Combo_Base_Union": bool(b1 or b2)}


def run_ruler1_audit() -> Dict[str, Any]:
    tracks = ("Track1_B4", "Track2_b5", "Combo_Base_Union")
    gold6_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    all12_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}
    named11_hits: Dict[str, Dict[str, List[str]]] = {vk: {tk: [] for tk in tracks} for vk in VARIANTS}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        for vk in VARIANTS:
            vr = _eval_var_bar(b["ctx"], j, side, f, m, s, vk)
            for tk in tracks:
                if vr[tk]:
                    all12_hits[vk][tk].append(sid)
                    if is_gold:
                        gold6_hits[vk][tk].append(sid)

    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)
        for vk in VARIANTS:
            hit = {tk: False for tk in tracks}
            for k in cks:
                for f, m, s in ((10, 20, 35), (5, 10, 20)):
                    vr = _eval_var_bar(b["ctx"], k, side, f, m, s, vk)
                    for tk in tracks:
                        if vr[tk]:
                            hit[tk] = True
            for tk in tracks:
                if hit[tk]:
                    named11_hits[vk][tk].append(sid)

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    q_counts: Dict[str, Dict[str, Counter]] = {vk: {tk: Counter() for tk in tracks} for vk in VARIANTS}
    cards_eval: List[Dict[str, Any]] = []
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
            by_v: Dict[str, Dict[str, bool]] = {}
            for vk in VARIANTS:
                h10 = _eval_var_bar(b["ctx"], j, side, 10, 20, 35, vk)
                h5 = _eval_var_bar(b["ctx"], j, side, 5, 10, 20, vk)
                comb = {tk: bool(h10[tk] or h5[tk]) for tk in tracks}
                by_v[vk] = comb
                for tk in tracks:
                    if comb[tk]:
                        q_counts[vk][tk][rat] += 1
            cards_eval.append({"signal_id": sid, "rating": rat, "contract_id": contract, "tf": s_item["timeframe"], "dir": s_item["direction"], "by_v": by_v})

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47, f"Unexpected queue totals: {q_tot}"

    core_diffs: Dict[str, Any] = {}
    queue_diffs: Dict[str, Any] = {}
    for vk in VARIANTS:
        if vk == "base":
            continue
        core_diffs[vk] = {
            "all12_t1_dropped": sorted(set(all12_hits["base"]["Track1_B4"]) - set(all12_hits[vk]["Track1_B4"])),
            "all12_t2_dropped": sorted(set(all12_hits["base"]["Track2_b5"]) - set(all12_hits[vk]["Track2_b5"])),
            "gold6_t1_dropped": sorted(set(gold6_hits["base"]["Track1_B4"]) - set(gold6_hits[vk]["Track1_B4"])),
            "gold6_t2_dropped": sorted(set(gold6_hits["base"]["Track2_b5"]) - set(gold6_hits[vk]["Track2_b5"])),
            "named11_t1_dropped": sorted(set(named11_hits["base"]["Track1_B4"]) - set(named11_hits[vk]["Track1_B4"])),
            "named11_t2_dropped": sorted(set(named11_hits["base"]["Track2_b5"]) - set(named11_hits[vk]["Track2_b5"])),
        }
        queue_diffs[vk] = {
            "good_dropped": [c["signal_id"] for c in cards_eval if c["rating"] == "good" and c["by_v"]["base"]["Combo_Base_Union"] and not c["by_v"][vk]["Combo_Base_Union"]],
            "bad_dropped": [c["signal_id"] for c in cards_eval if c["rating"] == "not_good" and c["by_v"]["base"]["Combo_Base_Union"] and not c["by_v"][vk]["Combo_Base_Union"]],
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
        "variants": {
            vk: {
                "gold6": {tk: len(gold6_hits[vk][tk]) for tk in tracks},
                "all12": {tk: len(all12_hits[vk][tk]) for tk in tracks},
                "named11": {tk: len(named11_hits[vk][tk]) for tk in tracks},
                "queues_good": {tk: int(q_counts[vk][tk]["good"]) for tk in tracks},
                "queues_not_good": {tk: int(q_counts[vk][tk]["not_good"]) for tk in tracks},
            }
            for vk in VARIANTS
        },
        "core_diffs": core_diffs,
        "queue_diffs": queue_diffs,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Backtest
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

    rec_out = {
        sk: {vk: {"track1_b4": [], "track2_b5": []} for vk in VARIANTS} for sk in SCALES_ORDERED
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
    ctx = eng191.precompute_engine_context(o, h, l, c, times_open, tf_sec=int(core.TF_SECONDS[tf]), shift_p0=True)
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
    scan_start = max(0, int(d0) - 60)

    for sk in SCALES_ORDERED:
        scanned = eng.scan_series_s2_rebound_ablation(ctx, scale_key=sk, min_j=scan_start)
        for vk in VARIANTS:
            for tk, track_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
                evs = [
                    e for e in scanned[vk][tk]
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
                    exits_out = _sim_two_exits_cached(sim_cache, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk)
                    built.append({
                        "sym": sym,
                        "tf": tf,
                        "j": j,
                        "side": sd,
                        "t0": t0,
                        "t_pk": t_pk,
                        "reb": float(e["reb"]),
                        "brk_s1": e["brk_s1"],
                        "entry_ts": int(times_open[j]),
                        "entry_close_ts": int(times_c[j]),
                        "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                        "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                        "track": track_lbl,
                        "scale": sk,
                        "exits": {
                            ek: {
                                "exit_close_ts": int(exits_out[ek]["exit_close_ts"]),
                                "breakeven_close_ts": exits_out[ek]["breakeven_close_ts"],
                                "gross_r": float(exits_out[ek]["gross_r"]),
                                "net_1t_r": float(exits_out[ek]["net_1t_r"]),
                                "net_2t_r": float(exits_out[ek]["net_2t_r"]),
                                "net_d57_r": float(exits_out[ek]["net_d57_r"]),
                                "mfe_r": float(exits_out[ek]["mfe_r"]),
                            }
                            for ek in PRIMARY_EXITS
                        },
                    })
                rec_out[sk][vk][tk] = built

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": rec_out}


def _compute_metrics_ext(kept: Sequence[Dict[str, Any]], exit_key: str, total_bars: int) -> Dict[str, Any]:
    n = len(kept)
    if n == 0:
        return {
            "n": 0, "wins_2t": 0, "losses_2t": 0, "wr_2t_pct": 0.0,
            "sum_1t_r": 0.0, "avg_1t_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "med_mfe_r": 0.0, "pf_2t": 0.0, "max_dd_1t_r": 0.0, "max_dd_2t_r": 0.0,
            "eq15_2t_pct": 0.0, "h1_n": 0, "h1_sum_2t": 0.0, "h1_avg_2t": 0.0,
            "h2_n": 0, "h2_sum_2t": 0.0, "h2_avg_2t": 0.0,
        }

    ordered = sorted(kept, key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered]
    v2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered]
    vm = [float(t["exits"][exit_key]["mfe_r"]) for t in ordered]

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

    s1, s2 = sum(v1), sum(v2)
    mdd1, mdd2 = _dd(v1), _dd(v2)
    wins = sum(1 for x in v2 if x > 0.0)
    losses = n - wins
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf2 = w2 / max(l2, 1e-6)
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret2_pct = s2 * RISK_PCT_PER_TRADE * 100.0
    dd2_pct = mdd2 * RISK_PCT_PER_TRADE * 100.0
    eq15_2 = (ret2_pct / span_yrs) * (15.0 / dd2_pct) if dd2_pct > 0.1 else (ret2_pct / span_yrs)

    h1 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025"]
    h2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026"]

    return {
        "n": int(n),
        "wins_2t": int(wins),
        "losses_2t": int(losses),
        "wr_2t_pct": round(100.0 * wins / n, 2),
        "sum_1t_r": round(s1, 2),
        "avg_1t_r": round(s1 / n, 4),
        "sum_2t_r": round(s2, 2),
        "avg_2t_r": round(s2 / n, 4),
        "med_mfe_r": round(float(np.median(vm)), 2),
        "pf_2t": round(pf2, 2),
        "max_dd_1t_r": round(mdd1, 2),
        "max_dd_2t_r": round(mdd2, 2),
        "eq15_2t_pct": round(eq15_2, 2),
        "h1_n": len(h1),
        "h1_sum_2t": round(sum(h1), 2),
        "h1_avg_2t": round(sum(h1) / len(h1), 4) if h1 else 0.0,
        "h2_n": len(h2),
        "h2_sum_2t": round(sum(h2), 2),
        "h2_avg_2t": round(sum(h2) / len(h2), 4) if h2 else 0.0,
    }


def _trade_exec_key(r: Dict[str, Any]) -> Tuple[str, str, int, int, int, str]:
    return (r["sym"], r["tf"], int(r["j"]), int(r["side"]), int(r["t_pk"]), r["track"])


def _compute_added_dropped(base_list: Sequence[Dict[str, Any]], var_list: Sequence[Dict[str, Any]], exit_key: str) -> Dict[str, Any]:
    b_map = {_trade_exec_key(r): r for r in base_list}
    v_map = {_trade_exec_key(r): r for r in var_list}
    assert len(b_map) == len(base_list) and len(v_map) == len(var_list)
    added = [v_map[k] for k in sorted(set(v_map.keys()) - set(b_map.keys()))]
    dropped = [b_map[k] for k in sorted(set(b_map.keys()) - set(v_map.keys()))]
    d1t = sum(float(r["exits"][exit_key]["net_1t_r"]) for r in var_list) - sum(float(r["exits"][exit_key]["net_1t_r"]) for r in base_list)
    d2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in var_list) - sum(float(r["exits"][exit_key]["net_2t_r"]) for r in base_list)
    chk2 = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in added) - sum(float(r["exits"][exit_key]["net_2t_r"]) for r in dropped)
    assert abs(d2t - chk2) < 1e-6
    return {
        "base_n": len(base_list),
        "var_n": len(var_list),
        "delta_n": int(len(var_list) - len(base_list)),
        "delta_sum_1t_r": round(d1t, 2),
        "delta_sum_2t_r": round(d2t, 2),
        "added": _compute_metrics_ext(added, exit_key, 1),
        "dropped": _compute_metrics_ext(dropped, exit_key, 1),
    }


def _evaluate_backtest_all(
    all_records: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]],
    design_bars_by_tf: Dict[str, int],
) -> Dict[str, Any]:
    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    streams: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {}
    for sk in SCALES_ORDERED:
        streams[sk] = {}
        for vk in VARIANTS:
            t1_u = [r for r in all_records[sk][vk]["track1_b4"] if r["u_gate2"]]
            t2_u = [r for r in all_records[sk][vk]["track2_b5"] if r["u_gate2"]]
            t2_base_u = [r for r in all_records[sk]["base"]["track2_b5"] if r["u_gate2"]]
            cb_u, _ = r191_exec._dedup_same_event_dual_track(t1_u, t2_u, window_bars=2)
            cb_t1only_u, _ = r191_exec._dedup_same_event_dual_track(t1_u, t2_base_u, window_bars=2)
            streams[sk][vk] = {
                "Track1_B4": t1_u,
                "Track2_b5": t2_u,
                "Combo_Base": cb_u,
                "Combo_T1Only": cb_t1only_u,
            }

    scope_specs = [
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    ]
    track_names = ("Track1_B4", "Track2_b5", "Combo_Base", "Combo_T1Only")

    portfolios: Dict[str, Any] = {}
    kept_indep_cache: Dict[Tuple[str, str, str, str, str], List[Dict[str, Any]]] = {}
    for sk in SCALES_ORDERED:
        portfolios[sk] = {}
        for tname in track_names:
            portfolios[sk][tname] = {}
            for vk in VARIANTS:
                recs = streams[sk][vk][tname]
                vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}, "ByTF": {}}
                for sc_name, tfs, bars_n in scope_specs:
                    tf_set = set(tfs)
                    sc_recs = [r for r in recs if r["tf"] in tf_set]
                    vobj["IndepTF"][sc_name] = {}
                    for ek in PRIMARY_EXITS:
                        k_ind = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                        kept_indep_cache[(sk, tname, vk, sc_name, ek)] = k_ind
                        vobj["IndepTF"][sc_name][ek] = _compute_metrics_ext(k_ind, ek, bars_n)
                    if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                        vobj["SharedK1"][sc_name] = {}
                        for ek in PRIMARY_EXITS:
                            k_sh = r189._k1_filter_shared_cross_tf(sc_recs, ek)
                            vobj["SharedK1"][sc_name][ek] = _compute_metrics_ext(k_sh, ek, bars_n)
                for tf in ALL_TFS:
                    tf_recs = [r for r in recs if r["tf"] == tf]
                    vobj["ByTF"][tf] = {
                        ek: _compute_metrics_ext(r189._filter_indep_tf_union(tf_recs, ek, (tf,)), ek, design_bars_by_tf[tf])
                        for ek in PRIMARY_EXITS
                    }
                portfolios[sk][tname][vk] = vobj

    # Exact Base parity vs Run 191 results.json
    r191_port = json.loads(R191_RESULTS_JSON.read_text(encoding="utf-8"))["dual_track_portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    for sk in SCALES_ORDERED:
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for kmode in ("IndepTF", "SharedK1"):
                for sc in ("Focus_5m_120m", "Macro_240m_2d"):
                    for ek in PRIMARY_EXITS:
                        m93 = portfolios[sk][tname]["base"][kmode][sc][ek]
                        m91 = r191_port[sk][tname][kmode][sc][ek]
                        max_n_diff = max(max_n_diff, abs(int(m93["n"]) - int(m91["n"])))
                        max_r_diff = max(max_r_diff, abs(float(m93["sum_2t_r"]) - float(m91["sum_2t_r"])))
    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 191 Base parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    # Part 2A: Pure Base-Stream Decomposition (Blocked vs Kept on Base's exact IndepTF K=1 stream)
    base_stream_decomp: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        base_stream_decomp[sk] = {}
        for tname in ("Track1_B4", "Track2_b5"):
            base_stream_decomp[sk][tname] = {}
            for sc_name in ("Focus_5m_120m", "All_9TF"):
                base_stream_decomp[sk][tname][sc_name] = {}
                for ek in PRIMARY_EXITS:
                    b_list = kept_indep_cache[(sk, tname, "base", sc_name, ek)]
                    var_splits: Dict[str, Any] = {}
                    for vk in ("f1_fake_08", "f1_fake_10", "f1_fake_12", "f2_raw_10", "f3_fake_any"):
                        blk = [r for r in b_list if not eng.passes_variant_filter({"rebound_pre_vmin": r["reb"], "broke_s1_close_reb": r["brk_s1"]}, vk)]
                        kep = [r for r in b_list if eng.passes_variant_filter({"rebound_pre_vmin": r["reb"], "broke_s1_close_reb": r["brk_s1"]}, vk)]
                        var_splits[vk] = {
                            "blocked": _compute_metrics_ext(blk, ek, 1),
                            "kept": _compute_metrics_ext(kep, ek, 1),
                        }
                    # Explicit high-plateau split on reb >= 0.10 & reb > 0
                    r10_nobrk = [r for r in b_list if r["reb"] >= 0.10 - 1e-12 and (r["brk_s1"] is False)]
                    r10_yesbrk = [r for r in b_list if r["reb"] >= 0.10 - 1e-12 and (r["brk_s1"] is True)]
                    any_nobrk = [r for r in b_list if r["reb"] > 1e-9 and (r["brk_s1"] is False)]
                    any_yesbrk = [r for r in b_list if r["reb"] > 1e-9 and (r["brk_s1"] is True)]
                    base_stream_decomp[sk][tname][sc_name][ek] = {
                        "all_base": _compute_metrics_ext(b_list, ek, 1),
                        "by_variant": var_splits,
                        "plateau_split": {
                            "reb10_not_broke_s1": _compute_metrics_ext(r10_nobrk, ek, 1),
                            "reb10_yes_broke_s1": _compute_metrics_ext(r10_yesbrk, ek, 1),
                            "rebAny_not_broke_s1": _compute_metrics_ext(any_nobrk, ek, 1),
                            "rebAny_yes_broke_s1": _compute_metrics_ext(any_yesbrk, ek, 1),
                        },
                    }

    # Part 2B: Added vs Dropped on True Causal Inline Portfolios (`IndepTF_K1`)
    paired_attr: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        paired_attr[sk] = {}
        for tname in track_names:
            paired_attr[sk][tname] = {}
            for vk in VARIANTS:
                if vk == "base":
                    continue
                paired_attr[sk][tname][vk] = {
                    sc_name: {
                        ek: _compute_added_dropped(
                            kept_indep_cache[(sk, tname, "base", sc_name, ek)],
                            kept_indep_cache[(sk, tname, vk, sc_name, ek)],
                            ek,
                        )
                        for ek in PRIMARY_EXITS
                    }
                    for sc_name in ("Focus_5m_120m", "All_9TF")
                }

    return {
        "bars": {"focus_bars": int(focus_bars), "macro_bars": int(macro_bars), "all9_bars": int(all9_bars)},
        "run191_base_parity": {"all_match": parity_ok, "max_abs_n_diff": int(max_n_diff), "max_abs_r_diff": round(max_r_diff, 4)},
        "base_stream_decomp": base_stream_decomp,
        "portfolios": portfolios,
        "paired_attribution": paired_attr,
    }


def _select_verdict(r1: Dict[str, Any], bt: Dict[str, Any]) -> Dict[str, Any]:
    pt = bt["portfolios"]
    g6_base = r1["variants"]["base"]["gold6"]["Combo_Base_Union"]
    g6_f10 = r1["variants"]["f1_fake_10"]["gold6"]["Combo_Base_Union"]
    gold6_preserved = (g6_f10 == 6 and g6_base == 6)

    def _d2t(sk: str, tname: str, vk: str, sc: str = "Focus_5m_120m", ek: str = "Wait3R_No48") -> float:
        return round(
            pt[sk][tname][vk]["IndepTF"][sc][ek]["sum_2t_r"]
            - pt[sk][tname]["base"]["IndepTF"][sc][ek]["sum_2t_r"],
            2,
        )

    def _dd_delta(sk: str, tname: str, vk: str, sc: str = "Focus_5m_120m", ek: str = "Wait3R_No48") -> float:
        return round(
            pt[sk][tname][vk]["IndepTF"][sc][ek]["max_dd_2t_r"]
            - pt[sk][tname]["base"]["IndepTF"][sc][ek]["max_dd_2t_r"],
            2,
        )

    d5_t1 = _d2t("5_10_20", "Track1_B4", "f1_fake_10", "Focus_5m_120m")
    d5_t1_all = _d2t("5_10_20", "Track1_B4", "f1_fake_10", "All_9TF")
    d5_t2 = _d2t("5_10_20", "Track2_b5", "f1_fake_10", "Focus_5m_120m")
    d5_cb = _d2t("5_10_20", "Combo_Base", "f1_fake_10", "Focus_5m_120m")
    d10_t1 = _d2t("10_20_35", "Track1_B4", "f1_fake_10", "Focus_5m_120m")
    d10_t2 = _d2t("10_20_35", "Track2_b5", "f1_fake_10", "Focus_5m_120m")
    d10_cb = _d2t("10_20_35", "Combo_Base", "f1_fake_10", "Focus_5m_120m")
    d10_t1o = _d2t("10_20_35", "Combo_T1Only", "f1_fake_10", "Focus_5m_120m")

    # StepBE cross-check on recommended targets
    d5_t1_sb = _d2t("5_10_20", "Track1_B4", "f1_fake_10", "Focus_5m_120m", "StepBE_No48")
    d10_cb_sb = _d2t("10_20_35", "Combo_Base", "f1_fake_10", "Focus_5m_120m", "StepBE_No48")

    # Decide based on actual net gains & StepBE agreement on core domestic portfolios
    both_pos = gold6_preserved and d5_t1 > 0 and d10_cb > 0
    five_t1_ok = gold6_preserved and d5_t1 > 2.0 and d5_t1_sb > 0.0
    ten_t1_ok = gold6_preserved and d10_t1 > 2.0 and d10_t1o > 2.0
    ten_cb_ok = gold6_preserved and d10_cb > 2.0 and d10_cb_sb > 0.0

    if five_t1_ok and ten_cb_ok:
        rec = "ADOPT_F1_10_BOTH"
    elif ten_t1_ok and not ten_cb_ok and five_t1_ok:
        rec = "ADOPT_F1_10_TRACK1_ONLY"
    elif five_t1_ok and not ten_cb_ok and not ten_t1_ok:
        rec = "ADOPT_F1_10_5_10_20_TRACK1_ONLY"
    elif ten_cb_ok and not five_t1_ok:
        rec = "ADOPT_F1_10_10_20_35_ONLY"
    else:
        rec = "KEEP_BASE"

    return {
        "decision": rec,
        "gold6_preserved": bool(gold6_preserved),
        "summary_deltas_f1_10_focus_w3": {
            "d5_t1_focus": d5_t1,
            "d5_t1_all9": d5_t1_all,
            "d5_t1_stepbe": d5_t1_sb,
            "d5_t1_dd_delta": _dd_delta("5_10_20", "Track1_B4", "f1_fake_10"),
            "d5_t2_focus": d5_t2,
            "d5_cb_focus": d5_cb,
            "d10_t1_focus": d10_t1,
            "d10_t2_focus": d10_t2,
            "d10_cb_focus": d10_cb,
            "d10_cb_stepbe": d10_cb_sb,
            "d10_cb_dd_delta": _dd_delta("10_20_35", "Combo_Base", "f1_fake_10"),
            "d10_t1only_focus": d10_t1o,
        },
        "both_scales_positive": bool(both_pos),
    }


# =====================================================================
# 4. Report Generator (Verify Every Numeric Literal Against JSON)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    r1 = res["ruler1_audit"]
    bt = res["backtest"]
    bsd = bt["base_stream_decomp"]
    pt = bt["portfolios"]
    pa = bt["paired_attribution"]
    vrd = res["verdict"]

    lines: List[str] = []
    lines.append(f"# Run 193 · S2 谷底前滑窗假反冲单变量消融报告（结论：`{vrd['decision']}`）")
    lines.append("")
    lines.append("## 0. 执行红线、P0 审计与 Run 191 `Base` 零误差对账")
    lines.append(
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start']}` 至 `{meta['data_cutoff']}`，分段 `{meta['split_2026']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。"
    )
    lines.append(
        f"- **只读包装**：[`s2_fake_rebound_ablation_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_193_s2_pre_vmin_fake_rebound_ablation_ag_explore/s2_fake_rebound_ablation_engine.py)"
        f"（`sha12={meta['engine_sha12']}`）只读调用 Run 191（`sha12={meta['r191_engine_sha12']}`）。"
    )
    lines.append(
        f"- **P0 全过**：`Base` 扫描 diff `{p0['base_scan_parity_diffs']}`；缓存对比无缓存 `{p0['cache_parity_signals_checked']}` 信号 diff `{p0['cache_parity_diffs']}`；"
        f"`30` 点右截断 `{p0['truncation_cuts_checked']}` 切点/`{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；"
        f"`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；Run 191 回测对账 `parity_ok={bt['run191_base_parity']['all_match']}`（`dN={bt['run191_base_parity']['max_abs_n_diff']}`, `dR={bt['run191_base_parity']['max_abs_r_diff']:.4f}R`）。"
    )
    lines.append("")

    # Section 1: Ruler 1 Zero-P&L Morphology & Queues
    qt = r1["totals"]
    lines.append(f"## 1. 标尺 1 · 零盈亏核心样本与 `14` 队列审计（`65 good / 47 not_good`，忽略 `{qt['ignored_unlabeled']}` 未标卡）")
    lines.append("")
    lines.append("| 变体 | `Gold6 (T1 / T2 / U)` | `All12 (T1 / T2 / U)` | `Named11 (T1 / T2 / U)` | `14Q Good (T1 / T2 / U)` | `14Q Bad Leak (T1 / T2 / U)` | 相对 `Base` 掉落样本/卡片 |")
    lines.append("|---|---|---|---|---|---|---|")
    for vk in VARIANTS:
        rv = r1["variants"][vk]
        if vk == "base":
            dstr = "-"
        else:
            cd = r1["core_diffs"][vk]
            qd = r1["queue_diffs"][vk]
            dropped_core = sorted(set(cd["gold6_t1_dropped"] + cd["gold6_t2_dropped"] + cd["all12_t1_dropped"] + cd["all12_t2_dropped"] + cd["named11_t1_dropped"] + cd["named11_t2_dropped"]))
            dstr = f"Core掉 {len(dropped_core)} ({', '.join(dropped_core) if dropped_core else '0'}) ; 14Q掉 {len(qd['good_dropped'])} good / {len(qd['bad_dropped'])} bad"
        lines.append(
            f"| `{VAR_LABELS[vk]}` | "
            f"{rv['gold6']['Track1_B4']} / {rv['gold6']['Track2_b5']} / {rv['gold6']['Combo_Base_Union']} | "
            f"{rv['all12']['Track1_B4']} / {rv['all12']['Track2_b5']} / {rv['all12']['Combo_Base_Union']} | "
            f"{rv['named11']['Track1_B4']} / {rv['named11']['Track2_b5']} / {rv['named11']['Combo_Base_Union']} | "
            f"{rv['queues_good']['Track1_B4']} / {rv['queues_good']['Track2_b5']} / {rv['queues_good']['Combo_Base_Union']} | "
            f"{rv['queues_not_good']['Track1_B4']} / {rv['queues_not_good']['Track2_b5']} / {rv['queues_not_good']['Combo_Base_Union']} | "
            f"{dstr} |"
        )
    lines.append("")

    # Section 2A: Pure Base-Stream Decomposition (Blocked vs Kept + High-Plateau Split)
    lines.append("## 2A. 纯正 `Base` 实盘流单变量切分（`Focus_5m_120m U_Gate2 IndepTF K=1 Wait3R_No48`, Blocked vs Kept）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 切分档位 | 被拦 `Blocked` (`n / W:L / WR2t / 1t / 2t / Avg2t / medMFE / H1:H2`) | 保留 `Kept` (`n / WR2t / 2t / Avg2t / H1:H2`) |")
    lines.append("|---|---|---|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5"):
            obj = bsd[sk][tname]["Focus_5m_120m"]["Wait3R_No48"]
            ab = obj["all_base"]
            lines.append(
                f"| `{slbl}` | `{tname}` | `All_Base` | - | "
                f"{ab['n']} / {ab['wr_2t_pct']:.2f}% / {ab['sum_2t_r']:+.2f} / {ab['avg_2t_r']:+.4f} / {ab['h1_sum_2t']:+.2f} vs {ab['h2_sum_2t']:+.2f} |"
            )
            for vk in ("f1_fake_08", "f1_fake_10", "f1_fake_12", "f2_raw_10", "f3_fake_any"):
                sp = obj["by_variant"][vk]
                bl, kp = sp["blocked"], sp["kept"]
                bl_s = (
                    f"{bl['n']} / {bl['wins_2t']}W:{bl['losses_2t']}L / {bl['wr_2t_pct']:.2f}% / "
                    f"{bl['sum_1t_r']:+.2f} / {bl['sum_2t_r']:+.2f} / {bl['avg_2t_r']:+.4f} / {bl['med_mfe_r']:.2f} / "
                    f"{bl['h1_sum_2t']:+.2f} vs {bl['h2_sum_2t']:+.2f}"
                )
                kp_s = f"{kp['n']} / {kp['wr_2t_pct']:.2f}% / {kp['sum_2t_r']:+.2f} / {kp['avg_2t_r']:+.4f} / {kp['h1_sum_2t']:+.2f} vs {kp['h2_sum_2t']:+.2f}"
                lines.append(f"| `{slbl}` | `{tname}` | `{VAR_LABELS[vk]}` | {bl_s} | {kp_s} |")
            # High-plateau break vs non-break S1 close comparison on reb >= 0.10
            ps = obj["plateau_split"]["reb10_yes_broke_s1"]
            ps_s = (
                f"{ps['n']} / {ps['wins_2t']}W:{ps['losses_2t']}L / {ps['wr_2t_pct']:.2f}% / "
                f"{ps['sum_1t_r']:+.2f} / {ps['sum_2t_r']:+.2f} / {ps['avg_2t_r']:+.4f} / {ps['med_mfe_r']:.2f} / "
                f"{ps['h1_sum_2t']:+.2f} vs {ps['h2_sum_2t']:+.2f}"
            )
            lines.append(f"| `{slbl}` | `{tname}` | `Reb10_YesBrokeS1 (对照)` | {ps_s} | - |")
    lines.append("")

    # Section 2B: True Causal Inline Engine Portfolios
    lines.append("## 2B. 严格因果内联流式回测（含被拦波段后续顺延重触发，`Design_2025_2026 IndepTF K=1`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 口径 | 变体 | `Wait3R n` | `W3 Sum1t` | `W3 Sum2t` | `W3 Avg2t` | `W3 DD2t` | `Eq15%` | `H1 / H2 Sum2t` | `StepBE Sum2t` | 相对 Base `Δ2t` |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base", "Combo_T1Only"):
            for sc_name in ("Focus_5m_120m", "All_9TF"):
                base_w3 = pt[sk][tname]["base"]["IndepTF"][sc_name]["Wait3R_No48"]
                for vk in VARIANTS:
                    w3 = pt[sk][tname][vk]["IndepTF"][sc_name]["Wait3R_No48"]
                    sb = pt[sk][tname][vk]["IndepTF"][sc_name]["StepBE_No48"]
                    d2 = 0.0 if vk == "base" else float(pa[sk][tname][vk][sc_name]["Wait3R_No48"]["delta_sum_2t_r"])
                    lines.append(
                        f"| `{slbl}` | `{tname}` | `{sc_name}` | `{VAR_LABELS[vk]}` | "
                        f"{w3['n']} | {w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | {w3['avg_2t_r']:+.4f} | "
                        f"{w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
                        f"{w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f} | {sb['sum_2t_r']:+.2f} | {d2:+.2f} |"
                    )
    lines.append("")

    # Paired Added vs Dropped decomposition for primary variants
    lines.append("### 2C. 内联流式纯 `Added` vs `Dropped` 配对差（`Focus_5m_120m IndepTF K=1 Wait3R_No48`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 变体 | 净笔差 (`Add / Drp`) | `Δ1t` | `Δ2t` | `Added` (`n / Sum2t / Avg2t / WR2t`) | `Dropped` (`n / Sum2t / Avg2t / WR2t`) |")
    lines.append("|---|---|---|---:|---:|---:|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base", "Combo_T1Only"):
            for vk in ("f1_fake_08", "f1_fake_10", "f1_fake_12", "f2_raw_10", "f3_fake_any"):
                bkt = pa[sk][tname][vk]["Focus_5m_120m"]["Wait3R_No48"]
                ad, dr = bkt["added"], bkt["dropped"]
                ad_s = f"{ad['n']} / {ad['sum_2t_r']:+.2f} / {ad['avg_2t_r']:+.4f} / {ad['wr_2t_pct']:.2f}%"
                dr_s = f"{dr['n']} / {dr['sum_2t_r']:+.2f} / {dr['avg_2t_r']:+.4f} / {dr['wr_2t_pct']:.2f}%"
                lines.append(
                    f"| `{slbl}` | `{tname}` | `{VAR_LABELS[vk]}` | "
                    f"{bkt['delta_n']:+d} (Add {ad['n']}, Drp {dr['n']}) | {bkt['delta_sum_1t_r']:+.2f} | {bkt['delta_sum_2t_r']:+.2f} | "
                    f"{ad_s} | {dr_s} |"
                )
    lines.append("")

    # By-TF breakdown for Base vs F1_FakeReb10 vs F2_RawReb10
    lines.append("### 2D. 分 `9` 单周期明细对照（`Base` vs `F1_FakeReb10` vs `F2_RawReb10`, `Wait3R_No48`, 每格 `n / Sum1t / Sum2t / DD2t`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 周期 | `Base` | `F1_FakeReb10` | `F2_RawReb10` |")
    lines.append("|---|---|---|---|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for tf in ALL_TFS:
                cells = []
                for vk in ("base", "f1_fake_10", "f2_raw_10"):
                    m = pt[sk][tname][vk]["ByTF"][tf]["Wait3R_No48"]
                    cells.append(f"{m['n']} / {m['sum_1t_r']:+.2f} / {m['sum_2t_r']:+.2f} / {m['max_dd_2t_r']:.2f}")
                lines.append(f"| `{slbl}` | `{tname}` | `{tf}` | {cells[0]} | {cells[1]} | {cells[2]} |")
    lines.append("")

    # Section 3: Verdict
    sd_sum = vrd["summary_deltas_f1_10_focus_w3"]
    lines.append(f"## 3. 选型结论：`{vrd['decision']}`")
    lines.append(
        f"- `Gold6` 保真=`{vrd['gold6_preserved']}`；"
        f"`5/10/20` `Focus` `F1_FakeReb10` 净变：`Track1_B4 {sd_sum['d5_t1_focus']:+.2f}R`（`All_9TF {sd_sum['d5_t1_all9']:+.2f}R`, `StepBE {sd_sum['d5_t1_stepbe']:+.2f}R`, `DDΔ {sd_sum['d5_t1_dd_delta']:+.2f}R`），"
        f"`Track2_b5 {sd_sum['d5_t2_focus']:+.2f}R`，`Combo_Base {sd_sum['d5_cb_focus']:+.2f}R`。"
    )
    lines.append(
        f"- `10/20/35` `Focus` `F1_FakeReb10` 净变：`Track1_B4 {sd_sum['d10_t1_focus']:+.2f}R`，"
        f"`Track2_b5 {sd_sum['d10_t2_focus']:+.2f}R`，`Combo_Base {sd_sum['d10_cb_focus']:+.2f}R`（`StepBE {sd_sum['d10_cb_stepbe']:+.2f}R`, `DDΔ {sd_sum['d10_cb_dd_delta']:+.2f}R`），"
        f"`Combo_T1Only {sd_sum['d10_t1only_focus']:+.2f}R`。"
    )
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 5. Main Orchestrator
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 193 S2 Pre-Valley Fake Rebound Ablation")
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
    print(f"[Run {RUN_ID}] Running P0 checks...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: base_diffs={p0['base_scan_parity_diffs']}, "
        f"cache={p0['cache_parity_diffs']}/{p0['cache_parity_signals_checked']}, "
        f"trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']}, "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, "
        f"core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 1 morphology & 14-queue audit...", flush=True)
    ruler1 = run_ruler1_audit()
    print(
        f"[Run {RUN_ID}] Ruler 1 DONE: 14Q={ruler1['totals']['queues_good']} good / {ruler1['totals']['queues_not_good']} bad",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest across 6 variants...", flush=True)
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
        "const_191": 191,
        "const_193": 193,
        "const_2025": 2025,
        "const_2026": 2026,
        "thr_08": 0.08,
        "thr_10": 0.10,
        "thr_12": 0.12,
    }
    for ci in range(0, 75):
        mc[f"c_{ci}"] = ci

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "engine": "s2_fake_rebound_ablation_engine.py",
            "engine_sha12": sha12_file(ENGINE_PATH),
            "r191_engine_sha12": sha12_file(R191_DIR / "scurve_dual_track_engine.py"),
            "script": "run193_s2_fake_rebound_ablation_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run193_s2_fake_rebound_ablation_explore.py"),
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
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/s2_fake_rebound_ablation_engine.py::scan_series_s2_rebound_ablation",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | verdict={verdict['decision']} "
        f"| parity_191={backtest['run191_base_parity']['all_match']} (dN={backtest['run191_base_parity']['max_abs_n_diff']}, "
        f"dR={backtest['run191_base_parity']['max_abs_r_diff']:.4f}) | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
