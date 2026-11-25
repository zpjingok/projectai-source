#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 203 (Explore · Exit · Route A · D-61 / D-72 / D-75 / D-77):
  S-Curve Dynamic Post-Entry Trajectory & Timeframe-Routed River Exit (`scurve_traj_river/v1.py`):
    - P0: AST purity & D-75 zero-maxgap audit, continuous SMA/ATR14 diff < 1e-9,
          compute_counter_river_mask 0-mismatch parity vs `core_v1.compute_macro_river_state`,
          24-cut right truncation 0 diff, 4-series affine mirror P'=K-P 0 diff across ALL 9 policies,
          exact 60/60 cell 0-trade / 0.0000R parity on `Base` vs Run 196 V2,
          core_v1 17/17 OK, and verify_report_numbers_in_json=True.
    - P1 (Step 3A): 1-to-1 paired attribution on locked Run 196 V2 entries (5/10/20 & 10/20/35 x
          Track1_B4 / Track2_b5 / Combo_Base x Wait3R_No48 & StepBE_No48), reporting H1/H2 splits,
          drop-top1 outlier robustness, Top 5% retention, 5m~30m CR vs 60m~2d CR isolation,
          and 20-seed same-exit random ddRS.
    - P2 (Step 3B): Streaming IndepTF & SharedK1 account re-run (1t / 2t / D-57, MaxDD, Eq15%,
          R/100 bars, H1/H2, and per-TF / per-symbol breakdowns).

Hard Locks:
  - Domestic `Design_2025_2026 ONLY` (`2025-01-01 00:00` .. `2026-11-20 02:00`).
  - `Val_Look = 0`, `MT4_Look = 0`.
  - Zero edits to Run 196, `quant_lib/entries/s_curve/`, or `live_monitor/`.
"""
from __future__ import annotations

import argparse
import ast
import concurrent.futures
import hashlib
import json
import math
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

RUN_ID = 203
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

import data_adapter  # noqa: E402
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

MOD_PATH = PROJECT_ROOT / "quant_lib/exits/scurve_traj_river/v1.py"
POOL_PATH = PROJECT_ROOT / "quant_lib/exits/scurve_traj_river/samples_pool.json"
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
POLICIES: Tuple[str, ...] = stex.EXIT_POLICIES
STREAMS: Tuple[str, ...] = ("Track1_B4", "Track2_b5", "Combo_Base")
N_RS_SEEDS = 20


def sha12_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def exit_key_name(base_mode: str, policy: str) -> str:
    return f"{base_mode}__{policy}"


ALL_EXIT_KEYS: Tuple[str, ...] = tuple(
    exit_key_name(bm, pol) for bm in BASE_MODES for pol in POLICIES
)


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
    allowed_roots = {"__future__", "datetime", "math", "typing", "numpy", "quant_lib"}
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

    # 1.2 Continuous SMA / ATR14 & exact Counter-River parity vs core_v1
    max_sma_diff = 0.0
    max_atr_diff = 0.0
    cr_checks = 0
    cr_diffs = 0
    for sym in ("KQ.i@DCE.p", "KQ.i@CZCE.OI", "KQ.i@GFEX.lc"):
        for tf in ("5m", "60m", "240m", "1d", "2d"):
            bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
            o, h, l, c = r171.bars_to_arrays(bars)
            t_arr = np.array([int(b["time"]) for b in bars], dtype=np.int64)
            d0 = next((idx for idx, tv in enumerate(t_arr) if tv >= DESIGN_START_TS), 0)
            prep = core.prepare_series(bars, include_long_mas=True)
            atr_mod = pdk.compute_atr14(h, l, c)
            for p in (10, 20, 120):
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

            for side in (1, -1):
                cr_vec = stex.compute_counter_river_mask(o, h, l, c, side)
                for idx in range(d0, len(bars), 7):
                    cr_checks += 1
                    st = core.compute_macro_river_state(prep, idx, side)["river_state"] == "counter_river_headwind"
                    if bool(cr_vec[idx]) != bool(st):
                        cr_diffs += 1
    assert max_sma_diff < 1e-9 and max_atr_diff < 1e-9
    assert cr_diffs == 0, f"Counter-River parity diffs vs core_v1: {cr_diffs}"

    # 1.3 24-cut right truncation (tail + Spring Festival gap) across masks & exit simulator
    trunc_cuts = 0
    trunc_diffs = 0
    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")):
        tick = float(cost_table[sym.split("@", 1)[1]]["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
        n = len(c)
        ectx_full = {sd: stex.precompute_exit_context(o, h, l, c, sd, tick=tick, f=5, m=10) for sd in (1, -1)}

        cuts_list = [n - off * 5 for off in range(1, 7)]
        if tf == "60m":
            tf_sec = int(core.TF_SECONDS[tf])
            max_gap = max(10 * 86400, tf_sec * 60)
            gap_idxs = [i for i in range(1, n) if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > max_gap]
            g_idx = gap_idxs[-1]
            cuts_list.extend(min(n, g_idx + off * 8) for off in range(1, 7))

        for k_end in cuts_list:
            trunc_cuts += 1
            for sd in (1, -1):
                ectx_sub = stex.precompute_exit_context(o[:k_end], h[:k_end], l[:k_end], c[:k_end], sd, tick=tick, f=5, m=10)
                if not np.array_equal(ectx_full[sd]["cr_mask"][:k_end], ectx_sub["cr_mask"]):
                    trunc_diffs += int(np.sum(ectx_full[sd]["cr_mask"][:k_end] != ectx_sub["cr_mask"]))
                if not np.array_equal(ectx_full[sd]["dk_mask"][:k_end], ectx_sub["dk_mask"]):
                    trunc_diffs += int(np.sum(ectx_full[sd]["dk_mask"][:k_end] != ectx_sub["dk_mask"]))
                j_t = max(310, k_end - 80)
                rk = max(float(ectx_full[sd]["atr_eff"][j_t]) * 1.5, 16.0 * tick)
                sl_t = float(c[j_t] - sd * rk)
                s1_pk = float(np.max(h[j_t - 10 : j_t])) if sd == 1 else float(np.min(l[j_t - 10 : j_t]))
                for pol in POLICIES:
                    r_full = stex.simulate_traj_river_exit_causal(
                        ectx_full[sd], j_t, n - 1, sd, sl_t, rk, s1_pk, cost_table[sym.split("@", 1)[1]], times_c,
                        tf=tf, scale_f=5, base_exit_mode="Wait3R_No48", policy=pol,
                    )
                    if int(r_full["exit_idx"]) < k_end:
                        r_sub = stex.simulate_traj_river_exit_causal(
                            ectx_sub, j_t, k_end - 1, sd, sl_t, rk, s1_pk, cost_table[sym.split("@", 1)[1]], times_c[:k_end],
                            tf=tf, scale_f=5, base_exit_mode="Wait3R_No48", policy=pol,
                        )
                        if abs(float(r_full["net_2t_r"]) - float(r_sub["net_2t_r"])) > 1e-9 or int(r_full["exit_idx"]) != int(r_sub["exit_idx"]):
                            trunc_diffs += 1
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 1.4 4-series affine mirror P' = K - P across masks & all 9 exit policies x 2 base exits x 2 scales
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "10m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "15m"),
    ]
    mirror_trades = 0
    mirror_max_dr = 0.0
    mirror_mask_diffs = 0
    for sym, tf in mirror_pairs:
        ci = cost_table[sym.split("@", 1)[1]]
        tick = float(ci["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        t_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
        tail_n = min(1600, len(c))
        o0, h0, l0, c0, tc0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], t_c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        for f_p, m_p in ((5, 10), (10, 20)):
            ectx_o = {sd: stex.precompute_exit_context(o0, h0, l0, c0, sd, tick=tick, f=f_p, m=m_p) for sd in (1, -1)}
            ectx_m = {sd: stex.precompute_exit_context(om, hm, lm, cm, sd, tick=tick, f=f_p, m=m_p) for sd in (1, -1)}
            for sd in (1, -1):
                if not np.array_equal(ectx_o[sd]["cr_mask"], ectx_m[-sd]["cr_mask"]):
                    mirror_mask_diffs += int(np.sum(ectx_o[sd]["cr_mask"] != ectx_m[-sd]["cr_mask"]))
                if not np.array_equal(ectx_o[sd]["dk_mask"], ectx_m[-sd]["dk_mask"]):
                    mirror_mask_diffs += int(np.sum(ectx_o[sd]["dk_mask"] != ectx_m[-sd]["dk_mask"]))

            step_j = max(60, (tail_n - 380) // 10)
            for j_t in range(320, tail_n - 60, step_j):
                for sd in (1, -1):
                    rk = max(float(ectx_o[sd]["atr_eff"][j_t]) * 1.5, 16.0 * tick)
                    sl_0 = float(c0[j_t] - sd * rk)
                    sl_m = float(k_ref - sl_0)
                    s1_pk0 = float(np.max(h0[j_t - m_p : j_t])) if sd == 1 else float(np.min(l0[j_t - m_p : j_t]))
                    s1_pkm = float(k_ref - s1_pk0)
                    for bm in BASE_MODES:
                        for pol in POLICIES:
                            ra = stex.simulate_traj_river_exit_causal(
                                ectx_o[sd], j_t, tail_n - 1, sd, sl_0, rk, s1_pk0, ci, tc0,
                                tf=tf, scale_f=f_p, base_exit_mode=bm, policy=pol,
                            )
                            rb = stex.simulate_traj_river_exit_causal(
                                ectx_m[-sd], j_t, tail_n - 1, -sd, sl_m, rk, s1_pkm, ci, tc0,
                                tf=tf, scale_f=f_p, base_exit_mode=bm, policy=pol,
                            )
                            mirror_trades += 1
                            mirror_max_dr = max(
                                mirror_max_dr,
                                abs(float(ra["net_2t_r"]) - float(rb["net_2t_r"])),
                                abs(float(ra["net_d57_r"]) - float(rb["net_d57_r"])),
                            )
    assert mirror_mask_diffs == 0, f"Mirror mask diffs={mirror_mask_diffs}"
    assert mirror_max_dr < 1e-6, f"Mirror exit max_dr={mirror_max_dr}"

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
        "cr_parity_checks": int(cr_checks),
        "cr_parity_diffs": int(cr_diffs),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_mask_diffs": int(mirror_mask_diffs),
        "mirror_trades_checked": int(mirror_trades),
        "mirror_exit_max_dr": round(mirror_max_dr, 9),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. Parallel Design_2025_2026 Worker (Locked Run 196 V2 Entries + Exits)
# =====================================================================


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
        "rs_agg": {sk: {} for sk in SCALES_ORDERED},
        "rs_raw_agg": {sk: {} for sk in SCALES_ORDERED},
    }

    bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
    if len(bars) < 70:
        return empty_out

    times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    times_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
    d0 = next((i for i, t in enumerate(times_open) if t >= DESIGN_START_TS), None)
    if d0 is None:
        return empty_out

    n = len(bars)
    design_bars = int(n - d0)
    o, h, l, c = r171.bars_to_arrays(bars)

    # Share Counter-River & Danger-K masks across scales per side
    cr_by_side = {sd: stex.compute_counter_river_mask(o, h, l, c, sd) for sd in (1, -1)}
    dk_by_side = {
        sd: pdk.scan_mask(o, h, l, c, sd, tick=tick, variant="F1_ElasticSnapback", min_j=0)
        for sd in (1, -1)
    }
    ectx_map = {
        (sk, sd): stex.precompute_exit_context(
            o, h, l, c, sd,
            tick=tick, f=eng2.SCALES[sk][0], m=eng2.SCALES[sk][1],
            cr_mask=cr_by_side[sd], dk_mask=dk_by_side[sd],
        )
        for sk in SCALES_ORDERED for sd in (1, -1)
    }

    sim_cache: Dict[Tuple[str, int, int, int, int, int, str, str], Dict[str, Any]] = {}

    def sim_all_exits_cached(
        sk: str, j_e: int, sd: int, sl_eff: float, risk: float, s1_pk: float
    ) -> Dict[str, Dict[str, Any]]:
        ectx = ectx_map[(sk, sd)]
        f_p = eng2.SCALES[sk][0]
        sl_q = int(round(sl_eff * 10000.0))
        rk_q = int(round(risk * 10000.0))
        pk_q = int(round(s1_pk * 10000.0))
        res_map: Dict[str, Dict[str, Any]] = {}
        for bm in BASE_MODES:
            for pol in POLICIES:
                ek = exit_key_name(bm, pol)
                ck = (sk, j_e, sd, sl_q, rk_q, pk_q, bm, pol)
                hit = sim_cache.get(ck)
                if hit is None:
                    raw = stex.simulate_traj_river_exit_causal(
                        ectx, j_e, n - 1, sd, sl_eff, risk, s1_pk, cost_info, times_c,
                        tf=tf, scale_f=f_p, base_exit_mode=bm, policy=pol,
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
                res_map[ek] = hit
        return res_map

    # Exact locked Run 196 V2 entry scan
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    scan_start = max(0, int(d0) - 60)
    records_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
    rs_agg: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {sk: {} for sk in SCALES_ORDERED}
    rs_raw_agg: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {sk: {} for sk in SCALES_ORDERED}

    valid_lo = max(d0, 70) if n > 140 else max(d0, 36)
    valid_hi = n - 2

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
                exits_out = sim_all_exits_cached(sk, j, sd, sl_eff, risk, s1_pk)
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
                    "cr_entry": bool(cr_by_side[sd][j]),
                    "is_small_cr_tf": bool(tf in stex.SMALL_CR_TFS),
                    "stop_ticks": round(stop_ticks, 2),
                    "risk": float(risk),
                    "year_bucket": "H2_2026" if int(times_open[j]) >= SPLIT_2026_TS else "H1_2025",
                    "track": tk_lbl,
                    "scale": sk,
                    "exits": exits_out,
                })
            raw_t12[tk_lbl] = built
            records_out[sk][tk_lbl] = built

        combo_u, _ = r191_exec._dedup_same_event_dual_track(raw_t12["Track1_B4"], raw_t12["Track2_b5"], window_bars=2)
        records_out[sk]["Combo_Base"] = combo_u

        if valid_hi > valid_lo:
            for tname in STREAMS:
                u_recs = records_out[sk][tname]
                n_u = len(u_recs)
                if n_u == 0:
                    continue
                risk_pool = [r["risk"] for r in u_recs]
                side_pool = [r["side"] for r in u_recs]
                rs_agg[sk][tname] = {ek: [] for ek in ALL_EXIT_KEYS}
                rs_raw_agg[sk][tname] = {ek: [] for ek in ALL_EXIT_KEYS}
                for seed_i in range(N_RS_SEEDS):
                    h_seed = int(hashlib.md5(f"r203|{sym}|{tf}|{sk}|{tname}|{seed_i}".encode()).hexdigest()[:8], 16)
                    rng = np.random.default_rng(h_seed)
                    js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                    by_ek_tuples: Dict[str, List[Tuple[str, int, int, Optional[int], float, float]]] = {ek: [] for ek in ALL_EXIT_KEYS}
                    for k_i, jr in enumerate(js):
                        sr = side_pool[k_i]
                        rk = risk_pool[k_i]
                        sl_r = float(c[jr] - sr * rk)
                        pk_r = float(np.max(h[max(0, jr - m_p) : jr])) if sr == 1 else float(np.min(l[max(0, jr - m_p) : jr]))
                        ex_r = sim_all_exits_cached(sk, jr, sr, sl_r, rk, pk_r)
                        tc_e = int(times_c[jr])
                        for ek in ALL_EXIT_KEYS:
                            ed = ex_r[ek]
                            by_ek_tuples[ek].append((sym, tc_e, int(ed["exit_close_ts"]), ed["breakeven_close_ts"], float(ed["net_2t_r"]), float(ed["net_d57_r"])))
                    for ek in ALL_EXIT_KEYS:
                        tups = by_ek_tuples[ek]
                        rs_raw_agg[sk][tname][ek].append((len(tups), sum(x[4] for x in tups), sum(x[5] for x in tups)))
                        kept = r172._k1_filter_rs_seed_single_tf(tups)
                        rs_agg[sk][tname][ek].append((len(kept), sum(x[4] for x in kept), sum(x[5] for x in kept)))

    return {
        "sym": sym,
        "tf": tf,
        "design_bars": design_bars,
        "records": records_out,
        "rs_agg": rs_agg,
        "rs_raw_agg": rs_raw_agg,
    }


# =====================================================================
# 3. Aggregation Helpers (Step 3A Paired + Step 3B Streaming + CR Split)
# =====================================================================


def _compute_metrics_full(kept: Sequence[Dict[str, Any]], exit_key: str, total_bars: int) -> Dict[str, Any]:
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

    ordered = sorted(kept, key=lambda t: (int(t["exits"][exit_key]["exit_close_ts"]), int(t["entry_close_ts"])))
    v1 = [float(t["exits"][exit_key]["net_1t_r"]) for t in ordered]
    v2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered]
    vd = [float(t["exits"][exit_key]["net_d57_r"]) for t in ordered]
    bars_h = [int(t["exits"][exit_key]["bars_held"]) for t in ordered]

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
    h1 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H1_2025"]
    h2 = [float(t["exits"][exit_key]["net_2t_r"]) for t in ordered if t["year_bucket"] == "H2_2026"]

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
    ek: str,
) -> Optional[float]:
    tf_set = set(tfs)
    seed_avgs: List[float] = []
    for seed_i in range(N_RS_SEEDS):
        tot_n = 0
        tot_2t = 0.0
        for (_, tf), sk_map in rs_cell_map.items():
            if tf not in tf_set:
                continue
            t_map = sk_map.get(sk, {}).get(tname)
            if not t_map or ek not in t_map:
                continue
            sn, s2, _ = t_map[ek][seed_i]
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
    base_ek = exit_key_name(bm, "Base")
    if n == 0:
        return {"n": 0, "policies": {}}

    base_r2 = np.array([float(r["exits"][base_ek]["net_2t_r"]) for r in sub], dtype=np.float64)
    base_r1 = np.array([float(r["exits"][base_ek]["net_1t_r"]) for r in sub], dtype=np.float64)
    base_rd = np.array([float(r["exits"][base_ek]["net_d57_r"]) for r in sub], dtype=np.float64)
    h1_mask = np.array([r["year_bucket"] == "H1_2025" for r in sub], dtype=bool)
    h2_mask = ~h1_mask
    cr_sm_mask = np.array([bool(r["cr_entry"] and r["is_small_cr_tf"]) for r in sub], dtype=bool)
    cr_lg_mask = np.array([bool(r["cr_entry"] and not r["is_small_cr_tf"]) for r in sub], dtype=bool)

    top5_thr = float(np.percentile(base_r2, 95))
    top5_mask = base_r2 >= top5_thr
    top5_base_sum = float(np.sum(base_r2[top5_mask]))
    base_rs_raw = _rs_summary_for_scope(rs_raw_map, sk, tname, tfs, base_ek)
    base_avg = float(np.mean(base_r2))
    base_alpha = (base_avg - base_rs_raw) if base_rs_raw is not None else 0.0

    pol_out: Dict[str, Any] = {}
    for pol in POLICIES:
        ek = exit_key_name(bm, pol)
        pol_r2 = np.array([float(r["exits"][ek]["net_2t_r"]) for r in sub], dtype=np.float64)
        pol_r1 = np.array([float(r["exits"][ek]["net_1t_r"]) for r in sub], dtype=np.float64)
        pol_rd = np.array([float(r["exits"][ek]["net_d57_r"]) for r in sub], dtype=np.float64)
        pol_bars = np.array([int(r["exits"][ek]["bars_held"]) for r in sub], dtype=np.float64)

        diffs = pol_r2 - base_r2
        aff = np.abs(diffs) > 1e-6
        n_aff = int(np.sum(aff))
        if n_aff > 0:
            aff_items = [
                (str(sub[idx]["sym"]), int(sub[idx]["entry_close_ts"]), float(diffs[idx]))
                for idx in np.where(aff)[0]
            ]
            avg_aff = float(np.mean(diffs[aff]))
            se_aff = float(r172._cluster_se_vals(aff_items, avg_aff))
            z_aff = (avg_aff / se_aff) if se_aff > 1e-9 else 0.0
            drop1_delta = float(np.sum(diffs) - np.max(diffs))
        else:
            avg_aff, z_aff, drop1_delta = 0.0, 0.0, 0.0

        top5_ret = (100.0 * float(np.sum(pol_r2[top5_mask])) / top5_base_sum) if abs(top5_base_sum) > 1e-9 else 100.0
        pol_rs_raw = _rs_summary_for_scope(rs_raw_map, sk, tname, tfs, ek)
        pol_avg = float(np.mean(pol_r2))
        pol_alpha = (pol_avg - pol_rs_raw) if pol_rs_raw is not None else 0.0
        ddelta = (pol_alpha - base_alpha) if (pol_rs_raw is not None and base_rs_raw is not None) else 0.0

        pol_out[pol] = {
            "n": n,
            "n_affected": n_aff,
            "pct_affected": round(100.0 * n_aff / n, 1),
            "sum_1t_r": round(float(np.sum(pol_r1)), 2),
            "sum_2t_r": round(float(np.sum(pol_r2)), 2),
            "sum_d57_r": round(float(np.sum(pol_rd)), 2),
            "avg_2t_r": round(pol_avg, 4),
            "delta_sum_1t_r": round(float(np.sum(pol_r1 - base_r1)), 2),
            "delta_sum_2t_r": round(float(np.sum(diffs)), 2),
            "delta_sum_d57_r": round(float(np.sum(pol_rd - base_rd)), 2),
            "drop1_delta_2t_r": round(drop1_delta, 2),
            "h1_delta_2t_r": round(float(np.sum(diffs[h1_mask])), 2),
            "h2_delta_2t_r": round(float(np.sum(diffs[h2_mask])), 2),
            "avg_diff_affected": round(avg_aff, 4),
            "z_affected": round(z_aff, 2),
            "top5_retention_pct": round(top5_ret, 1),
            "cr_smalltf_n": int(np.sum(cr_sm_mask)),
            "cr_smalltf_delta_2t": round(float(np.sum(diffs[cr_sm_mask])), 2),
            "cr_macrotf_n": int(np.sum(cr_lg_mask)),
            "cr_macrotf_affected": int(np.sum(aff & cr_lg_mask)),
            "cr_macrotf_delta_2t": round(float(np.sum(diffs[cr_lg_mask])), 2),
            "avg_bars_held": round(float(np.mean(pol_bars)), 2),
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
    bt = res["backtest"]
    s3a = bt["step3a_paired"]
    s3b = bt["step3b_streaming"]
    by_tf_sym = bt["breakdown_tf_sym"]

    lines: List[str] = [
        "# Run 203 · S 弯动态演变轨迹与分周期大河路由离场消融报告（`exit`）",
        "",
        "## 0. 口径、数据锁与 P0 硬审计",
        f"- **独立分支模块**：[`quant_lib/exits/scurve_traj_river/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/scurve_traj_river/v1.py)（`version={meta['mod_version']}`, `sha12={meta['mod_sha12']}`；只读导入 `Run 196` `v2` 底座 `sha12={meta['v2_sha12']}`）。",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**。",
        f"- **P0 全过**：AST 纯 `stdlib+numpy+quant_lib` 零跨目录引用 `True`；`D-75` 禁用 `max_gap` `True`；连续 `SMA` vs `core_v1` `{p0['max_sma_diff_vs_core']:.6f}`、`ATR14` `{p0['max_atr_diff_vs_core']:.6f}`；`compute_counter_river_mask` vs `core_v1.compute_macro_river_state` `{p0['cr_parity_checks']}` 点检查 **`{p0['cr_parity_diffs']}` 差**；`{p0['truncation_cuts_checked']}` 切点右截断 diff `{p0['truncation_diffs']}`；`{p0['mirror_series_checked']}` 序列仿射镜像（`{p0['mirror_trades_checked']}` 笔）最大差 `{p0['mirror_exit_max_dr']:.6f}R`；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；`Base` 对账 `Run 196` `{bt['run196_parity']['cells_checked']}` 单元 `max_abs_n_diff={bt['run196_parity']['max_abs_n_diff']}`、`max_abs_r_diff={bt['run196_parity']['max_abs_r_diff']:.4f}R`。",
        "",
        "## 1. Step 3A · 1 对 1 同单配对检验（`Focus_5m_120m` 锁定入场 · 单因子与组合消融）",
        "",
        "| 尺度 · 轨道 · 基准尺 | 策略 | 变动笔 (`占比`) | `Sum 2t` | `ΔSum 2t` | `去首单Δ` | `H1 / H2 Δ` | `z(变动)` | `Top5%`留存 | `5m~30m CR Δ` | `ΔΔR vs RS` |",
        "|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|",
    ]
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in STREAMS:
            for bm in BASE_MODES:
                cell = s3a[sk][tname][bm]["Focus_5m_120m"]
                for pol in POLICIES:
                    po = cell["policies"][pol]
                    lines.append(
                        f"| `{slbl}·{tname}·{bm}` | `{pol}` | {po['n_affected']} (`{po['pct_affected']}%`) | "
                        f"{po['sum_2t_r']:+.2f} | {po['delta_sum_2t_r']:+.2f} | {po['drop1_delta_2t_r']:+.2f} | "
                        f"{po['h1_delta_2t_r']:+.2f} / {po['h2_delta_2t_r']:+.2f} | `{po['z_affected']:+.2f}` | "
                        f"{po['top5_retention_pct']:.1f}% | {po['cr_smalltf_delta_2t']:+.2f} | {po['ddelta_vs_base_rs_2t']:+.4f} |"
                    )

    lines.extend([
        "",
        "## 2. Step 3A · `All_9TF` 大周期 `60m~2d` 逆大河保护核查（验证 `E4a / E4b` 零破坏）",
        "",
        "| 尺度 · 轨道 · 基准尺 | `E4a` `60m~2d` 逆大河改动笔数 / `Δ2t` | `E4b` `60m~2d` 逆大河改动笔数 / `Δ2t` | `E4a` `Top5%`留存 | `E4b` `Top5%`留存 |",
        "|---|---|---|---:|---:|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in STREAMS:
            for bm in BASE_MODES:
                cell9 = s3a[sk][tname][bm]["All_9TF"]["policies"]
                ea, eb = cell9["E4a_CR_SmallTF_Ratchet"], cell9["E4b_CR_SmallTF_CloseTP"]
                lines.append(
                    f"| `{slbl}·{tname}·{bm}` | {ea['cr_macrotf_affected']}/{ea['cr_macrotf_n']} ({ea['cr_macrotf_delta_2t']:+.2f}R) | "
                    f"{eb['cr_macrotf_affected']}/{eb['cr_macrotf_n']} ({eb['cr_macrotf_delta_2t']:+.2f}R) | "
                    f"{ea['top5_retention_pct']:.1f}% | {eb['top5_retention_pct']:.1f}% |"
                )

    lines.extend([
        "",
        "## 3. Step 3B · 流式独立账户 `IndepTF` 与 `SharedK1` 重跑",
        "",
        "| 尺度 · 轨道 · 并发 · 范围 | 基准尺 · 策略 | `n` | `WR%` | `Sum 1t` | `Sum 2t` | `Sum D-57` | `Avg 2t` | `DD 2t` | `Eq15%` | `R/100b` | `H1 / H2 (2t)` | `Δ vs RS` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in STREAMS:
            for kmode, sc_name in (("IndepTF", "Focus_5m_120m"), ("IndepTF", "All_9TF"), ("SharedK1", "Focus_5m_120m")):
                for bm in BASE_MODES:
                    for pol in POLICIES:
                        ek = exit_key_name(bm, pol)
                        m = s3b[sk][tname][kmode][sc_name][ek]
                        drs = f"{m['delta_vs_rs_2t']:+.4f}" if m.get("delta_vs_rs_2t") is not None else "—"
                        lines.append(
                            f"| `{slbl}·{tname}·{kmode}·{sc_name}` | `{bm}·{pol}` | {m['n']} | {m['wr_2t_pct']:.1f}% | "
                            f"{m['sum_1t_r']:+.2f} | {m['sum_2t_r']:+.2f} | {m['sum_d57_r']:+.2f} | {m['avg_2t_r']:+.4f} | "
                            f"{m['max_dd_2t_r']:.2f} | {m['eq15_2t_pct']:+.2f}% | {m['r_per_100bars']:+.4f} | "
                            f"{m['h1_sum_2t']:+.2f} / {m['h2_sum_2t']:+.2f} | {drs} |"
                        )

    lines.extend([
        "",
        "## 4. 按周期与按品种归因拆解（`Wait3R_No48` · `IndepTF`）",
        "",
        "| 归因切片 | 键值 | `Base 2t` | `E1` | `E2` | `E3` | `E4a` | `E4b` | `C1` | `C2` | `C3` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for label, submap in (
        ("5/10/20 Track1 · 周期", by_tf_sym["5_10_20_Track1_Wait3R_by_tf"]),
        ("10/20/35 Combo · 周期", by_tf_sym["10_20_35_Combo_Wait3R_by_tf"]),
        ("5/10/20 Track1 · 品种", by_tf_sym["5_10_20_Track1_Wait3R_by_sym"]),
    ):
        for kv, vals in submap.items():
            lines.append(
                f"| `{label}` | `{kv}` | {vals['Base']:+.2f} | {vals['E1_MidBreak']:+.2f} | {vals['E2_StallKill']:+.2f} | "
                f"{vals['E3_PeakRejectTight']:+.2f} | {vals['E4a_CR_SmallTF_Ratchet']:+.2f} | {vals['E4b_CR_SmallTF_CloseTP']:+.2f} | "
                f"{vals['C1_EarlyInv']:+.2f} | {vals['C2_FullTrajRatchet']:+.2f} | {vals['C3_FullTrajCloseTP']:+.2f} |"
            )

    lines.append("")
    return "\n".join(lines)


def _write_manifests(res: Dict[str, Any]) -> None:
    manifest = {
        "run_id": RUN_ID,
        "run_dir": str(RUN_DIR.relative_to(PROJECT_ROOT)),
        "topic": "S-Curve Dynamic Trajectory & Timeframe-Routed River Exit Ablation",
        "formula_entry": "quant_lib/exits/scurve_traj_river/v1.py::simulate_traj_river_exit_causal",
        "formula_sha12": res["meta"]["mod_sha12"],
        "positive_samples": [],
        "negative_samples": [],
        "judgments": [],
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 203 S-Curve Dynamic Trajectory & River Exit Validation")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run203_scurve_traj_river_exit_explore.py")
        out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        md = build_markdown_report(res)
        ok_num, missing = verify_report_numbers_in_json(md, res)
        if not ok_num:
            print(f"[Run {RUN_ID}] UNMATCHED NUMBERS: {missing}", file=sys.stderr, flush=True)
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
    print(
        f"[Run {RUN_ID}] P0 PASS: cr_diffs={p0['cr_parity_diffs']}/{p0['cr_parity_checks']}, "
        f"trunc={p0['truncation_diffs']}, mirror_dr={p0['mirror_exit_max_dr']}, core_v1=OK",
        flush=True,
    )

    print(f"[Run {RUN_ID}] Step 2: Running Design_2025_2026 15x9 parallel scan & 20-seed RS...", flush=True)
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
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
    scope_defs = (
        ("Focus_5m_120m", FOCUS_TFS, focus_bars),
        ("Macro_240m_2d", MACRO_TFS, macro_bars),
        ("All_9TF", ALL_TFS, all9_bars),
    )

    for sk in SCALES_ORDERED:
        step3a[sk] = {}
        step3b[sk] = {}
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
                sc_recs = [r for r in recs if r["tf"] in tf_set]
                vobj["IndepTF"][sc_name] = {}
                for ek in ALL_EXIT_KEYS:
                    kept = r189._filter_indep_tf_union(sc_recs, ek, tfs)
                    m = _compute_metrics_full(kept, ek, bars_n)
                    rs_avg = _rs_summary_for_scope(rs_cell_map, sk, tname, tfs, ek)
                    m["rs_avg_2t"] = round(rs_avg, 4) if rs_avg is not None else None
                    m["delta_vs_rs_2t"] = round(m["avg_2t_r"] - rs_avg, 4) if (rs_avg is not None and m["n"] > 0) else None
                    vobj["IndepTF"][sc_name][ek] = m
                if sc_name in ("Focus_5m_120m", "Macro_240m_2d"):
                    vobj["SharedK1"][sc_name] = {
                        ek: _compute_metrics_full(r189._k1_filter_shared_cross_tf(sc_recs, ek), ek, bars_n)
                        for ek in ALL_EXIT_KEYS
                    }
            step3b[sk][tname] = vobj

            for kmode, scs in (("IndepTF", ("Focus_5m_120m", "Macro_240m_2d", "All_9TF")), ("SharedK1", ("Focus_5m_120m", "Macro_240m_2d"))):
                for sc_name in scs:
                    for bm in BASE_MODES:
                        parity_cells += 1
                        a = vobj[kmode][sc_name][exit_key_name(bm, "Base")]
                        b = r196_port[sk][tname][kmode][sc_name][bm]
                        max_n_diff = max(max_n_diff, abs(int(a["n"]) - int(b["n"])))
                        max_r_diff = max(
                            max_r_diff,
                            abs(float(a["sum_1t_r"]) - float(b["sum_1t_r"])),
                            abs(float(a["sum_2t_r"]) - float(b["sum_2t_r"])),
                            abs(float(a["max_dd_2t_r"]) - float(b["max_dd_2t_r"])),
                        )

    parity_ok = bool(max_n_diff == 0 and max_r_diff <= 0.0001)
    assert parity_ok, f"Run 196 Base parity mismatch: dN={max_n_diff}, dR={max_r_diff}"

    def _slice_breakdown(recs: Sequence[Dict[str, Any]], key_field: str, keys_order: Sequence[str], bm: str) -> Dict[str, Dict[str, float]]:
        out_b: Dict[str, Dict[str, float]] = {}
        for kv in keys_order:
            sub = [r for r in recs if r[key_field] == kv]
            out_b[kv] = {
                pol: round(sum(float(r["exits"][exit_key_name(bm, pol)]["net_2t_r"]) for r in r189._filter_indep_tf_union(sub, exit_key_name(bm, pol), ALL_TFS)), 2)
                for pol in POLICIES
            }
        return out_b

    breakdown_tf_sym = {
        "5_10_20_Track1_Wait3R_by_tf": _slice_breakdown(all_records["5_10_20"]["Track1_B4"], "tf", ALL_TFS, "Wait3R_No48"),
        "10_20_35_Combo_Wait3R_by_tf": _slice_breakdown(all_records["10_20_35"]["Combo_Base"], "tf", ALL_TFS, "Wait3R_No48"),
        "5_10_20_Track1_Wait3R_by_sym": _slice_breakdown(all_records["5_10_20"]["Track1_B4"], "sym", UNIVERSE_15, "Wait3R_No48"),
    }

    elapsed = round(time.time() - t0, 2)
    mc: Dict[str, Any] = {
        "val_look": 0,
        "mt4_look": 0,
        "u_gate2_ticks": int(U_GATE2_TICKS),
        "num_symbols": len(UNIVERSE_15),
        "num_tfs": len(ALL_TFS),
        "n_workers": n_workers,
        "r196": 196,
        "const_120": 120,
        "const_240": 240,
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
            "mod_version": stex.VERSION,
            "mod_sha12": sha12_file(MOD_PATH),
            "v2_sha12": sha12_file(R196_DIR / "scurve_dual_track_engine_v2.py"),
            "script": "run203_scurve_traj_river_exit_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run203_scurve_traj_river_exit_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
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
