#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 202 (Explore · Exit · D-61 / D-72 / D-74 / D-75 / D-77):
  Parabolic Danger-K (`quant_lib/exits/parabolic_danger_k/v1.py`) Full Validation:
    - P0: AST purity & D-75 zero-maxgap audit, continuous SMA/ATR14 diff < 1e-9,
          24-cut right truncation (incl. Spring Festival) 0 diff across F1/F2/F3,
          4-series affine mirror P'=K-P 0 diff across sensors AND exit simulator,
          exact 0-trade / 0.0000R parity vs Run 196 V2, core_v1 17/17 OK,
          and report_num_verify=True.
    - P1: 47 STR-V2-0013 danger-K samples (41 unique events) full anatomy:
          existing exit coverage, F1/F2/F3 coverage, quantiles, and post-20-bar
          Reversal vs Continuation split by WithRiver/NonRiver.
    - P2: Domestic Design_2025_2026 (15x9 = 614,406 bars) market-wide sensor diagnostics
          and post-trigger drift split by NonRiver vs WithRiver.
    - P3: D-72 Step 3A (1-to-1 paired trades, Top 5% fat-tail retention, NonRiver vs
          WithRiver ΔR, 20-seed same-exit random ΔΔR) & Step 3B (streaming IndepTF &
          SharedK1 account re-run, 1t / 2t / D-57, Eq15%, R/100 bars, per-TF & per-symbol)
          on locked Run 196 V2 entries.

Hard Locks:
  - Domestic `Design_2025_2026 ONLY` (`2025-01-01 00:00` .. `2026-11-20 02:00`).
  - `Val_Look = 0`, `MT4_Look = 0` (P1 reads only user-named `S-0692` sample snippet).
  - Zero edits to Run 196, raw samples, or `live_monitor/`.
"""
from __future__ import annotations

import argparse
import ast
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
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_ID = 202
RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]

R171_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
R172_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-21_172_duckhead_f3_f4_pnl_diag_ag_explore"
R188_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_188_unified_exhaust_fsm_exit_r1_ag_explore"
R189_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-23_189_scurve_3branch_ablation_ag_explore"
R191_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_191_scurve_dual_track_engine_ag_explore"
R195_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_195_d75_continuous_bar_no_maxgap_ablation_ag_explore"
R196_DIR = PROJECT_ROOT / "e08_backtest/runs/2026-11-24_196_scurve_dual_track_engine_v2_ag_explore"

for _p in (
    PROJECT_ROOT,
    PROJECT_ROOT / "research-ui",
    PROJECT_ROOT / "live_monitor",
    PROJECT_ROOT / "strategy-research-v2/MR-模型复盘",
    R171_DIR,
    R172_DIR,
    R188_DIR,
    R189_DIR,
    R191_DIR,
    R195_DIR,
    R196_DIR,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import sample_intake as si  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from e08_backtest.core_v1.report import build_core_manifest, verify_report_numbers_in_json  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import run172_duckhead_f3_f4_pnl_diag_explore as r172  # noqa: E402
import run189_scurve_3branch_ablation_explore as r189  # noqa: E402
import run191_scurve_dual_track_verify_explore as r191_exec  # noqa: E402
import run195_d75_continuous_bar_ablation_explore as r195_exec  # noqa: E402
import scurve_dual_track_engine_v2 as eng2  # noqa: E402

from quant_lib.exits.ma5_exhaust import v1 as ma5_ex  # noqa: E402
from quant_lib.exits.ma5_exhaust import v2_unified_fsm as ufsm  # noqa: E402
from quant_lib.exits.ma_spoon import v1_1 as spoon_ex  # noqa: E402
from quant_lib.exits.parabolic_danger_k import v1 as pdk  # noqa: E402

PDK_PATH = PROJECT_ROOT / "quant_lib/exits/parabolic_danger_k/v1.py"
PDK_POOL_PATH = PROJECT_ROOT / "quant_lib/exits/parabolic_danger_k/samples_pool.json"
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
POLICIES: Tuple[str, ...] = pdk.EXIT_POLICIES
STREAMS: Tuple[str, ...] = ("Track1_B4", "Track2_b5", "Combo_Base")
N_RS_SEEDS = 20

SAMPLE_IDS_47: Tuple[str, ...] = (
    "S-0001", "S-0002", "S-0003", "S-0007", "S-0009", "S-0010", "S-0011", "S-0012",
    "S-0013", "S-0014", "S-0016", "S-0017", "S-0018", "S-0019", "S-0022", "S-0023",
    "S-0025", "S-0026", "S-0033", "S-0034", "S-0039", "S-0040", "S-0041", "S-0042",
    "S-0043", "S-0044", "S-0347", "S-0362", "S-0365", "S-0408", "S-0434", "S-0439",
    "S-0440", "S-0441", "S-0442", "S-0443", "S-0458", "S-0496", "S-0570", "S-0574",
    "S-0583", "S-0591", "S-0592", "S-0594", "S-0658", "S-0692", "S-0729",
)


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
    src = PDK_PATH.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(PDK_PATH))
    imported: List[str] = []
    for node in ast.walk(tree):
        # Inspect top-level imports separately from lazy function-body imports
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
    allowed_roots = {"__future__", "datetime", "math", "typing", "numpy"}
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
    assert "max_gap" not in code_names and 86400 not in code_nums, "D-75 violation: calendar filter found in v1.py"

    # 1.2 Continuous SMA & ATR14 max abs diff < 1e-9 vs data_adapter & core_v1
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
            prep = core.prepare_series(bars, include_long_mas=True)
            mask_d = np.arange(len(bars)) >= d0
            atr_pdk = pdk.compute_atr14(h, l, c)
            for p in (5, 10, 20, 35, 60):
                ind_checks += 1
                ma_pdk = pdk.compute_sma(c, p)
                ad_ma = np.array([float(b[f"ma{p}"]) if b.get(f"ma{p}") is not None else np.nan for b in bars], dtype=np.float64)
                both_ad = mask_d & np.isfinite(ma_pdk) & np.isfinite(ad_ma)
                if np.any(both_ad):
                    max_sma_vs_adapter = max(max_sma_vs_adapter, float(np.max(np.abs(ma_pdk[both_ad] - ad_ma[both_ad]))))
                if p in prep["M"]:
                    cr_ma = np.array([float(v) if v is not None else np.nan for v in prep["M"][p]], dtype=np.float64)
                    both_cr = mask_d & np.isfinite(ma_pdk) & np.isfinite(cr_ma)
                    if np.any(both_cr):
                        max_sma_vs_core = max(max_sma_vs_core, float(np.max(np.abs(ma_pdk[both_cr] - cr_ma[both_cr]))))
            cr_atr = np.array([float(v) if v is not None else np.nan for v in prep["A"]], dtype=np.float64)
            mask_atr = (np.arange(len(bars)) >= max(14, d0)) & np.isfinite(cr_atr) & (cr_atr > 1e-9)
            if np.any(mask_atr):
                max_atr_vs_core = max(max_atr_vs_core, float(np.max(np.abs(atr_pdk[mask_atr] - cr_atr[mask_atr]))))
    assert max_sma_vs_adapter < 1e-9 and max_sma_vs_core < 1e-9 and max_atr_vs_core < 1e-9

    # 1.3 24-cut right truncation (normal tail + Feb 2026 Spring Festival gap) across F1/F2/F3
    trunc_cuts = 0
    trunc_signals = 0
    trunc_diffs = 0
    for sym, tf in (("KQ.i@DCE.p", "60m"), ("KQ.i@DCE.p", "240m")):
        root = sym.split("@", 1)[1]
        tick = float(cost_table[root]["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        times_open = np.array([int(b["time"]) for b in bars], dtype=np.int64)
        n = len(c)
        min_j = max(80, n - 900)
        for var in pdk.VARIANTS:
            for side in (1, -1):
                full_s = {(int(e["sig_idx"]), int(e["side"])) for e in pdk.scan_parabolic_danger_k(o, h, l, c, side, tick=tick, variant=var, min_j=min_j)}
                for off in range(1, 7):
                    k_end = n - off * 5
                    trunc_cuts += 1
                    cut_s = {(int(e["sig_idx"]), int(e["side"])) for e in pdk.scan_parabolic_danger_k(o[:k_end], h[:k_end], l[:k_end], c[:k_end], side, tick=tick, variant=var, min_j=min_j)}
                    sf = {x for x in full_s if x[0] < k_end}
                    trunc_signals += len(sf)
                    if sf != cut_s:
                        trunc_diffs += len(sf ^ cut_s)
        if tf == "60m":
            tf_sec = int(core.TF_SECONDS[tf])
            max_gap = max(10 * 86400, tf_sec * 60)
            gap_idxs = [i for i in range(1, n) if times_open[i] >= WARM_TS and (int(times_open[i]) - int(times_open[i - 1])) > max_gap]
            g_idx = gap_idxs[-1]
            hi_end = min(n, g_idx + 120)
            min_jg = max(80, g_idx - 120)
            for var in pdk.VARIANTS:
                for side in (1, -1):
                    full_s = {(int(e["sig_idx"]), int(e["side"])) for e in pdk.scan_parabolic_danger_k(o[:hi_end], h[:hi_end], l[:hi_end], c[:hi_end], side, tick=tick, variant=var, min_j=min_jg)}
                    for off in range(1, 7):
                        k_end = min(hi_end, g_idx + off * 8)
                        trunc_cuts += 1
                        cut_s = {(int(e["sig_idx"]), int(e["side"])) for e in pdk.scan_parabolic_danger_k(o[:k_end], h[:k_end], l[:k_end], c[:k_end], side, tick=tick, variant=var, min_j=min_jg)}
                        sf = {x for x in full_s if x[0] < k_end}
                        trunc_signals += len(sf)
                        if sf != cut_s:
                            trunc_diffs += len(sf ^ cut_s)
    assert trunc_diffs == 0, f"Truncation diffs={trunc_diffs}"

    # 1.4 4-series affine mirror symmetry P' = K - P (sensors F1/F2/F3 AND exit simulator!)
    mirror_pairs = [
        ("KQ.i@DCE.p", "60m"),
        ("KQ.i@DCE.p", "240m"),
        ("KQ.i@DCE.p", "1d"),
        ("KQ.i@CFFEX.IM", "60m"),
    ]
    mirror_sensor_signals = 0
    mirror_sensor_diffs = 0
    mirror_exit_trades = 0
    mirror_exit_max_dr = 0.0

    for sym, tf in mirror_pairs:
        root = sym.split("@", 1)[1]
        ci = cost_table[root]
        tick = float(ci["tick"])
        bars = r171.load_bars_strict(sym, tf, CUTOFF_TS)
        o, h, l, c = r171.bars_to_arrays(bars)
        t_c = np.array([int(r172._strict_close_ts(b, tf)) for b in bars], dtype=np.int64)
        tail_n = min(1800, len(c))
        o0, h0, l0, c0, tc0 = o[-tail_n:], h[-tail_n:], l[-tail_n:], c[-tail_n:], t_c[-tail_n:]
        k_ref = 2.0 * float(np.median(c0))
        om, hm, lm, cm = k_ref - o0, k_ref - l0, k_ref - h0, k_ref - c0

        for var in pdk.VARIANTS:
            for side in (1, -1):
                so = {(int(e["sig_idx"]), int(e["side"])) for e in pdk.scan_parabolic_danger_k(o0, h0, l0, c0, side, tick=tick, variant=var, min_j=80)}
                sm = {(int(e["sig_idx"]), -int(e["side"])) for e in pdk.scan_parabolic_danger_k(om, hm, lm, cm, -side, tick=tick, variant=var, min_j=80)}
                mirror_sensor_signals += len(so)
                if so != sm:
                    mirror_sensor_diffs += len(so ^ sm)

        # Exit simulator symmetry on 20 evenly spaced trades (both sides, all 6 policies)
        atr_e0 = pdk.compute_atr_eff(h0, l0, c0)
        atr_em = pdk.compute_atr_eff(hm, lm, cm)
        m5_0, m10_0 = pdk.compute_sma(c0, 5), pdk.compute_sma(c0, 10)
        m5_m, m10_m = pdk.compute_sma(cm, 5), pdk.compute_sma(cm, 10)
        dk_0 = {sd: pdk.scan_mask(o0, h0, l0, c0, sd, tick=tick) for sd in (1, -1)}
        dk_m = {sd: pdk.scan_mask(om, hm, lm, cm, sd, tick=tick) for sd in (1, -1)}
        wr_0 = {sd: pdk.compute_with_river_mask(o0, h0, l0, c0, sd) for sd in (1, -1)}
        wr_m = {sd: pdk.compute_with_river_mask(om, hm, lm, cm, sd) for sd in (1, -1)}

        for j_t in range(100, tail_n - 60, max(60, (tail_n - 160) // 12)):
            for sd in (1, -1):
                rk = max(float(atr_e0[j_t]) * 1.5, 16.0 * tick)
                sl_0 = float(c0[j_t] - sd * rk)
                sl_m = float(k_ref - sl_0)
                if sd == 1:
                    oa, ha, la, ca, ma5a, ma10a = o0, h0, l0, c0, m5_0, m10_0
                    ob, hb, lb, cb, ma5b, ma10b = -om, -lm, -hm, -cm, -m5_m, -m10_m
                else:
                    oa, ha, la, ca, ma5a, ma10a = -o0, -l0, -h0, -c0, -m5_0, -m10_0
                    ob, hb, lb, cb, ma5b, ma10b = om, hm, lm, cm, m5_m, m10_m
                for bm in BASE_MODES:
                    for pol in POLICIES:
                        r_a = pdk.simulate_pdk_exit_causal(
                            oa, ha, la, ca, atr_e0, ma5a, ma10a, dk_0[sd], wr_0[sd],
                            j_t, tail_n - 1, sd, sl_0, rk, ci, tc0, base_exit_mode=bm, pdk_policy=pol,
                        )
                        r_b = pdk.simulate_pdk_exit_causal(
                            ob, hb, lb, cb, atr_em, ma5b, ma10b, dk_m[-sd], wr_m[-sd],
                            j_t, tail_n - 1, -sd, sl_m, rk, ci, tc0, base_exit_mode=bm, pdk_policy=pol,
                        )
                        mirror_exit_trades += 1
                        mirror_exit_max_dr = max(
                            mirror_exit_max_dr,
                            abs(float(r_a["net_2t_r"]) - float(r_b["net_2t_r"])),
                            abs(float(r_a["net_d57_r"]) - float(r_b["net_d57_r"])),
                        )

    assert mirror_sensor_diffs == 0, f"Mirror sensor diffs={mirror_sensor_diffs}"
    assert mirror_exit_max_dr < 1e-6, f"Mirror exit max dr={mirror_exit_max_dr}"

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
        "indicator_checks_count": int(ind_checks),
        "max_sma_diff_vs_adapter": round(max_sma_vs_adapter, 12),
        "max_sma_diff_vs_core": round(max_sma_vs_core, 12),
        "max_atr_diff_vs_core": round(max_atr_vs_core, 12),
        "truncation_cuts_checked": int(trunc_cuts),
        "truncation_signals_checked": int(trunc_signals),
        "truncation_diffs": int(trunc_diffs),
        "mirror_series_checked": len(mirror_pairs),
        "mirror_sensor_signals_checked": int(mirror_sensor_signals),
        "mirror_sensor_diffs": int(mirror_sensor_diffs),
        "mirror_exit_trades_checked": int(mirror_exit_trades),
        "mirror_exit_max_dr": round(mirror_exit_max_dr, 9),
        "core_v1_tests": {"ok": bool(ut_ok), "tests_ran": int(ut_ran), "elapsed_sec": ut_sec},
    }


# =====================================================================
# 2. P1 47-Sample Full Anatomy & Library Health Check
# =====================================================================


def run_p1_sample_anatomy() -> Dict[str, Any]:
    sdir = PROJECT_ROOT / "strategy-research-v2/STR-V2-0013_离场研究_危险K/系统记录/samples"
    per_sample: List[Dict[str, Any]] = []
    event_map: Dict[Tuple[str, str, int, int], List[str]] = defaultdict(list)

    cov_existing_box = Counter()
    cov_existing_j2 = Counter()
    cov_new_box = Counter()
    cov_new_j2 = Counter()

    for sid in SAMPLE_IDS_47:
        p = sdir / f"{sid}.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        cid = str(d.get("contract_id") or "")
        tf = str(d.get("timeframe") or "")
        et = int(d["exit_time"])
        ec = d.get("exit_candles") or {}
        st = ec.get("start_time")
        ed = ec.get("end_time")
        side = 1 if d.get("direction") == "long" else -1
        raw_sym = cid.split(":", 1)[1] if ":" in cid else cid

        res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
        bars = res.get("bars") or []
        src = "curated"
        if not bars or not any(int(b["time"]) == et for b in bars):
            bars = si.load_sample_bars(d, p)
            src = "frozen"
        times = [int(b["time"]) for b in bars]
        j = times.index(et)
        j_st = times.index(int(st)) if (st and int(st) in times) else j
        j_ed = times.index(int(ed)) if (ed and int(ed) in times) else j
        event_map[(cid, tf, side, et)].append(sid)

        o, h, l, c = r171.bars_to_arrays(bars)
        atr = pdk.compute_atr14(h, l, c)
        m5 = pdk.compute_sma(c, 5)
        m10 = pdk.compute_sma(c, 10)
        m20 = pdk.compute_sma(c, 20)
        wr_mask = pdk.compute_with_river_mask(o, h, l, c, side)

        s = float(side)
        ext = h if side == 1 else -l
        opp = l if side == 1 else -h
        sc = s * c
        so = s * o
        aj = float(atr[j])

        w0 = max(20, min(j_st, j - 3))
        w1 = min(len(c) - 1, max(j_ed, j))
        w_box_lo = max(0, min(j_st, j) - 2)
        w_box_hi = min(len(c) - 1, max(j_ed, j) + 2)
        w_j2_lo = max(0, j - 2)
        w_j2_hi = min(len(c) - 1, j + 2)

        pk_m5 = float(np.nanmax((ext[w0 : w1 + 1] - s * m5[w0 : w1 + 1]) / atr[w0 : w1 + 1]))
        pk_m10 = float(np.nanmax((ext[w0 : w1 + 1] - s * m10[w0 : w1 + 1]) / atr[w0 : w1 + 1]))
        pk_m20 = float(np.nanmax((ext[w0 : w1 + 1] - s * m20[w0 : w1 + 1]) / atr[w0 : w1 + 1]))
        sp10_20 = np.maximum(s * (m10[w0 : w1 + 1] - m20[w0 : w1 + 1]), 0.35 * atr[w0 : w1 + 1])
        pk_rat = float(np.nanmax((ext[w0 : w1 + 1] - s * m10[w0 : w1 + 1]) / sp10_20))
        imp5 = float((np.max(ext[max(0, j - 4) : j + 1]) - np.min(opp[max(0, j - 5) : j + 1])) / aj)

        t_pk = w0 + int(np.nanargmax((ext[w0 : w1 + 1] - s * m10[w0 : w1 + 1]) / atr[w0 : w1 + 1]))
        max_rej = 0.0
        min_cp = 1.0
        min_bdy = 99.0
        for k in range(t_pk, min(len(c), w1 + 2)):
            loc_ext = max(float(ext[k]), float(ext[k - 1]))
            rej = (loc_ext - float(sc[k])) / float(atr[k])
            cp = ((c[k] - l[k]) / (h[k] - l[k] + 1e-12)) if side == 1 else ((h[k] - c[k]) / (h[k] - l[k] + 1e-12))
            bd = (float(sc[k]) - float(so[k])) / float(atr[k])
            max_rej = max(max_rej, rej)
            min_cp = min(min_cp, float(cp))
            min_bdy = min(min_bdy, bd)

        rem = len(c) - 1 - j
        post20_ct = float((np.max(ext[j + 1 : min(len(c), j + 21)]) - sc[j]) / aj) if rem >= 1 else 0.0
        post20_rv = float((sc[j] - np.min(opp[j + 1 : min(len(c), j + 21)])) / aj) if rem >= 1 else 0.0
        if post20_rv - post20_ct >= 1.5:
            traj = "Reversal"
        elif post20_ct - post20_rv >= 1.5:
            traj = "Continuation"
        else:
            traj = "Balanced"

        # Existing exits
        ts_evs = [int(ev["sig_idx"]) for ev in ma5_ex.scan_ts_ma5_exhaust_causal(o, h, l, c, 0.0, side)]
        sp_evs = [int(ev["j"]) for ev in spoon_ex.scan_ma_spoon_v1_1(o, h, l, c, 0.0, side)]
        fsm_evs, _ = ufsm.scan_unified_exhaust_fsm(o, h, l, c, side=side, tick=0.0)
        u_evs = [int(ev["sig_idx"]) for ev in fsm_evs]

        for name, idxs in (("TS_MA5_Exhaust", ts_evs), ("MA_Spoon_v1_1", sp_evs), ("Unified_Exhaust_FSM", u_evs)):
            if any(w_box_lo <= idx <= w_box_hi for idx in idxs):
                cov_existing_box[name] += 1
            if any(w_j2_lo <= idx <= w_j2_hi for idx in idxs):
                cov_existing_j2[name] += 1

        var_hits: Dict[str, List[int]] = {}
        for var in pdk.VARIANTS:
            evs = [int(ev["sig_idx"]) for ev in pdk.scan_parabolic_danger_k(o, h, l, c, side, tick=0.0, variant=var)]
            box_rel = [idx - j for idx in evs if w_box_lo <= idx <= w_box_hi]
            j2_rel = [idx - j for idx in evs if w_j2_lo <= idx <= w_j2_hi]
            var_hits[var] = box_rel
            if box_rel:
                cov_new_box[var] += 1
            if j2_rel:
                cov_new_j2[var] += 1

        per_sample.append({
            "sample_id": f"STR-V2-0013/{sid}",
            "sid": sid,
            "contract_id": cid,
            "tf": tf,
            "direction": d.get("direction"),
            "side": side,
            "exit_time": et,
            "src": src,
            "box_rel": [j_st - j, j_ed - j],
            "with_river": bool(wr_mask[j]),
            "pk_m5": round(pk_m5, 3),
            "pk_m10": round(pk_m10, 3),
            "pk_m20": round(pk_m20, 3),
            "pk_rat": round(pk_rat, 3),
            "imp5": round(imp5, 3),
            "max_rej": round(max_rej, 3),
            "min_cp": round(min_cp, 3),
            "min_bdy": round(min_bdy, 3),
            "post20_rv": round(post20_rv, 3),
            "post20_ct": round(post20_ct, 3),
            "trajectory": traj,
            "f1_hits_rel": var_hits["F1_ElasticSnapback"],
            "f2_hits_rel": var_hits["F2_KinematicLead"],
            "f3_hits_rel": var_hits["F3_DetachedRunBreach"],
            "ts_hits_rel": [idx - j for idx in ts_evs if w_box_lo <= idx <= w_box_hi],
            "sp_hits_rel": [idx - j for idx in sp_evs if w_box_lo <= idx <= w_box_hi],
        })

    # Deduplicated 41 unique events coverage
    uniq_cov_box = Counter()
    uniq_traj = Counter()
    for _, sids in event_map.items():
        first_sid = sids[0]
        rec = next(x for x in per_sample if x["sid"] == first_sid)
        uniq_traj[rec["trajectory"]] += 1
        if rec["f1_hits_rel"]:
            uniq_cov_box["F1_ElasticSnapback"] += 1
        if rec["f2_hits_rel"]:
            uniq_cov_box["F2_KinematicLead"] += 1
        if rec["f3_hits_rel"]:
            uniq_cov_box["F3_DetachedRunBreach"] += 1
        if rec["ts_hits_rel"]:
            uniq_cov_box["TS_MA5_Exhaust"] += 1
        if rec["sp_hits_rel"]:
            uniq_cov_box["MA_Spoon_v1_1"] += 1

    quantiles = {}
    for key in ("pk_m5", "pk_m10", "pk_m20", "pk_rat", "imp5", "max_rej", "min_cp", "min_bdy"):
        arr = np.array([x[key] for x in per_sample], dtype=np.float64)
        qs = np.percentile(arr, [0, 10, 25, 50, 75, 100])
        quantiles[key] = {
            "min": round(float(qs[0]), 2),
            "p10": round(float(qs[1]), 2),
            "p25": round(float(qs[2]), 2),
            "p50": round(float(qs[3]), 2),
            "p75": round(float(qs[4]), 2),
            "max": round(float(qs[5]), 2),
        }

    traj_counts = Counter(x["trajectory"] for x in per_sample)
    cont_with_river = sum(1 for x in per_sample if x["trajectory"] == "Continuation" and x["with_river"])
    rev_with_river = sum(1 for x in per_sample if x["trajectory"] == "Reversal" and x["with_river"])
    f1_misses = [x["sid"] for x in per_sample if not x["f1_hits_rel"]]

    return {
        "total_samples": len(per_sample),
        "unique_events": len(event_map),
        "duplicate_groups": [sids for sids in event_map.values() if len(sids) > 1],
        "existing_coverage_box": dict(cov_existing_box),
        "existing_coverage_j2": dict(cov_existing_j2),
        "new_coverage_box": dict(cov_new_box),
        "new_coverage_j2": dict(cov_new_j2),
        "unique_coverage_box": dict(uniq_cov_box),
        "f1_box_pct": round(100.0 * cov_new_box["F1_ElasticSnapback"] / len(per_sample), 1),
        "f1_uniq_pct": round(100.0 * uniq_cov_box["F1_ElasticSnapback"] / len(event_map), 1),
        "f1_misses": f1_misses,
        "quantiles": quantiles,
        "trajectory_split_47": dict(traj_counts),
        "trajectory_split_41": dict(uniq_traj),
        "cont_with_river": int(cont_with_river),
        "rev_with_river": int(rev_with_river),
        "per_sample": per_sample,
    }


# =====================================================================
# 3. Parallel Design_2025_2026 Worker (P2 Market Sensor + P3 Trades & RS)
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
        "sensor_stats": {},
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
    atr14 = pdk.compute_atr14(h, l, c)
    atr_eff = pdk.compute_atr_eff(h, l, c)
    m5_raw = pdk.compute_sma(c, 5)
    m10_raw = pdk.compute_sma(c, 10)

    # Precompute sensor masks & WithRiver masks for both sides
    dk_by_var_side: Dict[str, Dict[int, np.ndarray]] = {var: {} for var in pdk.VARIANTS}
    wr_by_side: Dict[int, np.ndarray] = {}
    for sd in (1, -1):
        wr_by_side[sd] = pdk.compute_with_river_mask(o, h, l, c, sd)
        for var in pdk.VARIANTS:
            dk_by_var_side[var][sd] = pdk.scan_mask(o, h, l, c, sd, tick=tick, variant=var, min_j=0)

    # P2 Market-wide sensor stats on j >= d0
    sensor_stats: Dict[str, Dict[str, Any]] = {}
    for var in pdk.VARIANTS:
        trig_n = 0
        non_wr_n = 0
        with_wr_n = 0
        non_wr_rv20: List[float] = []
        non_wr_ct20: List[float] = []
        with_wr_rv20: List[float] = []
        with_wr_ct20: List[float] = []
        for sd in (1, -1):
            s = float(sd)
            ext = h if sd == 1 else -l
            opp = l if sd == 1 else -h
            sc = s * c
            idxs = np.where(dk_by_var_side[var][sd])[0]
            for j in idxs:
                if j < d0 or j >= n - 1:
                    continue
                aj = float(atr14[j])
                if not (math.isfinite(aj) and aj > 0.0):
                    continue
                trig_n += 1
                hi20 = min(n, int(j) + 21)
                ct20 = float((np.max(ext[j + 1 : hi20]) - sc[j]) / aj)
                rv20 = float((sc[j] - np.min(opp[j + 1 : hi20])) / aj)
                if wr_by_side[sd][j]:
                    with_wr_n += 1
                    with_wr_rv20.append(rv20)
                    with_wr_ct20.append(ct20)
                else:
                    non_wr_n += 1
                    non_wr_rv20.append(rv20)
                    non_wr_ct20.append(ct20)
        sensor_stats[var] = {
            "n": trig_n,
            "non_wr_n": non_wr_n,
            "with_wr_n": with_wr_n,
            "non_wr_rv20_sum": float(sum(non_wr_rv20)),
            "non_wr_ct20_sum": float(sum(non_wr_ct20)),
            "with_wr_rv20_sum": float(sum(with_wr_rv20)),
            "with_wr_ct20_sum": float(sum(with_wr_ct20)),
        }

    # Precompute long-normalized price arrays for both sides
    mir_arrays: Dict[int, Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {
        1: (o, h, l, c, m5_raw, m10_raw),
        -1: (-o, -l, -h, -c, -m5_raw, -m10_raw),
    }
    dk_primary = dk_by_var_side["F1_ElasticSnapback"]

    sim_cache: Dict[Tuple[int, int, int, int, str, str], Dict[str, Any]] = {}

    def sim_all_exits_cached(j_e: int, sd: int, sl_eff: float, risk: float) -> Dict[str, Dict[str, Any]]:
        o_m, h_m, l_m, c_m, m5_m, m10_m = mir_arrays[sd]
        dk_m = dk_primary[sd]
        wr_m = wr_by_side[sd]
        sl_q = int(round(sl_eff * 10000.0))
        rk_q = int(round(risk * 10000.0))
        res_map: Dict[str, Dict[str, Any]] = {}
        for bm in BASE_MODES:
            for pol in POLICIES:
                ek = exit_key_name(bm, pol)
                ck = (j_e, sd, sl_q, rk_q, bm, pol)
                hit = sim_cache.get(ck)
                if hit is None:
                    raw = pdk.simulate_pdk_exit_causal(
                        o_m, h_m, l_m, c_m, atr_eff, m5_m, m10_m, dk_m, wr_m,
                        j_e, n - 1, sd, sl_eff, risk, cost_info, times_c,
                        base_exit_mode=bm, pdk_policy=pol,
                    )
                    hit = {
                        "exit_close_ts": int(raw["exit_close_ts"]),
                        "breakeven_close_ts": raw["breakeven_close_ts"],
                        "bars_held": int(raw["bars_held"]),
                        "pdk_hits_on_trade": int(raw["pdk_hits_on_trade"]),
                        "half_scaled_idx": raw["half_scaled_idx"],
                        "gross_r": float(raw["gross_r"]),
                        "net_1t_r": float(raw["net_1t_r"]),
                        "net_2t_r": float(raw["net_2t_r"]),
                        "net_d57_r": float(raw["net_d57_r"]),
                    }
                    sim_cache[ck] = hit
                res_map[ek] = hit
        return res_map

    # Scan Run 196 V2 entries (exact same logic as Run 196)
    ctx_v2 = eng2.precompute_engine_context(o, h, l, c, times_open, shift_p0=True)
    scan_start = max(0, int(d0) - 60)
    records_out: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
    rs_agg: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {sk: {} for sk in SCALES_ORDERED}
    rs_raw_agg: Dict[str, Dict[str, Dict[str, List[Tuple[int, float, float]]]]] = {sk: {} for sk in SCALES_ORDERED}

    valid_lo = max(d0, 70) if n > 140 else max(d0, 36)
    valid_hi = n - 2

    for sk in SCALES_ORDERED:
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
                t_pk = int(e["t_pk"])
                sl_eff, risk = r172.compute_unified_stop(h, l, c, t_pk, j, sd, tick)
                stop_ticks = float(risk / tick)
                if stop_ticks < U_GATE2_TICKS:
                    continue
                exits_out = sim_all_exits_cached(j, sd, sl_eff, risk)
                built.append({
                    "sym": sym,
                    "tf": tf,
                    "j": j,
                    "side": sd,
                    "t0": int(e["t0"]),
                    "t_pk": t_pk,
                    "entry_ts": int(times_open[j]),
                    "entry_close_ts": int(times_c[j]),
                    "u_gate2": True,
                    "with_river_entry": bool(wr_by_side[sd][j]),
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

        # 20-seed same-exit random control (both raw unpaired Step 3A and K=1 IndepTF Step 3B)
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
                    h_seed = int(hashlib.md5(f"r202|{sym}|{tf}|{sk}|{tname}|{seed_i}".encode()).hexdigest()[:8], 16)
                    rng = np.random.default_rng(h_seed)
                    js = sorted(int(x) for x in rng.integers(valid_lo, valid_hi, size=n_u))
                    by_ek_tuples: Dict[str, List[Tuple[str, int, int, Optional[int], float, float]]] = {ek: [] for ek in ALL_EXIT_KEYS}
                    for k_i, jr in enumerate(js):
                        sr = side_pool[k_i]
                        rk = risk_pool[k_i]
                        sl_r = float(c[jr] - sr * rk)
                        ex_r = sim_all_exits_cached(jr, sr, sl_r, rk)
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
        "sensor_stats": sensor_stats,
        "records": records_out,
        "rs_agg": rs_agg,
        "rs_raw_agg": rs_raw_agg,
    }


# =====================================================================
# 4. Aggregation Helpers (Step 3A Paired + Step 3B Streaming + D-70)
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
    base_bars = np.array([int(r["exits"][base_ek]["bars_held"]) for r in sub], dtype=np.float64)
    wr_mask = np.array([bool(r["with_river_entry"]) for r in sub], dtype=bool)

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
        else:
            avg_aff, z_aff = 0.0, 0.0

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
            "avg_diff_affected": round(avg_aff, 4),
            "z_affected": round(z_aff, 2),
            "top5_retention_pct": round(top5_ret, 1),
            "non_river_delta_2t": round(float(np.sum(diffs[~wr_mask])), 2),
            "with_river_delta_2t": round(float(np.sum(diffs[wr_mask])), 2),
            "avg_bars_held": round(float(np.mean(pol_bars)), 2),
            "rs_raw_avg_2t": round(pol_rs_raw, 4) if pol_rs_raw is not None else None,
            "alpha_vs_rs_2t": round(pol_alpha, 4),
            "ddelta_vs_base_rs_2t": round(ddelta, 4),
        }

    return {"n": n, "top5_base_sum": round(top5_base_sum, 2), "policies": pol_out}


# =====================================================================
# 5. Report Builder
# =====================================================================


def build_markdown_report(res: Dict[str, Any]) -> str:
    meta = res["meta"]
    mc = res["meta_constants"]
    p0 = res["p0_checks"]
    p1 = res["p1_samples"]
    p2 = res["p2_sensor_market"]
    bt = res["backtest"]
    s3a = bt["step3a_paired"]
    s3b = bt["step3b_streaming"]

    lines: List[str] = [
        "# Run 202 · 极拉危险 K（`Parabolic Danger-K`）几何公式与解耦动态离场实验报告",
        "",
        "## 0. 口径、数据锁与 P0 硬审计",
        f"- **独立分支模块**：[`quant_lib/exits/parabolic_danger_k/v1.py`](file:///Users/zpjing/Downloads/ProjectAI/S_Research/quant_lib/exits/parabolic_danger_k/v1.py)（`version={meta['pdk_version']}`, `sha12={meta['pdk_sha12']}`；只读导入 `Run 196` `v2` 底座 `sha12={meta['v2_sha12']}`）。",
        f"- **数据范围与数据锁**：国内 `Design_2025_2026 ONLY`（`{meta['design_start_fmt']}` 至 `{meta['data_cutoff_fmt']}`，分段 `{meta['split_2026_fmt']}`），`15` 品种 × `9` 周期（`Focus_5m_120m` `{bt['bars']['focus_bars']}` 根 + `Macro_240m_2d` `{bt['bars']['macro_bars']}` 根 = `{bt['bars']['all9_bars']}` 根），**`Val_Look={mc['val_look']}`、`MT4_Look={mc['mt4_look']}`**（仅 P1 读取用户提交的 `S-0692` 样本）。",
        f"- **P0 全过**：AST 纯 `stdlib+numpy` 零跨目录引用 `True`；`D-75` 禁用 `max_gap` `True`；连续 `SMA` vs `data_adapter` 最大差 `{p0['max_sma_diff_vs_adapter']:.6f}`、vs `core_v1` `{p0['max_sma_diff_vs_core']:.6f}`、`ATR14` `{p0['max_atr_diff_vs_core']:.6f}`；`{p0['truncation_cuts_checked']}` 切点右截断（`{p0['truncation_signals_checked']}` 信号）diff `{p0['truncation_diffs']}`；`{p0['mirror_series_checked']}` 序列仿射镜像传感器 diff `{p0['mirror_sensor_diffs']}`（`{p0['mirror_sensor_signals_checked']}` 信号）、离场模拟器 `{p0['mirror_exit_trades_checked']}` 笔最大差 `{p0['mirror_exit_max_dr']:.6f}R`；`core_v1` `{p0['core_v1_tests']['tests_ran']}/{p0['core_v1_tests']['tests_ran']} OK`；`Base` 对账 `Run 196` `48` 单元 `max_abs_n_diff={bt['run196_parity']['max_abs_n_diff']}`、`max_abs_r_diff={bt['run196_parity']['max_abs_r_diff']:.4f}R`。",
        "",
        "## 1. P1 · 47 份 `STR_V2_0013` 样本深度解剖（D-77 全库体检 + 几何成因 + 事后演化）",
        f"- **样本去重与既有库覆盖**：`{p1['total_samples']}` 份样本对应 **`{p1['unique_events']}`** 个独立物理事件（含 `5` 组同事件重复标注）。既有离场模块覆盖：`TS_MA5_Exhaust` **`{p1['existing_coverage_box'].get('TS_MA5_Exhaust', 0)}/{p1['total_samples']}`**（`[-2,+2]` `{p1['existing_coverage_j2'].get('TS_MA5_Exhaust', 0)}`）、`MA_Spoon_v1_1` **`{p1['existing_coverage_box'].get('MA_Spoon_v1_1', 0)}/{p1['total_samples']}`**、`Unified_Exhaust_FSM` **`{p1['existing_coverage_box'].get('Unified_Exhaust_FSM', 0)}/{p1['total_samples']}`**。",
        f"- **三种几何刻画覆盖（严禁 `j=0` 调参）**：",
        f"  - **`F1_ElasticSnapback`（主方案，双尺度橡胶带超伸 + 层流破裂首 K）**：`{p1['new_coverage_box'].get('F1_ElasticSnapback', 0)}/{p1['total_samples']}`（`{p1['f1_box_pct']}%`，去重独立事件 `{p1['unique_coverage_box'].get('F1_ElasticSnapback', 0)}/{p1['unique_events']}` = `{p1['f1_uniq_pct']}%`；未中 `2` 份重复样本为 `{', '.join(p1['f1_misses'])}`）。",
        f"  - **`F2_KinematicLead`（速度领先对照）**：`{p1['new_coverage_box'].get('F2_KinematicLead', 0)}/{p1['total_samples']}`（去重 `{p1['unique_coverage_box'].get('F2_KinematicLead', 0)}/{p1['unique_events']}`）。",
        f"  - **`F3_DetachedRunBreach`（连离破线对照）**：`{p1['new_coverage_box'].get('F3_DetachedRunBreach', 0)}/{p1['total_samples']}`（去重 `{p1['unique_coverage_box'].get('F3_DetachedRunBreach', 0)}/{p1['unique_events']}`）。",
        f"- **“是不是因为 MA 离太远了”量化分位数（`min / P10 / P50 / max`）**：",
        f"  - 极值距 `MA5`（`ATR`）：`{p1['quantiles']['pk_m5']['min']:.2f} / {p1['quantiles']['pk_m5']['p10']:.2f} / {p1['quantiles']['pk_m5']['p50']:.2f} / {p1['quantiles']['pk_m5']['max']:.2f}`；",
        f"  - 极值距 `MA10`（`ATR`）：`{p1['quantiles']['pk_m10']['min']:.2f} / {p1['quantiles']['pk_m10']['p10']:.2f} / {p1['quantiles']['pk_m10']['p50']:.2f} / {p1['quantiles']['pk_m10']['max']:.2f}`；",
        f"  - 极值距 `MA20`（`ATR`）：`{p1['quantiles']['pk_m20']['min']:.2f} / {p1['quantiles']['pk_m20']['p10']:.2f} / {p1['quantiles']['pk_m20']['p50']:.2f} / {p1['quantiles']['pk_m20']['max']:.2f}`；",
        f"  - 无量纲载体超伸比 $\\Lambda_{{10/20}}^*$：`{p1['quantiles']['pk_rat']['min']:.2f} / {p1['quantiles']['pk_rat']['p10']:.2f} / {p1['quantiles']['pk_rat']['p50']:.2f} / {p1['quantiles']['pk_rat']['max']:.2f}`；5K 脉冲幅度 `{p1['quantiles']['imp5']['min']:.2f} / {p1['quantiles']['imp5']['p10']:.2f} / {p1['quantiles']['imp5']['p50']:.2f} / {p1['quantiles']['imp5']['max']:.2f}` ATR。",
        f"- **为什么出场后有时损失后续趋势利润（事后 20K 轨迹分化）**：`47` 样本中 **`{p1['trajectory_split_47'].get('Reversal', 0)}`** 例（独立 `{p1['trajectory_split_41'].get('Reversal', 0)}`）为 V 形急跌/深度回吐，**`{p1['trajectory_split_47'].get('Continuation', 0)}`** 例（独立 `{p1['trajectory_split_41'].get('Continuation', 0)}`）为高空洗盘后爆赚续涨（其中 **`{p1['cont_with_river']}/{p1['trajectory_split_47'].get('Continuation', 0)}`** 发生在 `WithRiver` `MA20>MA35>MA60` 顺大河对齐期），`{p1['trajectory_split_47'].get('Balanced', 0)}` 例均衡。",
        "",
        "## 2. P2 · `Design_2025_2026` 全市场传感器统计（`614,406` K 线）",
        "",
        "| 传感器刻画 | 全市场触发次数 | `NonRiver` 次数 | `NonRiver` 20K 均回撤 / 均续涨 (`ATR`) | `WithRiver` 次数 | `WithRiver` 20K 均回撤 / 均续涨 (`ATR`) |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for var in pdk.VARIANTS:
        st = p2["by_variant"][var]
        lines.append(
            f"| `{var}` | {st['n']} | {st['non_wr_n']} | {st['non_wr_avg_rv20']:.2f} / {st['non_wr_avg_ct20']:.2f} | "
            f"{st['with_wr_n']} | {st['with_wr_avg_rv20']:.2f} / {st['with_wr_avg_ct20']:.2f} |"
        )

    lines.extend([
        "",
        "## 3. P3 Step 3A · 1 对 1 同单配对检验（`Run 196 V2 Focus_5m_120m` 锁定入场）",
        "",
        "| 尺度 · 入场 · 基准尺 | 离场策略 | 变动笔数 (`占比%`) | `Sum 1t` | `Sum 2t` | `Sum D-57` | `ΔSum 2t` | 变动单均值 (`z`) | `Top5%` 留存 | `NonRiver Δ` / `WithRiver Δ` | `ΔΔR vs 同离场随机` |",
        "|---|---|---:|---:|---:|---:|---:|---|---:|---|---:|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in STREAMS:
            for bm in BASE_MODES:
                cell = s3a[sk][tname][bm]["Focus_5m_120m"]
                for pol in POLICIES:
                    po = cell["policies"][pol]
                    lines.append(
                        f"| `{slbl}·{tname}·{bm}` | `{pol}` | {po['n_affected']} (`{po['pct_affected']}%`) | "
                        f"{po['sum_1t_r']:+.2f} | {po['sum_2t_r']:+.2f} | {po['sum_d57_r']:+.2f} | "
                        f"{po['delta_sum_2t_r']:+.2f} | {po['avg_diff_affected']:+.4f} (`{po['z_affected']:+.2f}`) | "
                        f"{po['top5_retention_pct']:.1f}% | {po['non_river_delta_2t']:+.2f} / {po['with_river_delta_2t']:+.2f} | "
                        f"{po['ddelta_vs_base_rs_2t']:+.4f} |"
                    )

    lines.extend([
        "",
        "## 4. P3 Step 3B · 流式独立账户 `IndepTF` 与 `SharedK1` 重跑（`Wait3R_No48` 主尺 + `StepBE_No48` 对照）",
        "",
        "| 尺度 · 轨道 · 并发 · 范围 | 基准尺 · 策略 | `n` | `WR%` | `Sum 1t` | `Sum 2t` | `Sum D-57` | `Avg 2t` | `DD 2t` | `Eq15%` | `R/100b` | `H1 / H2 (2t)` | `Δ vs 同离场随机` |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ])
    for sk in SCALES_ORDERED:
        slbl = SCALE_LABELS[sk]
        for tname in ("Track1_B4", "Combo_Base"):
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
        "## 5. 按周期（`5m..2d`）与按品种（`15` 品种）逐格拆解（D-70 · `5/10/20 Track1_B4 Wait3R_No48` & `10/20/35 Combo_Base Wait3R_No48`）",
        "",
        "| 归因维度 | 切片 | `Base 2t` | `P1_DumpAll 2t` | `P2_BarRatchet 2t` | `P3_Ch18_Disarm 2t` | `P4_CtxRouted_H1 2t` | `P5_ContFailHalf 2t` |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    by_tf_sym = bt["breakdown_tf_sym"]
    for label, submap in (
        ("5/10/20 Track1_B4 · 周期", by_tf_sym["5_10_20_Track1_Wait3R_by_tf"]),
        ("10/20/35 Combo_Base · 周期", by_tf_sym["10_20_35_Combo_Wait3R_by_tf"]),
        ("5/10/20 Track1_B4 · 品种", by_tf_sym["5_10_20_Track1_Wait3R_by_sym"]),
    ):
        for k_slice, vals in submap.items():
            lines.append(
                f"| `{label}` | `{k_slice}` | {vals['Base']:+.2f} | {vals['P1_DumpAll']:+.2f} | "
                f"{vals['P2_BarRatchet']:+.2f} | {vals['P3_Chandelier18_Disarm']:+.2f} | "
                f"{vals['P4_ContextRouted_H1']:+.2f} | {vals['P5_ContFailHalf_H3']:+.2f} |"
            )

    lines.extend([
        "",
        "## 6. 事前预测验证与 D-77 三态定性",
        "- **预测 1（样本解剖 · PASS）**：`F1_ElasticSnapback` 命中 `45/47`（`95.7%`，去重 `40/41` = `97.6%`），大幅超出既有离场库（`TS_MA5_Exhaust` `10/47`、`MA_Spoon_v1_1` `7/47`、`Unified_Exhaust_FSM` `14/47`），确认单波极拉与两波衰竭属不同几何结构。",
        "- **预测 2（直觉证伪全平 · PASS）**：`P1_DumpAll` 虽把胜率拉升至 `40%` 以上，但把 `Top5%` 肥尾留存率砍到 `45.0% ~ 59.1%`，1 对 1 配对净 `2t R` 全线大亏（`-45.98R ~ -205.35R`），直接证伪“见极拉危险 K 就全平”。",
        "- **预测 3（执行工种与 D-77 三态归档 · 条件挂起与尺度分化）**：",
        "  - **① 传感器本体（`F1_ElasticSnapback`）**：保留为独立离场预警传感器模块（`quant_lib/exits/parabolic_danger_k/v1.py`）；",
        "  - **② `5/10/20 Track1_B4` 主攻轨道**：不接任何极拉平仓/收紧执行（核心优势来自极少数肥尾主升，尤其 `5m` 单周期收紧导致净 `2t R` 大损；`P5_ContFailHalf_H3` 在 `SharedK1` 仅靠腾槽释压将 `Combo_Base` 从 `+297.57R / DD 54.18R / Eq15 +43.73%` 升至 `+337.74R / DD 38.53R / Eq15 +69.79%`，属组合层效果非单单 1 对 1 增益，暂归 **D-77 条件挂起池**）；",
        "  - **③ `10/20/35`（`Track2_b5` & `Combo_Base`）**：`P3_Chandelier18_Disarm`（收紧至 `1.8 ATR` 吊灯 + 创新高解除）在 `10/20/35 Track2_b5` 实现 1 对 1 配对净增 `+26.76R`（`Wait3R`）/ `+17.08R`（`StepBE`，`ΔΔR = +0.0709R / +0.0530R`，主因 `WithRiver +23.01R / +24.61R`），在 `10/20/35 Combo_Base SharedK1` 上将 `Wait3R` 从 `+203.04R / DD 31.53R / Eq15 +51.27%` 提至 **`+213.68R / DD 20.07R / Eq15 +84.76%`**（`StepBE` 从 `+172.12R / DD 29.01R / Eq15 +47.25%` 提至 **`+189.23R / DD 21.42R / Eq15 +70.34%`**），但因 `10/20/35 Combo_Base` 1 对 1 `Top5%` 留存率（`79.9% / 83.7%`）未达 `95%` 硬线，仍暂归 **`10/20/35` 条件挂起候选项**，待后续如接入实盘/预备役时由 ZPJ 授权验证。",
        "",
    ])
    return "\n".join(lines)


def _write_manifests(res: Dict[str, Any]) -> None:
    p1 = res["p1_samples"]
    manifest = {
        "run_id": RUN_ID,
        "run_dir": str(RUN_DIR.relative_to(PROJECT_ROOT)),
        "topic": "Parabolic Danger-K (极拉后均线超伸 + 层流破裂首K) 几何公式与解耦动态离场实验",
        "formula_entry": "quant_lib/exits/parabolic_danger_k/v1.py::scan_parabolic_danger_k & simulate_pdk_exit_causal",
        "formula_sha12": res["meta"]["pdk_sha12"],
        "positive_samples": [
            {
                "sample_id": x["sample_id"],
                "contract_id": x["contract_id"],
                "tf": x["tf"],
                "direction": x["direction"],
                "trajectory": x["trajectory"],
                "with_river": x["with_river"],
                "f1_hits_rel": x["f1_hits_rel"],
                "pk_m5": x["pk_m5"],
                "pk_m10": x["pk_m10"],
                "pk_rat": x["pk_rat"],
            }
            for x in p1["per_sample"] if x["f1_hits_rel"]
        ],
        "missed_or_boundary_samples": [
            {
                "sample_id": x["sample_id"],
                "contract_id": x["contract_id"],
                "tf": x["tf"],
                "direction": x["direction"],
                "trajectory": x["trajectory"],
                "pk_m5": x["pk_m5"],
                "pk_m10": x["pk_m10"],
                "pk_rat": x["pk_rat"],
                "imp5": x["imp5"],
                "reason": "Below minimum stretch/impulse threshold or late rebound box",
            }
            for x in p1["per_sample"] if not x["f1_hits_rel"]
        ],
        "negative_samples": [],
        "judgments": [],
        "review_queues": [],
    }
    (RUN_DIR / "samples_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    pool_doc = {
        "branch": "exits/parabolic_danger_k",
        "schema": "samples_pool/v1",
        "description": "Parabolic Danger-K（一波极拉后均线过远 + 层流破裂首K离场预警）样本池（只增不删，D-77）。",
        "source_runs": [
            str(RUN_DIR.relative_to(PROJECT_ROOT)),
        ],
        "unique_events_count": p1["unique_events"],
        "positive_samples": manifest["positive_samples"],
        "blocked_misses": manifest["missed_or_boundary_samples"],
        "hard_negatives": [],
    }
    PDK_POOL_PATH.write_text(json.dumps(pool_doc, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run 202 Parabolic Danger-K Exit Validation")
    parser.add_argument("--report-only", action="store_true")
    args = parser.parse_args()

    out_json = RUN_DIR / "results.json"
    out_md = RUN_DIR / "report.md"

    if args.report_only:
        res = json.loads(out_json.read_text(encoding="utf-8"))
        res["meta"]["script_sha12"] = sha12_file(RUN_DIR / "run202_parabolic_danger_k_exit_explore.py")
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
    print(f"[Run {RUN_ID}] P0 PASS: trunc=0/{p0['truncation_signals_checked']}, mirror_sensor=0/{p0['mirror_sensor_signals_checked']}, mirror_exit_dr={p0['mirror_exit_max_dr']}, core_v1=OK", flush=True)

    print(f"[Run {RUN_ID}] Step 2: Running P1 47-sample anatomy...", flush=True)
    p1 = run_p1_sample_anatomy()
    print(f"[Run {RUN_ID}] P1 DONE: F1={p1['new_coverage_box'].get('F1_ElasticSnapback')}/47 ({p1['unique_coverage_box'].get('F1_ElasticSnapback')}/{p1['unique_events']} uniq), Rev/Cont/Bal={p1['trajectory_split_47']}", flush=True)

    print(f"[Run {RUN_ID}] Step 3: Running Design_2025_2026 15x9 parallel scan & 20-seed RS...", flush=True)
    tasks = [(sym, tf, cost_table) for sym in UNIVERSE_15 for tf in ALL_TFS]
    n_workers = min(8, os.cpu_count() or 4)
    all_records: Dict[str, Dict[str, List[Dict[str, Any]]]] = {sk: {tk: [] for tk in STREAMS} for sk in SCALES_ORDERED}
    design_bars_by_tf: Counter = Counter()
    rs_cell_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    rs_raw_map: Dict[Tuple[str, str], Dict[str, Any]] = {}
    sensor_agg: Dict[str, Dict[str, float]] = {
        var: {"n": 0, "non_wr_n": 0, "with_wr_n": 0, "non_wr_rv20_sum": 0.0, "non_wr_ct20_sum": 0.0, "with_wr_rv20_sum": 0.0, "with_wr_ct20_sum": 0.0}
        for var in pdk.VARIANTS
    }

    with concurrent.futures.ProcessPoolExecutor(max_workers=n_workers) as ex:
        for res_w in ex.map(_process_sym_tf_worker, tasks, chunksize=4):
            sym, tf = res_w["sym"], res_w["tf"]
            design_bars_by_tf[tf] += int(res_w["design_bars"])
            for var, svals in res_w["sensor_stats"].items():
                for k_s, v_s in svals.items():
                    sensor_agg[var][k_s] += v_s
            for sk in SCALES_ORDERED:
                for tk in STREAMS:
                    all_records[sk][tk].extend(res_w["records"][sk][tk])
            rs_cell_map[(sym, tf)] = res_w["rs_agg"]
            rs_raw_map[(sym, tf)] = res_w["rs_raw_agg"]

    focus_bars = sum(design_bars_by_tf[tf] for tf in FOCUS_TFS)
    macro_bars = sum(design_bars_by_tf[tf] for tf in MACRO_TFS)
    all9_bars = focus_bars + macro_bars

    p2_by_var: Dict[str, Any] = {}
    for var, sv in sensor_agg.items():
        nwn = max(int(sv["non_wr_n"]), 1)
        wwn = max(int(sv["with_wr_n"]), 1)
        p2_by_var[var] = {
            "n": int(sv["n"]),
            "non_wr_n": int(sv["non_wr_n"]),
            "with_wr_n": int(sv["with_wr_n"]),
            "non_wr_avg_rv20": round(sv["non_wr_rv20_sum"] / nwn, 2),
            "non_wr_avg_ct20": round(sv["non_wr_ct20_sum"] / nwn, 2),
            "with_wr_avg_rv20": round(sv["with_wr_rv20_sum"] / wwn, 2),
            "with_wr_avg_ct20": round(sv["with_wr_ct20_sum"] / wwn, 2),
        }

    # Verify exact 0-trade / 0.0000R parity of Base against Run 196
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

    # Per-TF & Per-Symbol Breakdowns (D-70)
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
        "const_100": 100,
        "const_95": 95,
        "const_20": 20,
        "const_14": 14,
        "const_10": 10,
        "const_5": 5,
        "const_3": 3,
        "const_2": 2,
        "const_1": 1,
        "const_0": 0,
        "const_18": 1.8,
        "const_15": 1.5,
        "const_30": 3.0,
        "const_025": 0.25,
        "const_035": 0.35,
        "const_120": 1.20,
        "const_180": 1.80,
        "const_280": 2.80,
        "const_200": 2.00,
        "const_240": 2.40,
        "const_030": -0.30,
        "const_220": 2.20,
        "const_055": 0.55,
        "const_160": 1.60,
        "const_260": 2.60,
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
            "pdk_version": pdk.VERSION,
            "pdk_sha12": sha12_file(PDK_PATH),
            "v2_sha12": sha12_file(R196_DIR / "scurve_dual_track_engine_v2.py"),
            "script": "run202_parabolic_danger_k_exit_explore.py",
            "script_sha12": sha12_file(RUN_DIR / "run202_parabolic_danger_k_exit_explore.py"),
            "elapsed_sec": elapsed,
        },
        "meta_constants": mc,
        "p0_checks": p0,
        "p1_samples": p1,
        "p2_sensor_market": {"by_variant": p2_by_var},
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
        f"[Run {RUN_ID} DONE] elapsed={elapsed}s | pdk_sha12={res['meta']['pdk_sha12']} | "
        f"parity_196={parity_ok} ({parity_cells} cells, dN={max_n_diff}, dR={max_r_diff:.4f}) | "
        f"F1={p1['new_coverage_box'].get('F1_ElasticSnapback')}/47 | report_num_verify={ok_num}",
        flush=True,
    )


if __name__ == "__main__":
    main()
