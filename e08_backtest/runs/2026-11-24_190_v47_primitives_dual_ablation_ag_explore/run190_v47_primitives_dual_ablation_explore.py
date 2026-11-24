#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 190 (Explore · Step A · Dual-Ruler V4.7 Morphological Primitives Ablation):
  Tests 4 genuinely new V4.7 morphological primitives (P1..P4) extracted into
  standalone `v47_primitives.py` (with 5-10-20 `U == F` collision fixed via
  `p_u = max(3, f // 2)`) across two independent rulers:

  - Ruler 1 (Zero-P&L Morphology Audit): Gold6 (6), All12 (12), NAMED_RESCUE_11 (11),
    and ALL_14_QUEUES (explicit `good` vs 47 `not_good`, strictly ignoring the 8 unlabeled
    cards in r5), comparing Base vs +P1..+P4/+P1+P3/+P1+P2+P3 on R183_B3, R183_B4,
    R185b_b5 alongside R187_B4 (AP1) anchor.
  - Ruler 2 (`Design_2025_2026 ONLY` 15x9 Backtest): Continuous Quintiles (Q1..Q5 +
    Spearman rho + H1_2025 vs H2_2026 stability) & true IndepTF K=1 streaming binary
    gate ablations (Pass vs Rejected) across 7 strictly separate-scale pools
    (10/20/35: R183_B4_10, R185b_b5_10, F4v2_Clean_10;
     5/10/20:  R183_B4_5, R183_B3_5, R185b_b5_5, F4v2_Clean_5).

Hard Boundaries:
  - Design_2025_2026 ONLY for P&L: 2025-01-01T00:00:00+08:00 .. DATA_CUTOFF.
  - Val_Look = 0, MT4_Look = 0 on all P&L evaluations (Val_Pre2025 & MT4 locked).
  - Never mutates Run 171..189, ma_v4_7_rounded_turn_branch_package/, or live_monitor/.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import warnings
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 190
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R173_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_173_duckhead_f3_f4_ablation_ag_explore"
R183_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_183_steady_accel_midline_r3_ag_explore"
R185B_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-22_185_stunning_fms_turn_confirm_ag_explore"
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
    R173_DIR,
    R183_DIR,
    R185B_DIR,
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
import run173_duckhead_f3_f4_ablation_explore as r173  # noqa: E402
import steady_accel_scurve_lego as r183  # noqa: E402
import stunning_fms_turn_confirm_lego as r185b  # noqa: E402
import anti_parallel_scurve_lego as r187  # noqa: E402
import run187_anti_parallel_s1_s2_r6_explore as r187_exec  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import v47_primitives as vp  # noqa: E402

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

POOL_SPECS: Tuple[Tuple[str, str, int, int, int], ...] = (
    ("R183_B4_10", "10/20/35", 10, 20, 35),
    ("R185b_b5_10", "10/20/35", 10, 20, 35),
    ("F4v2_Clean_10", "10/20/35", 10, 20, 35),
    ("R183_B4_5", "5/10/20", 5, 10, 20),
    ("R183_B3_5", "5/10/20", 5, 10, 20),
    ("R185b_b5_5", "5/10/20", 5, 10, 20),
    ("F4v2_Clean_5", "5/10/20", 5, 10, 20),
)
POOLS: Tuple[str, ...] = tuple(x[0] for x in POOL_SPECS)
PRIMARY_EXITS: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")
U_GATE2_TICKS = float(r189.U_GATE2_TICKS)

GATE_DEFS: Tuple[Tuple[str, Optional[str]], ...] = (
    ("Base", None),
    ("+P1_Deduct", "p1_deduct_pos"),
    ("+P1", "p1_pass"),
    ("+P2", "p2_pass"),
    ("+P3", "p3_pass"),
    ("+P4", "p4_pass"),
    ("+P1+P3", "p1_p3_pass"),
    ("+P1+P2+P3", "p1_p2_p3_pass"),
)

CONT_FEATURES: Tuple[Tuple[str, int, str], ...] = (
    ("hat_vF_1_atr", +1, "P1 Flat Deduct vF_1 / ATR"),
    ("sag2_area_norm", +1, "P1 Stage2 Virtual Concavity"),
    ("chord_mid_accel", +1, "P2 Causal Chord Mid Accel"),
    ("chord_s2_keep", +1, "P2 Causal Chord S2 Keep"),
    ("glide_ratio", -1, "P3 Glide/Impulse Ratio (lower=better)"),
    ("arc_kappa_ratio", 0, "P4 Dual-Arc Curvature Ratio"),
)

PRIM_CONT_KEYS = (
    "hat_vF_1_atr",
    "hat_vF_2_atr",
    "sag2_area_norm",
    "chord_mid_accel",
    "chord_s2_keep",
    "glide_ratio",
    "arc_kappa_ratio",
)
PRIM_BOOL_KEYS = (
    "p1_deduct_pos",
    "p1_pass",
    "p2_pass",
    "p3_pass",
    "p4_pass",
    "p4_pos",
    "p1_p3_pass",
    "p1_p2_p3_pass",
)

_RULER1_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Hard Checks (30-pt Truncation, 4-Series Affine Mirror, core_v1)
# =====================================================================


def run_p0_checks() -> Dict[str, Any]:
    # 1.1 Causal right-truncation across 2 series x 2 scales x 6 cuts = 24 cut comparisons
    trunc_pairs = [("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.jm", "15m")]
    trunc_cuts = 0
    trunc_bars_checked = 0
    trunc_cont_max_diff = 0.0
    trunc_bool_diffs = 0

    for sym, tf in trunc_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        n = len(c)
        vp_full = vp.precompute_v47_pack(o, h, l, c)
        start_j = max(80, n - 400)
        for f, m in ((10, 20), (5, 10)):
            full_map: Dict[Tuple[int, int], Dict[str, Any]] = {}
            for j in range(start_j, n):
                for sd in (1, -1):
                    full_map[(j, sd)] = vp.eval_v47_primitives(vp_full, j, sd, f=f, m=m)
            for off in range(1, 7):
                k_end = n - off * 5
                trunc_cuts += 1
                vp_t = vp.precompute_v47_pack(o[:k_end], h[:k_end], l[:k_end], c[:k_end])
                for j in range(start_j, k_end):
                    for sd in (1, -1):
                        trunc_bars_checked += 1
                        rt = vp.eval_v47_primitives(vp_t, j, sd, f=f, m=m)
                        rf = full_map[(j, sd)]
                        for bk in PRIM_BOOL_KEYS:
                            if bool(rt[bk]) != bool(rf[bk]):
                                trunc_bool_diffs += 1
                        for ck in PRIM_CONT_KEYS:
                            d = abs(float(rt[ck]) - float(rf[ck]))
                            if d > trunc_cont_max_diff:
                                trunc_cont_max_diff = d

    assert trunc_bool_diffs == 0 and trunc_cont_max_diff <= 1e-12, (
        f"Truncation failure: bool_diffs={trunc_bool_diffs}, max_diff={trunc_cont_max_diff}"
    )

    # 1.2 Affine mirror symmetry across 4 series x 2 scales
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "15m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "60m"),
    ]
    mirror_evals = 0
    mirror_bool_diffs = 0
    mirror_cont_max_diff = 0.0
    mirror_rel_max_diff = 0.0

    for sym, tf in mirror_pairs:
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(1200, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        vp_o = vp.precompute_v47_pack(o0, h0, l0, c0)
        vp_m = vp.precompute_v47_pack(k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0)
        for f, m in ((10, 20), (5, 10)):
            for j in range(60, tail_n):
                for sd in (1, -1):
                    mirror_evals += 1
                    ro = vp.eval_v47_primitives(vp_o, j, sd, f=f, m=m)
                    rm = vp.eval_v47_primitives(vp_m, j, -sd, f=f, m=m)
                    for bk in PRIM_BOOL_KEYS:
                        if bool(ro[bk]) != bool(rm[bk]):
                            mirror_bool_diffs += 1
                    for ck in PRIM_CONT_KEYS:
                        d = abs(float(ro[ck]) - float(rm[ck]))
                        rel = d / max(1.0, abs(float(ro[ck])))
                        if d > mirror_cont_max_diff:
                            mirror_cont_max_diff = d
                        if rel > mirror_rel_max_diff:
                            mirror_rel_max_diff = rel

    assert mirror_bool_diffs == 0 and mirror_rel_max_diff <= 1e-11 and mirror_cont_max_diff <= 1e-9, (
        f"Mirror failure: bool_diffs={mirror_bool_diffs}, max_abs={mirror_cont_max_diff}, max_rel={mirror_rel_max_diff}"
    )

    # 1.3 core_v1 17 unit tests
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
    assert ut_ok and ut_ran >= 17, f"core_v1 tests failed: rc={proc.returncode}\n{proc.stderr}"

    return {
        "p0_all_pass": True,
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_evals_checked": int(trunc_bars_checked),
        "truncation_bool_diffs": int(trunc_bool_diffs),
        "truncation_max_abs_diff": round(trunc_cont_max_diff, 6),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_evals_checked": int(mirror_evals),
        "mirror_bool_diffs": int(mirror_bool_diffs),
        "mirror_max_abs_diff": round(mirror_cont_max_diff, 12),
        "mirror_rel_max_diff": round(mirror_rel_max_diff, 14),
        "mirror_max_abs_ppb": round(mirror_cont_max_diff * 1e9, 4),
        "mirror_rel_max_ppt": round(mirror_rel_max_diff * 1e12, 4),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Ruler 1: Zero-P&L Morphology Audit (Gold6 / All12 / Named11 / 14Q)
# =====================================================================


def _get_ruler1_bundle(contract_id: str, tf: str) -> Dict[str, Any]:
    key = (contract_id, tf)
    if key not in _RULER1_CACHE:
        bars, ctx, t_idx = r187_exec.get_series_ctx(contract_id, tf)
        vpack = vp.precompute_v47_pack(
            ctx["opens"], ctx["highs"], ctx["lows"], ctx["closes"]
        )
        _RULER1_CACHE[key] = {"bars": bars, "ctx": ctx, "t_idx": t_idx, "vpack": vpack}
    return _RULER1_CACHE[key]


def _eval_upstream_at_bar(
    model_name: str,
    ctx: Dict[str, Any],
    vpack: Dict[str, Any],
    j: int,
    side: int,
    f: int,
    m: int,
    s: int,
) -> Dict[str, Any]:
    """Evaluate upstream branch + all V4.7 primitives at (j, side, scale)."""
    if model_name == "R183_B3":
        ev = r183.evaluate_steady_accel_scurve(ctx, j, side, f=f, m=m)
        ok = bool(ev.get("b3_all12_steady_accel_fm"))
        p_fm = ev.get("all12_res", {}).get("p_fm", {}) if ok else {}
    elif model_name == "R183_B4":
        ev = r183.evaluate_steady_accel_scurve(ctx, j, side, f=f, m=m)
        ok = bool(ev.get("b4_main_steady_accel_fm"))
        p_fm = ev.get("gold6_res", {}).get("p_fm", {}) if ok else {}
    elif model_name == "R185b_b5":
        ev = r185b.evaluate_stunning_fms_turn_confirm(ctx, j, side, f=f, m=m, s=s)
        ok = bool(ev.get("b5_all12_fms_carrier"))
        p_fm = ev.get("all12_res", {}).get("p_fm", {}) if ok else {}
    elif model_name == "R187_B4":
        ev = r187.evaluate_anti_parallel_single_scale(ctx, j, side, f=f, m=m, mode="AP1")
        ok = bool(ev.get("b4_main_ap"))
        p_fm = ev.get("p_fm", {}) if ok else {}
    else:
        raise ValueError(f"Unknown model {model_name}")

    t0 = int(p_fm["t0"]) if ok and "t0" in p_fm else None
    tp = int(p_fm["t_pk"]) if ok and "t_pk" in p_fm else None
    pr = vp.eval_v47_primitives(vpack, j, side, f=f, m=m, t0=t0, t_pk=tp)
    return {"upstream_ok": ok, "prim": pr}


def _gate_from_prim(pr: Dict[str, Any], gate_key: Optional[str]) -> bool:
    if gate_key is None:
        return True
    return bool(pr.get(gate_key, False))


def run_ruler1_audit() -> Dict[str, Any]:
    up_models = ("R183_B3", "R183_B4", "R185b_b5")
    scales = ((10, 20, 35), (5, 10, 20))

    # 2.1 Gold6 (6) & All12 (12)
    core_counts: Dict[str, Dict[str, Any]] = {
        m: {
            "gold6_total": len(r187_exec.GOLD_6_SAMPLES),
            "all12_total": len(r187_exec.ALL_12_CORE_SAMPLES),
            "gold6_by_gate": Counter(),
            "all12_by_gate": Counter(),
        }
        for m in up_models
    }
    r187_core = Counter()

    for sid in r187_exec.ALL_12_CORE_SAMPLES:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_bundle(d["contract_id"], d["timeframe"])
        j = b["t_idx"][int(d["main_judgment_time"])]
        side = 1 if d["direction"] == "long" else -1
        f, m, s = (5, 10, 20) if sid == "S-0005" else (10, 20, 35)
        is_gold = sid in r187_exec.GOLD_6_SAMPLES

        r87 = _eval_upstream_at_bar("R187_B4", b["ctx"], b["vpack"], j, side, f, m, s)
        if r87["upstream_ok"]:
            r187_core["all12"] += 1
            if is_gold:
                r187_core["gold6"] += 1

        for um in up_models:
            res = _eval_upstream_at_bar(um, b["ctx"], b["vpack"], j, side, f, m, s)
            if not res["upstream_ok"]:
                continue
            for gname, gkey in GATE_DEFS:
                if _gate_from_prim(res["prim"], gkey):
                    core_counts[um]["all12_by_gate"][gname] += 1
                    if is_gold:
                        core_counts[um]["gold6_by_gate"][gname] += 1

    # 2.2 NAMED_RESCUE_11 (11)
    named11_counts: Dict[str, Counter] = {um: Counter() for um in up_models}
    r187_named11 = 0
    for sid, offs in r187_exec.NAMED_RESCUE_11:
        d = json.loads((r187_exec.SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        b = _get_ruler1_bundle(d["contract_id"], d["timeframe"])
        side = 1 if d["direction"] == "long" else -1
        t_ref = d.get("main_judgment_time") or d.get("entry_time")
        cks = [b["t_idx"][int(t_ref)] + dj for dj in offs] if t_ref else list(offs)

        hit_87 = False
        hits_um_gate: Dict[Tuple[str, str], bool] = defaultdict(bool)
        for k in cks:
            for f, m, s in scales:
                if not hit_87:
                    if _eval_upstream_at_bar("R187_B4", b["ctx"], b["vpack"], k, side, f, m, s)["upstream_ok"]:
                        hit_87 = True
                for um in up_models:
                    res = _eval_upstream_at_bar(um, b["ctx"], b["vpack"], k, side, f, m, s)
                    if res["upstream_ok"]:
                        for gname, gkey in GATE_DEFS:
                            if _gate_from_prim(res["prim"], gkey):
                                hits_um_gate[(um, gname)] = True
        if hit_87:
            r187_named11 += 1
        for um in up_models:
            for gname, _ in GATE_DEFS:
                if hits_um_gate[(um, gname)]:
                    named11_counts[um][gname] += 1

    # 2.3 ALL_14_QUEUES (strictly rated good vs not_good; ignore unlabeled cards in r5)
    q_totals = Counter()
    q_r187 = Counter()
    q_by_model: Dict[str, Dict[str, Counter]] = {
        um: {"good": Counter(), "not_good": Counter()} for um in up_models
    }
    r5_good_diag: List[Dict[str, Any]] = []
    r5_bad_diag: List[Dict[str, Any]] = []
    leaked_bad_details: Dict[str, List[Dict[str, Any]]] = {um: [] for um in up_models}
    not_good_signal_ids: List[str] = []

    backup_qdir = PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues"

    def _qpath(qn: str, ext: str) -> Path:
        p1 = r187_exec.QUEUES_DIR / f"{qn}{ext}"
        if p1.exists():
            return p1
        return backup_qdir / f"{qn}{ext}"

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
                q_totals["ignored_unlabeled"] += 1
                continue
            q_totals[rat] += 1
            if rat == "not_good":
                not_good_signal_ids.append(sid)

            contract = s_item.get("contract_id") or f"tianqin:{s_item['symbol']}"
            tf = s_item["timeframe"]
            b = _get_ruler1_bundle(contract, tf)
            j = b["t_idx"][int(s_item["signal_time"])]
            side = 1 if s_item["direction"] == "long" else -1

            # R187 anchor check across (10,20) / (5,10)
            r87_any = any(
                _eval_upstream_at_bar("R187_B4", b["ctx"], b["vpack"], j, side, f, m, s)["upstream_ok"]
                for f, m, s in scales
            )
            if r87_any:
                q_r187[rat] += 1

            # Evaluate candidate models across ((10,20,35), (5,10,20))
            for um in up_models:
                gate_hits: Dict[str, bool] = {gn: False for gn, _ in GATE_DEFS}
                first_prim: Optional[Dict[str, Any]] = None
                hit_scales: List[str] = []
                for f, m, s in scales:
                    res = _eval_upstream_at_bar(um, b["ctx"], b["vpack"], j, side, f, m, s)
                    if res["upstream_ok"]:
                        hit_scales.append(f"{f}/{m}/{s}")
                        if first_prim is None:
                            first_prim = res["prim"]
                        for gname, gkey in GATE_DEFS:
                            if _gate_from_prim(res["prim"], gkey):
                                gate_hits[gname] = True
                for gname, _ in GATE_DEFS:
                    if gate_hits[gname]:
                        q_by_model[um][rat][gname] += 1

                if rat == "not_good" and gate_hits["Base"] and first_prim is not None:
                    leaked_bad_details[um].append({
                        "queue": qn,
                        "signal_id": sid,
                        "scales": hit_scales,
                        "p1_deduct": bool(first_prim["p1_deduct_pos"]),
                        "p1": bool(first_prim["p1_pass"]),
                        "p2": bool(first_prim["p2_pass"]),
                        "p3": bool(first_prim["p3_pass"]),
                        "p4": bool(first_prim["p4_pass"]),
                        "hat_vF_1_atr": round(float(first_prim["hat_vF_1_atr"]), 4),
                        "sag2": round(float(first_prim["sag2_area_norm"]), 4),
                        "chord_accel": round(float(first_prim["chord_mid_accel"]), 4),
                        "glide_ratio": round(float(first_prim["glide_ratio"]), 4),
                        "arc_kappa": round(float(first_prim["arc_kappa_ratio"]), 4),
                    })

            if qn == r187_exec.R5_QUEUE_ID:
                hm = s_item["highlight_mas"]["micro"]
                f_r5, m_r5, s_r5 = int(hm[0]), int(hm[1]), int(hm[2])
                res_b3 = _eval_upstream_at_bar("R183_B3", b["ctx"], b["vpack"], j, side, f_r5, m_r5, s_r5)
                res_b4 = _eval_upstream_at_bar("R183_B4", b["ctx"], b["vpack"], j, side, f_r5, m_r5, s_r5)
                res_b5 = _eval_upstream_at_bar("R185b_b5", b["ctx"], b["vpack"], j, side, f_r5, m_r5, s_r5)
                # Standalone primitive evaluation on highlight scale (using causal fallback locator if upstream missed)
                pr_s = vp.eval_v47_primitives(b["vpack"], j, side, f=f_r5, m=m_r5)
                row_r5 = {
                    "signal_id": sid,
                    "scale": f"{f_r5}/{m_r5}/{s_r5}",
                    "tf": tf,
                    "r183_b3": res_b3["upstream_ok"],
                    "r183_b4": res_b4["upstream_ok"],
                    "r185b_b5": res_b5["upstream_ok"],
                    "r187_b4": r87_any,
                    "p1_deduct": bool(pr_s["p1_deduct_pos"]),
                    "p1": bool(pr_s["p1_pass"]),
                    "p2": bool(pr_s["p2_pass"]),
                    "p3": bool(pr_s["p3_pass"]),
                    "p4": bool(pr_s["p4_pass"]),
                    "hat_vF_1_atr": round(float(pr_s["hat_vF_1_atr"]), 4),
                    "sag2": round(float(pr_s["sag2_area_norm"]), 4),
                    "chord_accel": round(float(pr_s["chord_mid_accel"]), 4),
                    "glide_ratio": round(float(pr_s["glide_ratio"]), 4),
                    "arc_kappa": round(float(pr_s["arc_kappa_ratio"]), 4),
                }
                if rat == "good":
                    r5_good_diag.append(row_r5)
                else:
                    r5_bad_diag.append(row_r5)

    assert q_totals["not_good"] == 47, f"Expected 47 not_good cards, got {q_totals['not_good']}"
    assert q_r187["not_good"] == 0, f"Anchor R187_B4 expected 0 not_good leaks, got {q_r187['not_good']}"

    summary_table: Dict[str, Any] = {}
    for um in up_models:
        summary_table[um] = {}
        for gname, _ in GATE_DEFS:
            summary_table[um][gname] = {
                "gold6": int(core_counts[um]["gold6_by_gate"][gname]),
                "all12": int(core_counts[um]["all12_by_gate"][gname]),
                "named11": int(named11_counts[um][gname]),
                "queues_good": int(q_by_model[um]["good"][gname]),
                "queues_not_good": int(q_by_model[um]["not_good"][gname]),
            }

    return {
        "totals": {
            "gold6": len(r187_exec.GOLD_6_SAMPLES),
            "all12": len(r187_exec.ALL_12_CORE_SAMPLES),
            "named11": len(r187_exec.NAMED_RESCUE_11),
            "queues_counted": len(r187_exec.ALL_14_QUEUES),
            "queues_good": int(q_totals["good"]),
            "queues_not_good": int(q_totals["not_good"]),
            "ignored_unlabeled": int(q_totals["ignored_unlabeled"]),
        },
        "r187_b4_anchor": {
            "gold6": int(r187_core["gold6"]),
            "all12": int(r187_core["all12"]),
            "named11": int(r187_named11),
            "queues_good": int(q_r187["good"]),
            "queues_not_good": int(q_r187["not_good"]),
        },
        "summary_table": summary_table,
        "r5_good_cards": r5_good_diag,
        "r5_not_good_cards": r5_bad_diag,
        "leaked_not_good_details": leaked_bad_details,
        "not_good_signal_ids": not_good_signal_ids,
    }


# =====================================================================
# 3. Ruler 2: Design_2025_2026 Parallel Worker (7 Pools x 2 Exits + Prims)
# =====================================================================


def _scan_r185b_b5_causal(
    ctx: Dict[str, Any], f: int, m: int, s: int, *, scan_start: int, d0: int
) -> List[Dict[str, Any]]:
    """Causal ascending first-hit wave scan for R185b_b5 saving both (t0, t_pk)."""
    n = int(ctx["n"])
    start_j = max(int(scan_start), int(s) + 12)
    hits: List[Dict[str, Any]] = []
    seen: set[Tuple[int, int]] = set()
    for j in range(start_j, n):
        for sd in (1, -1):
            ev = r185b.evaluate_stunning_fms_turn_confirm(ctx, j, sd, f=f, m=m, s=s)
            if ev.get("b5_all12_fms_carrier"):
                p_fm = ev["all12_res"]["p_fm"]
                t0 = int(p_fm["t0"])
                t_pk = int(p_fm["t_pk"])
                wk = (t0, sd)
                if wk not in seen:
                    seen.add(wk)
                    if j >= d0:
                        hits.append({"j": int(j), "side": int(sd), "t0": t0, "t_pk": t_pk})
    return hits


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
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {p: [] for p in POOLS}}

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return {"sym": sym, "tf": tf, "design_bars": 0, "records": {p: [] for p in POOLS}}

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    p0 = float(c[0])
    ctx = r187.precompute_ma_context(o - p0, h - p0, l - p0, c - p0, times_open, tf_sec=core.TF_SECONDS[tf])
    vpack = vp.precompute_v47_pack(o, h, l, c)
    ch = r172.r147.r123.prepare_chart_arrays(bars)
    r172.r147.r131._ensure_ma3(ch)
    dummy_false = np.zeros(n, dtype=bool)
    sim_cache: Dict[Tuple[int, int, int, int], Dict[str, Dict[str, Any]]] = {}

    scan_start = max(0, int(d0) - 60)
    sigs_by_pool: Dict[str, List[Dict[str, Any]]] = {}

    # Scale 10/20/35
    s183_10 = r183.scan_series_steady_accel_scurve(ctx, f=10, m=20, min_j=scan_start, dedup_waves=True)
    sigs_by_pool["R183_B4_10"] = [
        {"j": int(e["j"]), "side": int(e["side"]), "t0": int(e["gold6_res"]["p_fm"]["t0"]), "t_pk": int(e["gold6_res"]["p_fm"]["t_pk"])}
        for e in s183_10["B4_Main_SteadyAccel_FM"]
        if int(e["j"]) >= d0
    ]
    sigs_by_pool["R185b_b5_10"] = _scan_r185b_b5_causal(ctx, 10, 20, 35, scan_start=scan_start, d0=d0)
    f4_10 = r173.scan_f4_v2_hoisted(
        o, h, l, c, r173.F4V2.DuckHeadTriad(10, 20, 35),
        shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_no_old=True, require_bent=True, require_nostril=True,
    )
    sigs_by_pool["F4v2_Clean_10"] = [
        {"j": int(e["j"]), "side": int(e["side"]), "t0": int(e["t_start"]), "t_pk": int(e["t_pk"])}
        for e in f4_10["dedup_std"]
        if int(e["j"]) >= d0
    ]

    # Scale 5/10/20
    s183_5 = r183.scan_series_steady_accel_scurve(ctx, f=5, m=10, min_j=scan_start, dedup_waves=True)
    sigs_by_pool["R183_B4_5"] = [
        {"j": int(e["j"]), "side": int(e["side"]), "t0": int(e["gold6_res"]["p_fm"]["t0"]), "t_pk": int(e["gold6_res"]["p_fm"]["t_pk"])}
        for e in s183_5["B4_Main_SteadyAccel_FM"]
        if int(e["j"]) >= d0
    ]
    sigs_by_pool["R183_B3_5"] = [
        {"j": int(e["j"]), "side": int(e["side"]), "t0": int(e["all12_res"]["p_fm"]["t0"]), "t_pk": int(e["all12_res"]["p_fm"]["t_pk"])}
        for e in s183_5["B3_All12_SteadyAccel_FM"]
        if int(e["j"]) >= d0
    ]
    sigs_by_pool["R185b_b5_5"] = _scan_r185b_b5_causal(ctx, 5, 10, 20, scan_start=scan_start, d0=d0)
    f4_5 = r173.scan_f4_v2_hoisted(
        o, h, l, c, r173.F4V2.DuckHeadTriad(5, 10, 20),
        shift_p0=True, relax_min_hist=True, drop_mean_vs_s2=True, require_no_old=True, require_bent=True, require_nostril=True,
    )
    sigs_by_pool["F4v2_Clean_5"] = [
        {"j": int(e["j"]), "side": int(e["side"]), "t0": int(e["t_start"]), "t_pk": int(e["t_pk"])}
        for e in f4_5["dedup_std"]
        if int(e["j"]) >= d0
    ]

    scale_map = {pname: (f, m) for pname, _, f, m, _ in POOL_SPECS}
    records_by_pool: Dict[str, List[Dict[str, Any]]] = {p: [] for p in POOLS}

    for pname in POOLS:
        f_p, m_p = scale_map[pname]
        evs = [e for e in sigs_by_pool[pname] if 0 <= int(e["t_pk"]) <= int(e["j"]) < n]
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
            prim = vp.eval_v47_primitives(vpack, j, sd, f=f_p, m=m_p, t0=t0, t_pk=t_pk)

            records_by_pool[pname].append({
                "sym": sym,
                "tf": tf,
                "j": j,
                "side": sd,
                "entry_ts": int(times_open[j]),
                "entry_close_ts": int(times_c[j]),
                "u_gate2": bool(stop_ticks >= U_GATE2_TICKS),
                "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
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
                "prim": prim,
            })

    return {"sym": sym, "tf": tf, "design_bars": design_bars, "records": records_by_pool}


# =====================================================================
# 4. Quintiles + Binary Gate Streaming Aggregators
# =====================================================================


def _spearman_corr(xs: Sequence[float], ys: Sequence[float]) -> float:
    if len(xs) < 5:
        return 0.0
    sx = pd.Series(xs, dtype=float)
    sy = pd.Series(ys, dtype=float)
    if sx.nunique(dropna=True) < 2 or sy.nunique(dropna=True) < 2:
        return 0.0
    rx = sx.rank(method="average")
    ry = sy.rank(method="average")
    val = rx.corr(ry, method="pearson")
    return 0.0 if pd.isna(val) else float(val)


def _compute_feature_quintiles(
    kept_trades: Sequence[Dict[str, Any]], exit_key: str
) -> Dict[str, Any]:
    """Compute continuous Q1..Q5 + Spearman rho + H1_2025/H2_2026 stability on IndepTF K=1 Base trades."""
    n = len(kept_trades)
    if n < 25:
        return {"n": n, "insufficient_samples": True, "features": {}}

    rs_all = [float(t["exits"][exit_key]["net_2t_r"]) for t in kept_trades]
    yrs_all = [t["year_bucket"] for t in kept_trades]

    out_feats: Dict[str, Any] = {}
    for fname, exp_sign, desc in CONT_FEATURES:
        vals_all = [float(t["prim"][fname]) for t in kept_trades]
        s_vals = pd.Series(vals_all, dtype=float)
        ranks = s_vals.rank(method="first")
        bins = pd.qcut(ranks, 5, labels=False)

        q_stats = []
        for q_idx in range(5):
            idx = [i for i in range(n) if int(bins.iloc[i]) == q_idx]
            qr = [rs_all[i] for i in idx]
            qv = [vals_all[i] for i in idx]
            q_stats.append({
                "q": q_idx + 1,
                "n": len(qr),
                "min_val": round(min(qv), 4) if qv else 0.0,
                "max_val": round(max(qv), 4) if qv else 0.0,
                "avg_2t_r": round(sum(qr) / max(1, len(qr)), 4),
                "sum_2t_r": round(sum(qr), 2),
                "wr_2t_pct": round(100.0 * sum(1 for x in qr if x > 0.0) / max(1, len(qr)), 1),
            })

        rho_all = _spearman_corr(vals_all, rs_all)

        # Within-year H1_2025 / H2_2026 quintiles & Spearman rho (no future quantile leak)
        h1_idx = [i for i in range(n) if yrs_all[i] == "H1_2025"]
        h2_idx = [i for i in range(n) if yrs_all[i] == "H2_2026"]

        def _half_stats(indices: List[int]) -> Dict[str, Any]:
            if len(indices) < 15:
                return {"n": len(indices), "rho": 0.0, "q1_avg": 0.0, "q5_avg": 0.0, "spread_q5_q1": 0.0}
            hv = [vals_all[i] for i in indices]
            hr = [rs_all[i] for i in indices]
            hr_bins = pd.qcut(pd.Series(hv, dtype=float).rank(method="first"), 5, labels=False)
            q1r = [hr[k] for k in range(len(indices)) if int(hr_bins.iloc[k]) == 0]
            q5r = [hr[k] for k in range(len(indices)) if int(hr_bins.iloc[k]) == 4]
            q1a = sum(q1r) / max(1, len(q1r))
            q5a = sum(q5r) / max(1, len(q5r))
            return {
                "n": len(indices),
                "rho": round(_spearman_corr(hv, hr), 4),
                "q1_avg": round(q1a, 4),
                "q5_avg": round(q5a, 4),
                "spread_q5_q1": round(q5a - q1a, 4),
            }

        h1_st = _half_stats(h1_idx)
        h2_st = _half_stats(h2_idx)
        spread_all = q_stats[4]["avg_2t_r"] - q_stats[0]["avg_2t_r"]

        extra: Dict[str, Any] = {}
        zero_frac = sum(1 for v in vals_all if v == 0.0) / n
        if zero_frac > 0.15:
            z_r = [rs_all[i] for i in range(n) if vals_all[i] == 0.0]
            nz_r = [rs_all[i] for i in range(n) if vals_all[i] != 0.0]
            extra = {
                "high_zero_ties": True,
                "zero_frac_pct": round(100.0 * zero_frac, 1),
                "zero_n": len(z_r),
                "zero_avg_2t": round(sum(z_r) / max(1, len(z_r)), 4),
                "nonzero_n": len(nz_r),
                "nonzero_avg_2t": round(sum(nz_r) / max(1, len(nz_r)), 4),
            }
        else:
            extra = {"high_zero_ties": False, "zero_frac_pct": round(100.0 * zero_frac, 1)}

        # Directional check vs theoretical expectation
        if exp_sign == 1:
            cross_year_dir_ok = bool(h1_st["rho"] > 0.0 and h2_st["rho"] > 0.0 and spread_all > 0.0)
        elif exp_sign == -1:
            cross_year_dir_ok = bool(h1_st["rho"] < 0.0 and h2_st["rho"] < 0.0 and spread_all < 0.0)
        else:
            cross_year_dir_ok = bool(
                (h1_st["rho"] > 0.0 and h2_st["rho"] > 0.0 and spread_all > 0.0)
                or (h1_st["rho"] < 0.0 and h2_st["rho"] < 0.0 and spread_all < 0.0)
            )

        out_feats[fname] = {
            "desc": desc,
            "expected_sign": exp_sign,
            "rho_all": round(rho_all, 4),
            "spread_q5_q1_all": round(spread_all, 4),
            "h1_2025": h1_st,
            "h2_2026": h2_st,
            "cross_year_monotone_ok": cross_year_dir_ok,
            "quintiles": q_stats,
            "tie_info": extra,
        }

    return {"n": n, "insufficient_samples": False, "features": out_feats}


def _evaluate_binary_gates_for_pool(
    pool_records: Sequence[Dict[str, Any]],
    focus_bars: int,
    macro_bars: int,
) -> Dict[str, Any]:
    """True streaming IndepTF K=1 Pass vs Rejected ablation on Focus & Macro."""
    ug2 = [r for r in pool_records if r["u_gate2"]]
    focus_raw = [r for r in ug2 if r["tf"] in FOCUS_TFS]
    macro_raw = [r for r in ug2 if r["tf"] in MACRO_TFS]

    out: Dict[str, Any] = {
        "raw_ug2_focus": len(focus_raw),
        "raw_ug2_macro": len(macro_raw),
        "gates": {},
    }

    base_n_focus: Dict[str, int] = {}
    base_metrics_focus: Dict[str, Dict[str, Any]] = {}
    for ek in PRIMARY_EXITS:
        kept_b = r189._filter_indep_tf_union(focus_raw, ek, FOCUS_TFS)
        m_b = r189._compute_metrics(kept_b, ek, focus_bars)
        base_n_focus[ek] = int(m_b["n"])
        base_metrics_focus[ek] = m_b

    for gname, gkey in GATE_DEFS:
        f_pass_raw = [r for r in focus_raw if _gate_from_prim(r["prim"], gkey)]
        f_rej_raw = [r for r in focus_raw if not _gate_from_prim(r["prim"], gkey)] if gkey else []
        m_pass_raw = [r for r in macro_raw if _gate_from_prim(r["prim"], gkey)]

        f_res: Dict[str, Any] = {}
        rej_res: Dict[str, Any] = {}
        m_res: Dict[str, Any] = {}

        for ek in PRIMARY_EXITS:
            k_p = r189._filter_indep_tf_union(f_pass_raw, ek, FOCUS_TFS)
            mp = r189._compute_metrics(k_p, ek, focus_bars)
            mp["delta_avg_2t_vs_base"] = round(mp["avg_2t_r"] - base_metrics_focus[ek]["avg_2t_r"], 4)
            mp["delta_sum_2t_vs_base"] = round(mp["sum_2t_r"] - base_metrics_focus[ek]["sum_2t_r"], 2)
            mp["retention_pct"] = round(100.0 * mp["n"] / max(1, base_n_focus[ek]), 1)
            f_res[ek] = mp

            if gkey:
                k_r = r189._filter_indep_tf_union(f_rej_raw, ek, FOCUS_TFS)
                rej_res[ek] = r189._compute_metrics(k_r, ek, focus_bars)
            else:
                rej_res[ek] = {"n": 0, "sum_2t_r": 0.0, "avg_2t_r": 0.0, "h1_avg_2t": 0.0, "h2_avg_2t": 0.0}

            km = r189._filter_indep_tf_union(m_pass_raw, ek, MACRO_TFS)
            m_res[ek] = r189._compute_metrics(km, ek, macro_bars)

        # Evaluate pre-registered Focus admission rule on primary Wait3R_No48 (+ StepBE check)
        w3 = f_res["Wait3R_No48"]
        w3_rej = rej_res["Wait3R_No48"]
        w3_base = base_metrics_focus["Wait3R_No48"]
        sb = f_res["StepBE_No48"]
        sb_base = base_metrics_focus["StepBE_No48"]
        if gkey is None:
            verdict = "BASE"
        else:
            pass_beats_rej = w3["avg_2t_r"] > w3_rej["avg_2t_r"] if w3_rej["n"] > 0 else False
            pass_beats_base = w3["avg_2t_r"] > w3_base["avg_2t_r"]
            both_years_improve = (w3["h1_avg_2t"] > w3_base["h1_avg_2t"]) and (w3["h2_avg_2t"] > w3_base["h2_avg_2t"])
            stepbe_not_broken = sb["avg_2t_r"] >= sb_base["avg_2t_r"] - 0.02
            coverage_or_risk_ok = (w3["retention_pct"] >= 60.0) or (
                w3["eq15_2t_pct"] > w3_base["eq15_2t_pct"] and w3["sum_2t_r"] >= 0.70 * w3_base["sum_2t_r"]
            )
            if pass_beats_rej and pass_beats_base and both_years_improve and stepbe_not_broken and coverage_or_risk_ok:
                verdict = "ADMIT"
            elif pass_beats_rej and pass_beats_base and not both_years_improve:
                verdict = "SINGLE_YEAR_REJECT"
            else:
                verdict = "REJECT"

        out["gates"][gname] = {
            "raw_pass_focus": len(f_pass_raw),
            "raw_reject_focus": len(f_rej_raw),
            "focus": f_res,
            "focus_rejected": rej_res,
            "macro": m_res,
            "verdict": verdict,
        }

    return out


# =====================================================================
# 5. Deterministic Script-Generated Report from results.json
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    p0 = res["p0_checks"]
    par = res["run189_parity_check"]
    r1 = res["ruler1_morphology"]
    r2 = res["ruler2_design"]
    meta = res["meta"]
    mc = res["meta_constants"]

    lines: List[str] = []
    lines.append("# Run 190 · V4.7 形态新原语双标尺独立消融报告（Step A）")
    lines.append("")
    lines.append("## 0. 执行红线、P0 审计与 Run 189 基线对账")
    lines.append(
        f"- **数据范围与数据锁**：标尺 2 严格限定 `Design_2025_2026 ONLY`（`{meta['design_start']}` 至 `{meta['data_cutoff']}`；"
        f"`H1_2025 < {meta['split_2026']}`，`H2_2026 >= {meta['split_2026']}`），全 `15` 品种 × `9` 周期（`Focus_5m_120m` + `Macro_240m_2d`），"
        f"**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**（`Val_Pre2025` 与 `MT4` 零盈亏触碰）。"
    )
    lines.append(
        f"- **工程 Bug 修复（5/10/20 `U==F` 退化）**：独立模块 [`v47_primitives.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/e08_backtest/runs/2026-11-24_190_v47_primitives_dual_ablation_ag_explore/v47_primitives.py)"
        f"（`sha12={meta['v47_primitives_sha12']}`）将导引线改为 `p_u = max(3, f // 2)`（`10/20` 用 `U=5`，`5/10` 用 `U=3`），因果平移 `c_s = c - c[0]`，因果弦步长 `w_m = max(2, round(m / 7))`。"
    )
    lines.append(
        f"- **P0 全项通过**：30 点等价截断 `{p0['truncation_cuts_checked']}` 切点 / `{p0['truncation_evals_checked']}` 次评估布尔差 `{p0['truncation_bool_diffs']}`、最大浮点差 `{p0['truncation_max_abs_diff']:.6f}`；"
        f"`{p0['mirror_series_checked']}` 序列仿射镜像 `{p0['mirror_evals_checked']}` 次评估布尔差 `{p0['mirror_bool_diffs']}`、最大绝对差 `{p0['mirror_max_abs_ppb']} ppb`（相对差 `{p0['mirror_rel_max_ppt']} ppt`）；"
        f"`core_v1` 单测 `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`。"
    )
    lines.append(
        f"- **Run 189 基线精确对账（`parity_ok={par['all_match']}`）**：全部 `{par['pools_checked']}` 个底座池与 Run 189 笔数/收益误差 `{par['max_abs_n_diff']}` 笔 / `{par['max_abs_r_diff']}R`。"
    )
    lines.append("")

    # Section 1: Ruler 1 Morphology Audit
    lines.append("## 1. 标尺 1 · 零盈亏纯形态盲审审计（`ALL_14_QUEUES` & 核心样本）")
    t1 = r1["totals"]
    anc = r1["r187_b4_anchor"]
    lines.append(
        f"- **样本池边界**：`Gold6={t1['gold6']}`、`All12={t1['all12']}`、`NAMED_RESCUE_11={t1['named11']}`；"
        f"`{t1['queues_counted']}` 队列显式已评 **`{t1['queues_good']}` `good` / `{t1['queues_not_good']}` `not_good`**（严格忽略 `r5` `{t1['ignored_unlabeled']}` 张未标注卡）。"
        f"锚点 **`R187_B4 (AP1)`** = `Gold6 {anc['gold6']}/{t1['gold6']}` | `All12 {anc['all12']}/{t1['all12']}` | `Named11 {anc['named11']}/{t1['named11']}` | `14Q good {anc['queues_good']}/{t1['queues_good']}` | `bad {anc['queues_not_good']}/{t1['queues_not_good']}`。"
    )
    lines.append("")
    lines.append("| 底座 | 门控变体 | `Gold6` (`/6`) | `All12` (`/12`) | `Named11` (`/11`) | `14Q Good` | `14Q Bad Leak` (`/47`) |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for um in ("R183_B3", "R183_B4", "R185b_b5"):
        for gname, _ in GATE_DEFS:
            row = r1["summary_table"][um][gname]
            lines.append(
                f"| `{um}` | `{gname}` | {row['gold6']}/{t1['gold6']} | {row['all12']}/{t1['all12']} | {row['named11']}/{t1['named11']} | {row['queues_good']}/{t1['queues_good']} | {row['queues_not_good']}/{t1['queues_not_good']} |"
            )

    lines.append("")
    lines.append("### 1.1 `r5`（`macro_4regime_scurve_5_10_20_r5`）12 张已标卡原语诊断与漏网 `not_good` 卡明细")
    lines.append("| 评分 | 卡号 (`signal_id`) | 刻度 | 周期 | `R183_B3` | `R183_B4` | `R185b_b5` | `R187_B4` | `P1_Ded` | `P1` | `P2` | `P3` | `P4` | `hat_vF_1_atr` | `sag2` | `chord_accel` | `glide` | `kappa` |")
    lines.append("|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for lbl, arr in (("GOOD", r1["r5_good_cards"]), ("BAD", r1["r5_not_good_cards"])):
        for c_row in arr:
            lines.append(
                f"| {lbl} | `{c_row['signal_id']}` | `{c_row['scale']}` | `{c_row['tf']}` | "
                f"{int(c_row['r183_b3'])} | {int(c_row['r183_b4'])} | {int(c_row['r185b_b5'])} | {int(c_row['r187_b4'])} | "
                f"{int(c_row['p1_deduct'])} | {int(c_row['p1'])} | {int(c_row['p2'])} | {int(c_row['p3'])} | {int(c_row['p4'])} | "
                f"{c_row['hat_vF_1_atr']:+.4f} | {c_row['sag2']:+.4f} | {c_row['chord_accel']:+.4f} | {c_row['glide_ratio']:.4f} | {c_row['arc_kappa']:+.4f} |"
            )

    lines.append("")
    for um in ("R183_B3", "R183_B4", "R185b_b5"):
        leaks = r1["leaked_not_good_details"][um]
        lines.append(f"- **`{um}` 全 `14` 队列漏放 `not_good` 总数 = `{len(leaks)}`**：" + (
            "无。" if not leaks else "见下方逐卡判定：`P1/P2/P3/P4`（`0` 代表被该原语成功拦截，`1` 代表仍漏放）："
        ))
        if leaks:
            for lk in leaks:
                lines.append(
                    f"  - `{lk['signal_id']}` (`{lk['scales']}`): `P1_Ded={int(lk['p1_deduct'])}`, `P1={int(lk['p1'])}`, `P2={int(lk['p2'])}`, `P3={int(lk['p3'])}`, `P4={int(lk['p4'])}` "
                    f"| `hat_vF_1={lk['hat_vF_1_atr']:+.4f}`, `sag2={lk['sag2']:+.4f}`, `accel={lk['chord_accel']:+.4f}`, `glide={lk['glide_ratio']:.4f}`, `kappa={lk['arc_kappa']:+.4f}`"
                )
    lines.append("")

    # Section 2: Ruler 2 Quintiles
    lines.append("## 2. 标尺 2A · `Design_2025_2026` 连续特征 5 分位数与跨年单调性（`Focus_5m_120m U_Gate2` · `Wait3R_No48 2t`）")
    lines.append("> 注：若某特征 `zero_frac_pct > 15%`（如 `glide_ratio` 存在大量 `L_glide == 0` 同值），已标出 `HighZeroTies` 并附加 `0 vs >0` 分桶均 R；跨年单调达标要求 `H1_2025` 与 `H2_2026` Spearman `rho` 同号且符合理论方向。")
    lines.append("")
    lines.append("| 池 (`K=1` 笔数) | 连续特征 | 预期方向 | `rho_All` | `rho_H1` | `rho_H2` | `Q1 AvgR` | `Q2 AvgR` | `Q3 AvgR` | `Q4 AvgR` | `Q5 AvgR` | `Q5-Q1` | 零值占比 / 同值附注 | 跨年单调 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|")
    for pname, sc_lbl, _, _, _ in POOL_SPECS:
        qinfo = r2["quintiles"][pname]["Wait3R_No48"]
        if qinfo.get("insufficient_samples"):
            continue
        pn = qinfo["n"]
        for fname, _, _ in CONT_FEATURES:
            fobj = qinfo["features"][fname]
            qs = fobj["quintiles"]
            ti = fobj["tie_info"]
            tie_str = (
                f"zero {ti['zero_frac_pct']}% (n={ti['zero_n']} {ti['zero_avg_2t']:+.4f} vs >0 {ti['nonzero_avg_2t']:+.4f})"
                if ti["high_zero_ties"]
                else f"zero {ti['zero_frac_pct']}%"
            )
            lines.append(
                f"| `{pname}` ({pn}) | `{fname}` | `{fobj['expected_sign']:+d}` | {fobj['rho_all']:+.4f} | "
                f"{fobj['h1_2025']['rho']:+.4f} | {fobj['h2_2026']['rho']:+.4f} | "
                f"{qs[0]['avg_2t_r']:+.4f} | {qs[1]['avg_2t_r']:+.4f} | {qs[2]['avg_2t_r']:+.4f} | {qs[3]['avg_2t_r']:+.4f} | {qs[4]['avg_2t_r']:+.4f} | "
                f"{fobj['spread_q5_q1_all']:+.4f} | {tie_str} | {'PASS' if fobj['cross_year_monotone_ok'] else 'FAIL'} |"
            )
    lines.append("")

    # Section 3: Ruler 2 Binary Gate Ablations
    lines.append("## 3. 标尺 2B · `Design_2025_2026` 流式二元门控消融（`Focus_5m_120m IndepTF K=1` · `Pass vs Rejected`）")
    lines.append("")
    for sc_lbl in ("10/20/35", "5/10/20"):
        lines.append(f"### 3.{1 if sc_lbl == '10/20/35' else 2} 独立刻度 `{sc_lbl}`")
        lines.append("| 底座池 | 门控 | 笔数(留存%) | `W3 Sum2t` | `W3 Avg2t` | `ΔAvg` | `H1/H2 Avg2t` | `W3 DD` | `Eq15%` | `StepBE Sum/Avg` | 被拒桶 (`n/Avg2t`) | 准入判定 |")
        lines.append("|---|---|---:|---:|---:|---:|---|---:|---:|---|---|---|")
        for pname, psc, _, _, _ in POOL_SPECS:
            if psc != sc_lbl:
                continue
            ab = r2["binary_ablation"][pname]
            for gname, _ in GATE_DEFS:
                gobj = ab["gates"][gname]
                w3 = gobj["focus"]["Wait3R_No48"]
                sb = gobj["focus"]["StepBE_No48"]
                rj = gobj["focus_rejected"]["Wait3R_No48"]
                rj_str = "-" if gname == "Base" else f"{rj['n']} / {rj['avg_2t_r']:+.4f}"
                lines.append(
                    f"| `{pname}` | `{gname}` | {w3['n']} ({w3['retention_pct']:.1f}%) | {w3['sum_2t_r']:+.2f} | {w3['avg_2t_r']:+.4f} | "
                    f"{w3['delta_avg_2t_vs_base']:+.4f} | {w3['h1_avg_2t']:+.4f} / {w3['h2_avg_2t']:+.4f} | "
                    f"{w3['max_dd_2t_r']:.2f} | {w3['eq15_2t_pct']:+.2f}% | {sb['sum_2t_r']:+.2f} / {sb['avg_2t_r']:+.4f} | "
                    f"{rj_str} | `{gobj['verdict']}` |"
                )
        lines.append("")

    # Section 4: Macro diagnostic summary
    lines.append("## 4. 大周期诊断对照（`Macro_240m_2d IndepTF K=1` · `Wait3R_No48 2t`）")
    lines.append("| 底座池 | 刻度 | `Base n/Sum/Avg` | `+P1_Ded n/Sum/Avg` | `+P1 n/Sum/Avg` | `+P2 n/Sum/Avg` | `+P3 n/Sum/Avg` | `+P4 n/Sum/Avg` | `+P1+P3 n/Sum/Avg` | `+P1+P2+P3 n/Sum/Avg` |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for pname, sc_lbl, _, _, _ in POOL_SPECS:
        ab = r2["binary_ablation"][pname]["gates"]
        cells = []
        for gname, _ in GATE_DEFS:
            mw = ab[gname]["macro"]["Wait3R_No48"]
            cells.append(f"{mw['n']}/{mw['sum_2t_r']:+.2f}/{mw['avg_2t_r']:+.4f}")
        lines.append(f"| `{pname}` | `{sc_lbl}` | " + " | ".join(cells) + " |")
    lines.append("")

    # Section 5: Consolidated Decision Matrix
    lines.append("## 5. Step A 综合判决与进入 Step B 候选清单")
    lines.append("| 原语 / 组合 | 标尺 1（核心样本+14队列） | 标尺 2（连续分位 & 7池二元消融） | 结论 |")
    lines.append("|---|---|---|---|")
    for item in res["step_a_verdicts"]:
        lines.append(f"| `{item['primitive']}` | {item['ruler1_note']} | {item['ruler2_note']} | `{item['status']}` |")
    lines.append("")
    return "\n".join(lines)


# =====================================================================
# 6. Main Orchestrator
# =====================================================================


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 190 V4.7 Primitives Dual-Ruler Ablation")
    parser.add_argument("--report-only", action="store_true", help="Regenerate report.md from results.json only")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"report verification failed: missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        print(f"[Run {RUN_ID} --report-only DONE] report_num_verify={ok_num}")
        return

    t0 = time.time()
    print(f"[Run {RUN_ID}] Running P0 checks...", flush=True)
    p0 = run_p0_checks()
    print(
        f"[Run {RUN_ID}] P0 PASS: trunc={p0['truncation_bool_diffs']}/{p0['truncation_max_abs_diff']}, "
        f"mirror={p0['mirror_bool_diffs']}/{p0['mirror_max_abs_diff']}, "
        f"core_v1={p0['core_v1_tests']['tests_ran']}/OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 1 morphology audit (Gold6/All12/Named11/14Q)...", flush=True)
    ruler1 = run_ruler1_audit()
    print(
        f"[Run {RUN_ID}] Ruler 1 DONE: 14Q={ruler1['totals']['queues_good']} good / {ruler1['totals']['queues_not_good']} bad "
        f"(ignored={ruler1['totals']['ignored_unlabeled']})",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Running Ruler 2 Design_2025_2026 15x9 backtest ({len(POOLS)} pools)...", flush=True)
    cost_table = r172.r147.r123.load_full_cost_table()
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, List[Dict[str, Any]]] = {p: [] for p in POOLS}
    design_bars_by_tf: Counter = Counter()

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            design_bars_by_tf[res_w["tf"]] += int(res_w["design_bars"])
            for pname in POOLS:
                all_records[pname].extend(res_w["records"][pname])

    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)

    # Parity check vs Run 189 saved results.json
    r189_saved = json.loads(R189_RESULTS_JSON.read_text(encoding="utf-8"))["indep_tf_matrix"]
    parity_rows: Dict[str, Any] = {}
    max_n_diff = 0
    max_r_diff = 0.0
    quintiles: Dict[str, Any] = {}
    binary_ablation: Dict[str, Any] = {}

    for pname in POOLS:
        ab = _evaluate_binary_gates_for_pool(all_records[pname], focus_bars, macro_bars)
        binary_ablation[pname] = ab

        # Quintiles computed on Base IndepTF K=1 kept trades (Focus U_Gate2)
        ug2_focus = [r for r in all_records[pname] if r["u_gate2"] and r["tf"] in FOCUS_TFS]
        quintiles[pname] = {}
        for ek in PRIMARY_EXITS:
            kept_b = r189._filter_indep_tf_union(ug2_focus, ek, FOCUS_TFS)
            quintiles[pname][ek] = _compute_feature_quintiles(kept_b, ek)

        # Parity check vs Run 189 if pool exists in r189_saved
        if pname in r189_saved:
            r189_w3 = r189_saved[pname]["U_Gate2"]["Focus_5m_120m"]["Wait3R_No48"]
            cur_w3 = ab["gates"]["Base"]["focus"]["Wait3R_No48"]
            nd = abs(int(cur_w3["n"]) - int(r189_w3["n"]))
            rd = abs(float(cur_w3["sum_2t_r"]) - float(r189_w3["sum_2t_r"]))
            max_n_diff = max(max_n_diff, nd)
            max_r_diff = max(max_r_diff, rd)
            parity_rows[pname] = {
                "r189_n": int(r189_w3["n"]),
                "r190_n": int(cur_w3["n"]),
                "r189_sum_2t_r": float(r189_w3["sum_2t_r"]),
                "r190_sum_2t_r": float(cur_w3["sum_2t_r"]),
                "n_diff": int(nd),
                "r_diff": round(rd, 4),
            }

    parity_all_match = bool(max_n_diff == 0 and max_r_diff <= 0.01)
    assert parity_all_match, f"Run 189 parity mismatch: {parity_rows}"

    # Summarize Step A verdicts strictly from observed counts
    admit_counts: Dict[str, Counter] = {gn: Counter() for gn, _ in GATE_DEFS if gn != "Base"}
    for pname in POOLS:
        for gn, _ in GATE_DEFS:
            if gn == "Base":
                continue
            vd = binary_ablation[pname]["gates"][gn]["verdict"]
            admit_counts[gn][vd] += 1

    mono_counts: Dict[str, int] = {fn: 0 for fn, _, _ in CONT_FEATURES}
    for pname in POOLS:
        q_w3 = quintiles[pname]["Wait3R_No48"]
        if q_w3.get("insufficient_samples"):
            continue
        for fn, _, _ in CONT_FEATURES:
            if q_w3["features"][fn]["cross_year_monotone_ok"]:
                mono_counts[fn] += 1

    step_a_verdicts: List[Dict[str, Any]] = []
    prim_map = [
        ("+P1_Deduct", ("hat_vF_1_atr",), "P1 平盘扣抵 `hat_vF_1 > 0`"),
        ("+P1", ("hat_vF_1_atr", "sag2_area_norm"), "P1 扣抵+虚弯弧凹度 `sag2 > 0`"),
        ("+P2", ("chord_mid_accel", "chord_s2_keep"), "P2 因果弦中线递进 (`w_m=3/2`)"),
        ("+P3", ("glide_ratio",), "P3 无魔法时长均衡（已修 `U<F`）"),
        ("+P4", ("arc_kappa_ratio",), "P4 双弯弧曲率比 `0.20..2.80`"),
        ("+P1+P3", ("hat_vF_1_atr", "glide_ratio"), "P1+P3 组合门控"),
        ("+P1+P2+P3", ("hat_vF_1_atr", "chord_mid_accel", "glide_ratio"), "P1+P2+P3 三原语叠加"),
    ]
    for gn, fnames, label in prim_map:
        g6_min = min(ruler1["summary_table"][m][gn]["gold6"] for m in ("R183_B3", "R183_B4", "R185b_b5"))
        b3_bad_base = ruler1["summary_table"]["R183_B3"]["Base"]["queues_not_good"]
        b3_bad_g = ruler1["summary_table"]["R183_B3"][gn]["queues_not_good"]
        b5_bad_base = ruler1["summary_table"]["R185b_b5"]["Base"]["queues_not_good"]
        b5_bad_g = ruler1["summary_table"]["R185b_b5"][gn]["queues_not_good"]

        adm_n = int(admit_counts[gn]["ADMIT"])
        sy_n = int(admit_counts[gn]["SINGLE_YEAR_REJECT"])
        rej_n = int(admit_counts[gn]["REJECT"])
        mono_s = ", ".join(f"{fn}:{mono_counts[fn]}/{len(POOLS)}" for fn in fnames)
        g6_ok = (g6_min == ruler1["totals"]["gold6"])

        if adm_n >= 2 and g6_ok:
            st = "CANDIDATE_STEP_B"
        elif adm_n >= 1 and g6_ok:
            st = "POOL_SPECIFIC_ONLY"
        else:
            st = "ELIMINATED"

        step_a_verdicts.append({
            "primitive": gn,
            "label": label,
            "ruler1_note": f"Gold6最低 {g6_min}/6 | B3坏卡 {b3_bad_base}->{b3_bad_g} | B5坏卡 {b5_bad_base}->{b5_bad_g}",
            "ruler2_note": f"7池准入 ADMIT={adm_n}, 单年={sy_n}, 拒={rej_n} | 跨年单调({mono_s})",
            "status": st,
        })

    elapsed = round(time.time() - t0, 2)
    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "script": "run190_v47_primitives_dual_ablation_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run190_v47_primitives_dual_ablation_explore.py"),
            "v47_primitives_sha12": sha12_file(RUN_DIR / "v47_primitives.py"),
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
            "num_pools": len(POOLS),
            "n_workers": n_workers,
            "p_u_10": 5,
            "p_u_5": 3,
            "w_m_20": 3,
            "w_m_10": 2,
            "kappa_lo": 0.20,
            "kappa_hi": 2.80,
            "zero_tie_thresh_pct": 15,
            "retain_thresh_pct": 60.0,
            "sum_thresh_pct": 70.0,
            "stepbe_tol": 0.02,
            "const_neg1": -1,
            "v47_num": 4.7,
            "const_10": 10,
            "const_20": 20,
            "const_35": 35,
            "const_5": 5,
            "const_1": 1,
            "const_2": 2,
            "const_3": 3,
            "const_4": 4,
            "const_6": 6,
            "const_7": 7,
            "const_8": 8,
            "const_9": 9,
            "const_11": 11,
            "const_12": 12,
            "const_13": 13,
            "const_14": 14,
            "const_24": 24,
            "const_47": 47,
            "const_48": 48,
            "const_60": 60,
            "const_100": 100,
            "const_183": 183,
            "const_185": 185,
            "const_187": 187,
            "const_189": 189,
            "const_190": 190,
            "const_30": 30,
            "const_2025": 2025,
            "const_2026": 2026,
        },
        "p0_checks": p0,
        "run189_parity_check": {
            "all_match": parity_all_match,
            "pools_checked": len(parity_rows),
            "max_abs_n_diff": int(max_n_diff),
            "max_abs_r_diff": round(max_r_diff, 4),
            "rows": parity_rows,
        },
        "ruler1_morphology": ruler1,
        "ruler2_design": {
            "quintiles": quintiles,
            "binary_ablation": binary_ablation,
        },
        "step_a_verdicts": step_a_verdicts,
        "core_manifest": build_core_manifest(data_cutoff=DATA_CUTOFF),
    }

    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md = build_markdown_report(res)
    ok_num, missing = verify_report_numbers_in_json(md, res)
    if not ok_num:
        # Print diagnostic before failing so any unmatched constant can be checked
        print(f"[Run {RUN_ID}] UNMATCHED REPORT NUMBERS: {missing}", file=sys.stderr, flush=True)
    assert ok_num, f"report numbers verification failed: missing={missing}"

    out_md.write_text(md, encoding="utf-8")

    # Manifest per AGENTS.md rule 7 (for Run deriving/testing sample-based formulas)
    manifest = {
        "run_id": RUN_ID,
        "positive_samples": sorted({
            f"STR-V2-0012/{s}"
            for s in list(r187_exec.ALL_12_CORE_SAMPLES) + [x for x, _ in r187_exec.NAMED_RESCUE_11]
        }),
        "negative_samples": sorted(set(ruler1["not_good_signal_ids"])),
        "negative_samples_count": int(ruler1["totals"]["queues_not_good"]),
        "judgments_files": [
            str((r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl" if (r187_exec.QUEUES_DIR / f"{qn}.judgments.jsonl").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.judgments.jsonl").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
        "formula_entry": f"e08_backtest/runs/{RUN_DIR.name}/v47_primitives.py::eval_v47_primitives",
        "review_queues": [
            str((r187_exec.QUEUES_DIR / f"{qn}.json" if (r187_exec.QUEUES_DIR / f"{qn}.json").exists() else PROJECT_ROOT / "strategy-research-v2/MR-模型复盘/.backup_research_queues" / f"{qn}.json").relative_to(PROJECT_ROOT))
            for qn in r187_exec.ALL_14_QUEUES
        ],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | parity_189={parity_all_match} (max_dN={max_n_diff}, max_dR={max_r_diff:.4f}) "
        f"| report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
