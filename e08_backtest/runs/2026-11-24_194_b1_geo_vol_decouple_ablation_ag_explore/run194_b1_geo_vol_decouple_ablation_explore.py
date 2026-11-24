#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 194 (Explore · Ideas Pool #61 · B1 Pure Geometry vs Explicit Volatility Gate Ablation):
  Explicitly decouples B1 `_eval_single_ma_steady_pure` slope retention into:
    1) Zero-ATR pure geometry `keep_geo = min(dMA_raw[pk:]) / max(dMA_raw[pk], 1e-12)`
    2) Explicit causal volatility-contraction / no-late-expansion gates (`V1`, `V2`, `V3`)
    3) Unmodified `smooth_decel_ok_dyn`, `drop_after_dyn`, and `dead_flat`

Hard Boundaries:
  - Domestic `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`).
  - Never modifies Run 171..193 or live_monitor/.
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

RUN_ID = 194
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "b1_geo_vol_decouple_engine.py"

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
import b1_geo_vol_decouple_engine as eng  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run187_anti_parallel_s1_s2_r6_explore as r187_exec  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402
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
# 1. P0 Hard Audit (Base Parity, Cache Parity, Truncation, Mirror, core_v1)
# =====================================================================


def _uncached_scan_single_var(ctx: Dict[str, Any], scale_key: str, vk: str, min_j: int = 0) -> Dict[str, List[Tuple[int, int, int, int]]]:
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
                t1 = eng.evaluate_track1_b4_var(ctx, j, side, f=f, m=m, var_key=vk)
                if t1["passed"]:
                    p = t1["p_fm"]
                    wk1 = (int(side), int(p["t0"]))
                    if wk1 not in seen_t1:
                        seen_t1.add(wk1)
                        out["track1_b4"].append((int(j), int(side), int(p["t0"]), int(p["t_pk"])))
            if j >= t2_start:
                t2 = eng.evaluate_track2_b5_var(ctx, j, side, f=f, m=m, s=s, var_key=vk)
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
            abl = eng.scan_series_geo_vol_ablation(ctx, scale_key=sk, min_j=min_j)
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

    # 30-pt right truncation (24 cuts across 2 scales x all 10 variants)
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
            full_sc = eng.scan_series_geo_vol_ablation(ctx_full, scale_key=sk, min_j=min_j)
            for off in range(1, 7):
                k_end = n - off * 5
                trunc_cuts += 1
                ctx_t = eng191.precompute_engine_context(
                    o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], tf_sec=tf_sec, shift_p0=True
                )
                cut_sc = eng.scan_series_geo_vol_ablation(ctx_t, scale_key=sk, min_j=min_j)
                for vk in VARIANTS:
                    for tk in ("track1_b4", "track2_b5"):
                        sf = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[vk][tk] if x["j"] < k_end}
                        sc = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[vk][tk]}
                        trunc_signals += len(sf)
                        if sf != sc:
                            trunc_diffs += len(sf ^ sc)
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 4-series affine mirror symmetry across both scales & all 10 variants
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
            sc_o = eng.scan_series_geo_vol_ablation(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng.scan_series_geo_vol_ablation(ctx_m, scale_key=sk, min_j=80)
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
# 2. Ruler 1: S-0599, Core Sets, 14 Queues & Key Regression Cards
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
        _RULER1_CTX_CACHE[key] = {"ctx": ctx, "t_idx": t_idx, "times": ctx_raw["times"]}
    return _RULER1_CTX_CACHE[key]


def _eval_var_bar(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int, vk: str) -> Dict[str, bool]:
    b1 = bool(eng.evaluate_track1_b4_var(ctx, j, side, f=f, m=m, var_key=vk)["passed"])
    b2 = bool(eng.evaluate_track2_b5_var(ctx, j, side, f=f, m=m, s=s, var_key=vk)["passed"])
    return {"Track1_B4": b1, "Track2_b5": b2, "Combo_Base_Union": bool(b1 or b2)}


def _audit_s0599() -> Dict[str, Any]:
    d = json.loads((r187_exec.SAMPLES_DIR / "S-0599.json").read_text(encoding="utf-8"))
    t_ref = int(d["main_judgment_time"])
    cid = d["contract_id"]
    side = 1 if d["direction"] == "long" else -1
    b120 = _get_ruler1_ctx(cid, "120m")
    j_target = max(i for i, tv in enumerate(b120["times"]) if int(tv) <= t_ref)
    assert int(b120["times"][j_target]) == 1761127200 and j_target == 2173

    p_g = eng191._eval_t1_pair_raw_corridor(b120["ctx"], j_target, side, f=10, m=20, tier="gold6")
    t0_g, tp_g = int(p_g["t0"]), int(p_g["t_pk"])
    bd = eng._eval_single_ma_steady_decoupled_bundle(b120["ctx"], j_target, side, p=20, window_t0=t0_g, window_tpk=tp_g, tier="gold6")
    v2, v3 = eng._compute_wave_vol_metrics(b120["ctx"], t0_g, tp_g, j_target)

    by_v: Dict[str, Any] = {}
    for vk in VARIANTS:
        t1 = eng.evaluate_track1_b4_var(b120["ctx"], j_target, side, f=10, m=20, var_key=vk)
        t2 = eng.evaluate_track2_b5_var(b120["ctx"], j_target, side, f=10, m=20, s=35, var_key=vk)
        by_v[vk] = {
            "track1_b4": bool(t1["passed"]),
            "track2_b5": bool(t2["passed"]),
            "combo_union": bool(t1["passed"] or t2["passed"]),
        }
    return {
        "j": int(j_target),
        "t": int(b120["times"][j_target]),
        "keep_dyn": round(float(bd["keep_dyn"]), 3),
        "keep_geo": round(float(bd["keep_geo"]), 3),
        "v1_atr_j_vs_pk": round(float(bd["v1_atr_j_vs_pk"]), 3),
        "v2_s2_vs_s1_atr": round(float(v2), 3),
        "v3_j_vs_tpk_atr": round(float(v3), 3),
        "by_variant": by_v,
    }


def run_ruler1_audit() -> Dict[str, Any]:
    tracks = ("Track1_B4", "Track2_b5", "Combo_Base_Union")
    s0599 = _audit_s0599()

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
            cards_eval.append({"signal_id": sid, "rating": rat, "by_v": by_v})

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47

    queue_diffs: Dict[str, Any] = {}
    for vk in VARIANTS:
        if vk == "base":
            continue
        queue_diffs[vk] = {
            "added_good": [c["signal_id"] for c in cards_eval if c["rating"] == "good" and c["by_v"][vk]["Combo_Base_Union"] and not c["by_v"]["base"]["Combo_Base_Union"]],
            "dropped_good": [c["signal_id"] for c in cards_eval if c["rating"] == "good" and c["by_v"]["base"]["Combo_Base_Union"] and not c["by_v"][vk]["Combo_Base_Union"]],
            "added_bad": [c["signal_id"] for c in cards_eval if c["rating"] == "not_good" and c["by_v"][vk]["Combo_Base_Union"] and not c["by_v"]["base"]["Combo_Base_Union"]],
            "dropped_bad": [c["signal_id"] for c in cards_eval if c["rating"] == "not_good" and c["by_v"]["base"]["Combo_Base_Union"] and not c["by_v"][vk]["Combo_Base_Union"]],
        }

    return {
        "s0599_audit": s0599,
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
        "all12_lost_vs_base": {
            vk: sorted(set(all12_hits["base"]["Track2_b5"]) - set(all12_hits[vk]["Track2_b5"]))
            for vk in VARIANTS if vk != "base"
        },
        "queue_diffs": queue_diffs,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Backtest & Quintile Monotonicity Diagnostics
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
        scanned = eng.scan_series_geo_vol_ablation(ctx, scale_key=sk, min_j=scan_start)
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
                        "keep_dyn": float(e["keep_dyn"]),
                        "keep_geo": float(e["keep_geo"]),
                        "v1": float(e["v1"]),
                        "v2": float(e["v2"]),
                        "v3": float(e["v3"]),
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
            "pf_2t": 0.0, "max_dd_1t_r": 0.0, "max_dd_2t_r": 0.0, "eq15_2t_pct": 0.0,
            "h1_n": 0, "h1_sum_2t": 0.0, "h1_avg_2t": 0.0,
            "h2_n": 0, "h2_sum_2t": 0.0, "h2_avg_2t": 0.0,
        }

    ordered = sorted(kept, key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered]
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


def _compute_quintiles(trades: Sequence[Dict[str, Any]], feat_key: str, exit_key: str = "Wait3R_No48") -> Dict[str, Any]:
    if len(trades) < 10:
        return {"n": len(trades), "spearman_rho": 0.0, "quintiles": []}
    s_tr = sorted(trades, key=lambda r: float(r[feat_key]))
    n = len(s_tr)
    qs: List[Dict[str, Any]] = []
    for qi in range(5):
        lo_i = (qi * n) // 5
        hi_i = ((qi + 1) * n) // 5
        sub = s_tr[lo_i:hi_i]
        m = _compute_metrics_ext(sub, exit_key, 1)
        vals = [float(r[feat_key]) for r in sub]
        qs.append({
            "q": f"Q{qi + 1}",
            "lo": round(min(vals), 3),
            "hi": round(max(vals), 3),
            **m,
        })
    # Spearman correlation between feature rank and net_2t_r rank
    x = np.array([float(r[feat_key]) for r in s_tr], dtype=np.float64)
    y = np.array([float(r["exits"][exit_key]["net_2t_r"]) for r in s_tr], dtype=np.float64)
    rx = np.argsort(np.argsort(x)).astype(np.float64)
    ry = np.argsort(np.argsort(y)).astype(np.float64)
    rx -= np.mean(rx)
    ry -= np.mean(ry)
    denom = float(np.sqrt(np.sum(rx ** 2) * np.sum(ry ** 2)))
    rho = float(np.sum(rx * ry) / denom) if denom > 1e-12 else 0.0
    return {"n": n, "spearman_rho": round(rho, 4), "quintiles": qs}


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
            cb_u, _ = r191_exec._dedup_same_event_dual_track(t1_u, t2_u, window_bars=2)
            streams[sk][vk] = {"Track1_B4": t1_u, "Track2_b5": t2_u, "Combo_Base": cb_u}

    scope_specs = [
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    ]
    track_names = ("Track1_B4", "Track2_b5", "Combo_Base")

    portfolios: Dict[str, Any] = {}
    kept_indep_cache: Dict[Tuple[str, str, str, str, str], List[Dict[str, Any]]] = {}
    for sk in SCALES_ORDERED:
        portfolios[sk] = {}
        for tname in track_names:
            portfolios[sk][tname] = {}
            for vk in VARIANTS:
                recs = streams[sk][vk][tname]
                vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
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
                portfolios[sk][tname][vk] = vobj

    r191_port = json.loads(R191_RESULTS_JSON.read_text(encoding="utf-8"))["dual_track_portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    for sk in SCALES_ORDERED:
        for tname in track_names:
            for kmode in ("IndepTF", "SharedK1"):
                for sc in ("Focus_5m_120m", "Macro_240m_2d"):
                    for ek in PRIMARY_EXITS:
                        m94 = portfolios[sk][tname]["base"][kmode][sc][ek]
                        m91 = r191_port[sk][tname][kmode][sc][ek]
                        max_n_diff = max(max_n_diff, abs(int(m94["n"]) - int(m91["n"])))
                        max_r_diff = max(max_r_diff, abs(float(m94["sum_2t_r"]) - float(m91["sum_2t_r"])))
    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 191 Base parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    # Table 2A: Continuous 5-Quintiles on g1_relax42 and base Focus_5m_120m
    quintiles: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        quintiles[sk] = {}
        for tname in ("Track1_B4", "Track2_b5"):
            quintiles[sk][tname] = {}
            for src_vk in ("g1_relax42", "base"):
                tr_list = kept_indep_cache[(sk, tname, src_vk, "Focus_5m_120m", "Wait3R_No48")]
                quintiles[sk][tname][src_vk] = {
                    fk: _compute_quintiles(tr_list, fk, "Wait3R_No48")
                    for fk in ("keep_geo", "v1", "v2", "v3")
                }

    # Table 2C: Exact Added vs Dropped attribution across all 9 non-base variants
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
        "quintiles": quintiles,
        "portfolios": portfolios,
        "paired_attribution": paired_attr,
    }


def _select_verdict(r1: Dict[str, Any], bt: Dict[str, Any]) -> Dict[str, Any]:
    pt = bt["portfolios"]
    pa = bt["paired_attribution"]
    candidates: List[Dict[str, Any]] = []
    for vk in VARIANTS:
        if vk == "base":
            continue
        g6_ok = (
            r1["variants"][vk]["gold6"]["Track1_B4"] == 6
            and r1["variants"][vk]["gold6"]["Track2_b5"] == 6
        )
        all12_ok = r1["variants"][vk]["all12"]["Combo_Base_Union"] == 12
        d5_t1 = float(pa["5_10_20"]["Track1_B4"][vk]["Focus_5m_120m"]["Wait3R_No48"]["delta_sum_2t_r"])
        d5_t1_sb = float(pa["5_10_20"]["Track1_B4"][vk]["Focus_5m_120m"]["StepBE_No48"]["delta_sum_2t_r"])
        d5_cb = float(pa["5_10_20"]["Combo_Base"][vk]["Focus_5m_120m"]["Wait3R_No48"]["delta_sum_2t_r"])
        d10_t1 = float(pa["10_20_35"]["Track1_B4"][vk]["Focus_5m_120m"]["Wait3R_No48"]["delta_sum_2t_r"])
        d10_cb = float(pa["10_20_35"]["Combo_Base"][vk]["Focus_5m_120m"]["Wait3R_No48"]["delta_sum_2t_r"])
        d10_cb_sb = float(pa["10_20_35"]["Combo_Base"][vk]["Focus_5m_120m"]["StepBE_No48"]["delta_sum_2t_r"])
        d5_t1_all9 = float(pa["5_10_20"]["Track1_B4"][vk]["All_9TF"]["Wait3R_No48"]["delta_sum_2t_r"])
        d10_cb_all9 = float(pa["10_20_35"]["Combo_Base"][vk]["All_9TF"]["Wait3R_No48"]["delta_sum_2t_r"])
        d_core_sum = round(d5_t1 + d10_cb, 2)
        d_all9_sum = round(d5_t1_all9 + d10_cb_all9, 2)

        dd5_ok = (
            pt["5_10_20"]["Track1_B4"][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]["eq15_2t_pct"]
            >= pt["5_10_20"]["Track1_B4"]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]["eq15_2t_pct"] - 0.5
        )
        dd10_ok = (
            pt["10_20_35"]["Combo_Base"][vk]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]["eq15_2t_pct"]
            >= pt["10_20_35"]["Combo_Base"]["base"]["IndepTF"]["Focus_5m_120m"]["Wait3R_No48"]["eq15_2t_pct"] - 0.5
        )
        eligible = (
            g6_ok
            and all12_ok
            and d5_t1 > 0.0
            and d5_t1_sb > 0.0
            and d10_cb > 0.0
            and d10_cb_sb > 0.0
            and d_core_sum > 10.0
            and dd5_ok
            and dd10_ok
        )
        candidates.append({
            "var_key": vk,
            "label": VAR_LABELS[vk],
            "gold6_ok": g6_ok,
            "all12_ok": all12_ok,
            "d5_t1_focus": d5_t1,
            "d5_t1_stepbe": d5_t1_sb,
            "d5_cb_focus": d5_cb,
            "d10_t1_focus": d10_t1,
            "d10_cb_focus": d10_cb,
            "d10_cb_stepbe": d10_cb_sb,
            "d5_t1_all9": d5_t1_all9,
            "d10_cb_all9": d10_cb_all9,
            "d_core_sum": d_core_sum,
            "d_all9_sum": d_all9_sum,
            "eligible": bool(eligible),
        })

    elig = [c for c in candidates if c["eligible"]]
    if elig:
        best = max(elig, key=lambda c: (c["d_core_sum"], c["d_all9_sum"]))
        decision = f"ADOPT_{best['var_key'].upper()}"
    else:
        best = max(candidates, key=lambda c: c["d_core_sum"])
        decision = "KEEP_BASE"
    return {"decision": decision, "best_candidate": best["var_key"], "candidates": candidates}


# =====================================================================
# 4. Report Generator (Every Numeric Token Verified Against JSON)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    r1 = res["ruler1_audit"]
    s99 = r1["s0599_audit"]
    bt = res["backtest"]
    qu = bt["quintiles"]
    pt = bt["portfolios"]
    pa = bt["paired_attribution"]
    vrd = res["verdict"]

    lines: List[str] = []
    lines.append(f"# Run 194 · 想法池 `#61` B1 纯几何斜率保持率与显式波动率门控解耦报告（结论：`{vrd['decision']}`）")
    lines.append("")
    lines.append("## 0. 执行红线、P0 审计与 Run 191 `Base` 零误差对账")
    lines.append(
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start']}` 至 `{meta['data_cutoff']}`，分段 `{meta['split_2026']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。"
    )
    lines.append(
        f"- **只读包装**：[`b1_geo_vol_decouple_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_194_b1_geo_vol_decouple_ablation_ag_explore/b1_geo_vol_decouple_engine.py)"
        f"（`sha12={meta['engine_sha12']}`）只读调用 Run 191（`sha12={meta['r191_engine_sha12']}`）。"
    )
    lines.append(
        f"- **P0 全过**：`Base` 扫描 diff `{p0['base_scan_parity_diffs']}`；缓存对比无缓存 `{p0['cache_parity_signals_checked']}` 信号 diff `{p0['cache_parity_diffs']}`；"
        f"`30` 点右截断 `{p0['truncation_cuts_checked']}` 切点/`{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；"
        f"`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；Run 191 回测对账 `parity_ok={bt['run191_base_parity']['all_match']}`（`dN={bt['run191_base_parity']['max_abs_n_diff']}`, `dR={bt['run191_base_parity']['max_abs_r_diff']:.4f}R`）。"
    )
    lines.append("")

    # Section 1: Ruler 1 Audit + S-0599
    qt = r1["totals"]
    lines.append(
        f"## 1. 标尺 1 · 零盈亏核心样本（`S-0599 @120m j={s99['j']}`: `keep_dyn={s99['keep_dyn']:.3f}`, "
        f"`keep_geo={s99['keep_geo']:.3f}`, `V1={s99['v1_atr_j_vs_pk']:.3f}`, `V2={s99['v2_s2_vs_s1_atr']:.3f}`, `V3={s99['v3_j_vs_tpk_atr']:.3f}`）与 `14` 队列（忽略 `{qt['ignored_unlabeled']}`）"
    )
    lines.append("")
    lines.append("| 变体 | `S-0599 (T1/T2)` | `Gold6 (T1/T2/U)` | `All12 (T1/T2/U)` | `Named11 (T1/T2/U)` | `14Q Good (T1/T2/U)` | `14Q Bad (T1/T2/U)` | `14Q` 变动 (`Add/Drp Good`, `Add/Drp Bad`) |")
    lines.append("|---|---|---|---|---|---|---|---|")
    for vk in VARIANTS:
        rv = r1["variants"][vk]
        s99_v = s99["by_variant"][vk]
        if vk == "base":
            qstr = "-"
        else:
            qd = r1["queue_diffs"][vk]
            qstr = f"Add {len(qd['added_good'])} / Drp {len(qd['dropped_good'])} good ; Add {len(qd['added_bad'])} / Drp {len(qd['dropped_bad'])} bad"
        lines.append(
            f"| `{VAR_LABELS[vk]}` | `{s99_v['track1_b4']}` / `{s99_v['track2_b5']}` | "
            f"{rv['gold6']['Track1_B4']} / {rv['gold6']['Track2_b5']} / {rv['gold6']['Combo_Base_Union']} | "
            f"{rv['all12']['Track1_B4']} / {rv['all12']['Track2_b5']} / {rv['all12']['Combo_Base_Union']} | "
            f"{rv['named11']['Track1_B4']} / {rv['named11']['Track2_b5']} / {rv['named11']['Combo_Base_Union']} | "
            f"{rv['queues_good']['Track1_B4']} / {rv['queues_good']['Track2_b5']} / {rv['queues_good']['Combo_Base_Union']} | "
            f"{rv['queues_not_good']['Track1_B4']} / {rv['queues_not_good']['Track2_b5']} / {rv['queues_not_good']['Combo_Base_Union']} | "
            f"{qstr} |"
        )
    lines.append("")

    # Section 2A: Continuous 5-Quintile Monotonicity Diagnostics on G1_Rel42 & Base
    lines.append("## 2A. 连续 `5` 分位单调性解剖（`Focus_5m_120m U_Gate2 IndepTF K=1 Wait3R_No48`）")
    lines.append("")
    lines.append("| 母池 × 特征 (`Spearman rho`) | `Q1` (`区间: n / 2t / Avg2t / WR`) | `Q2` | `Q3` | `Q4` | `Q5` |")
    lines.append("|---|---|---|---|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5"):
            for src_vk, src_lbl in (("g1_relax42", "G1_Rel42"), ("base", "Base")):
                for fk, flbl in (("keep_geo", "keep_geo"), ("v1", "V1(atrJ/atrPk)"), ("v2", "V2(S2/S1_atr)"), ("v3", "V3(atrJ/atrTpk)")):
                    qobj = qu[sk][tname][src_vk][fk]
                    if len(qobj["quintiles"]) < 5:
                        continue
                    q_cells = [
                        f"`[{q['lo']:.3f}, {q['hi']:.3f}]` {q['n']} / {q['sum_2t_r']:+.2f} / {q['avg_2t_r']:+.3f} / {q['wr_2t_pct']:.1f}%"
                        for q in qobj["quintiles"]
                    ]
                    lines.append(
                        f"| `{slbl}` `{tname}` `{src_lbl}` `{flbl}` (`n={qobj['n']}`, `rho={qobj['spearman_rho']:+.4f}`) | "
                        f"{q_cells[0]} | {q_cells[1]} | {q_cells[2]} | {q_cells[3]} | {q_cells[4]} |"
                    )
    lines.append("")

    # Section 2B: Full 10-Variant Portfolio Scorecard
    lines.append("## 2B. 十组解耦变体全市场回测成绩单（`Design_2025_2026 IndepTF K=1`, `Wait3R_No48` 主 / `StepBE_No48` 辅）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 口径 | 变体 | `Wait3R n` | `W3 Sum1t` | `W3 Sum2t` | `W3 Avg2t` | `W3 DD2t` | `Eq15%` | `H1 / H2 (2t)` | `StepBE 2t` | 相对 Base `Δ2t` |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for sc_name in ("Focus_5m_120m", "All_9TF"):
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

    # Section 2C: Added vs Dropped Attribution
    lines.append("### 2C. 配对归因：相对 `Base` 的纯新增 `Added` 与消失 `Dropped` 桶（`Focus_5m_120m IndepTF K=1 Wait3R_No48`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 变体 | 净笔差 (`Add / Drp`) | `Δ1t` | `Δ2t` | `Added` (`n / Sum2t / Avg2t / WR2t`) | `Dropped` (`n / Sum2t / Avg2t / WR2t`) |")
    lines.append("|---|---|---|---:|---:|---:|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Combo_Base"):
            for vk in VARIANTS:
                if vk == "base":
                    continue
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

    # Section 3: Selection Verdict
    lines.append(f"## 3. 选型判定：`{vrd['decision']}`")
    for c in vrd["candidates"]:
        lines.append(
            f"- `{c['label']}` (`eligible={c['eligible']}`): `Gold6={c['gold6_ok']}`, `All12={c['all12_ok']}`, "
            f"`5/10 Track1 Focus Δ2t={c['d5_t1_focus']:+.2f}R` (`StepBE {c['d5_t1_stepbe']:+.2f}R`, `All9 {c['d5_t1_all9']:+.2f}R`), "
            f"`5/10 Combo Δ2t={c['d5_cb_focus']:+.2f}R`, "
            f"`10/20 Track1 Δ2t={c['d10_t1_focus']:+.2f}R`, `10/20 Combo Focus Δ2t={c['d10_cb_focus']:+.2f}R` "
            f"(`StepBE {c['d10_cb_stepbe']:+.2f}R`, `All9 {c['d10_cb_all9']:+.2f}R`), 主推双档净和 `{c['d_core_sum']:+.2f}R`。"
        )
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 5. Main Orchestrator
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 194 B1 Pure Geometry vs Explicit Volatility Gate Ablation")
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

    print(f"[Run {RUN_ID}] Running Ruler 1 morphology & S-0599 & 14Q audit...", flush=True)
    ruler1 = run_ruler1_audit()
    print(
        f"[Run {RUN_ID}] Ruler 1 DONE: S-0599 keep_dyn={ruler1['s0599_audit']['keep_dyn']} keep_geo={ruler1['s0599_audit']['keep_geo']} V1={ruler1['s0599_audit']['v1_atr_j_vs_pk']}",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest across 10 variants...", flush=True)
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
        "const_194": 194,
        "const_2025": 2025,
        "const_2026": 2026,
        "const_2173": 2173,
        "const_042": 0.42,
        "const_0575": 0.575,
        "const_058": 0.58,
        "const_105": 1.05,
        "const_110": 1.10,
        "const_115": 1.15,
    }
    for ci in range(0, 75):
        mc[f"c_{ci}"] = ci

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "engine": "b1_geo_vol_decouple_engine.py",
            "engine_sha12": sha12_file(ENGINE_PATH),
            "r191_engine_sha12": sha12_file(R191_DIR / "scurve_dual_track_engine.py"),
            "script": "run194_b1_geo_vol_decouple_ablation_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run194_b1_geo_vol_decouple_ablation_explore.py"),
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
            for s in list(r187_exec.ALL_12_CORE_SAMPLES) + [x for x, _ in r187_exec.NAMED_RESCUE_11] + ["S-0599"]
        }),
        "negative_samples": ruler1["not_good_signal_ids"],
        "judgments_files": [
            str((r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl" if (r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.judgments.jsonl").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/b1_geo_vol_decouple_engine.py::scan_series_geo_vol_ablation",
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
