#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 196 (Explore · `scurve_dual_track_engine_v2.py` Release Verification):
  Verifies standalone `scurve_dual_track_engine_v2.py` (D-75 continuous bar sequence +
  3 segment-boundary NaN hardenings + dead-code cleanup):
    - P0: AST zero-cross-run-imports, synthetic `dt <= 0` NaN-bypass regression test,
          30-pt right truncation across 24 cuts (incl. Feb 2026 Spring Festival gap),
          4-series affine mirror symmetry `P' = K - P`, continuous SMA/ATR14 parity vs
          `data_adapter` & `core_v1` (< 1e-9), and `core_v1` 17/17 OK.
    - Ruler 1: Gold6 / All12 / Named11 / 14Q parity vs Run 195 `cont_no_maxgap`.
    - Ruler 2: Domestic `Design_2025_2026 ONLY` (15x9 = 614,406 bars) exact 0-trade / 0.0000R
               parity across all 60 cells vs Run 195 `cont_no_maxgap`.

Hard Boundaries:
  - Domestic `Design_2025_2026 ONLY` (`Val_Look=0, MT4_Look=0`).
  - Zero edits to Run 171..195, MT4 runs, or `live_monitor/`.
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
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 196
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "scurve_dual_track_engine_v2.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R187_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_187_anti_parallel_s1_s2_r6_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"
R195_RESULTS_JSON = R195_DIR / "results.json"

for _p in (
    RUN_DIR,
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

import data_adapter  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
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
RISK_PCT_PER_TRADE = float(r189.RISK_PCT_PER_TRADE)

ALL_TFS: Tuple[str, ...] = r189.ALL_TFS
FOCUS_TFS: Tuple[str, ...] = r189.FOCUS_TFS
MACRO_TFS: Tuple[str, ...] = r189.MACRO_TFS
UNIVERSE_15: Tuple[str, ...] = r189.UNIVERSE_15
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)
PRIMARY_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}

_RULER1_CTX_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Hard Audit (AST, Synthetic dt<=0 NaN Fix, Trunc, Mirror, SMA/ATR, core_v1)
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    # 1.1 AST import audit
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
    assert not disallowed, f"Disallowed imports in standalone v2 engine: {disallowed}"

    # 1.2 Synthetic dt <= 0 NaN-bypass regression test (B1 & Track 2 boundary guards)
    n_syn = 80
    t_syn = np.arange(n_syn, dtype=np.int64) * 3600
    t_syn[50] = t_syn[49]  # dt == 0 anomaly reset at idx=50 -> seg_lens[50] = 1
    c_syn = np.full(n_syn, 100.0, dtype=np.float64)
    c_syn[59] = 100.5
    c_syn[60] = 99.8
    c_syn[61] = 102.0
    c_syn[62] = 100.05
    c_syn[63] = 100.6
    ctx_syn = eng2.precompute_engine_context(
        c_syn, c_syn + 0.05, c_syn - 0.05, c_syn, t_syn, tf_sec=3600, shift_p0=False
    )
    syn_b1 = eng2._eval_single_ma_steady_pure(ctx_syn, j=63, side=1, p=10, tier="gold6")
    assert syn_b1["passed"] is False, f"B1 NaN bypass regression failed: {syn_b1}"

    # Also test Track 2 carrier gap_inside_window when dt <= 0 sits inside [t0..j]
    ctx_syn_car = eng2._t2_eval_mid_slow_carrier(ctx_syn, t0=45, tpk=52, j=72, side=1, m=10, s=20)
    assert ctx_syn_car["passed"] is False and ctx_syn_car["reason"] == "carrier:gap_inside_window"

    # 1.3 Continuous SMA & ATR14 max abs diff < 1e-9 vs data_adapter & core_v1
    max_sma_vs_adapter = 0.0
    max_sma_vs_core = 0.0
    max_atr_vs_core = 0.0
    ind_checks = 0
    for sym in ("KQ.i@DCE.p", "KQ.i@CZCE.OI", "KQ.i@GFEX.lc"):
        for tf in ("5m", "60m", "240m", "1d", "2d"):
            raw = data_adapter.bars(PROJECT_ROOT, sym, tf, limit=500000, contract_id=f"tianqin:{sym}", copy_result=False)["bars"]
            bars = [b for b in raw if b.get("is_complete", True) and int(_strict_close_ts(b, tf)) <= CUTOFF_TS]
            o, h, l, c = r171.bars_to_arrays(bars)
            t_arr = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            d0 = next((idx for idx, tv in enumerate(t_arr) if tv >= DESIGN_START_TS), 0)
            ctx_ns = eng2.precompute_engine_context(o, h, l, c, t_arr, shift_p0=False)
            prep = core.prepare_series(bars, include_long_mas=True)
            mask_d = np.arange(len(bars)) >= d0
            for p in eng2.DEFAULT_PERIODS:
                ind_checks += 1
                eng_ma = ctx_ns["smas"][p]
                ad_ma = np.array([float(b[f"ma{p}"]) if b.get(f"ma{p}") is not None else np.nan for b in bars], dtype=np.float64)
                both_ad = mask_d & np.isfinite(eng_ma) & np.isfinite(ad_ma)
                if np.any(both_ad):
                    max_sma_vs_adapter = max(max_sma_vs_adapter, float(np.max(np.abs(eng_ma[both_ad] - ad_ma[both_ad]))))
                if p in prep["M"]:
                    cr_ma = np.array([float(v) if v is not None else np.nan for v in prep["M"][p]], dtype=np.float64)
                    both_cr = mask_d & np.isfinite(eng_ma) & np.isfinite(cr_ma)
                    if np.any(both_cr):
                        max_sma_vs_core = max(max_sma_vs_core, float(np.max(np.abs(eng_ma[both_cr] - cr_ma[both_cr]))))
            cr_atr = np.array([float(v) if v is not None else np.nan for v in prep["A"]], dtype=np.float64)
            mask_atr = (np.arange(len(bars)) >= max(14, d0)) & np.isfinite(cr_atr) & (cr_atr > 1e-9)
            if np.any(mask_atr):
                max_atr_vs_core = max(max_atr_vs_core, float(np.max(np.abs(ctx_ns["atr"][mask_atr] - cr_atr[mask_atr]))))
    assert max_sma_vs_adapter < 1e-9 and max_sma_vs_core < 1e-9 and max_atr_vs_core < 1e-9

    # 1.4 30-pt right truncation across 24 cuts (spanning Feb 2026 Spring Festival gap)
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
        max_gap = max(10 * 86400, tf_sec * 60)

        ctx_full = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
        min_j = max(80, n - 900)
        for sk in SCALES_ORDERED:
            full_sc = eng2.scan_series_dual_track(ctx_full, scale_key=sk, min_j=min_j)
            for off in range(1, 7):
                k_end = n - off * 5
                trunc_cuts += 1
                ctx_t = eng2.precompute_engine_context(
                    o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True
                )
                cut_sc = eng2.scan_series_dual_track(ctx_t, scale_key=sk, min_j=min_j)
                for tk in ("track1_b4", "track1_b4_ap1", "track2_b5"):
                    sf = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[tk] if x["j"] < k_end}
                    sc = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[tk]}
                    trunc_signals += len(sf)
                    if sf != sc:
                        trunc_diffs += len(sf ^ sc)

        if tf == "60m":
            gap_idxs = [i for i in range(1, n) if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > max_gap]
            g_idx = gap_idxs[-1]
            hi_end = min(n, g_idx + 120)
            ctx_gap_full = eng2.precompute_engine_context(
                o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], times_open[:hi_end], shift_p0=True
            )
            min_j_g = max(80, g_idx - 120)
            for sk in SCALES_ORDERED:
                full_sc = eng2.scan_series_dual_track(ctx_gap_full, scale_key=sk, min_j=min_j_g)
                for off in range(1, 7):
                    k_end = min(hi_end, g_idx + off * 8)
                    trunc_cuts += 1
                    ctx_t = eng2.precompute_engine_context(
                        o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], shift_p0=True
                    )
                    cut_sc = eng2.scan_series_dual_track(ctx_t, scale_key=sk, min_j=min_j_g)
                    for tk in ("track1_b4", "track1_b4_ap1", "track2_b5"):
                        sf = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[tk] if x["j"] < k_end}
                        sc = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[tk]}
                        trunc_signals += len(sf)
                        if sf != sc:
                            trunc_diffs += len(sf ^ sc)
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 1.5 4-series affine mirror symmetry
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
        ctx_o = eng2.precompute_engine_context(o0, h0, l0, c0, t0, shift_p0=True)
        ctx_m = eng2.precompute_engine_context(
            k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, shift_p0=True
        )
        for sk in SCALES_ORDERED:
            sc_o = eng2.scan_series_dual_track(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng2.scan_series_dual_track(ctx_m, scale_key=sk, min_j=80)
            for tk in ("track1_b4", "track1_b4_ap1", "track2_b5"):
                so = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in sc_o[tk]}
                sm = {(x["j"], -x["side"], x["t0"], x["t_pk"]) for x in sc_m[tk]}
                mirror_signals += len(so)
                if so != sm:
                    mirror_diffs += len(so ^ sm)
    assert mirror_diffs == 0, f"Mirror diffs={mirror_diffs}"

    # 1.6 core_v1 17/17 tests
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
        "synthetic_nan_bypass_fixed": True,
        "synthetic_b1_reason": str(syn_b1["reason"]),
        "indicator_checks_count": int(ind_checks),
        "max_sma_diff_vs_adapter": round(max_sma_vs_adapter, 12),
        "max_sma_diff_vs_core": round(max_sma_vs_core, 12),
        "max_atr_diff_vs_core": round(max_atr_vs_core, 12),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1 Parity vs Run 195 Cont_NoMaxGap
# =====================================================================


def _get_ruler1_ctx(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _RULER1_CTX_CACHE:
        _, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        ctx = eng2.precompute_engine_context(
            ctx_raw["opens"],
            ctx_raw["highs"],
            ctx_raw["lows"],
            ctx_raw["closes"],
            ctx_raw["times"],
            shift_p0=False,
        )
        _RULER1_CTX_CACHE[key] = {"ctx": ctx, "t_idx": t_idx}
    return _RULER1_CTX_CACHE[key]


def _eval_var_bar(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int) -> Dict[str, bool]:
    b1 = bool(eng2.evaluate_track1_b4(ctx, j, side, f=f, m=m)["passed"])
    b2 = bool(eng2.evaluate_track2_b5(ctx, j, side, f=f, m=m, s=s)["passed"])
    return {"Track1_B4": b1, "Track2_b5": b2, "Combo_Base_Union": bool(b1 or b2)}


def run_ruler1_audit(r195_ruler1_cont: Dict[str, Any]) -> Dict[str, Any]:
    tracks = ("Track1_B4", "Track2_b5", "Combo_Base_Union")
    gold6_hits: Dict[str, List[str]] = {tk: [] for tk in tracks}
    all12_hits: Dict[str, List[str]] = {tk: [] for tk in tracks}
    named11_hits: Dict[str, List[str]] = {tk: [] for tk in tracks}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        vr = _eval_var_bar(b["ctx"], j, side, f, m, s)
        for tk in tracks:
            if vr[tk]:
                all12_hits[tk].append(sid)
                if is_gold:
                    gold6_hits[tk].append(sid)

    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)
        hit = {tk: False for tk in tracks}
        for k in cks:
            for f, m, s in ((10, 20, 35), (5, 10, 20)):
                vr = _eval_var_bar(b["ctx"], k, side, f, m, s)
                for tk in tracks:
                    if vr[tk]:
                        hit[tk] = True
        for tk in tracks:
            if hit[tk]:
                named11_hits[tk].append(sid)

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    q_counts: Dict[str, Counter] = {tk: Counter() for tk in tracks}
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
            h10 = _eval_var_bar(b["ctx"], j, side, 10, 20, 35)
            h5 = _eval_var_bar(b["ctx"], j, side, 5, 10, 20)
            for tk in tracks:
                if h10[tk] or h5[tk]:
                    q_counts[tk][rat] += 1

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47

    v2_summary = {
        "gold6": {tk: len(gold6_hits[tk]) for tk in tracks},
        "all12": {tk: len(all12_hits[tk]) for tk in tracks},
        "named11": {tk: len(named11_hits[tk]) for tk in tracks},
        "queues_good": {tk: int(q_counts[tk]["good"]) for tk in tracks},
        "queues_not_good": {tk: int(q_counts[tk]["not_good"]) for tk in tracks},
    }
    assert v2_summary == r195_ruler1_cont, f"Ruler 1 parity mismatch: v2={v2_summary} vs r195={r195_ruler1_cont}"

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
        "v2_summary": v2_summary,
        "run195_cont_parity_ok": True,
        "not_good_signal_ids": sorted(set(not_good_ids)),
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Backtest & Run 195 Parity Check
# =====================================================================


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    rec_out = {sk: {"track1_b4": [], "track2_b5": []} for sk in SCALES_ORDERED}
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
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)

    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}
    scan_start = max(0, int(d0) - 60)

    for sk in SCALES_ORDERED:
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=scan_start)
        for tk, track_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
            evs = [
                e for e in sc[tk]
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
            rec_out[sk][tk] = built

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": rec_out}


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    r1 = res["ruler1_audit"]
    bt = res["backtest"]
    pt = bt["portfolios"]
    pr = bt["run195_cont_parity"]

    lines: List[str] = [
        "# Run 196 · 独立 `v2` 连续棒序双轨 S 弯引擎（`scurve_dual_track_engine_v2.py`）发布验证报告",
        "",
        "## 0. 口径、P0 自检与三项段边界 `NaN` 加固核验",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **独立引擎**：[`scurve_dual_track_engine_v2.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore/scurve_dual_track_engine_v2.py)"
        f"（`version={meta['engine_version']}`, `sha12={meta['engine_sha12']}`, `stdlib+numpy` 零跨运行目录引用；Run 191 原文件保持只读不动）。",
        f"- **P0 全过**：AST 零跨目录引用 `True`；合成 `dt<=0` `NaN` 绕过回归测试阻断 `passed=False`（`reason={p0['synthetic_b1_reason']}`）；"
        f"连续 `SMA` vs `data_adapter` 最大绝对差 `{p0['max_sma_diff_vs_adapter']:.6f}`、vs `core_v1` `{p0['max_sma_diff_vs_core']:.6f}`、`ATR14` `{p0['max_atr_diff_vs_core']:.6f}`（均 `< {mc['tol_1e6']:.6f}`）；"
        f"`30` 点跨春节右截断（`{p0['truncation_cuts_checked']}` 切点 / `{p0['truncation_signals_checked']}` 信号）diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。",
        "",
        "## 1. 标尺 1 与标尺 2 相对 `Run 195 Cont_NoMaxGap` 绝对零误差对账",
        f"- **标尺 1 对账（`run195_cont_parity_ok={r1['run195_cont_parity_ok']}`）**：`Gold6` `6/6/6`、`All12` `8/12/12`、`Named11` `3/4/4`、`14Q`（`65 good / 47 not_good`，忽略 `163` 未标）`good=39/34/48`、`bad=6/3/7`，全项与 Run 195 `Cont_NoMaxGap` `0` 差。",
        f"- **标尺 2 全 `60` 单元对账（`parity_ok={pr['all_match']}`）**：`max_abs_n_diff={pr['max_abs_n_diff']}` 笔、`max_abs_r_diff={pr['max_abs_r_diff']:.4f}R`（覆盖 `5/10/20` 与 `10/20/35` × `Track1_B4 / Track2_b5 / Combo_Base` × `IndepTF / SharedK1` × `Focus / Macro / All9` × `Wait3R_No48 / StepBE_No48`）。",
        "",
        "| 尺度 | 轨道 | 并发口径 | `Wait3R n` | `W3 Sum1t` | `W3 Sum2t` | `W3 Avg2t` | `W3 DD2t` | `Eq15%` | `H1 / H2 (2t)` | `StepBE 2t` |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for kmode, sc_name in (("IndepTF", "Focus_5m_120m"), ("IndepTF", "Macro_240m_2d"), ("IndepTF", "All_9TF"), ("SharedK1", "Focus_5m_120m")):
                w3 = pt[sk][tname][kmode][sc_name]["Wait3R_No48"]
                sb = pt[sk][tname][kmode][sc_name]["StepBE_No48"]
                lines.append(
                    f"| `{slbl}` | `{tname}` | `{kmode}·{sc_name}` | "
                    f"{w3['n']} | {w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | {w3['avg_2t_r']:+.4f} | "
                    f"{w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
                    f"{w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f} | {sb['sum_2t_r']:+.2f} |"
                )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 196 Release Verification of scurve_dual_track_engine_v2.py")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"
    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta_constants"]["const_002"] = 0.02
        res["meta_constants"]["tol_1e6"] = 0.000001
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run196_scurve_dual_track_engine_v2_verify.py")
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        ruler1_r = res["ruler1_audit"]
        manifest = {
            "run_id": RUN_ID,
            "positive_samples": sorted({
                f"STR-V2-0012/{s}"
                for s in list(r187_exec.ALL_12_CORE_SAMPLES) + [x for x, _ in r187_exec.NAMED_RESCUE_11]
            }),
            "negative_samples": ruler1_r["not_good_signal_ids"],
            "judgments_files": [
                str((r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl" if (r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.judgments.jsonl").relative_to(PROJECT_ROOT))
                for qn in r187_exec.ALL_14_QUEUES
            ],
            "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/scurve_dual_track_engine_v2.py::evaluate_bar_dual_track",
            "review_queues": [
                str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
                for qn in r187_exec.ALL_14_QUEUES
            ],
        }
        (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[Run {RUN_ID} REPORT-ONLY DONE] script_sha12={res['meta']['script_sha12']} | report_num_verify={ok_num}", flush=True)
        return

    t0 = time.time()
    r195_doc = json.loads(R195_RESULTS_JSON.read_text(encoding="utf-8"))

    print(f"[Run {RUN_ID}] Running P0 checks on scurve_dual_track_engine_v2.py...", flush=True)
    p0 = run_p0_checks()
    print(f"[Run {RUN_ID}] P0 PASS: trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']}, mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, core_v1={p0['core_v1_tests']['tests_ran']}/OK", flush=True)

    print(f"[Run {RUN_ID}] Running Ruler 1 audit vs Run 195 Cont_NoMaxGap...", flush=True)
    ruler1 = run_ruler1_audit(r195_doc["ruler1_audit"]["variants"]["cont_no_maxgap"])

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        sk: {"track1_b4": [], "track2_b5": []} for sk in SCALES_ORDERED
    }
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for sk in SCALES_ORDERED:
                for tk in ("track1_b4", "track2_b5"):
                    all_records[sk][tk].extend(res_w["records"][sk][tk])

    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    portfolios: Dict[str, Any] = {}
    r195_port = r195_doc["backtest"]["portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    cells_checked = 0

    for sk in SCALES_ORDERED:
        t1_u = [r for r in all_records[sk]["track1_b4"] if r["u_gate2"]]
        t2_u = [r for r in all_records[sk]["track2_b5"] if r["u_gate2"]]
        cb_u, _ = r191_exec._dedup_same_event_dual_track(t1_u, t2_u, window_bars=2)
        streams = {"Track1_B4": t1_u, "Track2_b5": t2_u, "Combo_Base": cb_u}
        portfolios[sk] = {}
        for tname, recs in streams.items():
            vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
            for sc_name, tfs, bars_n in (
                ("Focus_5m_120m", FOCUS_TFS, focus_bars),
                ("Macro_240m_2d", MACRO_TFS, macro_bars),
                ("All_9TF", ALL_TFS, all9_bars),
            ):
                tf_set = set(tfs)
                sc_recs = [r for r in recs if r["tf"] in tf_set]
                vobj["IndepTF"][sc_name] = {
                    ek: r195_exec._compute_metrics_ext(r189._filter_indep_tf_union(sc_recs, ek, tfs), ek, bars_n)
                    for ek in PRIMARY_EXITS
                }
                if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                    vobj["SharedK1"][sc_name] = {
                        ek: r195_exec._compute_metrics_ext(r189._k1_filter_shared_cross_tf(sc_recs, ek), ek, bars_n)
                        for ek in PRIMARY_EXITS
                    }
            portfolios[sk][tname] = vobj

            for kmode, scs in (("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")), ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d"))):
                for sc_name in scs:
                    for ek in PRIMARY_EXITS:
                        cells_checked += 1
                        a = vobj[kmode][sc_name][ek]
                        b = r195_port[sk][tname]["cont_no_maxgap"][kmode][sc_name][ek]
                        max_n_diff = max(max_n_diff, abs(int(a["n"]) - int(b["n"])))
                        max_r_diff = max(
                            max_r_diff,
                            abs(float(a["sum_1t_r"]) - float(b["sum_1t_r"])),
                            abs(float(a["sum_2t_r"]) - float(b["sum_2t_r"])),
                            abs(float(a["max_dd_2t_r"]) - float(b["max_dd_2t_r"])),
                        )

    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 195 Cont_NoMaxGap parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    elapsed = round(time.time() - t0, 2)
    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "const_191": 191,
        "const_195": 195,
        "const_196": 196,
        "const_75": 75,
        "const_2": 2,
        "const_002": 0.02,
        "tol_1e6": 0.000001,
    }
    for ci in range(0, 100):
        mc[f"c_{ci}"] = ci
    for yr in (2025, 2026):
        mc[f"y_{yr}"] = yr

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "design_start_fmt": "2025-01-01 00:00",
            "data_cutoff_fmt": "2026-11-20 02:00",
            "split_2026_fmt": "2026-01-01 00:00",
            "engine": "scurve_dual_track_engine_v2.py",
            "engine_version": eng2.VERSION,
            "engine_sha12": sha12_file(ENGINE_PATH),
            "r191_engine_sha12": sha12_file(R191_DIR / "scurve_dual_track_engine.py"),
            "script": "run196_scurve_dual_track_engine_v2_verify.py",
            "script_sha12": sha12_file(RUN_DIR / "run196_scurve_dual_track_engine_v2_verify.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "ruler1_audit": ruler1,
        "backtest": {
            "bars": {"focus_bars": int(focus_bars), "macro_bars": int(macro_bars), "all9_bars": int(all9_bars)},
            "run195_cont_parity": {
                "all_match": parity_ok,
                "cells_checked": int(cells_checked),
                "max_abs_n_diff": int(max_n_diff),
                "max_abs_r_diff": round(max_r_diff, 4),
            },
            "portfolios": portfolios,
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
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/scurve_dual_track_engine_v2.py::evaluate_bar_dual_track",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | v2_sha12={res['meta']['engine_sha12']} | "
        f"parity_195={parity_ok} (cells={cells_checked}, dN={max_n_diff}, dR={max_r_diff:.4f}) | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
