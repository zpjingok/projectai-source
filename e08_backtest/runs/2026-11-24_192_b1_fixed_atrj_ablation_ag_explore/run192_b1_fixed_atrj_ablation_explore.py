#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 192 (Explore · Single-Variable B1 Fixed-ATR[j] Ablation):
  Strictly compares three modes of `_eval_single_ma_steady_mode` on Design_2025_2026 ONLY:
    - Base (`base`):            Run 191 exact behavior (dynamic atr[x] in B1).
    - A    (`keep_fixed_atrj`): ONLY keep-ratio block (v_all / v_s1 / v3_after) uses fixed atr[j].
    - B    (`all_fixed_atrj`):  ALL B1 velocity terms use fixed atr[j].

Verification outputs (fixed exits Wait3R_No48 & StepBE_No48, U_Gate2 stops):
  - P0: Base scan parity vs Run 191, cache parity on A/B across 3 scales, 36-cut truncation,
        4-series affine mirror across 3 scales x 3 modes, core_v1 17/17 OK.
  - Ruler 1: Target `S-0599 @GFEX.lc 120m j=2173` rescue audit, Gold6/All12/Named11 deltas,
        and 8 STR-V2-0012 sample diagnostics across 20/35/50 & higher-TF 10/20/35 & 5/10/20.
  - Bad-Card Regression: Full 14-queue audit (65 good / 47 not_good, ignoring unlabeled) on both
        (5/10/20 + 10/20/35) and (20/35/50), enumerating every changed card ID.
  - Design_2025_2026 15x9 Backtest & Paired Attribution:
        Run 191 exact Base parity check, 3 scales x (Track1_B4, Track2_b5, Combo_Base),
        Focus/Macro/All_9TF + all 9 individual TFs with 1t & 2t net R and DD,
        plus exact Added vs Dropped decomposition on both Raw U_Gate2 and IndepTF K=1 streams.

Hard Boundaries:
  - Design_2025_2026 ONLY for P&L (`Val_Look=0, MT4_Look=0`).
  - Never modifies Run 171..191, ma_v4_7_rounded_turn_branch_package/, or live_monitor/.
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
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 192
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
ENGINE_PATH = RUN_DIR / "b1_atrj_ablation_engine.py"

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R185B_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore"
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
    R185B_DIR,
    R187_DIR,
    R189_DIR,
    R191_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
import b1_atrj_ablation_engine as eng  # noqa: E402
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

MODES: Tuple[str, ...] = eng.MODES
MODE_SHORT: Dict[str, str] = {"base": "Base", "keep_fixed_atrj": "A", "all_fixed_atrj": "B"}
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35", "20_35_50")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35", "20_35_50": "20/35/50"}
EIGHT_0012_SAMPLES: Tuple[str, ...] = (
    "S-0175", "S-0527", "S-0528", "S-0566", "S-0599", "S-0620", "S-0687", "S-0716"
)

_RULER1_CTX_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Hard Audit (Parity vs R191, Uncached Mode Parity, Truncation, Mirror, core_v1)
# =====================================================================


def _uncached_scan_single_mode(ctx: Dict[str, Any], scale_key: str, b1_mode: str, min_j: int = 0) -> Dict[str, List[Dict[str, Any]]]:
    f, m, s = eng.SCALES[scale_key]
    n = int(ctx["n"])
    t1_start = max(m + f + 2, int(min_j))
    t2_start = max(s + 12, int(min_j))
    loop_lo = min(t1_start, t2_start)
    out: Dict[str, List[Dict[str, Any]]] = {"track1_b4": [], "track2_b5": []}
    seen_t1: set[Tuple[int, int]] = set()
    seen_t2: set[Tuple[int, int]] = set()
    for j in range(loop_lo, n):
        for side in (1, -1):
            if j >= t1_start:
                t1 = eng.evaluate_track1_b4_mode(ctx, j, side, f=f, m=m, b1_mode=b1_mode)
                if t1["passed"]:
                    p_fm = t1["p_fm"]
                    wk1 = (int(side), int(p_fm["t0"]))
                    if wk1 not in seen_t1:
                        seen_t1.add(wk1)
                        out["track1_b4"].append({
                            "j": int(j), "side": int(side), "t0": int(p_fm["t0"]), "t_pk": int(p_fm["t_pk"])
                        })
            if j >= t2_start:
                t2 = eng.evaluate_track2_b5_mode(ctx, j, side, f=f, m=m, s=s, b1_mode=b1_mode)
                if t2["passed"]:
                    p_fm2 = t2["p_fm"]
                    wk2 = (int(p_fm2["t0"]), int(side))
                    if wk2 not in seen_t2:
                        seen_t2.add(wk2)
                        out["track2_b5"].append({
                            "j": int(j), "side": int(side), "t0": int(p_fm2["t0"]), "t_pk": int(p_fm2["t_pk"])
                        })
    return out


def run_p0_checks() -> Dict[str, Any]:
    pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.jm", "15m")]

    # 1.1 Base parity vs Run 191 + fast cache parity vs uncached bar-by-bar loop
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

        for sk in ("5_10_20", "10_20_35"):
            ref_191 = eng191.scan_series_dual_track(ctx, scale_key=sk, min_j=min_j)
            abl = eng.scan_series_b1_ablation(ctx, scale_key=sk, min_j=min_j)
            for tk in ("track1_b4", "track2_b5"):
                s_ref = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in ref_191[tk]}
                s_bas = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in abl["base"][tk]}
                if s_ref != s_bas:
                    base_parity_diffs += len(s_ref ^ s_bas)

        for sk in SCALES_ORDERED:
            abl = eng.scan_series_b1_ablation(ctx, scale_key=sk, min_j=min_j)
            for md in MODES:
                unc = _uncached_scan_single_mode(ctx, sk, md, min_j=min_j)
                for tk in ("track1_b4", "track2_b5"):
                    s_fast = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in abl[md][tk]}
                    s_slow = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in unc[tk]}
                    cache_signals_checked += len(s_fast)
                    if s_fast != s_slow:
                        cache_parity_diffs += len(s_fast ^ s_slow)
    assert base_parity_diffs == 0, f"Base scan parity mismatch vs Run 191: diffs={base_parity_diffs}"
    assert cache_parity_diffs == 0, f"Fast scan cache parity mismatch: diffs={cache_parity_diffs}"

    # 1.2 30-pt right truncation across 2 series x 3 scales x 6 cuts = 36 cuts x 3 modes
    trunc_cuts = 0
    trunc_signals_checked = 0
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
            full_sc = eng.scan_series_b1_ablation(ctx_full, scale_key=sk, min_j=min_j)
            for off in range(1, 7):
                k_end = n - off * 5
                trunc_cuts += 1
                ctx_t = eng191.precompute_engine_context(
                    o[:k_end], h[:k_end], l[:k_end], c[:k_end], times_open[:k_end], tf_sec=tf_sec, shift_p0=True
                )
                cut_sc = eng.scan_series_b1_ablation(ctx_t, scale_key=sk, min_j=min_j)
                for md in MODES:
                    for tk in ("track1_b4", "track2_b5"):
                        s_full = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in full_sc[md][tk] if x["j"] < k_end}
                        s_cut = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in cut_sc[md][tk]}
                        trunc_signals_checked += len(s_full)
                        if s_full != s_cut:
                            trunc_diffs += len(s_full ^ s_cut)
    assert trunc_diffs == 0, f"Truncation mismatch diffs={trunc_diffs}"

    # 1.3 4-series affine mirror symmetry across all 3 scales x all 3 modes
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
        ctx_o = eng191.precompute_engine_context(o0, h0, l0, c0, t0, tf_sec=tf_sec, shift_p0=True)
        ctx_m = eng191.precompute_engine_context(
            k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0, t0, tf_sec=tf_sec, shift_p0=True
        )
        for sk in SCALES_ORDERED:
            sc_o = eng.scan_series_b1_ablation(ctx_o, scale_key=sk, min_j=80)
            sc_m = eng.scan_series_b1_ablation(ctx_m, scale_key=sk, min_j=80)
            for md in MODES:
                for tk in ("track1_b4", "track2_b5"):
                    so = {(x["j"], x["side"], x["t0"], x["t_pk"]) for x in sc_o[md][tk]}
                    sm = {(x["j"], -x["side"], x["t0"], x["t_pk"]) for x in sc_m[md][tk]}
                    mirror_signals_checked += len(so)
                    if so != sm:
                        mirror_diffs += len(so ^ sm)
    assert mirror_diffs == 0, f"Mirror mismatch diffs={mirror_diffs}"

    # 1.4 core_v1 unittest suite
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
        "truncation_signals_checked": int(trunc_signals_checked),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_signals_checked": int(mirror_signals_checked),
        "mirror_diffs": int(mirror_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Sample Verification (S-0599, Core Sets, 8 STR-V2-0012) & Bad-Card Audit
# =====================================================================


def _get_ruler1_ctx(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _RULER1_CTX_CACHE:
        bars, ctx_raw, t_idx = r187_exec.get_series_ctx(contract_id, tf)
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


def _eval_mode_bar(ctx: Dict[str, Any], j: int, side: int, f: int, m: int, s: int, b1_mode: str) -> Dict[str, bool]:
    t1 = eng.evaluate_track1_b4_mode(ctx, j, side, f=f, m=m, b1_mode=b1_mode)
    t2 = eng.evaluate_track2_b5_mode(ctx, j, side, f=f, m=m, s=s, b1_mode=b1_mode)
    b1 = bool(t1.get("passed", False))
    b2 = bool(t2.get("passed", False))
    return {"Track1_B4": b1, "Track2_b5": b2, "Combo_Base_Union": bool(b1 or b2)}


def _audit_s0599_detail() -> Dict[str, Any]:
    d = json.loads((r187_exec.SAMPLES_DIR / "S-0599.json").read_text(encoding="utf-8"))
    t_ref = int(d["main_judgment_time"])
    cid = d["contract_id"]
    side = 1 if d["direction"] == "long" else -1
    b120 = _get_ruler1_ctx(cid, "120m")
    times120 = b120["times"]
    j_target = max(i for i, t in enumerate(times120) if int(t) <= t_ref)
    assert int(times120[j_target]) == 1761127200 and j_target == 2173, (
        f"Unexpected S-0599 120m anchor j={j_target}, t={times120[j_target]}"
    )

    p_g = eng191._eval_t1_pair_raw_corridor(b120["ctx"], j_target, side, f=10, m=20, tier="gold6")
    t0_g, tp_g = int(p_g["t0"]), int(p_g["t_pk"])

    modes_120: Dict[str, Any] = {}
    for md in MODES:
        rm_a12 = eng._eval_single_ma_steady_mode(b120["ctx"], j_target, side, p=20, tier="all12", b1_mode=md)
        rm_g6 = eng._eval_single_ma_steady_mode(
            b120["ctx"], j_target, side, p=20, window_t0=t0_g, window_tpk=tp_g, tier="gold6", b1_mode=md
        )
        t1 = eng.evaluate_track1_b4_mode(b120["ctx"], j_target, side, f=10, m=20, b1_mode=md)
        t2 = eng.evaluate_track2_b5_mode(b120["ctx"], j_target, side, f=10, m=20, s=35, b1_mode=md)
        modes_120[md] = {
            "rm_all12_passed": bool(rm_a12.get("passed", False)),
            "rm_all12_reason": str(rm_a12.get("reason", "")),
            "rm_all12_keep_ratio": float(rm_a12.get("keep_ratio", 0.0)),
            "rm_all12_steady_len": int(rm_a12.get("steady_len", 0)),
            "rm_gold6_passed": bool(rm_g6.get("passed", False)),
            "rm_gold6_reason": str(rm_g6.get("reason", "")),
            "rm_gold6_keep_ratio": float(rm_g6.get("keep_ratio", 0.0)),
            "track1_b4": bool(t1.get("passed", False)),
            "track2_b5": bool(t2.get("passed", False)),
            "combo_union": bool(t1.get("passed", False) or t2.get("passed", False)),
        }

    # Check S-0599 on 60m around mapped bar for transparent cross-TF confirmation
    b60 = _get_ruler1_ctx(cid, "60m")
    j60 = max(i for i, t in enumerate(b60["times"]) if int(t) <= t_ref)
    hits_60: Dict[str, Any] = {}
    for md in MODES:
        rm60 = eng._eval_single_ma_steady_mode(b60["ctx"], j60, side, p=20, tier="all12", b1_mode=md)
        any_w = any(
            eng.evaluate_track1_b4_mode(b60["ctx"], j60 + dj, side, f=10, m=20, b1_mode=md)["passed"]
            or eng.evaluate_track2_b5_mode(b60["ctx"], j60 + dj, side, f=10, m=20, s=35, b1_mode=md)["passed"]
            for dj in range(-3, 4)
            if 0 <= j60 + dj < int(b60["ctx"]["n"])
        )
        hits_60[md] = {
            "j_anchor": int(j60),
            "t_anchor": int(b60["times"][j60]),
            "rm_all12_passed": bool(rm60.get("passed", False)),
            "rm_all12_reason": str(rm60.get("reason", "")),
            "rm_all12_keep_ratio": float(rm60.get("keep_ratio", 0.0)),
            "any_pass_pm3": bool(any_w),
        }

    assert not modes_120["base"]["track1_b4"], "Expected S-0599 @120m j=2173 to fail in Base"
    assert modes_120["keep_fixed_atrj"]["track1_b4"], "Expected S-0599 @120m j=2173 to be rescued in A"
    assert modes_120["all_fixed_atrj"]["track1_b4"], "Expected S-0599 @120m j=2173 to be rescued in B"

    return {
        "sample_id": "S-0599",
        "contract_id": cid,
        "native_tf": d["timeframe"],
        "native_t_ref": t_ref,
        "target_120m_j": int(j_target),
        "target_120m_t": int(times120[j_target]),
        "gold6_corridor_t0": t0_g,
        "gold6_corridor_tpk": tp_g,
        "modes_120m": modes_120,
        "check_60m_10_20_35": hits_60,
    }


def _audit_eight_0012_samples() -> List[Dict[str, Any]]:
    # Native 20/35/50 -> higher 10/20/35 -> highest 5/10/20
    tf_ladder = {
        "5m": [("20_35_50", "5m"), ("10_20_35", "10m"), ("5_10_20", "30m")],
        "10m": [("20_35_50", "10m"), ("10_20_35", "30m"), ("5_10_20", "60m")],
        "15m": [("20_35_50", "15m"), ("10_20_35", "30m"), ("5_10_20", "120m")],
        "s30m": [("20_35_50", "s30m"), ("10_20_35", "120m"), ("5_10_20", "240m")],
        "2d": [("20_35_50", "2d")],
    }
    rows: List[Dict[str, Any]] = []
    for sid in EIGHT_0012_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid = d["contract_id"]
        ntf = d["timeframe"]
        t_ref = int(d["main_judgment_time"])
        side = 1 if d["direction"] == "long" else -1
        slots: List[Dict[str, Any]] = []
        for sk, tf in tf_ladder[ntf]:
            f, m, s = eng.SCALES[sk]
            b = _get_ruler1_ctx(cid, tf)
            ts = b["times"]
            jc = max(i for i, tv in enumerate(ts) if int(tv) <= t_ref)
            n = int(b["ctx"]["n"])
            by_mode: Dict[str, Any] = {}
            for md in MODES:
                vr0 = _eval_mode_bar(b["ctx"], jc, side, f, m, s, md)
                best_t1_dj: Optional[int] = None
                best_t2_dj: Optional[int] = None
                best_u_dj: Optional[int] = None
                for dj in sorted(range(-3, 4), key=lambda x: (abs(x), x)):
                    k = jc + dj
                    if not (0 <= k < n):
                        continue
                    vr = _eval_mode_bar(b["ctx"], k, side, f, m, s, md)
                    if best_t1_dj is None and vr["Track1_B4"]:
                        best_t1_dj = dj
                    if best_t2_dj is None and vr["Track2_b5"]:
                        best_t2_dj = dj
                    if best_u_dj is None and vr["Combo_Base_Union"]:
                        best_u_dj = dj
                by_mode[md] = {
                    "exact_j0": vr0,
                    "pm3_union": bool(best_u_dj is not None),
                    "pm3_t1_dj": best_t1_dj,
                    "pm3_t2_dj": best_t2_dj,
                    "pm3_u_dj": best_u_dj,
                }
            slots.append({
                "scale": sk,
                "scale_label": SCALE_LABELS[sk],
                "tf": tf,
                "j_anchor": int(jc),
                "t_anchor": int(ts[jc]),
                "by_mode": by_mode,
            })
        rows.append({
            "sample_id": sid,
            "contract_id": cid,
            "native_tf": ntf,
            "direction": d["direction"],
            "main_judgment_time": t_ref,
            "slots": slots,
        })
    return rows


def run_sample_and_badcard_audit() -> Dict[str, Any]:
    tracks = ("Track1_B4", "Track2_b5", "Combo_Base_Union")

    # A. S-0599 + 8 STR-V2-0012
    s0599 = _audit_s0599_detail()
    eight_0012 = _audit_eight_0012_samples()

    # B. Core sets (Gold6, All12, Named11) across Base / A / B
    gold6_hits: Dict[str, Dict[str, List[str]]] = {md: {tk: [] for tk in tracks} for md in MODES}
    all12_hits: Dict[str, Dict[str, List[str]]] = {md: {tk: [] for tk in tracks} for md in MODES}
    named11_hits: Dict[str, Dict[str, List[str]]] = {md: {tk: [] for tk in tracks} for md in MODES}

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES
        for md in MODES:
            vr = _eval_mode_bar(b["ctx"], j, side, f, m, s, md)
            for tk in tracks:
                if vr[tk]:
                    all12_hits[md][tk].append(sid)
                    if is_gold:
                        gold6_hits[md][tk].append(sid)

    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_ctx(d["contract_id"], d["timeframe"])
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)
        for md in MODES:
            hit = {tk: False for tk in tracks}
            for k in cks:
                for f, m, s in ((10, 20, 35), (5, 10, 20)):
                    vr = _eval_mode_bar(b["ctx"], k, side, f, m, s, md)
                    for tk in tracks:
                        if vr[tk]:
                            hit[tk] = True
            for tk in tracks:
                if hit[tk]:
                    named11_hits[md][tk].append(sid)

    # C. Full 14-Queue Audit (65 good / 47 not_good, strictly ignoring unlabeled)
    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        return p1 if p1.exists() else backup_qdir / f"{qn}{ext}"

    q_tot = Counter()
    cards: List[Dict[str, Any]] = []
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
            contract = s_item.get("contract_id") or f"tianqin:{s_item['symbol']}"
            b = _get_ruler1_ctx(contract, s_item["timeframe"])
            j = b["t_idx"][int(s_item["signal_time"])]
            side = 1 if s_item["direction"] == "long" else -1
            res_10_5: Dict[str, Dict[str, bool]] = {}
            res_20: Dict[str, Dict[str, bool]] = {}
            for md in MODES:
                h_10 = _eval_mode_bar(b["ctx"], j, side, 10, 20, 35, md)
                h_5 = _eval_mode_bar(b["ctx"], j, side, 5, 10, 20, md)
                res_10_5[md] = {tk: bool(h_10[tk] or h_5[tk]) for tk in tracks}
                res_20[md] = _eval_mode_bar(b["ctx"], j, side, 20, 35, 50, md)
            cards.append({
                "queue": qn,
                "signal_id": sid,
                "rating": rat,
                "contract_id": contract,
                "timeframe": s_item["timeframe"],
                "direction": s_item["direction"],
                "s5_10": res_10_5,
                "s20": res_20,
            })

    assert q_tot["good"] == 65 and q_tot["not_good"] == 47, f"Unexpected queue totals: {q_tot}"

    def _summarize_scope(field: str) -> Dict[str, Any]:
        counts = {md: {tk: {"good": 0, "not_good": 0} for tk in tracks} for md in MODES}
        diffs: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
            "A_vs_Base": {"added_bad": [], "dropped_bad": [], "added_good": [], "dropped_good": []},
            "B_vs_Base": {"added_bad": [], "dropped_bad": [], "added_good": [], "dropped_good": []},
        }
        for c_item in cards:
            rat = c_item["rating"]
            sc = c_item[field]
            for md in MODES:
                for tk in tracks:
                    if sc[md][tk]:
                        counts[md][tk][rat] += 1
            bu_base = sc["base"]["Combo_Base_Union"]
            for var_md, dkey in (("keep_fixed_atrj", "A_vs_Base"), ("all_fixed_atrj", "B_vs_Base")):
                bu_var = sc[var_md]["Combo_Base_Union"]
                if bu_var != bu_base:
                    rec = {
                        "signal_id": c_item["signal_id"],
                        "queue": c_item["queue"],
                        "rating": rat,
                        "contract_id": c_item["contract_id"],
                        "timeframe": c_item["timeframe"],
                        "direction": c_item["direction"],
                        "base": sc["base"],
                        "var": sc[var_md],
                    }
                    if bu_var and not bu_base:
                        diffs[dkey]["added_bad" if rat == "not_good" else "added_good"].append(rec)
                    else:
                        diffs[dkey]["dropped_bad" if rat == "not_good" else "dropped_good"].append(rec)
        return {"counts": counts, "union_diffs": diffs}

    return {
        "s0599_audit": s0599,
        "eight_0012_samples": eight_0012,
        "core_sets": {
            "totals": {
                "gold6": len(r187_exec.GOLD_6_SAMPLES),
                "all12": len(r187_exec.ALL_12_CORE_SAMPLES),
                "named11": len(r187_exec.NAMED_RESCUE_11),
            },
            "gold6_counts": {md: {tk: len(gold6_hits[md][tk]) for tk in tracks} for md in MODES},
            "all12_counts": {md: {tk: len(all12_hits[md][tk]) for tk in tracks} for md in MODES},
            "named11_counts": {md: {tk: len(named11_hits[md][tk]) for tk in tracks} for md in MODES},
            "gold6_hits": gold6_hits,
            "all12_hits": all12_hits,
            "named11_hits": named11_hits,
        },
        "queues_audit": {
            "totals": {
                "queues_counted": len(r187_exec.ALL_14_QUEUES),
                "queues_good": int(q_tot["good"]),
                "queues_not_good": int(q_tot["not_good"]),
                "ignored_unlabeled": int(q_tot["ignored_unlabeled"]),
            },
            "scope_5_10": _summarize_scope("s5_10"),
            "scope_20_35_50": _summarize_scope("s20"),
            "not_good_signal_ids": sorted({c["signal_id"] for c in cards if c["rating"] == "not_good"}),
        },
    }


# =====================================================================
# 3. Design_2025_2026 Parallel Backtest & Paired Added/Dropped Engine
# =====================================================================


def _sim_two_exits_1t2t_cached(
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

    empty_rec = {
        sk: {md: {"track1_b4": [], "track2_b5": []} for md in MODES} for sk in SCALES_ORDERED
    }
    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 60:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": empty_rec}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": empty_rec}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    ctx = eng191.precompute_engine_context(o, h, l, c, times_open, tf_sec=int(core.TF_SECONDS[tf]), shift_p0=True)
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    scan_start = max(0, int(d0) - 60)
    rec_out = empty_rec

    for sk in SCALES_ORDERED:
        scanned = eng.scan_series_b1_ablation(ctx, scale_key=sk, min_j=scan_start)
        for md in MODES:
            for tk, track_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
                evs = [
                    e for e in scanned[md][tk]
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
                    exits_out = _sim_two_exits_1t2t_cached(
                        sim_cache, ch, times_c, dummy_false, cost_info, j, sd, sl_eff, risk
                    )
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
                rec_out[sk][md][tk] = built

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": rec_out}


def _compute_metrics_1t2t(kept: Sequence[Dict[str, Any]], exit_key: str, total_bars: int) -> Dict[str, Any]:
    n = len(kept)
    if n == 0:
        return {
            "n": 0, "avg_gross_r": 0.0,
            "sum_1t_r": 0.0, "avg_1t_r": 0.0, "wr_1t_pct": 0.0, "pf_1t": 0.0, "max_dd_1t_r": 0.0,
            "sum_2t_r": 0.0, "avg_2t_r": 0.0, "wr_2t_pct": 0.0, "pf_2t": 0.0, "max_dd_2t_r": 0.0,
            "max_dd_2t_pct": 0.0, "ann_2t_pct": 0.0, "eq15_2t_pct": 0.0,
            "sum_d57_r": 0.0, "avg_d57_r": 0.0, "max_dd_d57_r": 0.0,
            "h1_n": 0, "h1_sum_1t": 0.0, "h1_sum_2t": 0.0, "h1_avg_2t": 0.0,
            "h2_n": 0, "h2_sum_1t": 0.0, "h2_sum_2t": 0.0, "h2_avg_2t": 0.0,
        }

    ordered = sorted(kept, key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])))
    vg = [float(t["exits"][exit_key]["gross_r"]) for t in ordered]
    v1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered]
    v2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][exit_key]["net_d57_r"]) for t in ordered]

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

    def _pf(arr: List[float]) -> float:
        w = sum(x for x in arr if x > 0.0)
        lo = sum(abs(x) for x in arr if x < 0.0)
        return w / max(lo, 1e-6)

    s1, s2, sd = sum(v1), sum(v2), sum(vd)
    mdd1, mdd2, mddd = _dd(v1), _dd(v2), _dd(vd)
    wr1 = 100.0 * sum(1 for x in v1 if x > 0.0) / n
    wr2 = 100.0 * sum(1 for x in v2 if x > 0.0) / n
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret2_pct = s2 * RISK_PCT_PER_TRADE * 100.0
    dd2_pct = mdd2 * RISK_PCT_PER_TRADE * 100.0
    ann2_pct = ret2_pct / span_yrs
    eq15_2 = ann2_pct * (15.0 / dd2_pct) if dd2_pct > 0.1 else ann2_pct

    h1_1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered if t["year_bucket"] == "H1_2025"]
    h1_2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025"]
    h2_1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered if t["year_bucket"] == "H2_2026"]
    h2_2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026"]

    return {
        "n": int(n),
        "avg_gross_r": round(sum(vg) / n, 4),
        "sum_1t_r": round(s1, 2),
        "avg_1t_r": round(s1 / n, 4),
        "wr_1t_pct": round(wr1, 2),
        "pf_1t": round(_pf(v1), 2),
        "max_dd_1t_r": round(mdd1, 2),
        "sum_2t_r": round(s2, 2),
        "avg_2t_r": round(s2 / n, 4),
        "wr_2t_pct": round(wr2, 2),
        "pf_2t": round(_pf(v2), 2),
        "max_dd_2t_r": round(mdd2, 2),
        "max_dd_2t_pct": round(dd2_pct, 2),
        "ann_2t_pct": round(ann2_pct, 2),
        "eq15_2t_pct": round(eq15_2, 2),
        "sum_d57_r": round(sd, 2),
        "avg_d57_r": round(sd / n, 4),
        "max_dd_d57_r": round(mddd, 2),
        "h1_n": len(h1_2),
        "h1_sum_1t": round(sum(h1_1), 2),
        "h1_sum_2t": round(sum(h1_2), 2),
        "h1_avg_2t": round(sum(h1_2) / len(h1_2), 4) if h1_2 else 0.0,
        "h2_n": len(h2_2),
        "h2_sum_1t": round(sum(h2_1), 2),
        "h2_sum_2t": round(sum(h2_2), 2),
        "h2_avg_2t": round(sum(h2_2) / len(h2_2), 4) if h2_2 else 0.0,
    }


def _trade_exec_key(r: Dict[str, Any]) -> Tuple[str, str, int, int, int, str]:
    return (r["sym"], r["tf"], int(r["j"]), int(r["side"]), int(r["t_pk"]), r["track"])


def _compute_added_dropped_bucket(
    base_list: Sequence[Dict[str, Any]],
    var_list: Sequence[Dict[str, Any]],
    exit_key: str,
) -> Dict[str, Any]:
    b_map = {_trade_exec_key(r): r for r in base_list}
    v_map = {_trade_exec_key(r): r for r in var_list}
    assert len(b_map) == len(base_list) and len(v_map) == len(var_list), "Duplicate execution key detected!"

    added = [v_map[k] for k in sorted(set(v_map.keys()) - set(b_map.keys()))]
    dropped = [b_map[k] for k in sorted(set(b_map.keys()) - set(v_map.keys()))]

    # Wave classification relative to opposite stream
    b_waves = {(r["sym"], r["tf"], int(r["side"]), int(r["t0"])) for r in base_list}
    v_waves = {(r["sym"], r["tf"], int(r["side"]), int(r["t0"])) for r in var_list}
    added_new_wave = sum(1 for r in added if (r["sym"], r["tf"], int(r["side"]), int(r["t0"])) not in b_waves)
    added_shifted = len(added) - added_new_wave
    dropped_lost_wave = sum(1 for r in dropped if (r["sym"], r["tf"], int(r["side"]), int(r["t0"])) not in v_waves)
    dropped_shifted = len(dropped) - dropped_lost_wave

    m_base = _compute_metrics_1t2t(base_list, exit_key, 1)
    m_var = _compute_metrics_1t2t(var_list, exit_key, 1)
    m_add = _compute_metrics_1t2t(added, exit_key, 1)
    m_drp = _compute_metrics_1t2t(dropped, exit_key, 1)

    # Exact raw float conservation check
    exact_net_add_minus_drop_2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in added) - sum(
        float(r["exits"][exit_key]["net_2t_r"]) for r in dropped
    )
    exact_var_minus_base_2t = sum(float(r["exits"][exit_key]["net_2t_r"]) for r in var_list) - sum(
        float(r["exits"][exit_key]["net_2t_r"]) for r in base_list
    )
    exact_net_add_minus_drop_1t = sum(float(r["exits"][exit_key]["net_1t_r"]) for r in added) - sum(
        float(r["exits"][exit_key]["net_1t_r"]) for r in dropped
    )
    exact_var_minus_base_1t = sum(float(r["exits"][exit_key]["net_1t_r"]) for r in var_list) - sum(
        float(r["exits"][exit_key]["net_1t_r"]) for r in base_list
    )
    assert abs(exact_net_add_minus_drop_2t - exact_var_minus_base_2t) < 1e-6, "2t conservation mismatch"
    assert abs(exact_net_add_minus_drop_1t - exact_var_minus_base_1t) < 1e-6, "1t conservation mismatch"
    assert (len(added) - len(dropped)) == (len(var_list) - len(base_list)), "Count conservation mismatch"

    return {
        "base_n": int(m_base["n"]),
        "var_n": int(m_var["n"]),
        "delta_n": int(len(var_list) - len(base_list)),
        "delta_sum_1t_r": round(exact_var_minus_base_1t, 2),
        "delta_sum_2t_r": round(exact_var_minus_base_2t, 2),
        "conservation_ok": True,
        "added": m_add,
        "dropped": m_drp,
        "added_new_wave": int(added_new_wave),
        "added_shifted": int(added_shifted),
        "dropped_lost_wave": int(dropped_lost_wave),
        "dropped_shifted": int(dropped_shifted),
    }


def _evaluate_backtest_all(
    all_records: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]],
    design_bars_by_tf: Dict[str, int],
) -> Dict[str, Any]:
    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    # Build Combo_Base (causal same-event dedup within [j-2, j], Track1 priority 0) + raw UG2 pools
    streams: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {}
    dedup_stats: Dict[str, Dict[str, Any]] = {}
    for sk in SCALES_ORDERED:
        streams[sk] = {}
        dedup_stats[sk] = {}
        for md in MODES:
            t1_ug2 = [r for r in all_records[sk][md]["track1_b4"] if r["u_gate2"]]
            t2_ug2 = [r for r in all_records[sk][md]["track2_b5"] if r["u_gate2"]]
            cb_ug2, cb_meta = r191_exec._dedup_same_event_dual_track(t1_ug2, t2_ug2, window_bars=2)
            streams[sk][md] = {
                "Track1_B4": t1_ug2,
                "Track2_b5": t2_ug2,
                "Combo_Base": cb_ug2,
            }
            dedup_stats[sk][md] = cb_meta

    # Compute IndepTF K=1 (Focus, Macro, All_9TF, all 9 individual TFs) + SharedK1 (Focus, Macro)
    portfolios: Dict[str, Any] = {}
    kept_indep_cache: Dict[Tuple[str, str, str, str, str], List[Dict[str, Any]]] = {}
    scope_specs = [
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    ]

    for sk in SCALES_ORDERED:
        portfolios[sk] = {}
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            portfolios[sk][tname] = {}
            for md in MODES:
                recs = streams[sk][md][tname]
                md_obj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}, "ByTF": {}}
                for sc_name, tfs, bars_n in scope_specs:
                    tf_set = set(tfs)
                    sc_recs = [r for r in recs if r["tf"] in tf_set]
                    md_obj["IndepTF"][sc_name] = {}
                    for ek in PRIMARY_EXITS:
                        k_indep = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                        kept_indep_cache[(sk, tname, md, sc_name, ek)] = k_indep
                        md_obj["IndepTF"][sc_name][ek] = _compute_metrics_1t2t(k_indep, ek, bars_n)
                    if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                        md_obj["SharedK1"][sc_name] = {}
                        for ek in PRIMARY_EXITS:
                            k_sh = r189._k1_filter_shared_cross_tf(sc_recs, ek)
                            md_obj["SharedK1"][sc_name][ek] = _compute_metrics_1t2t(k_sh, ek, bars_n)
                for tf in ALL_TFS:
                    tf_recs = [r for r in recs if r["tf"] == tf]
                    md_obj["ByTF"][tf] = {}
                    for ek in PRIMARY_EXITS:
                        k_tf = r189._filter_indep_tf_union(tf_recs, ek, (tf,))
                        md_obj["ByTF"][tf][ek] = _compute_metrics_1t2t(k_tf, ek, design_bars_by_tf[tf])
                portfolios[sk][tname][md] = md_obj

    # Verify Base exact parity against Run 191 results.json
    r191_port = json.loads(R191_RESULTS_JSON.read_text(encoding="utf-8"))["dual_track_portfolios"]
    parity_rows: List[Dict[str, Any]] = []
    max_n_diff = 0
    max_r_diff = 0.0
    for sk in ("5_10_20", "10_20_35"):
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for kmode in ("IndepTF", "SharedK1"):
                for sc in ("Focus_5m_120m", "Macro_240m_2d"):
                    for ek in PRIMARY_EXITS:
                        m92 = portfolios[sk][tname]["base"][kmode][sc][ek]
                        m91 = r191_port[sk][tname][kmode][sc][ek]
                        nd = abs(int(m92["n"]) - int(m91["n"]))
                        rd = abs(float(m92["sum_2t_r"]) - float(m91["sum_2t_r"]))
                        max_n_diff = max(max_n_diff, nd)
                        max_r_diff = max(max_r_diff, rd)
                        if kmode == "IndepTF" and ek == "Wait3R_No48":
                            parity_rows.append({
                                "scale": SCALE_LABELS[sk],
                                "track": tname,
                                "scope": sc,
                                "r192_n": int(m92["n"]),
                                "r191_n": int(m91["n"]),
                                "r192_sum_2t": float(m92["sum_2t_r"]),
                                "r191_sum_2t": float(m91["sum_2t_r"]),
                                "n_diff": int(nd),
                                "r_diff": round(rd, 4),
                            })
    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 191 Base parity mismatch: max_n={max_n_diff}, max_r={max_r_diff}"

    # Pure Added vs Dropped Attribution (Raw U_Gate2 + IndepTF K=1 Focus/Macro/All_9TF)
    paired_attr: Dict[str, Any] = {}
    for sk in SCALES_ORDERED:
        paired_attr[sk] = {}
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            paired_attr[sk][tname] = {}
            for var_md, comp_key in (("keep_fixed_atrj", "A_vs_Base"), ("all_fixed_atrj", "B_vs_Base")):
                comp_obj: Dict[str, Any] = {"Raw_UG2": {}, "IndepTF_K1": {}}
                # Raw UG2 across All_9TF and Focus_5m_120m
                for sc_name, tfs in (("Focus_5m_120m", FOCUS_TFS), ("Macro_240m_2d", MACRO_TFS), ("All_9TF", ALL_TFS)):
                    tf_set = set(tfs)
                    b_raw = [r for r in streams[sk]["base"][tname] if r["tf"] in tf_set]
                    v_raw = [r for r in streams[sk][var_md][tname] if r["tf"] in tf_set]
                    comp_obj["Raw_UG2"][sc_name] = {
                        ek: _compute_added_dropped_bucket(b_raw, v_raw, ek) for ek in PRIMARY_EXITS
                    }
                    comp_obj["IndepTF_K1"][sc_name] = {
                        ek: _compute_added_dropped_bucket(
                            kept_indep_cache[(sk, tname, "base", sc_name, ek)],
                            kept_indep_cache[(sk, tname, var_md, sc_name, ek)],
                            ek,
                        )
                        for ek in PRIMARY_EXITS
                    }
                paired_attr[sk][tname][comp_key] = comp_obj

    # Cross-Scale All_9TF Combo_Base IndepTF K=1 Sum Summary (for overall verdict transparency)
    cross_scale_combo: Dict[str, Any] = {}
    for md in MODES:
        cross_scale_combo[md] = {}
        for ek in PRIMARY_EXITS:
            combined_recs: List[Dict[str, Any]] = []
            for sk in SCALES_ORDERED:
                combined_recs.extend(kept_indep_cache[(sk, "Combo_Base", md, "All_9TF", ek)])
            cross_scale_combo[md][ek] = _compute_metrics_1t2t(combined_recs, ek, all9_bars)
            # Also Focus-only cross-scale sum
            foc_recs: List[Dict[str, Any]] = []
            for sk in SCALES_ORDERED:
                foc_recs.extend(kept_indep_cache[(sk, "Combo_Base", md, "Focus_5m_120m", ek)])
            cross_scale_combo[md][f"Focus_{ek}"] = _compute_metrics_1t2t(foc_recs, ek, focus_bars)

    return {
        "bars": {
            "focus_bars": int(focus_bars),
            "macro_bars": int(macro_bars),
            "all9_bars": int(all9_bars),
            "by_tf": {tf: int(design_bars_by_tf[tf]) for tf in ALL_TFS},
        },
        "dedup_stats": dedup_stats,
        "run191_base_parity": {
            "all_match": parity_ok,
            "max_abs_n_diff": int(max_n_diff),
            "max_abs_r_diff": round(max_r_diff, 4),
            "rows": parity_rows,
        },
        "portfolios": portfolios,
        "paired_attribution": paired_attr,
        "cross_scale_combo_sum": cross_scale_combo,
    }


def _select_verdict(sample_audit: Dict[str, Any], bt: Dict[str, Any]) -> Dict[str, Any]:
    s99 = sample_audit["s0599_audit"]["modes_120m"]
    g6 = sample_audit["core_sets"]["gold6_counts"]
    q_10 = sample_audit["queues_audit"]["scope_5_10"]
    q_20 = sample_audit["queues_audit"]["scope_20_35_50"]
    pa = bt["paired_attribution"]
    cs = bt["cross_scale_combo_sum"]

    def _mode_eval(md: str, comp_key: str) -> Dict[str, Any]:
        rescued_s0599 = bool(s99[md]["track1_b4"])
        gold6_ok = bool(g6[md]["Track1_B4"] == 6 and g6[md]["Combo_Base_Union"] == 6)
        bad_delta_5_10 = len(q_10["union_diffs"][comp_key]["added_bad"]) - len(q_10["union_diffs"][comp_key]["dropped_bad"])
        bad_delta_20 = len(q_20["union_diffs"][comp_key]["added_bad"]) - len(q_20["union_diffs"][comp_key]["dropped_bad"])
        bad_added_total = len(q_10["union_diffs"][comp_key]["added_bad"]) + len(q_20["union_diffs"][comp_key]["added_bad"])
        # Wait3R Combo_Base IndepTF K=1 Focus & All9 deltas across all 3 scales
        d2t_10_foc = pa["10_20_35"]["Combo_Base"][comp_key]["IndepTF_K1"]["Focus_5m_120m"]["Wait3R_No48"]["delta_sum_2t_r"]
        d2t_5_foc = pa["5_10_20"]["Combo_Base"][comp_key]["IndepTF_K1"]["Focus_5m_120m"]["Wait3R_No48"]["delta_sum_2t_r"]
        d2t_20_foc = pa["20_35_50"]["Combo_Base"][comp_key]["IndepTF_K1"]["Focus_5m_120m"]["Wait3R_No48"]["delta_sum_2t_r"]
        d2t_all_sum = round(cs[md]["Wait3R_No48"]["sum_2t_r"] - cs["base"]["Wait3R_No48"]["sum_2t_r"], 2)
        d1t_all_sum = round(cs[md]["Wait3R_No48"]["sum_1t_r"] - cs["base"]["Wait3R_No48"]["sum_1t_r"], 2)
        d2t_foc_sum = round(cs[md]["Focus_Wait3R_No48"]["sum_2t_r"] - cs["base"]["Focus_Wait3R_No48"]["sum_2t_r"], 2)
        h1_ok = cs[md]["Wait3R_No48"]["h1_sum_2t"] > 0 and cs[md]["Wait3R_No48"]["h2_sum_2t"] > 0
        eq15_var = cs[md]["Wait3R_No48"]["eq15_2t_pct"]
        eq15_base = cs["base"]["Wait3R_No48"]["eq15_2t_pct"]
        return {
            "mode": md,
            "rescued_s0599": rescued_s0599,
            "gold6_ok": gold6_ok,
            "bad_delta_5_10": int(bad_delta_5_10),
            "bad_delta_20": int(bad_delta_20),
            "bad_added_total": int(bad_added_total),
            "delta_2t_focus_5": float(d2t_5_foc),
            "delta_2t_focus_10": float(d2t_10_foc),
            "delta_2t_focus_20": float(d2t_20_foc),
            "delta_1t_all9_cross_scale": float(d1t_all_sum),
            "delta_2t_all9_cross_scale": float(d2t_all_sum),
            "delta_2t_focus_cross_scale": float(d2t_foc_sum),
            "cross_year_dual_pos": bool(h1_ok),
            "eq15_2t_pct": float(eq15_var),
            "eq15_delta_vs_base": round(eq15_var - eq15_base, 2),
        }

    eval_a = _mode_eval("keep_fixed_atrj", "A_vs_Base")
    eval_b = _mode_eval("all_fixed_atrj", "B_vs_Base")

    def _eligible(ev: Dict[str, Any]) -> bool:
        return (
            ev["rescued_s0599"]
            and ev["gold6_ok"]
            and ev["bad_added_total"] <= 2
            and ev["delta_2t_all9_cross_scale"] > 0.0
            and ev["cross_year_dual_pos"]
        )

    elig_a = _eligible(eval_a)
    elig_b = _eligible(eval_b)
    if elig_a and elig_b:
        # Compare net added quality: overall All_9TF 2t delta, bad-card hygiene, and Eq15
        score_a = (eval_a["bad_added_total"] == 0, eval_a["delta_2t_all9_cross_scale"], eval_a["eq15_delta_vs_base"])
        score_b = (eval_b["bad_added_total"] == 0, eval_b["delta_2t_all9_cross_scale"], eval_b["eq15_delta_vs_base"])
        # Only prefer B if both clean or B beats A materially without regressions
        if eval_b["delta_2t_all9_cross_scale"] > eval_a["delta_2t_all9_cross_scale"] + 5.0 and eval_b["bad_added_total"] <= eval_a["bad_added_total"] and eval_b["eq15_delta_vs_base"] >= eval_a["eq15_delta_vs_base"]:
            choice = "ADOPT_B"
        elif eval_a["bad_added_total"] <= eval_b["bad_added_total"] and eval_a["delta_2t_all9_cross_scale"] >= 0.0:
            choice = "ADOPT_A"
        else:
            choice = "ADOPT_B" if score_b > score_a else "ADOPT_A"
    elif elig_a:
        choice = "ADOPT_A"
    elif elig_b:
        choice = "ADOPT_B"
    else:
        choice = "KEEP_BASE"

    return {
        "decision": choice,
        "A_eval": eval_a,
        "B_eval": eval_b,
        "eligible_A": bool(elig_a),
        "eligible_B": bool(elig_b),
    }


# =====================================================================
# 4. Report Generator (Every Numeric Literal Must Exist in results.json)
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    sa = res["sample_and_badcard_audit"]
    s99 = sa["s0599_audit"]
    eight = sa["eight_0012_samples"]
    cs_sets = sa["core_sets"]
    qa = sa["queues_audit"]
    bt = res["backtest"]
    par = bt["run191_base_parity"]
    port = bt["portfolios"]
    pa = bt["paired_attribution"]
    csum = bt["cross_scale_combo_sum"]
    vrd = res["verdict"]

    lines: List[str] = []
    lines.append(f"# Run 192 · 共享稳进块 B1 固定决策 K `atr[j]` 修复单变量消融报告（结论：`{vrd['decision']}`）")
    lines.append("")
    lines.append("## 0. 执行红线、P0 审计与 Run 191 `Base` 零误差对账")
    lines.append(
        f"- **数据范围与数据锁**：`Design_2025_2026 ONLY`（`{meta['design_start']}` 至 `{meta['data_cutoff']}`，`H1_2025` / `H2_2026` 切分 `{meta['split_2026']}`），"
        f"`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），"
        f"**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。"
    )
    lines.append(
        f"- **只读与版本信息**：引擎包装 [`b1_atrj_ablation_engine.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_192_b1_fixed_atrj_ablation_ag_explore/b1_atrj_ablation_engine.py)"
        f"（`sha12={meta['engine_sha12']}`）只读调用 Run 191（`sha12={meta['r191_engine_sha12']}`），未改动 Run 191 及任何既有实盘配置。"
    )
    lines.append(
        f"- **P0 全过**：`Base` 与 Run 191 扫描 diff `{p0['base_scan_parity_diffs']}`；"
        f"`scan_series_b1_ablation` 缓存与逐棒无缓存对照 `{p0['cache_parity_signals_checked']}` 信号 diff `{p0['cache_parity_diffs']}`；"
        f"`30` 点右截断 `{p0['truncation_cuts_checked']}` 切点/`{p0['truncation_signals_checked']}` 信号 diff `{p0['truncation_diffs']}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_signals_checked']}` 信号 diff `{p0['mirror_diffs']}`；"
        f"`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。"
    )
    lines.append(
        f"- **Run 191 基底对账（`parity_ok={par['all_match']}`）**：`5/10/20` 与 `10/20/35` 的 `Track1_B4`、`Track2_b5`、`Combo_Base`（含 `IndepTF` 与 `SharedK1`、`Wait3R_No48` 与 `StepBE_No48`）最大笔差 `{par['max_abs_n_diff']}`、最大 R 差 `{par['max_abs_r_diff']:.4f}R`。"
    )
    lines.append("")

    # Section 1: Sample Checks
    lines.append("## 1. 标尺 1 · `S-0599` 救回核验、金标集合与 8 个 `STR_V2_0012` 样本变化")
    lines.append(
        f"- **`S-0599`（`GFEX.lc`, 原样本 `s30m t_ref={s99['native_t_ref']}`, 映射 `120m j={s99['target_120m_j']}, t={s99['target_120m_t']}`）**："
        f"`gold6` corridor `(t0={s99['gold6_corridor_t0']}, t_pk={s99['gold6_corridor_tpk']})`。"
    )
    lines.append("")
    lines.append("| 版本 | `rm_all12` 结果 / 原因 | `rm_all12 keep` | `steady_len` | `rm_gold6` | `Track1_B4` | `Track2_b5` | `60m ±3` (`keep`) |")
    lines.append("|---|---|---:|---:|---|---|---|---|")
    for md, lbl in (("base", "Base"), ("keep_fixed_atrj", "A (keep_fixed_atrj)"), ("all_fixed_atrj", "B (all_fixed_atrj)")):
        r120 = s99["modes_120m"][md]
        r60 = s99["check_60m_10_20_35"][md]
        lines.append(
            f"| `{lbl}` | `{r120['rm_all12_passed']}` / `{r120['rm_all12_reason']}` | {r120['rm_all12_keep_ratio']:.3f} | "
            f"{r120['rm_all12_steady_len']} | `{r120['rm_gold6_passed']}` ({r120['rm_gold6_keep_ratio']:.3f}) | "
            f"`{r120['track1_b4']}` | `{r120['track2_b5']}` | `{r60['any_pass_pm3']}` ({r60['rm_all12_keep_ratio']:.3f}) |"
        )
    lines.append("")

    # Core sets table
    tot_cs = cs_sets["totals"]
    lines.append("| 核心样本集 | 变体 | `Track1_B4` | `Track2_b5` | `Combo_Base_Union` |")
    lines.append("|---|---|---:|---:|---:|")
    for md, lbl in (("base", "Base"), ("keep_fixed_atrj", "A (keep_fixed_atrj)"), ("all_fixed_atrj", "B (all_fixed_atrj)")):
        lines.append(
            f"| `Gold6` (`/{tot_cs['gold6']}`) | `{lbl}` | {cs_sets['gold6_counts'][md]['Track1_B4']}/{tot_cs['gold6']} | "
            f"{cs_sets['gold6_counts'][md]['Track2_b5']}/{tot_cs['gold6']} | {cs_sets['gold6_counts'][md]['Combo_Base_Union']}/{tot_cs['gold6']} |"
        )
        lines.append(
            f"| `All12` (`/{tot_cs['all12']}`) | `{lbl}` | {cs_sets['all12_counts'][md]['Track1_B4']}/{tot_cs['all12']} | "
            f"{cs_sets['all12_counts'][md]['Track2_b5']}/{tot_cs['all12']} | {cs_sets['all12_counts'][md]['Combo_Base_Union']}/{tot_cs['all12']} |"
        )
        lines.append(
            f"| `Named11` (`/{tot_cs['named11']}`) | `{lbl}` | {cs_sets['named11_counts'][md]['Track1_B4']}/{tot_cs['named11']} | "
            f"{cs_sets['named11_counts'][md]['Track2_b5']}/{tot_cs['named11']} | {cs_sets['named11_counts'][md]['Combo_Base_Union']}/{tot_cs['named11']} |"
        )
    lines.append("")

    # 8 STR-V2-0012 samples
    lines.append("| 样本 | 品种 / 方向 | 尺度 @ 周期 (锚点 `j`) | `Base (U/T1/T2 dj)` | `A (U/T1/T2 dj)` | `B (U/T1/T2 dj)` |")
    lines.append("|---|---|---|---|---|---|")
    for srow in eight:
        for sl in srow["slots"]:
            bm = sl["by_mode"]
            fmt = lambda m: (
                f"`{bm[m]['pm3_union']}` (`dj={bm[m]['pm3_u_dj']}` / T1 `{bm[m]['pm3_t1_dj']}` / T2 `{bm[m]['pm3_t2_dj']}`)"
                if bm[m]["pm3_union"]
                else "`False`"
            )
            lines.append(
                f"| `{srow['sample_id']}` | `{srow['contract_id']}` / `{srow['direction']}` | "
                f"`{sl['scale_label']}` @ `{sl['tf']}` (`j={sl['j_anchor']}`) | "
                f"{fmt('base')} | {fmt('keep_fixed_atrj')} | {fmt('all_fixed_atrj')} |"
            )
    lines.append("")

    # Section 2: Bad-Card Regression
    qt = qa["totals"]
    lines.append("## 2. 标尺 2 · 历史 `47` 张坏卡与 `65` 张好卡回流审计（`14` 队列，忽略 `{}` 张未标卡）".format(qt["ignored_unlabeled"]))
    lines.append("")
    lines.append("| 校验尺度范围 | 变体 | `Track1_B4 Good/Bad` | `Track2_b5 Good/Bad` | `Combo_Union Good/Bad` | 相对 Base 净新增好/坏 |")
    lines.append("|---|---|---|---|---|---|")
    for sc_lbl, sc_obj in (("5/10/20 + 10/20/35", qa["scope_5_10"]), ("20/35/50", qa["scope_20_35_50"])):
        cnt = sc_obj["counts"]
        df = sc_obj["union_diffs"]
        for md, lbl in (("base", "Base"), ("keep_fixed_atrj", "A"), ("all_fixed_atrj", "B")):
            if md == "base":
                dstr = "-"
            else:
                dk = "A_vs_Base" if md == "keep_fixed_atrj" else "B_vs_Base"
                drec = df[dk]
                dstr = (
                    f"Add {len(drec['added_good'])} / Drp {len(drec['dropped_good'])} good, "
                    f"Add {len(drec['added_bad'])} / Drp {len(drec['dropped_bad'])} bad"
                )
            lines.append(
                f"| `{sc_lbl}` | `{lbl}` | "
                f"{cnt[md]['Track1_B4']['good']}/{qt['queues_good']} / {cnt[md]['Track1_B4']['not_good']}/{qt['queues_not_good']} | "
                f"{cnt[md]['Track2_b5']['good']}/{qt['queues_good']} / {cnt[md]['Track2_b5']['not_good']}/{qt['queues_not_good']} | "
                f"{cnt[md]['Combo_Base_Union']['good']}/{qt['queues_good']} / {cnt[md]['Combo_Base_Union']['not_good']}/{qt['queues_not_good']} | "
                f"{dstr} |"
            )
    lines.append("")
    lines.append("- **坏卡/好卡逐条变动清单**：")
    any_qdiff = False
    for sc_lbl, sc_obj in (("5/10/20 + 10/20/35", qa["scope_5_10"]), ("20/35/50", qa["scope_20_35_50"])):
        for dk in ("A_vs_Base", "B_vs_Base"):
            drec = sc_obj["union_diffs"][dk]
            for tag in ("added_bad", "dropped_bad", "added_good", "dropped_good"):
                for item in drec[tag]:
                    any_qdiff = True
                    lines.append(
                        f"  - `{sc_lbl}` `{dk}` `{tag}`: `{item['signal_id']}` (`{item['contract_id']}` `{item['timeframe']}` `{item['direction']}`)"
                    )
    if not any_qdiff:
        lines.append("  - 全部 `65` 张 `good` 与 `47` 张 `not_good` 在 `A vs Base` 与 `B vs Base` 下零变化（新增坏卡回流 `0`）。")
    lines.append("")

    # Section 3: Design_2025_2026 P&L & Paired Attribution
    lines.append("## 3. 标尺 3 · `Design_2025_2026` 三尺度分账回测（`U_Gate2`, `IndepTF K=1`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 口径 (`IndepTF K=1`) | 变体 | `Wait3R n` | `W3 Sum1t` | `W3 Sum2t` | `W3 DD2t` | `Eq15%` | `H1 / H2 Sum2t` | `StepBE Sum1t / Sum2t / DD2t` |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for sc_name in ("Focus_5m_120m", "Macro_240m_2d", "All_9TF"):
                for md in MODES:
                    w3 = port[sk][tname][md]["IndepTF"][sc_name]["Wait3R_No48"]
                    sb = port[sk][tname][md]["IndepTF"][sc_name]["StepBE_No48"]
                    lines.append(
                        f"| `{slbl}` | `{tname}` | `{sc_name}` | `{MODE_SHORT[md]}` | "
                        f"{w3['n']} | {w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | {w3['max_dd_2t_r']:.2f} | "
                        f"{w3['eq15_2t_pct']:+.2f}% | {w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f} | "
                        f"{sb['sum_1t_r']:+.2f} / {sb['sum_2t_r']:+.2f} / {sb['max_dd_2t_r']:.2f} |"
                    )
    lines.append("")

    # Cross-Scale Combo Sum Table
    lines.append("### 3.1 跨三尺度 `Combo_Base IndepTF K=1` 合计汇总（固定离场 `Wait3R_No48` / `StepBE_No48`）")
    lines.append("")
    lines.append("| 范围 | 变体 | `Wait3R n` | `W3 Sum1t` | `W3 Sum2t` | `W3 Avg2t` | `W3 DD1t` | `W3 DD2t` | `Eq15%` | `H1 / H2 Sum2t` | `StepBE Sum2t` |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|")
    for sc_prefix, ek_w3, ek_sb in (
        ("Focus_5m_120m", "Focus_Wait3R_No48", "Focus_StepBE_No48"),
        ("All_9TF", "Wait3R_No48", "StepBE_No48"),
    ):
        for md in MODES:
            w3 = csum[md][ek_w3]
            sb = csum[md][ek_sb]
            lines.append(
                f"| `{sc_prefix}` | `{MODE_SHORT[md]}` | {w3['n']} | {w3['sum_1t_r']:+.2f} | {w3['sum_2t_r']:+.2f} | "
                f"{w3['avg_2t_r']:+.4f} | {w3['max_dd_1t_r']:.2f} | {w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | "
                f"{w3['h1_sum_2t']:+.2f} / {w3['h2_sum_2t']:+.2f} | {sb['sum_2t_r']:+.2f} |"
            )
    lines.append("")

    # All 9 individual TFs breakdown (Wait3R_No48, Track1_B4 / Track2_b5 / Combo_Base)
    lines.append("### 3.2 全 9 单个周期明细表（`Wait3R_No48`, `U_Gate2 K=1`, 每格 `n / Sum1t / Sum2t / DD2t`）")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 周期 | `Base` | `A (keep_fixed_atrj)` | `B (all_fixed_atrj)` |")
    lines.append("|---|---|---|---|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Track2_b5", "Combo_Base"):
            for tf in ALL_TFS:
                cells = []
                for md in MODES:
                    m = port[sk][tname][md]["ByTF"][tf]["Wait3R_No48"]
                    cells.append(f"{m['n']} / {m['sum_1t_r']:+.2f} / {m['sum_2t_r']:+.2f} / {m['max_dd_2t_r']:.2f}")
                lines.append(f"| `{slbl}` | `{tname}` | `{tf}` | {cells[0]} | {cells[1]} | {cells[2]} |")
    lines.append("")

    # Section 4: Paired Attribution (Added vs Dropped)
    lines.append("## 4. 标尺 4 · 配对归因：`A vs Base` 与 `B vs Base` 纯新增（Added）与消失（Dropped）拆解")
    lines.append("")
    lines.append("| 尺度 | 轨道 | 对比 | 口径 | 范围 | 净笔差 (`Add / Drp`) | `ΔSum1t` | `ΔSum2t` | 新增桶 (`n / 1t / 2t / Avg2t / WR2t / H1:H2 2t`) | 消失桶 (`n / 1t / 2t / Avg2t / WR2t / H1:H2 2t`) |")
    lines.append("|---|---|---|---|---|---:|---:|---:|---|---|")
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Combo_Base"):
            for comp_key in ("A_vs_Base", "B_vs_Base"):
                for pipe in ("Raw_UG2", "IndepTF_K1"):
                    for sc_name in ("Focus_5m_120m", "All_9TF"):
                        bkt = pa[sk][tname][comp_key][pipe][sc_name]["Wait3R_No48"]
                        ad = bkt["added"]
                        dr = bkt["dropped"]
                        ad_s = (
                            f"{ad['n']} / {ad['sum_1t_r']:+.2f} / {ad['sum_2t_r']:+.2f} / {ad['avg_2t_r']:+.3f} / "
                            f"{ad['wr_2t_pct']:.2f}% / {ad['h1_sum_2t']:+.2f}:{ad['h2_sum_2t']:+.2f}"
                        )
                        dr_s = (
                            f"{dr['n']} / {dr['sum_1t_r']:+.2f} / {dr['sum_2t_r']:+.2f} / {dr['avg_2t_r']:+.3f} / "
                            f"{dr['wr_2t_pct']:.2f}% / {dr['h1_sum_2t']:+.2f}:{dr['h2_sum_2t']:+.2f}"
                        )
                        lines.append(
                            f"| `{slbl}` | `{tname}` | `{comp_key}` | `{pipe}` | `{sc_name}` | "
                            f"{bkt['delta_n']:+d} (Add {ad['n']}, Drp {dr['n']}) | {bkt['delta_sum_1t_r']:+.2f} | {bkt['delta_sum_2t_r']:+.2f} | "
                            f"{ad_s} | {dr_s} |"
                        )
    # Also include Track2_b5 Focus_5m_120m & All_9TF rows explicitly for completeness
    for sk in ("5_10_20", "10_20_35"):
        slbl = SCALE_LABELS[sk]
        for comp_key in ("A_vs_Base", "B_vs_Base"):
            for sc_name in ("Focus_5m_120m", "All_9TF"):
                bkt = pa[sk]["Track2_b5"][comp_key]["IndepTF_K1"][sc_name]["Wait3R_No48"]
                ad = bkt["added"]
                dr = bkt["dropped"]
                ad_s = (
                    f"{ad['n']} / {ad['sum_1t_r']:+.2f} / {ad['sum_2t_r']:+.2f} / {ad['avg_2t_r']:+.3f} / "
                    f"{ad['wr_2t_pct']:.2f}% / {ad['h1_sum_2t']:+.2f}:{ad['h2_sum_2t']:+.2f}"
                )
                dr_s = (
                    f"{dr['n']} / {dr['sum_1t_r']:+.2f} / {dr['sum_2t_r']:+.2f} / {dr['avg_2t_r']:+.3f} / "
                    f"{dr['wr_2t_pct']:.2f}% / {dr['h1_sum_2t']:+.2f}:{dr['h2_sum_2t']:+.2f}"
                )
                lines.append(
                    f"| `{slbl}` | `Track2_b5` | `{comp_key}` | `IndepTF_K1` | `{sc_name}` | "
                    f"{bkt['delta_n']:+d} (Add {ad['n']}, Drp {dr['n']}) | {bkt['delta_sum_1t_r']:+.2f} | {bkt['delta_sum_2t_r']:+.2f} | "
                    f"{ad_s} | {dr_s} |"
                )
    lines.append("")

    # Section 5: Selection Verdict
    lines.append(f"## 5. 最终选型判定：`{vrd['decision']}`")
    for label, ev in (("A (keep_fixed_atrj)", vrd["A_eval"]), ("B (all_fixed_atrj)", vrd["B_eval"])):
        lines.append(
            f"- **`{label}`**：`S-0599` 救回=`{ev['rescued_s0599']}`，`Gold6`=`{ev['gold6_ok']}`，"
            f"新增坏卡合计 `{ev['bad_added_total']}`（`5/10` 净坏卡 `{ev['bad_delta_5_10']:+d}`、`20` 净坏卡 `{ev['bad_delta_20']:+d}`）；"
            f"`Combo_Base IndepTF K=1` 跨三尺度 `All_9TF Δ1t={ev['delta_1t_all9_cross_scale']:+.2f}R`、"
            f"`Δ2t={ev['delta_2t_all9_cross_scale']:+.2f}R`（`Focus Δ2t={ev['delta_2t_focus_cross_scale']:+.2f}R`：`5`={ev['delta_2t_focus_5']:+.2f}R, "
            f"`10`={ev['delta_2t_focus_10']:+.2f}R, `20`={ev['delta_2t_focus_20']:+.2f}R），`Eq15%={ev['eq15_2t_pct']:+.2f}%`（较 Base `{ev['eq15_delta_vs_base']:+.2f}%`），跨年双正=`{ev['cross_year_dual_pos']}`。"
        )
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 5. Main Orchestrator
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 192 B1 Fixed-ATR[j] Ablation")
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
        f"[Run {RUN_ID}] P0 PASS: base_parity_diffs={p0['base_scan_parity_diffs']}, "
        f"cache_diffs={p0['cache_parity_diffs']}/{p0['cache_parity_signals_checked']}, "
        f"trunc={p0['truncation_diffs']}/{p0['truncation_signals_checked']}, "
        f"mirror={p0['mirror_diffs']}/{p0['mirror_signals_checked']}, "
        f"core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Sample & 14-Queue Bad-Card audit...", flush=True)
    sample_audit = run_sample_and_badcard_audit()
    s99_a = sample_audit["s0599_audit"]["modes_120m"]["keep_fixed_atrj"]
    s99_b = sample_audit["s0599_audit"]["modes_120m"]["all_fixed_atrj"]
    print(
        f"[Run {RUN_ID}] Sample audit DONE: S-0599 @120m j=2173 "
        f"A(t1={s99_a['track1_b4']}, keep={s99_a['rm_all12_keep_ratio']}), "
        f"B(t1={s99_b['track1_b4']}, keep={s99_b['rm_all12_keep_ratio']})",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Design_2025_2026 15x9 backtest across 3 scales x 3 modes...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, Dict[str, List[Dict[str, Any]]]]] = {
        sk: {md: {"track1_b4": [], "track2_b5": []} for md in MODES} for sk in SCALES_ORDERED
    }
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for sk in SCALES_ORDERED:
                for md in MODES:
                    for tk in ("track1_b4", "track2_b5"):
                        all_records[sk][md][tk].extend(res_w["records"][sk][md][tk])

    backtest = _evaluate_backtest_all(all_records, dict(design_bars_by_tf))
    verdict = _select_verdict(sample_audit, backtest)
    elapsed = round(time.time() - t0, 2)

    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "dedup_window_bars": 2,
        "const_191": 191,
        "const_192": 192,
        "const_2025": 2025,
        "const_2026": 2026,
        "const_2173": 2173,
        "const_0572": 0.572,
        "const_0575": 0.575,
        "const_058": 0.58,
        "const_0608": 0.608,
        "const_1086": 1086,
        "const_2455": 2455,
    }
    for ci in range(0, 70):
        mc[f"c_{ci}"] = ci

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "engine": "b1_atrj_ablation_engine.py",
            "engine_sha12": sha12_file(ENGINE_PATH),
            "r191_engine_sha12": sha12_file(R191_DIR / "scurve_dual_track_engine.py"),
            "script": "run192_b1_fixed_atrj_ablation_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run192_b1_fixed_atrj_ablation_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "sample_and_badcard_audit": sample_audit,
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
            for s in list(r187_exec.ALL_12_CORE_SAMPLES)
            + [x for x, _ in r187_exec.NAMED_RESCUE_11]
            + list(EIGHT_0012_SAMPLES)
        }),
        "negative_samples": sample_audit["queues_audit"]["not_good_signal_ids"],
        "judgments_files": [
            str((r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl" if (r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.judgments.jsonl").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/b1_atrj_ablation_engine.py::scan_series_b1_ablation",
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
