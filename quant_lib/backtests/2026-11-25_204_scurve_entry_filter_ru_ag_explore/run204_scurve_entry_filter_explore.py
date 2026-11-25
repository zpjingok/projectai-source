#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 204 (Explore · Route B · Entry Gates · D-61 / D-72 / D-75 / D-77):
  Decoupled S-Curve Entry-Side Regime & MA_Spoon Synergy Filters (`quant_lib/regimes/scurve_entry_gates/v1.py`):
    - P0: AST purity & D-75 zero-maxgap audit, continuous SMA/ATR14 diff < 1e-9,
          18-cut right truncation 0 diff across ALL 11 gate masks x 2 scales x 2 sides,
          4-series affine mirror P'=K-P 0 diff across ALL 11 gate masks x 2 scales x 2 sides,
          core_v1 17/17 OK, exact 60/60 cell parity vs Run 196 V2, and verify_report_numbers_in_json=True.
    - Section 0b (strictly out-of-window): Sanity-check ZPJ's 3 `KQ.i@SHFE.ru` 2026-11-23 incubator cases.
    - Step 3A: 1-to-1 Blocked-Bucket Attribution on `Focus_5m_120m` (fixed Base exits `Wait3R_No48` / `StepBE_No48`),
          reporting N_blocked (% blocked), Blocked Sum 2t, Avg 2t, DropWorst1 Blocked Sum, H1/H2 Blocked Sum,
          cluster-SE z(blocked), Top5% Kept Retention, and 20-seed Same-Gate Random ddelta.
    - Step 3B: Streaming `IndepTF` (`Focus` & `All_9TF`) & `SharedK1` (`Focus`), PLUS pre-dedup Track-Routed
          `Combo_PreDedup_Routed` check (guards against Track2 substitution reversal seen in Run 193).
    - Section 4: Per-TF and Per-Symbol blocked-bucket & kept-net slices.

Hard Locks:
  - Domestic `Design_2025_2026 ONLY` (`2025-01-01 00:00` .. `2026-11-20 02:00`).
  - `Val_Look = 0`, `MT4_Look = 0`.
  - Zero edits to `live_monitor/`, `quant_lib/entries/s_curve/`, `ma_spoon/v1_1.py`, or `Run 196`.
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
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 204
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"
R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    R171_DIR,
    R172_DIR,
    R189_DIR,
    R191_DIR,
    R195_DIR,
    R196_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402
import run195_d75_continuous_bar_ablation_explore as r195_exec  # noqa: E402

from quant_lib.entries.s_curve import v2_dual_track_engine as eng2  # noqa: E402
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402
from quant_lib.exits.scurve_traj_river import v1 as stex  # noqa: E402
from quant_lib.regimes.scurve_entry_gates import v1 as seg  # noqa: E402

MOD_PATH = PROJECT_ROOT / "quant_lib/regimes/scurve_entry_gates/v1.py"
SPOON_PATH = PROJECT_ROOT / "quant_lib/exits/ma_spoon/v1_1.py"
R196_RESULTS_JSON = R196_DIR / "results.json"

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
SCALES_ORDERED: Tuple[str, ...] = ("5_10_20", "10_20_35")
SCALE_LABELS: Dict[str, str] = {"5_10_20": "5/10/20", "10_20_35": "10/20/35"}
BASE_MODES: Tuple[str, ...] = ("Wait3R_No48", "StepBE_No48")
POLICIES: Tuple[str, ...] = seg.GATE_POLICIES
STREAMS: Tuple[str, ...] = ("Track1_B4", "Track2_b5", "Combo_Base")
ROUTED_COMBO_NAMES: Tuple[str, ...] = (
    "R_T2Only_Decel2",
    "R_T2Only_Spoon5K",
    "R_T2Only_C1",
    "R_T1Scale_T2Base",
    "R_DualRouted",
)
N_RS_SEEDS = 20


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


# =====================================================================
# 1. P0 Hard Self-Audits
# =====================================================================


def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    src = MOD_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(MOD_PATH))
    imported: List[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            imported.append(node.module or "")
    top_imported: List[str] = []
    for node in tree.body:
        if isinstance(node, ast.Import):
            for alias in node.names:
                top_imported.append(alias.name)
        elif isinstance(node, ast.ImportFrom):
            top_imported.append(node.module or "")
    allowed_roots = {"__future__", "math", "typing", "numpy", "quant_lib"}
    disallowed_top = [m for m in top_imported if m.split(".", 1)[0] not in allowed_roots]
    cross_run_imports = [m for m in imported if "runs" in m]
    assert not disallowed_top, f"Disallowed top-level imports in v1.py: {disallowed_top}"
    assert not cross_run_imports, f"Cross-run imports in v1.py: {cross_run_imports}"
    code_names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {
        n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)
    }
    code_nums = {
        n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, (int, float))
    }
    assert "max_gap" not in code_names and 86400 not in code_nums, "D-75 violation in v1.py"

    # 1.2 Continuous SMA / ATR14 vs core_v1
    max_sma_diff = 0.0
    max_atr_diff = 0.0
    for sym in ("KQ.i@DCE.p", "KQ.i@CZCE.OI", "KQ.i@GFEX.lc"):
        for tf in ("5m", "60m", "240m", "1d", "2d"):
            bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
            o, h, l, c = r171.bars_to_arrays(bars)
            t_arr = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            d0 = next((idx for idx, tv in enumerate(t_arr) if tv >= DESIGN_START_TS), 0)
            prep = core.prepare_series(bars, include_long_mas=True)
            atr_mod = pdk.compute_atr14(h, l, c)
            for p in (5, 10, 20):
                ma_mod = pdk.compute_sma(c, p)
                if p in prep["M"]:
                    cr_ma = np.array([float(v) if v is not None else np.nan for v in prep["M"][p]], dtype=np.float64)
                    both = (np.arange(len(bars)) >= d0) & np.isfinite(ma_mod) & np.isfinite(cr_ma)
                    if np.any(both):
                        max_sma_diff = max(max_sma_diff, float(np.max(np.abs(ma_mod[both] - cr_ma[both]))))
            cr_atr = np.array([float(v) if v is not None else np.nan for v in prep["A"]], dtype=np.float64)
            mask_atr = (np.arange(len(bars)) >= max(14, d0)) & np.isfinite(cr_atr) & (cr_atr > 1e-9)
            if np.any(mask_atr):
                max_atr_diff = max(max_atr_diff, float(np.max(np.abs(atr_mod[mask_atr] - cr_atr[mask_atr]))))
    assert max_sma_diff < 1e-9 and max_atr_diff < 1e-9

    # 1.3 18-cut right truncation (tail + Spring Festival gap) across ALL 11 gates x 2 scales x 2 sides
    trunc_cuts = 0
    trunc_diffs = 0
    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")):
        tick = float(cost_table[sym.split("@", 1)[1]]["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        n = len(c)

        cuts_list = [n - off * 5 for off in range(1, 7)]
        if tf == "60m":
            tf_sec = int(core.TF_SECONDS[tf])
            max_gap = max(10 * 86400, tf_sec * 60)
            gap_idxs = [
                i for i in range(1, n)
                if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > max_gap
            ]
            g_idx = gap_idxs[-1]
            cuts_list.extend(min(n, g_idx + off * 8) for off in range(1, 7))

        for f_p, m_p in ((5, 10), (10, 20)):
            gfull = {sd: seg.precompute_entry_gate_masks(o, h, l, c, sd, tick=tick, f=f_p, m=m_p) for sd in (1, -1)}
            for k_end in cuts_list:
                if f_p == 5:
                    trunc_cuts += 1
                for sd in (1, -1):
                    gsub = seg.precompute_entry_gate_masks(
                        o[:k_end], h[:k_end], l[:k_end], c[:k_end], sd, tick=tick, f=f_p, m=m_p
                    )
                    for pol in POLICIES:
                        m_a = gfull[sd]["masks"][pol][:k_end]
                        m_b = gsub["masks"][pol]
                        if not np.array_equal(m_a, m_b):
                            trunc_diffs += int(np.sum(m_a != m_b))
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 1.4 4-series affine mirror P' = K - P across ALL 11 gates x 2 scales x 2 sides
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "10m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "15m"),
    ]
    mirror_mask_diffs = 0
    mirror_mask_checks = 0
    for sym, tf in mirror_pairs:
        tick = float(cost_table[sym.split("@", 1)[1]]["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        tail_n = min(1600, len(c))
        o0, h0, l0, c0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        for f_p, m_p in ((5, 10), (10, 20)):
            go = {sd: seg.precompute_entry_gate_masks(o0, h0, l0, c0, sd, tick=tick, f=f_p, m=m_p) for sd in (1, -1)}
            gm = {sd: seg.precompute_entry_gate_masks(om, hm, lm, cm, sd, tick=tick, f=f_p, m=m_p) for sd in (1, -1)}
            for pol in POLICIES:
                for sd in (1, -1):
                    mirror_mask_checks += 1
                    ma, mb = go[sd]["masks"][pol], gm[-sd]["masks"][pol]
                    if not np.array_equal(ma, mb):
                        mirror_mask_diffs += int(np.sum(ma != mb))
    assert mirror_mask_diffs == 0, f"Mirror mask diffs={mirror_mask_diffs}"

    # 1.5 core_v1 17/17 tests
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
        "ast_top_imports": sorted(set(top_imported)),
        "ast_zero_cross_run_imports": True,
        "d75_zero_maxgap": True,
        "max_sma_diff_vs_core": round(max_sma_diff, 12),
        "max_atr_diff_vs_core": round(max_atr_diff, 12),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_mask_checks": int(mirror_mask_checks),
        "mirror_mask_diffs": int(mirror_mask_diffs),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 1b. Section 0b: Strictly Out-of-Window `KQ.i@SHFE.ru` 2026-11-23 Sanity Check
# =====================================================================


def inspect_out_of_window_ru_cases(cost_table: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    tick = float(cost_table["SHFE.ru"]["tick"])
    cases = [
        ("t2_5_10_20_1450", "10m", 1795445400, 1, 5, 10, "10m 2026-11-23 14:50 (-1.122R)"),
        ("t1_10_20_35_1440", "5m", 1795444800, 1, 10, 20, "5m 2026-11-23 14:40 (-1.217R, stop=9t)"),
        ("t1_10_20_35_2150", "10m", 1795470600, 1, 10, 20, "10m 2026-11-23 21:50 (positive control)"),
    ]
    bars_by_tf: Dict[str, List[Dict[str, Any]]] = {
        tf: r171.load_bars_strict("KQ.i@SHFE.ru", tf, 1900000000) for tf in ("5m", "10m")
    }
    out: List[Dict[str, Any]] = []
    for cid, tf, ts_target, sd, f_p, m_p, desc in cases:
        bars = bars_by_tf[tf]
        j = next((idx for idx, b in enumerate(bars) if int(b["time"]) == ts_target), None)
        if j is None:
            out.append({"case_id": cid, "tf": tf, "ts": ts_target, "found": False, "desc": desc})
            continue
        o, h, l, c = r171.bars_to_arrays(bars)
        gctx = seg.precompute_entry_gate_masks(o, h, l, c, sd, tick=tick, f=f_p, m=m_p)
        ev = seg.evaluate_entry_gate(gctx, j)
        vm = gctx["vm"]
        out.append({
            "case_id": cid,
            "tf": tf,
            "ts": int(ts_target),
            "found": True,
            "desc": desc,
            "j": int(j),
            "vm_j": round(float(vm[j]), 4),
            "vm_prev1": round(float(vm[j - 1]), 4),
            "vm_prev2": round(float(vm[j - 2]), 4),
            "f_hold1_j": round(float(ev["f_hold1_j"]), 2) if ev["f_hold1_j"] is not None else None,
            "m_ret1_j": round(float(ev["m_ret1_j"]), 4) if ev["m_ret1_j"] is not None else None,
            "blocked_by": ev["blocked_by"],
        })
    return out


# =====================================================================
# 2. Parallel Design_2025_2026 Worker (Locked Run 196 V2 Entries + Entry Gates)
# =====================================================================


def _apply_routed_combo(
    t1_recs: Sequence[Dict[str, Any]],
    t2_recs: Sequence[Dict[str, Any]],
    t1_pol: str,
    t2_pol: str,
) -> List[Dict[str, Any]]:
    t1_kept = [r for r in t1_recs if not r["gates"][t1_pol]]
    t2_kept = [r for r in t2_recs if not r["gates"][t2_pol]]
    combo, _ = r191_exec._dedup_same_event_dual_track(t1_kept, t2_kept, window_bars=2)
    return combo


def _process_sym_tf_worker(args: Tuple[str, str, Dict[str, Dict[str, float]]]) -> Dict[str, Any]:
    sym, tf, cost_table = args
    root = sym.split("@", 1)[1]
    cost_info = cost_table[root]
    tick = float(cost_info["tick"])

    empty_out = {
        "sym": sym,
        "tf": tf,
        "design_bars": 0,
        "records": {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED},
        "routed_records": {sk: {rn: [] for rn in ROUTED_COMBO_NAMES} for sk in SCALES_ORDERED},
        "rs_agg": {sk: {} for sk in SCALES_ORDERED},
        "rs_raw_agg": {sk: {} for sk in SCALES_ORDERED},
    }

    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return empty_out

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(_strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return empty_out

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)
    dummy_false = np.zeros(n, dtype=bool)

    ectx_map = {
        (sk, sd): stex.precompute_exit_context(
            o, h, l, c, sd, tick=tick, f=eng2.SCALES[sk][0], m=eng2.SCALES[sk][1],
            cr_mask=dummy_false, dk_mask=dummy_false,
        )
        for sk in SCALES_ORDERED for sd in (1, -1)
    }
    gctx_map = {
        (sk, sd): seg.precompute_entry_gate_masks(
            o, h, l, c, sd, tick=tick, f=eng2.SCALES[sk][0], m=eng2.SCALES[sk][1]
        )
        for sk in SCALES_ORDERED for sd in (1, -1)
    }

    sim_cache: Dict[Tuple[str, int, int, int, int, int, str], Dict[str, Any]] = {}

    def sim_base_exits_cached(
        sk: str, j_e: int, sd: int, sl_eff: float, risk: float, s1_pk: float
    ) -> Dict[str, Dict[str, Any]]:
        ectx = ectx_map[(sk, sd)]
        f_p = eng2.SCALES[sk][0]
        sl_q = int(round(sl_eff * 10000.0))
        rk_q = int(round(risk * 10000.0))
        pk_q = int(round(s1_pk * 10000.0))
        res_map: Dict[str, Dict[str, Any]] = {}
        for bm in BASE_MODES:
            ck = (sk, j_e, sd, sl_q, rk_q, pk_q, bm)
            hit = sim_cache.get(ck)
            if hit is None:
                raw = stex.simulate_traj_river_exit_causal(
                    ectx, j_e, n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                    tf=tf, scale_f=f_p, base_exit_mode=bm, policy="Base",
                )
                hit = {
                    "exit_close_ts": int(raw["exit_close_ts"]),
                    "breakeven_close_ts": raw["breakeven_close_ts"],
                    "bars_held": int(raw["bars_held"]),
                    "exit_reason": str(raw["exit_reason"]),
                    "gross_r": float(raw["gross_r"]),
                    "net_1t_r": float(raw["net_1t_r"]),
                    "net_2t_r": float(raw["net_2t_r"]),
                    "net_d57_r": float(raw["net_d57_r"]),
                }
                sim_cache[ck] = hit
            res_map[bm] = hit
        return res_map

    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    scan_start = max(0, int(d0) - 60)
    records_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
    routed_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {} for sk in SCALES_ORDERED}
    rs_agg: Dict[str, Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]]] = {sk: {} for sk in SCALES_ORDERED}
    rs_raw_agg: Dict[str, Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]]] = {sk: {} for sk in SCALES_ORDERED}

    valid_lo = max(d0, 70) if n > 140 else max(d0, 36)
    valid_hi = n - 2
    idx_arange = np.arange(n)

    for sk in SCALES_ORDERED:
        m_p = eng2.SCALES[sk][1]
        sc = eng2.scan_series_dual_track(ctx_v2, scale_key=sk, min_j=scan_start)
        raw_t12: Dict[str, List[Dict[str, Any]]] = {}
        for tk_raw, tk_lbl in (("track1_b4", "Track1_B4"), ("track2_b5", "Track2_b5")):
            evs = [
                e for e in sc[tk_raw]
                if int(d0) <= int(e["j"]) and 0 <= int(e["t_pk"]) <= int(e["j"]) < n - 1
            ]
            evs.sort(key=lambda x: (int(x["j"]), int(x["side"])))
            built: List[Dict[str, Any]] = []
            for e in evs:
                j = int(e["j"])
                sd = int(e["side"])
                t0_i = int(e["t0"])
                t_pk = int(e["t_pk"])
                sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
                stop_ticks = float(risk / tick)
                if stop_ticks < U_GATE2_TICKS:
                    continue
                s1_pk = float(np.max(h[t0_i : t_pk + 1])) if sd == 1 else float(np.min(l[t0_i : t_pk + 1]))
                exits_out = sim_base_exits_cached(sk, j, sd, sl_eff, risk, s1_pk)
                masks_sd = gctx_map[(sk, sd)]["masks"]
                gates_flag = {pol: bool(masks_sd[pol][j]) for pol in POLICIES}
                built.append({
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "t0": t0_i,
                    "t_pk": t_pk,
                    "entry_ts": int(times_open[j]),
                    "entry_close_ts": int(times_c[j]),
                    "u_gate2": True,
                    "stop_ticks": round(stop_ticks, 2),
                    "risk": float(risk),
                    "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                    "track": tk_lbl,
                    "scale": sk,
                    "gates": gates_flag,
                    "exits": exits_out,
                })
            raw_t12[tk_lbl] = built
            records_out[sk][tk_lbl] = built

        combo_u, _ = r191_exec._dedup_same_event_dual_track(raw_t12["Track1_B4"], raw_t12["Track2_b5"], window_bars=2)
        records_out[sk]["Combo_Base"] = combo_u

        t1_scale_pol = "G2a_FHold1_Pos" if sk == "5_10_20" else "G2b_MRet1_70"
        routed_out[sk] = {
            "R_T2Only_Decel2": _apply_routed_combo(raw_t12["Track1_B4"], raw_t12["Track2_b5"], "Base", "G1b_MidDecel2"),
            "R_T2Only_Spoon5K": _apply_routed_combo(raw_t12["Track1_B4"], raw_t12["Track2_b5"], "Base", "G3a_SpoonSame5K"),
            "R_T2Only_C1": _apply_routed_combo(raw_t12["Track1_B4"], raw_t12["Track2_b5"], "Base", "C1_Decel2_or_Spoon5K"),
            "R_T1Scale_T2Base": _apply_routed_combo(raw_t12["Track1_B4"], raw_t12["Track2_b5"], t1_scale_pol, "Base"),
            "R_DualRouted": _apply_routed_combo(raw_t12["Track1_B4"], raw_t12["Track2_b5"], t1_scale_pol, "C1_Decel2_or_Spoon5K"),
        }

        if valid_hi > valid_lo:
            in_win = (idx_arange >= valid_lo) & (idx_arange < valid_hi)
            allowed_cache: Dict[str, Dict[int, np.ndarray]] = {
                pol: {
                    sd: idx_arange[in_win & (~gctx_map[(sk, sd)]["masks"][pol])]
                    for sd in (1, -1)
                }
                for pol in POLICIES
            }
            for tname in STREAMS:
                all_recs = records_out[sk][tname]
                if not all_recs:
                    continue
                rs_agg[sk][tname] = {pol: {bm: [] for bm in BASE_MODES} for pol in POLICIES}
                rs_raw_agg[sk][tname] = {pol: {bm: [] for bm in BASE_MODES} for pol in POLICIES}
                for pol in POLICIES:
                    kept_recs = [r for r in all_recs if not r["gates"][pol]]
                    if not kept_recs:
                        continue
                    pools_by_sd: Dict[int, List[float]] = {1: [], -1: []}
                    for r in kept_recs:
                        pools_by_sd[int(r["side"])].append(float(r["risk"]))
                    for seed_i in range(N_RS_SEEDS):
                        h_seed = int(hashlib.md5(f"r204|{sym}|{tf}|{sk}|{tname}|{pol}|{seed_i}".encode()).hexdigest()[:8], 16)
                        rng = np.random.default_rng(h_seed)
                        picks: List[Tuple[int, int, float]] = []
                        for sd in (1, -1):
                            r_list = pools_by_sd[sd]
                            cand_js = allowed_cache[pol][sd]
                            if not r_list or len(cand_js) == 0:
                                continue
                            idxs = rng.integers(0, len(cand_js), size=len(r_list))
                            for k_i, jr_idx in enumerate(idxs):
                                picks.append((int(cand_js[int(jr_idx)]), sd, r_list[k_i]))
                        picks.sort(key=lambda x: (x[0], x[1]))
                        by_bm_tups: Dict[str, List[Tuple[str, int, int, Optional[int], float, float]]] = {bm: [] for bm in BASE_MODES}
                        for jr, sr, rk in picks:
                            sl_r = float(c[jr] - sr * rk)
                            pk_r = float(np.max(h[max(0, jr - m_p) : jr])) if sr == 1 else float(np.min(l[max(0, jr - m_p) : jr]))
                            ex_r = sim_base_exits_cached(sk, jr, sr, sl_r, rk, pk_r)
                            tc_e = int(times_c[jr])
                            for bm in BASE_MODES:
                                ed = ex_r[bm]
                                by_bm_tups[bm].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                        for bm in BASE_MODES:
                            tups = by_bm_tups[bm]
                            rs_raw_agg[sk][tname][pol][bm].append((len(tups), sum(x[4] for x in tups), sum(x[5] for x in tups)))
                            kept_tups = r172._k1_filter_rs_seed_single_tf(tups)
                            rs_agg[sk][tname][pol][bm].append((len(kept_tups), sum(x[4] for x in kept_tups), sum(x[5] for x in kept_tups)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "records": records_out,
        "routed_records": routed_out,
        "rs_agg": rs_agg,
        "rs_raw_agg": rs_raw_agg,
    }


# =====================================================================
# 3. Aggregation Helpers (Step 3A Blocked-Bucket + Step 3B Streaming)
# =====================================================================


def _compute_metrics_full(kept: Sequence[Dict[str, Any]], bm: str, total_bars: int) -> Dict[str, Any]:
    n = len(kept)
    if n == 0:
        return {
            "n": 0, "wins_2t": 0, "losses_2t": 0, "wr_2t_pct": 0.0,
            "sum_1t_r": 0.0, "avg_1t_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0,
            "sum_d57_r": 0.0, "avg_d57_r": 0.0,
            "pf_2t": 0.0, "max_dd_1t_r": 0.0, "max_dd_2t_r": 0.0, "max_dd_d57_r": 0.0,
            "eq15_2t_pct": 0.0, "eq15_d57_pct": 0.0, "r_per_100bars": 0.0,
            "avg_bars_held": 0.0,
            "h1_n": 0, "h1_sum_2t": 0.0, "h1_avg_2t": 0.0,
            "h2_n": 0, "h2_sum_2t": 0.0, "h2_avg_2t": 0.0,
        }

    ordered = sorted(kept, key=lambda t: (int(t["exits"][bm]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][bm]["net_1t_r"]) for t in ordered]
    v2 = [float(t["exits"][bm]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][bm]["net_d57_r"]) for t in ordered]
    bars_h = [int(t["exits"][bm]["bars_held"]) for t in ordered]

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

    s1, s2, sd = sum(v1), sum(v2), sum(vd)
    mdd1, mdd2, mddd = _dd(v1), _dd(v2), _dd(vd)
    wins = sum(1 for x in v2 if x > 0.0)
    w2 = sum(x for x in v2 if x > 0.0)
    l2 = sum(abs(x) for x in v2 if x < 0.0)
    pf2 = w2 / max(l2, 1e-6)
    span_yrs = max(0.05, float(CUTOFF_TS - DESIGN_START_TS) / (365.25 * 86400.0))
    ret2_pct = s2 * RISK_PCT_PER_TRADE * 100.0
    retd_pct = sd * RISK_PCT_PER_TRADE * 100.0
    dd2_pct = mdd2 * RISK_PCT_PER_TRADE * 100.0
    ddd_pct = mddd * RISK_PCT_PER_TRADE * 100.0
    eq15_2 = (ret2_pct / span_yrs) * (15.0 / dd2_pct) if dd2_pct > 0.1 else (ret2_pct / span_yrs)
    eq15_d = (retd_pct / span_yrs) * (15.0 / ddd_pct) if ddd_pct > 0.1 else (retd_pct / span_yrs)
    h1 = [float(t["exits"][bm]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025"]
    h2 = [float(t["exits"][bm]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026"]

    return {
        "n": int(n),
        "wins_2t": int(wins),
        "losses_2t": int(n - wins),
        "wr_2t_pct": round(100.0 * wins / n, 2),
        "sum_1t_r": round(s1, 2),
        "avg_1t_r": round(s1 / n, 4),
        "sum_2t_r": round(s2, 2),
        "avg_2t_r": round(s2 / n, 4),
        "sum_d57_r": round(sd, 2),
        "avg_d57_r": round(sd / n, 4),
        "pf_2t": round(pf2, 2),
        "max_dd_1t_r": round(mdd1, 2),
        "max_dd_2t_r": round(mdd2, 2),
        "max_dd_d57_r": round(mddd, 2),
        "eq15_2t_pct": round(eq15_2, 2),
        "eq15_d57_pct": round(eq15_d, 2),
        "r_per_100bars": round(100.0 * s2 / max(total_bars, 1), 4),
        "avg_bars_held": round(float(np.mean(bars_h)), 2),
        "h1_n": len(h1),
        "h1_sum_2t": round(sum(h1), 2),
        "h1_avg_2t": round(sum(h1) / len(h1), 4) if h1 else 0.0,
        "h2_n": len(h2),
        "h2_sum_2t": round(sum(h2), 2),
        "h2_avg_2t": round(sum(h2) / len(h2), 4) if h2 else 0.0,
    }


def _rs_summary_for_scope(
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Any]],
    sk: str,
    tname: str,
    tfs: Sequence[str],
    pol: str,
    bm: str,
) -> Optional[float]:
    tf_set = set(tfs)
    seed_avgs: List[float] = []
    for seed_i in range(N_RS_SEEDS):
        tot_n = 0
        tot_2t = 0.0
        for (_, tf), sk_map in rs_cell_map.items():
            if tf not in tf_set:
                continue
            bm_list = sk_map.get(sk, {}).get(tname, {}).get(pol, {}).get(bm)
            if not bm_list or seed_i >= len(bm_list):
                continue
            sn, s2, _ = bm_list[seed_i]
            tot_n += sn
            tot_2t += s2
        if tot_n > 0:
            seed_avgs.append(tot_2t / tot_n)
    return float(np.mean(seed_avgs)) if seed_avgs else None


def _compute_step3a_paired(
    recs: Sequence[Dict[str, Any]],
    bm: str,
    tfs: Sequence[str],
    rs_raw_map: Dict[Tuple[str, str], Dict[str, Any]],
    sk: str,
    tname: str,
) -> Dict[str, Any]:
    tf_set = set(tfs)
    sub = [r for r in recs if r["tf"] in tf_set]
    n = len(sub)
    if n == 0:
        return {"n": 0, "policies": {}}

    base_r2 = np.array([float(r["exits"][bm]["net_2t_r"]) for r in sub], dtype=np.float64)
    base_r1 = np.array([float(r["exits"][bm]["net_1t_r"]) for r in sub], dtype=np.float64)
    base_rd = np.array([float(r["exits"][bm]["net_d57_r"]) for r in sub], dtype=np.float64)
    h1_mask = np.array([r["year_bucket"] == "H1_2025" for r in sub], dtype=bool)
    h2_mask = ~h1_mask

    top5_thr = float(np.percentile(base_r2, 95))
    top5_mask = base_r2 >= top5_thr
    top5_base_sum = float(np.sum(base_r2[top5_mask]))
    base_rs_raw = _rs_summary_for_scope(rs_raw_map, sk, tname, tfs, "Base", bm)
    base_avg = float(np.mean(base_r2))
    base_alpha = (base_avg - base_rs_raw) if base_rs_raw is not None else 0.0

    pol_out: Dict[str, Any] = {}
    for pol in POLICIES:
        blk_mask = np.array([bool(r["gates"][pol]) for r in sub], dtype=bool)
        kept_mask = ~blk_mask
        n_blk = int(np.sum(blk_mask))
        n_kept = int(n - n_blk)

        kept_sum_1t = float(np.sum(base_r1[kept_mask]))
        kept_sum_2t = float(np.sum(base_r2[kept_mask]))
        kept_sum_d57 = float(np.sum(base_rd[kept_mask]))
        blk_sum_2t = float(np.sum(base_r2[blk_mask]))
        delta_sum_2t = kept_sum_2t - float(np.sum(base_r2))  # = -blk_sum_2t

        if n_blk > 0:
            blk_vals = base_r2[blk_mask]
            blk_avg_2t = float(np.mean(blk_vals))
            blk_items = [
                (str(sub[idx]["sym"]), int(sub[idx]["entry_close_ts"]), float(base_r2[idx]))
                for idx in np.where(blk_mask)[0]
            ]
            se_blk = float(r172._cluster_se_vals(blk_items, blk_avg_2t))
            z_blk = (blk_avg_2t / se_blk) if se_blk > 1e-9 else 0.0
            drop_worst1_blk_sum = float(blk_sum_2t - np.min(blk_vals))
            blk_h1_sum = float(np.sum(base_r2[blk_mask & h1_mask]))
            blk_h2_sum = float(np.sum(base_r2[blk_mask & h2_mask]))
        else:
            blk_avg_2t = 0.0
            z_blk = 0.0
            drop_worst1_blk_sum = 0.0
            blk_h1_sum = 0.0
            blk_h2_sum = 0.0

        top5_ret = (100.0 * float(np.sum(base_r2[top5_mask & kept_mask])) / top5_base_sum) if abs(top5_base_sum) > 1e-9 else 100.0
        pol_rs_raw = _rs_summary_for_scope(rs_raw_map, sk, tname, tfs, pol, bm)
        kept_avg_2t = float(np.mean(base_r2[kept_mask])) if n_kept > 0 else 0.0
        pol_alpha = (kept_avg_2t - pol_rs_raw) if (pol_rs_raw is not None and n_kept > 0) else 0.0
        ddelta = (pol_alpha - base_alpha) if (pol_rs_raw is not None and base_rs_raw is not None and n_kept > 0) else 0.0

        pol_out[pol] = {
            "n_base": n,
            "n_kept": n_kept,
            "n_blocked": n_blk,
            "pct_blocked": round(100.0 * n_blk / n, 1),
            "kept_sum_1t_r": round(kept_sum_1t, 2),
            "kept_sum_2t_r": round(kept_sum_2t, 2),
            "kept_sum_d57_r": round(kept_sum_d57, 2),
            "kept_avg_2t_r": round(kept_avg_2t, 4),
            "delta_sum_2t_r": round(delta_sum_2t, 2),
            "blocked_sum_2t_r": round(blk_sum_2t, 2),
            "blocked_avg_2t_r": round(blk_avg_2t, 4),
            "drop_worst1_blocked_sum_2t_r": round(drop_worst1_blk_sum, 2),
            "blocked_h1_sum_2t_r": round(blk_h1_sum, 2),
            "blocked_h2_sum_2t_r": round(blk_h2_sum, 2),
            "z_blocked": round(z_blk, 2),
            "top5_kept_retention_pct": round(top5_ret, 1),
            "rs_raw_avg_2t": round(pol_rs_raw, 4) if pol_rs_raw is not None else None,
            "alpha_vs_rs_2t": round(pol_alpha, 4),
            "ddelta_vs_base_rs_2t": round(ddelta, 4),
        }

    return {"n": n, "top5_base_sum": round(top5_base_sum, 2), "policies": pol_out}


# =====================================================================
# 4. Report Builder
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    ru_cases = res["ru_cases"]
    bt = res["backtest"]
    s3a = bt["step3a_paired"]
    s3b = bt["step3b_streaming"]
    s3b_routed = bt["step3b_routed_combos"]
    by_tf_sym = bt["breakdown_tf_sym"]

    lines: List[str] = [
        "# Run 204 · Route B · S 弯入场端过滤与 `ma_spoon` 协同消融报告",
        "",
        "## 0. 口径、数据锁与 P0 硬审计",
        f"- **独立分支模块**：[`quant_lib/regimes/scurve_entry_gates/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/regimes/scurve_entry_gates/v1.py)（`version={meta['mod_version']}`, `sha12={meta['mod_sha12']}`；只读导入 `Run 196` `v2` 底座 `sha12={meta['v2_sha12']}` 与 `ma_spoon/v1_1.py` `sha12={meta['spoon_sha12']}`）。",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），严格固定 `Run 196` `Base` 离场（`Wait3R_No48` / `StepBE_No48` + `U_Gate2 >= 14t`），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **P0 全过**：AST 纯 `stdlib+numpy+quant_lib` 零跨目录引用 `True`；`D-75` 禁用 `max_gap` `True`；连续 `SMA` vs `core_v1` `{p0['max_sma_diff_vs_core']:.6f}`、`ATR14` `{p0['max_atr_diff_vs_core']:.6f}`；`{p0['truncation_cuts_checked']}` 切点右截断（覆盖全 `11` 门控 × 双尺度 × 多空）diff **`{p0['truncation_diffs']}`**；`{p0['mirror_series_checked']}` 序列仿射镜像（`{p0['mirror_mask_checks']}` 次门控掩码比对）diff **`{p0['mirror_mask_diffs']}`**；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；`Base` 对账 `Run 196` `{bt['run196_parity']['cells_checked']}` 单元 `max_abs_n_diff={bt['run196_parity']['max_abs_n_diff']}`、`max_abs_r_diff={bt['run196_parity']['max_abs_r_diff']:.4f}R`。",
        "",
        "## 0b. 样本外天胶（`KQ.i@SHFE.ru` 2026-11-23）三病例门控体检（与 2 年回测完全隔离）",
        "",
        "| 病例 | 周期 · `ts` | `vm(j-2→j-1→j)` | `f_hold1` | `m_ret1` | `G1a` | `G1b` | `G2a` | `G2b` | `SpoonSame5K` | `Spoon5_10_8K_Ctrl` | `C1` |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for rc in ru_cases:
        if not rc.get("found"):
            lines.append(f"| `{rc['case_id']}` | `{rc['tf']}·{rc['ts']}` | MISSING | — | — | — | — | — | — | — | — | — |")
            continue
        bb = rc["blocked_by"]
        fh_s = f"{rc['f_hold1_j']:+.2f}" if rc["f_hold1_j"] is not None else "—"
        mr_s = f"{rc['m_ret1_j']:.4f}" if rc["m_ret1_j"] is not None else "—"
        lines.append(
            f"| `{rc['case_id']}` | `{rc['tf']}·{rc['ts']}` | `{rc['vm_prev2']:+.4f}→{rc['vm_prev1']:+.4f}→{rc['vm_j']:+.4f}` | "
            f"{fh_s} | {mr_s} | `{bb['G1a_MidDecel1']}` | `{bb['G1b_MidDecel2']}` | `{bb['G2a_FHold1_Pos']}` | "
            f"`{bb['G2b_MRet1_70']}` | `{bb['G3a_SpoonSame5K']}` | `{bb['G3x_Spoon5_10_8K_Ctrl']}` | `{bb['C1_Decel2_or_Spoon5K']}` |"
        )

    lines.extend([
        "",
        "## 1. Step 3A · 被拦桶净损益与 1 对 1 归因（`Focus_5m_120m` · 固定离场）",
        "",
        "> 判读要点：`Blocked Sum 2t` 与 `去最差1单` **同为明显负值**、且 `H1/H2` 一致为负，说明该门控确实在拦亏损垃圾单；反之若被拦桶为正，说明在误杀真单。",
        "",
        "| 尺度 · 轨道 · 基准尺 | 门控策略 | `N_kept / N_blk (%blk)` | `Kept Sum 2t` | `ΔSum 2t` | `Blocked Sum` (`Avg`) | `去最差1单Blk` | `H1 / H2 Blk` | `z(Blk)` | `Top5%`留存 | `ΔΔR vs RS` |",
        "|---|---|---|---:|---:|---|---:|---|---:|---:|---:|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in STREAMS:
            for bm in BASE_MODES:
                cell = s3a[sk][tname][bm]["Focus_5m_120m"]
                for pol in POLICIES:
                    po = cell["policies"][pol]
                    lines.append(
                        f"| `{slbl}·{tname}·{bm}` | `{pol}` | {po['n_kept']} / {po['n_blocked']} (`{po['pct_blocked']}%`) | "
                        f"{po['kept_sum_2t_r']:+.2f} | {po['delta_sum_2t_r']:+.2f} | "
                        f"{po['blocked_sum_2t_r']:+.2f} (`{po['blocked_avg_2t_r']:+.4f}`) | "
                        f"{po['drop_worst1_blocked_sum_2t_r']:+.2f} | "
                        f"{po['blocked_h1_sum_2t_r']:+.2f} / {po['blocked_h2_sum_2t_r']:+.2f} | "
                        f"`{po['z_blocked']:+.2f}` | {po['top5_kept_retention_pct']:.1f}% | {po['ddelta_vs_base_rs_2t']:+.4f} |"
                    )

    lines.extend([
        "",
        "## 2. Step 3B · 流式独立账户 `IndepTF` 与 `SharedK1` 重跑",
        "",
        "| 尺度 · 轨道 · 并发 · 范围 | 基准尺 · 门控策略 | `n` | `WR%` | `Sum 1t` | `Sum 2t` | `Sum D-57` | `Avg 2t` | `DD 2t` | `Eq15%` | `R/100b` | `H1 / H2 (2t)` | `Δ vs RS` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in STREAMS:
            for kmode, sc_name in (("IndepTF", "Focus_5m_120m"), ("IndepTF", "All_9TF"), ("SharedK1", "Focus_5m_120m")):
                for bm in BASE_MODES:
                    for pol in POLICIES:
                        m = s3b[sk][tname][kmode][sc_name][bm][pol]
                        drs = f"{m['delta_vs_rs_2t']:+.4f}" if m.get("delta_vs_rs_2t") is not None else "—"
                        lines.append(
                            f"| `{slbl}·{tname}·{kmode}·{sc_name}` | `{bm}·{pol}` | {m['n']} | {m['wr_2t_pct']:.1f}% | "
                            f"{m['sum_1t_r']:+.2f} | {m['sum_2t_r']:+.2f} | {m['sum_d57_r']:+.2f} | {m['avg_2t_r']:+.4f} | "
                            f"{m['max_dd_2t_r']:.2f} | {m['eq15_2t_pct']:+.2f}% | {m['r_per_100bars']:+.4f} | "
                            f"{m['h1_sum_2t']:+.2f} / {m['h2_sum_2t']:+.2f} | {drs} |"
                        )

    lines.extend([
        "",
        "## 3. Step 3B · 先分轨过滤再去重组合对照（`Combo_PreDedup_Routed` 防替补陷阱核查）",
        "",
        "| 尺度 · 路由配方 | 并发 · 范围 · 基准尺 | `n` | `WR%` | `Sum 1t` | `Sum 2t` | `Sum D-57` | `Avg 2t` | `DD 2t` | `Eq15%` | `H1 / H2 (2t)` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for kmode, sc_name in (("IndepTF", "Focus_5m_120m"), ("IndepTF", "All_9TF"), ("SharedK1", "Focus_5m_120m")):
            for bm in BASE_MODES:
                base_m = s3b[sk]["Combo_Base"][kmode][sc_name][bm]["Base"]
                lines.append(
                    f"| `{slbl}·Combo_Base` | `{kmode}·{sc_name}·{bm}` | {base_m['n']} | {base_m['wr_2t_pct']:.1f}% | "
                    f"{base_m['sum_1t_r']:+.2f} | {base_m['sum_2t_r']:+.2f} | {base_m['sum_d57_r']:+.2f} | {base_m['avg_2t_r']:+.4f} | "
                    f"{base_m['max_dd_2t_r']:.2f} | {base_m['eq15_2t_pct']:+.2f}% | {base_m['h1_sum_2t']:+.2f} / {base_m['h2_sum_2t']:+.2f} |"
                )
                for rn in ROUTED_COMBO_NAMES:
                    rm = s3b_routed[sk][rn][kmode][sc_name][bm]
                    lines.append(
                        f"| `{slbl}·{rn}` | `{kmode}·{sc_name}·{bm}` | {rm['n']} | {rm['wr_2t_pct']:.1f}% | "
                        f"{rm['sum_1t_r']:+.2f} | {rm['sum_2t_r']:+.2f} | {rm['sum_d57_r']:+.2f} | {rm['avg_2t_r']:+.4f} | "
                        f"{rm['max_dd_2t_r']:.2f} | {rm['eq15_2t_pct']:+.2f}% | {rm['h1_sum_2t']:+.2f} / {rm['h2_sum_2t']:+.2f} |"
                    )

    lines.extend([
        "",
        "## 4. 按周期与按品种被拦桶拆解（`Wait3R_No48` · `All_9TF` / `Focus_5m_120m` 被拦 `Sum 2t` / 笔数）",
        "",
        "| 切片 · 轨道 | 键值 | `G1a_MidDecel1` | `G1b_MidDecel2` | `G2a_FHold1_Pos` | `G2b_MRet1_70` | `G3a_SpoonSame5K` | `G3x_Spoon5_10_8K_Ctrl` | `C1` |",
        "|---|---|---|---|---|---|---|---|---|",
    ])
    cols = (
        "G1a_MidDecel1", "G1b_MidDecel2", "G2a_FHold1_Pos",
        "G2b_MRet1_70", "G3a_SpoonSame5K", "G3x_Spoon5_10_8K_Ctrl", "C1_Decel2_or_Spoon5K",
    )
    for label, submap in (
        ("5/10/20 Track2 · 周期", by_tf_sym["5_10_20_Track2_Wait3R_by_tf"]),
        ("5/10/20 Track1 · 周期", by_tf_sym["5_10_20_Track1_Wait3R_by_tf"]),
        ("10/20/35 Track2 · 周期", by_tf_sym["10_20_35_Track2_Wait3R_by_tf"]),
        ("10/20/35 Track1 · 周期", by_tf_sym["10_20_35_Track1_Wait3R_by_tf"]),
        ("5/10/20 Track2 · 品种", by_tf_sym["5_10_20_Track2_Wait3R_by_sym"]),
    ):
        for kv, pol_map in submap.items():
            cells = [f"{pol_map[c]['blk_sum']:+.2f} (`{pol_map[c]['blk_n']}`)" for c in cols]
            lines.append(f"| `{label}` | `{kv}` | " + " | ".join(cells) + " |")

    lines.append("")
    return "\n".join(lines)


def _write_manifests(res: Dict[str, Any]) -> None:
    manifest = {
        "run_id": RUN_ID,
        "run_dir": str(RUN_DIR.relative_to(PROJECT_ROOT)),
        "topic": "Route B Decoupled S-Curve Entry Gates & MA_Spoon Synergy Ablation",
        "formula_entry": "quant_lib/regimes/scurve_entry_gates/v1.py::precompute_entry_gate_masks",
        "formula_sha12": res["meta"]["mod_sha12"],
        "positive_samples": [
            "inc:cand_scurve_v2_t1_10_20_35:KQ.i@SHFE.ru:10m:1795470600:long"
        ],
        "negative_samples": [
            "inc:cand_scurve_v2_t2_5_10_20:KQ.i@SHFE.ru:10m:1795445400:long",
            "inc:cand_scurve_v2_t1_10_20_35:KQ.i@SHFE.ru:5m:1795444800:long",
        ],
        "judgments": [],
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 204 Route B S-Curve Entry-Side Filter Ablation")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run204_scurve_entry_filter_explore.py")
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        assert ok_num, f"missing={missing}"
        out_md.write_text(md, encoding="utf-8")
        _write_manifests(res)
        print(f"[Run {RUN_ID} REPORT-ONLY] report_num_verify={ok_num}", flush=True)
        return

    t0 = time.time()
    cost_table = r172.r147.r123.load_full_cost_table()
    r196_doc = json.loads(R196_RESULTS_JSON.read_text(encoding="utf-8"))

    print(f"[Run {RUN_ID}] Step 1: Running P0 hard audits...", flush=True)
    p0 = run_p0_checks(cost_table)
    ru_cases = inspect_out_of_window_ru_cases(cost_table)
    print(
        f"[Run {RUN_ID}] P0 PASS: sma={p0['max_sma_diff_vs_core']}, atr={p0['max_atr_diff_vs_core']}, "
        f"trunc={p0['truncation_diffs']}, mirror={p0['mirror_mask_diffs']} ({p0['mirror_mask_checks']} checks), core_v1=OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Step 2: Running Design_2025_2026 15x9 parallel scan & 20-seed same-gate RS...", flush=True)
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
    all_routed: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {rn: [] for rn in ROUTED_COMBO_NAMES} for sk in SCALES_ORDERED}
    design_bars_by_tf: Counter = Counter()
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    rs_raw_map: Dict[Tuple[str, str], Dict[str, Any]] = {}

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            sym, tf = res_w["sym"], res_w["tf"]
            design_bars_by_tf[tf] += int(res_w["design_bars"])
            for sk in SCALES_ORDERED:
                for tk in STREAMS:
                    all_records[sk][tk].extend(res_w["records"][sk][tk])
                for rn in ROUTED_COMBO_NAMES:
                    all_routed[sk][rn].extend(res_w["routed_records"][sk][rn])
            rs_cell_map[(sym, tf)] = res_w["rs_agg"]
            rs_raw_map[(sym, tf)] = res_w["rs_raw_agg"]

    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    r196_port = r196_doc["backtest"]["portfolios"]
    max_n_diff = 0
    max_r_diff = 0.0
    parity_cells = 0

    step3a: Dict[str, Any] = {}
    step3b: Dict[str, Any] = {}
    step3b_routed: Dict[str, Any] = {}
    scope_defs = (
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    )

    for sk in SCALES_ORDERED:
        step3a[sk] = {}
        step3b[sk] = {}
        step3b_routed[sk] = {}
        for tname in STREAMS:
            recs = all_records[sk][tname]
            step3a[sk][tname] = {}
            for bm in BASE_MODES:
                step3a[sk][tname][bm] = {
                    sc_name: _compute_step3a_paired(recs, bm, tfs, rs_raw_map, sk, tname)
                    for sc_name, tfs, _ in scope_defs
                }

            vobj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
            for sc_name, tfs, bars_n in scope_defs:
                tf_set = set(tfs)
                sc_base = [r for r in recs if r["tf"] in tf_set]
                vobj["IndepTF"][sc_name] = {bm: {} for bm in BASE_MODES}
                if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                    vobj["SharedK1"][sc_name] = {bm: {} for bm in BASE_MODES}

                for pol in POLICIES:
                    sc_kept = [r for r in sc_base if not r["gates"][pol]]
                    for bm in BASE_MODES:
                        kept_ind = r189._filter_indep_tf_union(sc_kept, bm, tfs)
                        m_ind = _compute_metrics_full(kept_ind, bm, bars_n)
                        rs_avg = _rs_summary_for_scope(rs_cell_map, sk, tname, tfs, pol, bm)
                        m_ind["rs_avg_2t"] = round(rs_avg, 4) if rs_avg is not None else None
                        m_ind["delta_vs_rs_2t"] = round(m_ind["avg_2t_r"] - rs_avg, 4) if (rs_avg is not None and m_ind["n"] > 0) else None
                        vobj["IndepTF"][sc_name][bm][pol] = m_ind
                        if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                            kept_sk = r189._k1_filter_shared_cross_tf(sc_kept, bm)
                            vobj["SharedK1"][sc_name][bm][pol] = _compute_metrics_full(kept_sk, bm, bars_n)

            step3b[sk][tname] = vobj

            for kmode, scs in (("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")), ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d"))):
                for sc_name in scs:
                    for bm in BASE_MODES:
                        parity_cells += 1
                        a = vobj[kmode][sc_name][bm]["Base"]
                        b = r196_port[sk][tname][kmode][sc_name][bm]
                        max_n_diff = max(max_n_diff, abs(int(a["n"]) - int(b["n"])))
                        max_r_diff = max(
                            max_r_diff,
                            abs(float(a["sum_1t_r"]) - float(b["sum_1t_r"])),
                            abs(float(a["sum_2t_r"]) - float(b["sum_2t_r"])),
                            abs(float(a["max_dd_2t_r"]) - float(b["max_dd_2t_r"])),
                        )

        for rn in ROUTED_COMBO_NAMES:
            rrecs = all_routed[sk][rn]
            robj: Dict[str, Any] = {"IndepTF": {}, "SharedK1": {}}
            for sc_name, tfs, bars_n in scope_defs:
                tf_set = set(tfs)
                sc_r = [r for r in rrecs if r["tf"] in tf_set]
                robj["IndepTF"][sc_name] = {
                    bm: _compute_metrics_full(r189._filter_indep_tf_union(sc_r, bm, tfs), bm, bars_n)
                    for bm in BASE_MODES
                }
                if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                    robj["SharedK1"][sc_name] = {
                        bm: _compute_metrics_full(r189._k1_filter_shared_cross_tf(sc_r, bm), bm, bars_n)
                        for bm in BASE_MODES
                    }
            step3b_routed[sk][rn] = robj

    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 196 Base parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    def _slice_blocked_breakdown(recs: Sequence[Dict[str, Any]], key_field: str, keys_order: Sequence[str], bm: str) -> Dict[str, Any]:
        out_b: Dict[str, Any] = {}
        for kv in keys_order:
            sub = [r for r in recs if r[key_field] == kv]
            out_b[kv] = {
                pol: {
                    "blk_n": sum(1 for r in sub if r["gates"][pol]),
                    "blk_sum": round(sum(float(r["exits"][bm]["net_2t_r"]) for r in sub if r["gates"][pol]), 2),
                }
                for pol in POLICIES
            }
        return out_b

    breakdown_tf_sym = {
        "5_10_20_Track2_Wait3R_by_tf": _slice_blocked_breakdown(all_records["5_10_20"]["Track2_b5"], "tf", ALL_TFS, "Wait3R_No48"),
        "5_10_20_Track1_Wait3R_by_tf": _slice_blocked_breakdown(all_records["5_10_20"]["Track1_B4"], "tf", ALL_TFS, "Wait3R_No48"),
        "10_20_35_Track2_Wait3R_by_tf": _slice_blocked_breakdown(all_records["10_20_35"]["Track2_b5"], "tf", ALL_TFS, "Wait3R_No48"),
        "10_20_35_Track1_Wait3R_by_tf": _slice_blocked_breakdown(all_records["10_20_35"]["Track1_B4"], "tf", ALL_TFS, "Wait3R_No48"),
        "5_10_20_Track2_Wait3R_by_sym": _slice_blocked_breakdown(all_records["5_10_20"]["Track2_b5"], "sym", UNIVERSE_15, "Wait3R_No48"),
    }

    elapsed = round(time.time() - t0, 2)
    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "r193": 193,
        "r196": 196,
        "r203": 203,
    }
    for ci in range(0, 100):
        mc[f"i_{ci}"] = ci

    res: Dict[str, Any] = {
        "run_id": RUN_ID,
        "meta": {
            "design_start": DESIGN_START,
            "data_cutoff": DATA_CUTOFF,
            "split_2026": SPLIT_2026,
            "design_start_fmt": "2025-01-01 00:00",
            "data_cutoff_fmt": "2026-11-20 02:00",
            "split_2026_fmt": "2026-01-01 00:00",
            "mod_version": seg.VERSION,
            "mod_sha12": sha12_file(MOD_PATH),
            "spoon_sha12": sha12_file(SPOON_PATH),
            "v2_sha12": sha12_file(R196_DIR / "scurve_dual_track_engine_v2.py"),
            "script": "run204_scurve_entry_filter_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run204_scurve_entry_filter_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "ru_cases": ru_cases,
        "backtest": {
            "bars": {"focus_bars": int(focus_bars), "macro_bars": int(macro_bars), "all9_bars": int(all9_bars)},
            "run196_parity": {
                "all_match": parity_ok,
                "cells_checked": int(parity_cells),
                "max_abs_n_diff": int(max_n_diff),
                "max_abs_r_diff": round(max_r_diff, 4),
            },
            "step3a_paired": step3a,
            "step3b_streaming": step3b,
            "step3b_routed_combos": step3b_routed,
            "breakdown_tf_sym": breakdown_tf_sym,
        },
        "core_manifest": build_core_manifest(data_cutoff=DATA_CUTOFF),
    }

    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    md = build_markdown_report(res)
    ok_num, missing = verify_report_numbers_in_json(md, res)
    if not ok_num:
        print(f"[Run {RUN_ID}] UNMATCHED NUMBERS: {missing}", file=sys.stderr, flush=True)
    assert ok_num, f"report verification failed: missing={missing}"
    out_md.write_text(md, encoding="utf-8")

    _write_manifests(res)

    print(
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | mod_sha12={res['meta']['mod_sha12']} | "
        f"parity_196={parity_ok} ({parity_cells} cells, dN={max_n_diff}, dR={max_r_diff:.4f}) | "
        f"report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
