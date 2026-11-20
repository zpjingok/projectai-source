#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 157 Explore (`2026-11-19`):
  Strict univariate anti-aging / terminal-trend-detection ablation on `ZC510_Curv_All + NonCR`
  across ALL 15 domestic futures (`KQ.i@*`) x ALL 9 timeframes (`5m..2d`) in `Design_2025_2026` ONLY:
    - Fixed baseline: `ZC510_Curv_All + NonCR + G_14t_W25 + StepBE` (+ Wait3R sensitivity & W1 ctrl)
    - Mechanism 2 (Macro River / v4 Orbit reverse terminal removal):
        * A1_Drop_Orbit2Plus (`not same_orb_2p`, keeps 0-orbit & 1-orbit)
        * A2_Drop_WithRiver_W2Plus (drops only `all_aligned_with_river & wave_ord >= 2`)
        * A3_Drop_WithRiver_All (keeps only `inside_river_tangle`)
    - Mechanism 3 (Zero-bar-magic-number Pool1 Youth/Aged ordinal window, Run 134):
        * B1_Skip_Pool1_Aged (drops when `hold_mask & not youth_mask`)
        * B2_Aged_OnlyW1 (drops when `pool1_aged & wave_ord >= 2`)
    - Mechanism 4 (Window-buffer exhaustion / single-bar wobble Char1 on (5,10)|(10,20)):
        * C1_Skip_Char1_v3a (zero-price-threshold `v3a_wave_med`, Run 144)
        * C2_Skip_Char1_v1 (UI active threshold `char1`, Run 138, explicitly notes 0.05 ATR constants)
        * C3a_Exit_X1d_v3a (no entry filter; tightens stop to 2-bar extreme inside 1.5R<=MFE<3.0R on v3a)
        * C3b_Exit_X1d_v1 (no entry filter; tightens stop to 2-bar extreme inside 1.5R<=MFE<3.0R on v1)
    - Layering control:
        * D1_SmallOnly_Best (applies best Small_5m_30m rule only on 5m..30m, leaves 60m..2d untouched)
        * Plus full 9-rule `SmallOnly` vs `All9TF` comparison matrix.

Strictly obeys D-61, D-70 & AGENTS.md:
  - `DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
  - `DESIGN_START = "2025-01-01T00:00:00+08:00"` (`Val_Pre2025` & `MT4` strictly untouched: `val_look_count_increment = 0`, `mt4_look_count_increment = 0`)
  - No bar-count-threshold magic numbers ("涨跌超过 N 根").
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import warnings
import zlib
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN134_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
)
RUN138_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
)
RUN144_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_144_零常数前瞻退窗余量Char1v3十档单调性与补丁准入四条消融_antigravity_explore"
)
RUN147_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-18_147_双档河道稳定扩张与Codex好K耦合消融及工种AB双策略回测_antigravity_explore"
)
RUN154_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_154_焦煤15m_SB1精剖复刻与首回10_20走廊分背景跨周期及离场单变量回测_antigravity_explore"
)
RUN155_DIR = (
    PROJECT_ROOT
    / "e08_backtest"
    / "runs"
    / "2026-11-19_155_ZC510叠加大河与v4平行轨道跨周期过滤单变量交互消融回测_antigravity_explore"
)

for p in (PROJECT_ROOT, RUN134_DIR, RUN138_DIR, RUN144_DIR, RUN147_DIR, RUN154_DIR, RUN155_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import run144_zero_param_char1_v3_and_admission_rules_explore as r144  # noqa: E402
import run147_dual_river_expansion_codex_k_and_worktype_ab_explore as r147  # noqa: E402
import run154_sb1_repro_c1_drawers_tfpair_and_exit_explore as r154  # noqa: E402
import run155_zc510_river_orbit_ablation_explore as r155  # noqa: E402

r123 = r147.r123
r124 = r147.r124
r132 = r147.r132

DATA_CUTOFF = r155.DATA_CUTOFF
CUTOFF_TS = r155.CUTOFF_TS
DESIGN_START = r155.DESIGN_START
DESIGN_START_TS = r155.DESIGN_START_TS
TFS: Tuple[str, ...] = r155.TFS
SMALL_TFS_SET = r155.SMALL_TFS_SET
BIG_TFS_SET = frozenset(tf for tf in TFS if tf not in SMALL_TFS_SET)
ROOT_TO_NAME = r155.ROOT_TO_NAME
ROOT_TO_SECTOR = r155.ROOT_TO_SECTOR

EXIT_KEYS_6: Tuple[str, ...] = (
    "StepBE",
    "Wait3R",
    "X1d_v3a_StepBE",
    "X1d_v1_StepBE",
    "X1d_v3a_Wait3R",
    "X1d_v1_Wait3R",
)


# =====================================================================
# Wrappers around Existing Feature & Exit Modules (Zero Magic Numbers)
# =====================================================================
def _compute_char1_both(ch: Dict[str, Any]) -> Dict[int, Dict[str, np.ndarray]]:
    """
    Compute causal `(5,10)` and `(10,20)` arrays for both zero-param `v3a_wave_med` (Run 144)
    and active UI `char1_v1` (Run 138) using Run 144 NEXT_SLOW_PAIR={(5,10):(10,20),(10,20):(20,35)}.
    """
    out: Dict[int, Dict[str, np.ndarray]] = {}
    for sd in (1, -1):
        b_510 = r138.compute_pair_terminal_arrays(ch, 5, 10, sd)
        b_1020 = r138.compute_pair_terminal_arrays(ch, 10, 20, sd)
        b_2035 = r138.compute_pair_terminal_arrays(ch, 20, 35, sd)
        s_510 = r144.compute_char1_suite(ch, 5, 10, sd, base_pair=b_510, next_pair_arr=b_1020)
        s_1020 = r144.compute_char1_suite(ch, 10, 20, sd, base_pair=b_1020, next_pair_arr=b_2035)
        out[sd] = {
            "v3a_510": s_510["v3a_wave_med"],
            "v3a_1020": s_1020["v3a_wave_med"],
            "v3a_comb": s_510["v3a_wave_med"] | s_1020["v3a_wave_med"],
            "v1_510": b_510["char1"],
            "v1_1020": b_1020["char1"],
            "v1_comb": b_510["char1"] | b_1020["char1"],
        }
    return out


def _sim_mode(
    ch: Dict[str, Any],
    j_e: int,
    max_idx: int,
    side: int,
    sl_p: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    exit_key: str,
    dummy_false: np.ndarray,
    term_masks: Dict[str, np.ndarray],
) -> Dict[str, Any]:
    if exit_key in ("StepBE", "Wait3R"):
        res = r147.sim_worktype_b_causal(
            ch, j_e, max_idx, side, sl_p, risk, cost_info, times_c,
            exit_mode=exit_key, danger_mask_side=dummy_false, macro_big_mask_side=dummy_false,
        )
    elif exit_key == "X1d_v3a_StepBE":
        res = r138.sim_xch3_with_terminal_exit(
            ch, term_masks["v3a_comb"], j_e, max_idx, side, sl_p, risk, cost_info, times_c,
            exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True,
        )
    elif exit_key == "X1d_v1_StepBE":
        res = r138.sim_xch3_with_terminal_exit(
            ch, term_masks["v1_comb"], j_e, max_idx, side, sl_p, risk, cost_info, times_c,
            exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True,
        )
    elif exit_key == "X1d_v3a_Wait3R":
        res = r138.sim_xch3_with_terminal_exit(
            ch, term_masks["v3a_comb"], j_e, max_idx, side, sl_p, risk, cost_info, times_c,
            exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=False,
        )
    elif exit_key == "X1d_v1_Wait3R":
        res = r138.sim_xch3_with_terminal_exit(
            ch, term_masks["v1_comb"], j_e, max_idx, side, sl_p, risk, cost_info, times_c,
            exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=False,
        )
    else:
        raise ValueError(f"Unknown exit_key: {exit_key}")

    # Normalize stop_pct to use abs(entry_p) for exact mirror symmetry on price-negated P0 bars
    res_clean = {
        "exit_idx": int(res["exit_idx"]),
        "exit_close_ts": int(res["exit_close_ts"]),
        "breakeven_idx": int(res["breakeven_idx"]) if res.get("breakeven_idx") is not None else None,
        "breakeven_close_ts": int(res["breakeven_close_ts"]) if res.get("breakeven_close_ts") is not None else None,
        "bars_held": int(res["bars_held"]),
        "exit_reason": str(res["exit_reason"]),
        "mfe_r": float(res["mfe_r"]),
        "gross_r": float(res["gross_r"]),
        "net_2t_r": float(res["net_2t_r"]),
        "net_d57_r": float(res["net_d57_r"]),
        "risk_pts": float(res["risk_pts"]),
        "entry_p": float(ch["c"][j_e]),
        "stop_pct": float(float(res["risk_pts"]) / max(abs(float(ch["c"][j_e])), 1e-9)),
        "one_lot_risk_rmb": float(res["one_lot_risk_rmb"]),
        "busy_idx": int(res["breakeven_idx"]) if res.get("breakeven_idx") is not None else int(res["exit_idx"]),
    }
    return res_clean


# =====================================================================
# P0 Hard Self-Checks (Must all pass with 0 diffs)
# =====================================================================
def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # 1) 2d close timestamp audit across all 15 symbols
    d2_total = d2_naive_leaks = d2_strict_leaks = d2_non_mono = d2_missing = 0
    for code, _, _ in core.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        bs2 = r155.load_bars_strict(sym, "2d", CUTOFF_TS)
        prev_c = -1
        for b in bs2:
            d2_total += 1
            be, td = b.get("bar_end"), b.get("trading_date")
            if not be or not td:
                d2_missing += 1
                continue
            be_ts = core.epoch_shanghai_wall_clock(str(be))
            if int(b["time"]) + core.TF_SECONDS["2d"] < be_ts:
                d2_naive_leaks += 1
            t_strict = r155.bar_close_ts_strict(b, "2d")
            if t_strict < be_ts:
                d2_strict_leaks += 1
            if t_strict <= prev_c:
                d2_non_mono += 1
            prev_c = t_strict

    # 2) 30-pt causal truncation on SHFE.br 10m & DCE.jm 2d covering ALL 6 feature sets
    def _collect_all(bars_x: Sequence[Dict[str, Any]], tick_x: float) -> Tuple[Dict[int, Any], np.ndarray, np.ndarray]:
        prep_x = core.prepare_series(bars_x, include_long_mas=True)
        ch_x, prep_x = r147._prepare_full_ch(bars_x, prep_x)
        r134._ensure_ma50(ch_x)
        os_x, oc_x = r155.compute_v4_orbit_series(bars_x)
        c1_map = _compute_char1_both(ch_x)
        n_x = len(bars_x)
        by_sd: Dict[int, Any] = {}
        for sd in (1, -1):
            zc_hits = r154.scan_zc510_variants(ch_x, tick_x, sd, min_j=65, resets=prep_x["resets"])["ZC510_Curv_All"]
            zc_set = {(int(s["j"]), int(s["wave_ord"]), round(float(s["sl_p"]), 6)) for s in zc_hits}
            rv_vec = [r123.compute_river_state_ch(ch_x, ii, sd) for ii in range(n_x)]
            hold_m, youth_m = r134.compute_pool1_state_series(ch_x, sd)
            aged_m = hold_m & (~youth_m)
            by_sd[sd] = {
                "zc": zc_set,
                "rv": rv_vec,
                "p1_hold": hold_m,
                "p1_youth": youth_m,
                "p1_aged": aged_m,
                "v3a_510": c1_map[sd]["v3a_510"],
                "v3a_1020": c1_map[sd]["v3a_1020"],
                "v1_510": c1_map[sd]["v1_510"],
                "v1_1020": c1_map[sd]["v1_1020"],
            }
        return by_sd, os_x, oc_x

    bars_br = r155.load_bars_strict("KQ.i@SHFE.br", "10m", CUTOFF_TS)[-900:]
    cinfo_br = cost_table["SHFE.br"]
    tick_br = float(cinfo_br["tick"])
    bars_jm2d = r155.load_bars_strict("KQ.i@DCE.jm", "2d", CUTOFF_TS)
    tick_jm = float(cost_table["DCE.jm"]["tick"])

    full_br, os_br, oc_br = _collect_all(bars_br, tick_br)
    full_jm2d, os_jm2d, oc_jm2d = _collect_all(bars_jm2d, tick_jm)

    rng = np.random.default_rng(157)
    trunc_diffs = 0
    for b_src, tk_src, fl_src, os_src, oc_src in (
        (bars_br, tick_br, full_br, os_br, oc_br),
        (bars_jm2d, tick_jm, full_jm2d, os_jm2d, oc_jm2d),
    ):
        ks = sorted(int(k) for k in rng.choice(np.arange(320, len(b_src) - 10), size=15, replace=False))
        for k in ks:
            sub_d, sub_os, sub_oc = _collect_all(b_src[: k + 1], tk_src)
            if not np.array_equal(os_src[: k + 1], sub_os) or not np.array_equal(oc_src[: k + 1], sub_oc):
                trunc_diffs += 1
            for sd in (1, -1):
                if {x for x in fl_src[sd]["zc"] if x[0] <= k} != sub_d[sd]["zc"]:
                    trunc_diffs += 1
                if fl_src[sd]["rv"][: k + 1] != sub_d[sd]["rv"]:
                    trunc_diffs += 1
                for ak in ("p1_hold", "p1_youth", "p1_aged", "v3a_510", "v3a_1020", "v1_510", "v1_1020"):
                    if not np.array_equal(fl_src[sd][ak][: k + 1], sub_d[sd][ak]):
                        trunc_diffs += 1

    # 3) Price-negation mirror symmetry on SHFE.br 10m & DCE.jm 2d
    sym_diffs = 0
    for b_src, tk_src, fl_src, os_src, oc_src in (
        (bars_br, tick_br, full_br, os_br, oc_br),
        (bars_jm2d, tick_jm, full_jm2d, os_jm2d, oc_jm2d),
    ):
        mir_b = r155._mirror_bars_preserve(b_src)
        m_d, m_os, m_oc = _collect_all(mir_b, tk_src)
        if not np.array_equal(-os_src, m_os) or not np.array_equal(oc_src, m_oc):
            sym_diffs += 1
        for sd in (1, -1):
            flipped_zc = {(j, wo, round(-slp, 6)) for j, wo, slp in fl_src[sd]["zc"]}
            if flipped_zc != m_d[-sd]["zc"] or fl_src[sd]["rv"] != m_d[-sd]["rv"]:
                sym_diffs += 1
            for ak in ("p1_hold", "p1_youth", "p1_aged", "v3a_510", "v3a_1020", "v1_510", "v1_1020"):
                if not np.array_equal(fl_src[sd][ak], m_d[-sd][ak]):
                    sym_diffs += 1

    # 4) Exit simulator mirror symmetry across ALL 6 exit keys + all-false parity with r147
    mir_br = r155._mirror_bars_preserve(bars_br)
    prep_o = core.prepare_series(bars_br, include_long_mas=True)
    ch_o, prep_o = r147._prepare_full_ch(bars_br, prep_o)
    prep_m = core.prepare_series(mir_br, include_long_mas=True)
    ch_m, prep_m = r147._prepare_full_ch(mir_br, prep_m)
    c1_o = _compute_char1_both(ch_o)
    c1_m = _compute_char1_both(ch_m)
    tc_br = np.array([r155.bar_close_ts_strict(b, "10m") for b in bars_br], dtype=np.int64)
    dummy_br = np.zeros(len(bars_br), dtype=bool)
    sim_sym_max_diff = 0.0
    x1d_parity_max_diff = 0.0
    sample_hits = r154.scan_zc510_variants(ch_o, tick_br, 1, min_j=65, resets=prep_o["resets"])["ZC510_Curv_All"][:12]
    for sh in sample_hits:
        je = int(sh["j"])
        for exk in EXIT_KEYS_6:
            r1 = _sim_mode(ch_o, je, len(bars_br) - 1, 1, float(sh["sl_p"]), float(sh["risk"]), cinfo_br, tc_br, exk, dummy_br, c1_o[1])
            r2 = _sim_mode(ch_m, je, len(bars_br) - 1, -1, -float(sh["sl_p"]), float(sh["risk"]), cinfo_br, tc_br, exk, dummy_br, c1_m[-1])
            sim_sym_max_diff = max(
                sim_sym_max_diff,
                abs(r1["net_2t_r"] - r2["net_2t_r"]),
                abs(r1["net_d57_r"] - r2["net_d57_r"]),
                abs(r1["bars_held"] - r2["bars_held"]),
                abs((r1["breakeven_close_ts"] or 0) - (r2["breakeven_close_ts"] or 0)),
            )
        # Verify r138 X1d with all-False term mask == r147 StepBE/Wait3R
        for step_b, ref_m in ((True, "StepBE"), (False, "Wait3R")):
            rx = r138.sim_xch3_with_terminal_exit(
                ch_o, dummy_br, je, len(bars_br) - 1, 1, float(sh["sl_p"]), float(sh["risk"]), cinfo_br, tc_br,
                exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=step_b,
            )
            rr = r147.sim_worktype_b_causal(
                ch_o, je, len(bars_br) - 1, 1, float(sh["sl_p"]), float(sh["risk"]), cinfo_br, tc_br,
                exit_mode=ref_m, danger_mask_side=dummy_br, macro_big_mask_side=dummy_br,
            )
            x1d_parity_max_diff = max(
                x1d_parity_max_diff,
                abs(float(rx["net_2t_r"]) - float(rr["net_2t_r"])),
                abs(float(rx["net_d57_r"]) - float(rr["net_d57_r"])),
                abs(int(rx["exit_idx"]) - int(rr["exit_idx"])),
            )

    # 5) Run core_v1 unit tests
    ut_proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", str(PROJECT_ROOT / "e08_backtest/core_v1/tests")],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
    )
    ut_ok = ut_proc.returncode == 0
    ut_ran = 0
    for ln in (ut_proc.stderr + "\n" + ut_proc.stdout).splitlines():
        if ln.startswith("Ran ") and " test" in ln:
            try:
                ut_ran = int(ln.split()[1])
            except Exception:
                pass

    p0_pass = (
        d2_strict_leaks == 0
        and d2_non_mono == 0
        and d2_missing == 0
        and trunc_diffs == 0
        and sym_diffs == 0
        and sim_sym_max_diff <= 1e-9
        and x1d_parity_max_diff <= 1e-9
        and ut_ok
        and ut_ran >= 17
    )
    return {
        "p0_pass": bool(p0_pass),
        "d2_audit": {
            "total_2d_bars_15syms": int(d2_total),
            "naive_open_plus_172800_leaks_prevented": int(d2_naive_leaks),
            "strict_close_ts_leaks": int(d2_strict_leaks),
            "strict_non_monotonic": int(d2_non_mono),
            "missing_metadata": int(d2_missing),
        },
        "truncation_points": 30,
        "truncation_diffs": int(trunc_diffs),
        "symmetry_diffs": int(sym_diffs),
        "sim_symmetry_max_diff_6modes": float(sim_sym_max_diff),
        "x1d_all_false_parity_max_diff": float(x1d_parity_max_diff),
        "core_v1_unittest": {"ran": int(ut_ran), "ok": bool(ut_ok)},
    }


# =====================================================================
# Per-Symbol Scanner (Design_2025_2026 ONLY)
# =====================================================================
def _process_symbol(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    code, cost_info = args
    sym = f"KQ.i@{code}"
    name = ROOT_TO_NAME[code]
    sector = ROOT_TO_SECTOR[code]
    tick = float(cost_info["tick"])

    zc_trades: List[Dict[str, Any]] = []
    rand_pool: List[Dict[str, Any]] = []
    tf_bars_meta: Dict[str, int] = {}
    tf_design_span: Dict[str, Tuple[int, int]] = {}
    pre_gate_cnt = 0
    counter_river_dropped_n = 0

    for tf in TFS:
        bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
        n = len(bars)
        if n < 100:
            continue
        times_c = np.array([r155.bar_close_ts_strict(b, tf) for b in bars], dtype=np.int64)
        first_des = int(np.searchsorted(times_c, DESIGN_START_TS, side="left"))
        if first_des >= n - 1:
            continue
        tf_bars_meta[tf] = int(n - first_des)
        tf_design_span[tf] = (int(times_c[first_des]), int(times_c[-1]))

        orb_s_arr, orb_c_arr = r155.compute_v4_orbit_series(bars)
        prep = core.prepare_series(bars, include_long_mas=True)
        ch, prep = r147._prepare_full_ch(bars, prep)
        r134._ensure_ma50(ch)
        tf_loc = r147._build_entry_loc_tags(ch, n)
        c1_map = _compute_char1_both(ch)
        p1_map = {sd: r134.compute_pool1_state_series(ch, sd) for sd in (1, -1)}

        dummy_false = np.zeros(n, dtype=bool)
        sim_cache: Dict[Tuple[int, int, int, str], Dict[str, Any]] = {}
        min_j_design = max(65, first_des)

        def _get_sim(je: int, sd: int, slp: float, rk: float, exk: str, tm: Dict[str, np.ndarray]) -> Dict[str, Any]:
            k = (je, sd, int(round(slp * 10000.0)), exk)
            val = sim_cache.get(k)
            if val is None:
                val = _sim_mode(ch, je, n - 1, sd, slp, rk, cost_info, times_c, exk, dummy_false, tm)
                sim_cache[k] = val
            return val

        for side in (1, -1):
            hold_m, youth_m = p1_map[side]
            cm_sd = c1_map[side]
            zc_hits = r154.scan_zc510_variants(
                ch, tick, side, min_j=min_j_design, resets=prep["resets"]
            )["ZC510_Curv_All"]

            for sig in zc_hits:
                je = int(sig["j"])
                if je >= n - 1:
                    continue
                aj = float(ch["atr_eff"][je])
                if not (np.isfinite(aj) and aj > 0.0):
                    continue
                pre_gate_cnt += 1
                st_ticks = float(sig["stop_ticks"])
                st_atr = float(sig["stop_atr"])
                if not r155._pass_g_14t_w25(st_ticks, st_atr, tf):
                    continue
                rv = str(r123.compute_river_state_ch(ch, je, side))
                if rv == "counter_river_headwind":
                    counter_river_dropped_n += 1
                    continue

                os_j = int(orb_s_arr[je])
                oc_j = int(orb_c_arr[je])
                same_orb_2p = bool(oc_j >= 2 and os_j == side)
                p1_hold_j = bool(hold_m[je])
                p1_youth_j = bool(youth_m[je])
                p1_aged_j = bool(p1_hold_j and not p1_youth_j)

                v3a_510_j = bool(cm_sd["v3a_510"][je] or cm_sd["v3a_510"][je - 1])
                v3a_1020_j = bool(cm_sd["v3a_1020"][je] or cm_sd["v3a_1020"][je - 1])
                v1_510_j = bool(cm_sd["v1_510"][je] or cm_sd["v1_510"][je - 1])
                v1_1020_j = bool(cm_sd["v1_1020"][je] or cm_sd["v1_1020"][je - 1])
                zone = r147._zone_tag(tf_loc, je, side)

                exits: Dict[str, Dict[str, Any]] = {}
                for exk in EXIT_KEYS_6:
                    exits[exk] = _get_sim(je, side, float(sig["sl_p"]), float(sig["risk"]), exk, cm_sd)

                zc_trades.append({
                    "sym": sym,
                    "symbol": sym,
                    "root": code,
                    "name": name,
                    "sector": sector,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"ZC510_Curv:{tf}",
                    "side": int(side),
                    "j": je,
                    "entry_ts": int(bars[je]["time"]),
                    "entry_close_ts": int(times_c[je]),
                    "stop_ticks": st_ticks,
                    "stop_atr": st_atr,
                    "wave_ord": int(sig["wave_ord"]),
                    "river_state": rv,
                    "same_orb_2p": same_orb_2p,
                    "p1_hold": p1_hold_j,
                    "p1_youth": p1_youth_j,
                    "p1_aged": p1_aged_j,
                    "char1_v3a_510": v3a_510_j,
                    "char1_v3a_1020": v3a_1020_j,
                    "char1_v3a_any": bool(v3a_510_j or v3a_1020_j),
                    "char1_v1_510": v1_510_j,
                    "char1_v1_1020": v1_1020_j,
                    "char1_v1_any": bool(v1_510_j or v1_1020_j),
                    "zone": zone,
                    "exits": exits,
                })

            # Matched-filter random carrier pool (Design_2025_2026 ONLY, NonCR)
            o_m, _, _, c_m, atr_m, ma_m = r132._mirror_chart_arrays(ch, side)
            m5_m, m10_m, m20_m = ma_m[5], ma_m[10], ma_m[20]
            for jr in range(min_j_design, n - 1):
                if prep["resets"][jr] or not prep["valid"][jr]:
                    continue
                aj = float(atr_m[jr])
                if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(m20_m[jr - 1])):
                    continue
                if c_m[jr] <= o_m[jr]:
                    continue
                if not (
                    m5_m[jr] > m10_m[jr] > m20_m[jr]
                    and m10_m[jr] > m10_m[jr - 1]
                    and m20_m[jr] > m20_m[jr - 1]
                ):
                    continue
                rv_r = str(r123.compute_river_state_ch(ch, jr, side))
                if rv_r == "counter_river_headwind":
                    continue
                sl_r, rk_r, st_ticks_r = r124.causal_swing_stop(ch, jr, side, tick, atr_floor=0.5)
                st_atr_r = float(st_ticks_r * tick / aj)
                if not r155._pass_g_14t_w25(float(st_ticks_r), st_atr_r, tf):
                    continue

                os_r = int(orb_s_arr[jr])
                oc_r = int(orb_c_arr[jr])
                r_exits: Dict[str, Dict[str, Any]] = {}
                for exk in EXIT_KEYS_6:
                    r_exits[exk] = _get_sim(jr, side, float(sl_r), float(rk_r), exk, cm_sd)

                rand_pool.append({
                    "sym": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"Rand:{tf}",
                    "side": int(side),
                    "j": int(jr),
                    "entry_close_ts": int(times_c[jr]),
                    "river_state": rv_r,
                    "same_orb_2p": bool(oc_r >= 2 and os_r == side),
                    "p1_aged": bool(hold_m[jr] and not youth_m[jr]),
                    "char1_v3a_any": bool(cm_sd["v3a_510"][jr] or cm_sd["v3a_510"][jr - 1] or cm_sd["v3a_1020"][jr] or cm_sd["v3a_1020"][jr - 1]),
                    "char1_v1_any": bool(cm_sd["v1_510"][jr] or cm_sd["v1_510"][jr - 1] or cm_sd["v1_1020"][jr] or cm_sd["v1_1020"][jr - 1]),
                    "zone": r147._zone_tag(tf_loc, jr, side),
                    "exits": r_exits,
                })

    return {
        "root": code,
        "sym": sym,
        "zc_trades": zc_trades,
        "rand_pool": rand_pool,
        "tf_bars_meta": tf_bars_meta,
        "tf_design_span": tf_design_span,
        "pre_gate_cnt": pre_gate_cnt,
        "counter_river_dropped_n": counter_river_dropped_n,
    }


# =====================================================================
# Variant Matrix & Evaluation Helpers
# =====================================================================
# (vid, mech_group, label, residuals, flt_fn, exit_fn_stepbe, exit_fn_wait3r, is_entry_filter)
VARIANT_BASE_SPECS: Tuple[Tuple[str, str, str, str, Callable[[Dict[str, Any]], bool], Callable[[Dict[str, Any]], str], Callable[[Dict[str, Any]], str], bool], ...] = (
    ("V01_Base_All_NonCR", "基线", "ZC510_All + NonCR (裸基线)", "0.5ATR; 大河3根/±0.02; 14t/2.5A; StepBE", lambda t: True, lambda t: "StepBE", lambda t: "Wait3R", False),
    ("V01b_Ctrl_W1_NonCR", "基线对照", "ZC510_W1 + NonCR (仅首波对照)", "同 V01 仅保留 wave_ord==1", lambda t: int(t["wave_ord"]) == 1, lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V02_A1_Drop_Orbit2Plus", "机制②", "剔除 v4 平行轨道 count>=2 (留0/1轨)", "v4 ORBIT_PAIRS + min_run=5", lambda t: not bool(t["same_orb_2p"]), lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V03_A2_Drop_WithRiver_W2Plus", "机制②", "仅剔顺大河末期多波 (WithRiver & W>=2)", "无新增常数 (沿用 NonCR 大河)", lambda t: not (t["river_state"] == "all_aligned_with_river" and int(t["wave_ord"]) >= 2), lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V04_A3_Drop_WithRiver_All", "机制②", "剔除全部顺大河 (仅留河内 Tangle)", "无新增常数 (沿用 NonCR 大河)", lambda t: t["river_state"] == "inside_river_tangle", lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V05_B1_Skip_Pool1_Aged", "机制③", "剔除 Pool1_Aged 衰老段 (Run 134)", "零根数魔数 (MA5..60 + dip20_ord<=1 + 5根同步扩口)", lambda t: not bool(t["p1_aged"]), lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V06_B2_Aged_OnlyW1", "机制③", "Pool1_Aged 衰老段仅留 W1 (关>=2)", "零根数魔数 (同 V05)", lambda t: not (bool(t["p1_aged"]) and int(t["wave_ord"]) >= 2), lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V07_C1_Skip_Char1_v3a", "机制④", "剔除 Char1_v3a 退窗耗尽 (Run 144 零阈值)", "仅均线周期与0 (<3波回退下一对)", lambda t: not bool(t["char1_v3a_any"]), lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V08_C2_Skip_Char1_v1", "机制④", "剔除 Char1_v1 单K摇摆 (UI 现役标签)", "含 0.05ATR 缓冲/1.20ATR/0.65/0.15ATR 常数", lambda t: not bool(t["char1_v1_any"]), lambda t: "StepBE", lambda t: "Wait3R", True),
    ("V09_C3a_Exit_X1d_v3a", "机制④(离场)", "不拦入场; 1.5~3R盲区遇 v3a 收紧2K极值", "1.5R<=MFE<3.0R + 持仓>=3根 + 2根极值", lambda t: True, lambda t: "X1d_v3a_StepBE", lambda t: "X1d_v3a_Wait3R", False),
    ("V10_C3b_Exit_X1d_v1", "机制④(离场)", "不拦入场; 1.5~3R盲区遇 v1 收紧2K极值", "同 C2 + [1.5R, 3.0R) + >=3根 + 2根极值", lambda t: True, lambda t: "X1d_v1_StepBE", lambda t: "X1d_v1_Wait3R", False),
)


def _materialize(trades: Sequence[Dict[str, Any]], exit_key_fn: Callable[[Dict[str, Any]], str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in trades:
        ek = exit_key_fn(t)
        ex = t["exits"][ek]
        out.append({
            "sym": t["sym"],
            "symbol": t["symbol"],
            "root": t["root"],
            "name": t["name"],
            "sector": t["sector"],
            "tf": t["tf"],
            "micro_tf": t["micro_tf"],
            "pair": t["pair"],
            "side": t["side"],
            "j": t["j"],
            "entry_ts": t["entry_ts"],
            "entry_close_ts": t["entry_close_ts"],
            "stop_ticks": t["stop_ticks"],
            "stop_atr": t["stop_atr"],
            "wave_ord": t["wave_ord"],
            "river_state": t["river_state"],
            "zone": t["zone"],
            **ex,
        })
    return out


def _eval_subset(
    raw_trades: Sequence[Dict[str, Any]],
    *,
    exit_key_fn: Callable[[Dict[str, Any]], str],
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    if not raw_trades:
        return {"raw_n": 0, "k1": {"n_trades": 0}, "zones": r155._zone_stats([])}, []
    sim_trades = _materialize(raw_trades, exit_key_fn)
    acc = r147._k1_select(sim_trades)
    ev = r123.evaluate_standalone_account(sim_trades, DESIGN_START_TS, CUTOFF_TS)
    se_sw = r155._cluster_se(acc, float(ev["net2t"]["avg_r"])) if ev.get("n_trades", 0) > 0 else 0.0
    raw_2t = [float(t["net_2t_r"]) for t in sim_trades]
    raw_d57 = [float(t["net_d57_r"]) for t in sim_trades]
    raw_wr = sum(1 for v in raw_2t if v > 0.0) / len(raw_2t) * 100.0
    ge3r_k1 = [float(t["net_2t_r"]) for t in acc if float(t["net_2t_r"]) >= 3.0]
    giveback_k1 = sum(1 for t in acc if float(t["mfe_r"]) >= 2.0 and float(t["net_2t_r"]) < 0.0)
    k1_d = r155._strip_ev(ev, se_sw)
    if k1_d.get("n_trades", 0) > 0:
        bars_k1 = [int(t["bars_held"]) for t in acc]
        k1_d["bars_held_med"] = round(float(np.median(bars_k1)), 1)
        k1_d["r_per_100_bars_d57"] = round(float(k1_d["d57_sum_r"]) / max(sum(bars_k1), 1) * 100.0, 4)
    res = {
        "raw_n": len(sim_trades),
        "raw_2t_sum_r": round(sum(raw_2t), 2),
        "raw_2t_avg_r": round(float(np.mean(raw_2t)), 4),
        "raw_d57_sum_r": round(sum(raw_d57), 2),
        "raw_d57_avg_r": round(float(np.mean(raw_d57)), 4),
        "raw_wr_pct": round(raw_wr, 1),
        "mean_stop_ticks": round(float(np.mean([float(t["stop_ticks"]) for t in sim_trades])), 1),
        "mean_stop_atr": round(float(np.mean([float(t["stop_atr"]) for t in sim_trades])), 2),
        "k1": k1_d,
        "k1_ge3r_n": len(ge3r_k1),
        "k1_ge3r_sum_r": round(sum(ge3r_k1), 2),
        "k1_ge2r_giveback_loss_n": int(giveback_k1),
        "zones": r155._zone_stats(acc),
    }
    return res, acc


def _eval_rand_20seeds(
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]],
    target_k1_trades: Sequence[Dict[str, Any]],
    *,
    rand_filter_fn: Callable[[Dict[str, Any]], bool],
    rand_exit_key_fn: Callable[[Dict[str, Any]], str],
    seed_salt: int,
) -> Dict[str, Any]:
    if not target_k1_trades:
        return {"n_med": 0}
    counts: Dict[Tuple[str, str], int] = defaultdict(int)
    for t in target_k1_trades:
        counts[(str(t["sym"]), str(t["tf"]))] += 1

    seed_trades: List[List[Dict[str, Any]]] = [[] for _ in range(20)]
    for (sym, tf), target_n in sorted(counts.items()):
        pool_raw = [r for r in rand_by_st.get((sym, tf), []) if rand_filter_fn(r)]
        if not pool_raw or target_n <= 0:
            continue
        pool_recs: List[Dict[str, Any]] = []
        for r in sorted(pool_raw, key=lambda x: (int(x["j"]), int(x["side"]))):
            ek = rand_exit_key_fn(r)
            ex = r["exits"][ek]
            pool_recs.append({
                "sym": r["sym"],
                "tf": r["tf"],
                "micro_tf": r["micro_tf"],
                "pair": r["pair"],
                "side": r["side"],
                "j": r["j"],
                "entry_close_ts": r["entry_close_ts"],
                "river_state": r["river_state"],
                "zone": r["zone"],
                **ex,
            })

        def _sim_mean(p: float) -> Tuple[float, List[List[Dict[str, Any]]]]:
            out_s: List[List[Dict[str, Any]]] = []
            for s_idx in range(20):
                seed_v = seed_salt + s_idx + (zlib.crc32(f"{sym}|{tf}".encode()) % 100000)
                rng = np.random.default_rng(seed_v)
                cur: List[Dict[str, Any]] = []
                busy_until = -1
                for rec in pool_recs:
                    jr = int(rec["j"])
                    if jr < busy_until:
                        continue
                    if p < 1.0 and rng.random() > p:
                        continue
                    busy_until = int(rec["busy_idx"])
                    cur.append(rec)
                out_s.append(cur)
            return float(np.mean([len(x) for x in out_s])), out_s

        m1, s1 = _sim_mean(1.0)
        if target_n >= m1 - 0.5:
            chosen = s1
        else:
            lo, hi = 0.0005, 1.0
            chosen = s1
            best_d = 1e9
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                mm, sm = _sim_mean(mid)
                if abs(mm - target_n) < best_d:
                    best_d = abs(mm - target_n)
                    chosen = sm
                if mm > target_n:
                    hi = mid
                else:
                    lo = mid
        for s_idx in range(20):
            seed_trades[s_idx].extend(chosen[s_idx])

    seed_evals: List[Dict[str, Any]] = []
    seed_zones: List[Dict[str, Any]] = []
    for s_idx in range(20):
        if seed_trades[s_idx]:
            ev_s = r123.evaluate_standalone_account(seed_trades[s_idx], DESIGN_START_TS, CUTOFF_TS)
            if ev_s.get("n_trades", 0) > 0:
                acc_s = r147._k1_select(seed_trades[s_idx])
                seed_evals.append(ev_s)
                seed_zones.append(r155._zone_stats(acc_s))
    if not seed_evals:
        return {"n_med": 0}

    avg_2t_list = [float(e["net2t"]["avg_r"]) for e in seed_evals]
    out_zones: Dict[str, Any] = {}
    for b in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry"):
        out_zones[b] = {
            "n_med": round(float(np.median([z[b]["n"] for z in seed_zones])), 1),
            "share_med_pct": round(float(np.median([z[b]["share_pct"] for z in seed_zones])), 1),
            "sum_r_med": round(float(np.median([z[b]["sum_r"] for z in seed_zones])), 2),
            "avg_r_med": round(float(np.median([z[b]["avg_r"] for z in seed_zones])), 4),
        }
    return {
        "seeds_n": len(seed_evals),
        "n_med": int(round(float(np.median([e["n_trades"] for e in seed_evals])))),
        "d57_ann_med": round(float(np.median([e["net_d57"]["ann_ret_pct"] for e in seed_evals])), 2),
        "net2t_sum_med": round(float(np.median([e["net2t"]["sum_r"] for e in seed_evals])), 2),
        "net2t_avg_med": round(float(np.median(avg_2t_list)), 4),
        "net2t_avg_mean": round(float(np.mean(avg_2t_list)), 4),
        "net2t_avg_sd": round(float(np.std(avg_2t_list, ddof=1)) if len(avg_2t_list) > 1 else 0.0, 4),
        "dd_med": round(float(np.median([e["net_d57"]["max_dd_pct"] for e in seed_evals])), 2),
        "eq15_med": round(float(np.median([e["net_d57"]["eq15_ann_pct"] for e in seed_evals])), 2),
        "pf_med": round(float(np.median([e["net_d57"]["profit_factor"] for e in seed_evals])), 2),
        "avg_2t_list": [round(x, 4) for x in avg_2t_list],
        "zones": out_zones,
    }


def _make_rand_filter_fn(vid: str, small_only: bool = False, src_flt_vid: Optional[str] = None) -> Callable[[Dict[str, Any]], bool]:
    check_vid = src_flt_vid or vid

    def _fn(r: Dict[str, Any]) -> bool:
        if small_only and r["tf"] not in SMALL_TFS_SET:
            return True
        if check_vid == "V02_A1_Drop_Orbit2Plus":
            return not bool(r["same_orb_2p"])
        if check_vid == "V04_A3_Drop_WithRiver_All":
            return r["river_state"] == "inside_river_tangle"
        if check_vid == "V05_B1_Skip_Pool1_Aged":
            return not bool(r["p1_aged"])
        if check_vid == "V07_C1_Skip_Char1_v3a":
            return not bool(r["char1_v3a_any"])
        if check_vid == "V08_C2_Skip_Char1_v1":
            return not bool(r["char1_v1_any"])
        return True

    return _fn


def _dropped_decomp_scope(
    base_raw_mat: Sequence[Dict[str, Any]],
    kept_raw_mat: Sequence[Dict[str, Any]],
    base_acc: Sequence[Dict[str, Any]],
    kept_acc: Sequence[Dict[str, Any]],
    base_ev: Dict[str, Any],
    kept_ev: Dict[str, Any],
    is_entry_filter: bool,
) -> Dict[str, Any]:
    dec = r155._dropped_decomp(base_raw_mat, kept_raw_mat, base_acc, kept_acc)
    ft = float(dec["k1_fat_tail_retain_pct"])
    base_eq15 = float(base_ev["k1"].get("d57_eq15_pct", 0.0))
    kept_eq15 = float(kept_ev["k1"].get("d57_eq15_pct", 0.0))
    kept_drnd = float((kept_ev.get("delta_vs_rand") or {}).get("delta_2t_avg_r") or 0.0)
    delta_eq15 = round(kept_eq15 - base_eq15, 2)
    delta_d57_sum = round(float(kept_ev["k1"].get("d57_sum_r", 0.0)) - float(base_ev["k1"].get("d57_sum_r", 0.0)), 2)

    if is_entry_filter:
        fail_drop_d57 = float(dec.get("dropped_d57_sum_r", 0.0)) > 0.0
        fail_drop_2t = float(dec.get("dropped_2t_sum_r", 0.0)) > 0.0
        fail_ft = ft < 80.0
        strict_pass = (not fail_drop_d57) and (not fail_drop_2t) and (not fail_ft) and (delta_eq15 > 0.0) and (kept_drnd > 0.0)
        verdict = "PASS" if strict_pass else "FAIL"
    else:
        fail_drop_d57 = False
        fail_drop_2t = False
        fail_ft = ft < 80.0
        strict_pass = (not fail_ft) and (delta_eq15 > 0.0) and (kept_drnd > 0.0)
        verdict = "PASS" if strict_pass else "FAIL"

    dec.update({
        "delta_k1_eq15_pct_vs_base": delta_eq15,
        "delta_k1_d57_sum_r_vs_base": delta_d57_sum,
        "fail_dropped_pos_d57": fail_drop_d57,
        "fail_dropped_pos_2t": fail_drop_2t,
        "fail_ft_lt80": fail_ft,
        "verdict": verdict,
    })
    return dec


def _paired_diff_exit(
    trades_src: Sequence[Dict[str, Any]],
    base_exit_key: str,
    test_exit_fn: Callable[[Dict[str, Any]], str],
) -> Dict[str, Any]:
    n = len(trades_src)
    if n == 0:
        return {"n": 0}
    b_2t = [float(t["exits"][base_exit_key]["net_2t_r"]) for t in trades_src]
    x_2t = [float(t["exits"][test_exit_fn(t)]["net_2t_r"]) for t in trades_src]
    b_d57 = [float(t["exits"][base_exit_key]["net_d57_r"]) for t in trades_src]
    x_d57 = [float(t["exits"][test_exit_fn(t)]["net_d57_r"]) for t in trades_src]
    diffs = [xv - bv for xv, bv in zip(x_2t, b_2t)]
    changed_idx = [i for i, d in enumerate(diffs) if abs(d) > 1e-6]
    improved = [i for i in changed_idx if diffs[i] > 1e-6]
    hurt = [i for i in changed_idx if diffs[i] < -1e-6]
    sd_d = float(np.std(diffs, ddof=1)) if n > 1 else 0.0
    pz = float(np.mean(diffs)) / (sd_d / math.sqrt(n)) if sd_d > 1e-9 and n > 1 else 0.0
    return {
        "n": n,
        "changed_n": len(changed_idx),
        "improved_n": len(improved),
        "improved_2t_sum_r": round(sum(diffs[i] for i in improved), 2),
        "hurt_n": len(hurt),
        "hurt_2t_sum_r": round(sum(diffs[i] for i in hurt), 2),
        "delta_raw_2t_sum_r": round(sum(diffs), 2),
        "delta_raw_2t_avg_r": round(float(np.mean(diffs)), 4),
        "delta_raw_d57_sum_r": round(sum(x_d57) - sum(b_d57), 2),
        "paired_z": round(pz, 2),
    }


def _evaluate_scope(
    scope_name: str,
    trades_src: Sequence[Dict[str, Any]],
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]],
    all_specs: Sequence[Tuple[str, str, str, str, Callable[[Dict[str, Any]], bool], Callable[[Dict[str, Any]], str], Callable[[Dict[str, Any]], str], bool, Optional[str], bool]],
    *,
    salt_base: int,
) -> Dict[str, Any]:
    sum_sb: Dict[str, Any] = {}
    sum_w3: Dict[str, Any] = {}
    drop_dec: Dict[str, Any] = {}
    paired_exit: Dict[str, Any] = {}

    raw_cache_sb: Dict[str, List[Dict[str, Any]]] = {}
    acc_cache_sb: Dict[str, List[Dict[str, Any]]] = {}

    for vid, grp, lbl, res_txt, flt_fn, sb_fn, w3_fn, is_flt, rnd_flt_vid, is_small_only in all_specs:
        sub = [t for t in trades_src if flt_fn(t)]
        raw_sb = _materialize(sub, sb_fn)
        ev_sb, acc_sb = _eval_subset(sub, exit_key_fn=sb_fn)
        r_fn = _make_rand_filter_fn(vid, small_only=is_small_only, src_flt_vid=rnd_flt_vid)
        r_sb = _eval_rand_20seeds(
            rand_by_st, acc_sb, rand_filter_fn=r_fn, rand_exit_key_fn=sb_fn,
            seed_salt=salt_base + 100 + zlib.crc32(f"{scope_name}|{vid}|sb".encode()) % 10000,
        )
        r155._attach_rand_delta(ev_sb, acc_sb, r_sb)
        ev_sb["group"] = grp
        ev_sb["label"] = lbl
        ev_sb["residuals"] = res_txt
        ev_sb["is_entry_filter"] = is_flt
        sum_sb[vid] = ev_sb
        raw_cache_sb[vid] = raw_sb
        acc_cache_sb[vid] = acc_sb

        ev_w3, acc_w3 = _eval_subset(sub, exit_key_fn=w3_fn)
        r_w3 = _eval_rand_20seeds(
            rand_by_st, acc_w3, rand_filter_fn=r_fn, rand_exit_key_fn=w3_fn,
            seed_salt=salt_base + 300 + zlib.crc32(f"{scope_name}|{vid}|w3".encode()) % 10000,
        )
        r155._attach_rand_delta(ev_w3, acc_w3, r_w3)

        # Paired StepBE vs Wait3R
        diffs_2t = [float(t["exits"][sb_fn(t)]["net_2t_r"]) - float(t["exits"][w3_fn(t)]["net_2t_r"]) for t in sub]
        sd_pw = float(np.std(diffs_2t, ddof=1)) if len(diffs_2t) > 1 else 0.0
        pz_pw = float(np.mean(diffs_2t)) / (sd_pw / math.sqrt(len(diffs_2t))) if sd_pw > 1e-9 and len(diffs_2t) > 1 else 0.0
        sum_w3[vid] = {
            "label": lbl,
            "StepBE": ev_sb,
            "Wait3R": ev_w3,
            "paired_stepbe_minus_wait3r": {
                "n": len(sub),
                "delta_raw_2t_sum_r": round(sum(diffs_2t), 2),
                "delta_raw_2t_avg_r": round(float(np.mean(diffs_2t)), 4) if diffs_2t else 0.0,
                "paired_z": round(pz_pw, 2),
                "delta_k1_eq15_pct": round(float(ev_sb["k1"].get("d57_eq15_pct", 0.0)) - float(ev_w3["k1"].get("d57_eq15_pct", 0.0)), 2),
            },
        }

        if vid in ("V09_C3a_Exit_X1d_v3a", "V10_C3b_Exit_X1d_v1") or (rnd_flt_vid in ("V09_C3a_Exit_X1d_v3a", "V10_C3b_Exit_X1d_v1")):
            paired_exit[vid] = {
                "StepBE_base": _paired_diff_exit(sub, "StepBE", sb_fn),
                "Wait3R_base": _paired_diff_exit(sub, "Wait3R", w3_fn),
            }

    base_ev = sum_sb["V01_Base_All_NonCR"]
    base_raw = raw_cache_sb["V01_Base_All_NonCR"]
    base_acc = acc_cache_sb["V01_Base_All_NonCR"]
    for vid, grp, lbl, res_txt, flt_fn, sb_fn, w3_fn, is_flt, rnd_flt_vid, is_small_only in all_specs:
        if vid == "V01_Base_All_NonCR":
            continue
        dec = _dropped_decomp_scope(
            base_raw, raw_cache_sb[vid], base_acc, acc_cache_sb[vid], base_ev, sum_sb[vid], is_flt
        )
        dec["label"] = lbl
        dec["group"] = grp
        drop_dec[vid] = dec
        sum_sb[vid]["verdict"] = dec["verdict"]
        sum_sb[vid]["k1_fat_tail_retain_pct"] = dec["k1_fat_tail_retain_pct"]
        sum_sb[vid]["delta_k1_eq15_pct_vs_base"] = dec["delta_k1_eq15_pct_vs_base"]

    base_ev["verdict"] = "BASE"
    base_ev["k1_fat_tail_retain_pct"] = 100.0
    base_ev["delta_k1_eq15_pct_vs_base"] = 0.0

    return {
        "summary_stepbe": sum_sb,
        "summary_wait3r": sum_w3,
        "dropped_decomp": drop_dec,
        "paired_exit": paired_exit,
    }


def main() -> None:
    t0 = time.time()
    script_bytes = Path(__file__).read_bytes()
    script_sha256 = hashlib.sha256(script_bytes).hexdigest()
    script_sha12 = script_sha256[:12]
    cost_table = r123.load_full_cost_table()

    # Stage 0: P0 Hard Self-Checks
    p0 = run_p0_selfchecks(cost_table)
    print(
        f"[P0] pass={p0['p0_pass']} trunc={p0['truncation_diffs']} sym={p0['symmetry_diffs']} "
        f"sim_sym={p0['sim_symmetry_max_diff_6modes']:.2e} x1d_par={p0['x1d_all_false_parity_max_diff']:.2e} "
        f"d2_leaks={p0['d2_audit']['strict_close_ts_leaks']} core_v1={p0['core_v1_unittest']['ran']}/{p0['core_v1_unittest']['ok']}",
        flush=True,
    )
    if not p0["p0_pass"]:
        raise RuntimeError(f"P0 self-check failed: {json.dumps(p0, ensure_ascii=False)}")

    # Stage 1: Parallel 15x9 Design_2025_2026 scan
    tasks = [(code, cost_table[code]) for code, _, _ in core.UNIVERSE_INSTRUMENTS]
    n_workers = min(8, os.cpu_count() or 4)
    all_zc_trades: List[Dict[str, Any]] = []
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    design_bars_by_tf: Counter = Counter()
    tf_span_acc: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
    pre_gate_tot = 0
    cr_drop_tot = 0

    with Pool(processes=n_workers) as pool:
        for res in pool.imap_unordered(_process_symbol, tasks):
            sym = res["sym"]
            for tf, cnt in res["tf_bars_meta"].items():
                design_bars_by_tf[tf] += cnt
            for tf, sp in res["tf_design_span"].items():
                tf_span_acc[tf].append(sp)
            pre_gate_tot += int(res["pre_gate_cnt"])
            cr_drop_tot += int(res["counter_river_dropped_n"])
            all_zc_trades.extend(res["zc_trades"])
            for r in res["rand_pool"]:
                rand_by_st[(sym, str(r["tf"]))].append(r)
            print(f"  done {sym} (noncr_gated={len(res['zc_trades'])}, +{time.time()-t0:.1f}s)", flush=True)

    all_zc_trades.sort(key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), str(t["tf"]), int(t["side"])))

    # Stage 2: First evaluate base 11 variants on Small_5m_30m so we can select D1_SmallOnly_Best programmatically
    small_trades = [t for t in all_zc_trades if t["tf"] in SMALL_TFS_SET]
    big_trades = [t for t in all_zc_trades if t["tf"] in BIG_TFS_SET]
    small_rand = {k: v for k, v in rand_by_st.items() if k[1] in SMALL_TFS_SET}
    big_rand = {k: v for k, v in rand_by_st.items() if k[1] in BIG_TFS_SET}

    base11_ext = [(*spec, spec[0], False) for spec in VARIANT_BASE_SPECS]
    small_pre = _evaluate_scope("SmallPre", small_trades, small_rand, base11_ext, salt_base=157200)

    # Programmatically choose single best mechanism among V02..V10 on Small_5m_30m
    cands_vids = [s[0] for s in VARIANT_BASE_SPECS[2:]]  # V02 .. V10
    passing_cands = [v for v in cands_vids if small_pre["dropped_decomp"][v]["verdict"] == "PASS"]
    ft80_cands = [v for v in cands_vids if not small_pre["dropped_decomp"][v]["fail_ft_lt80"]]
    pool_pick = passing_cands if passing_cands else (ft80_cands if ft80_cands else cands_vids)
    best_small_vid = max(
        pool_pick,
        key=lambda v: float(small_pre["summary_stepbe"][v]["k1"].get("d57_eq15_pct", -1e9)),
    )
    best_spec = {s[0]: s for s in VARIANT_BASE_SPECS}[best_small_vid]
    best_small_strict_pass = bool(passing_cands)

    # Full 12-variant list including V11_D1_SmallOnly_Best
    def _d1_flt(t: Dict[str, Any]) -> bool:
        return True if t["tf"] not in SMALL_TFS_SET else best_spec[4](t)

    def _d1_sb(t: Dict[str, Any]) -> str:
        return "StepBE" if t["tf"] not in SMALL_TFS_SET else best_spec[5](t)

    def _d1_w3(t: Dict[str, Any]) -> str:
        return "Wait3R" if t["tf"] not in SMALL_TFS_SET else best_spec[6](t)

    all12_specs = [
        *base11_ext,
        (
            "V11_D1_SmallOnly_Best",
            "分层对照",
            f"仅小周期(5m..30m)启用 {best_small_vid}, 大周期(60m..2d)全放行",
            best_spec[3],
            _d1_flt,
            _d1_sb,
            _d1_w3,
            best_spec[7],
            best_small_vid,
            True,
        ),
    ]

    # Stage 3: Full evaluations across All9TF, Small_5m_30m, Big_60m_2d
    res_all9 = _evaluate_scope("All9TF", all_zc_trades, rand_by_st, all12_specs, salt_base=157100)
    res_small = _evaluate_scope("Small5_30", small_trades, small_rand, all12_specs, salt_base=157200)
    res_big = _evaluate_scope("Big60_2d", big_trades, big_rand, all12_specs, salt_base=157300)

    # Stage 3b: Full 9-rule SmallOnly matrix vs All9TF (for all V02..V10)
    small_only_specs = []
    for vid, grp, lbl, res_txt, flt_fn, sb_fn, w3_fn, is_flt in VARIANT_BASE_SPECS[2:]:
        so_vid = f"SO_{vid}"
        small_only_specs.append((
            so_vid,
            "分层对照",
            f"SmallOnly({vid})",
            res_txt,
            (lambda t, fn=flt_fn: True if t["tf"] not in SMALL_TFS_SET else fn(t)),
            (lambda t, sfn=sb_fn: "StepBE" if t["tf"] not in SMALL_TFS_SET else sfn(t)),
            (lambda t, wfn=w3_fn: "Wait3R" if t["tf"] not in SMALL_TFS_SET else wfn(t)),
            is_flt,
            vid,
            True,
        ))
    # Include V01 base for decomp reference inside SmallOnly matrix
    small_only_with_base = [(*VARIANT_BASE_SPECS[0], "V01_Base_All_NonCR", False), *small_only_specs]
    res_small_only_matrix = _evaluate_scope("SmallOnlyAll9", all_zc_trades, rand_by_st, small_only_with_base, salt_base=157400)

    # Stage 4: Run 155 exact baseline parity verification
    r155_json = json.loads((RUN155_DIR / "results_run155.json").read_text(encoding="utf-8"))
    parity_checks = {}
    parity_ok = True
    for r157_vid, r155_ev in (
        ("V01_Base_All_NonCR|StepBE", r155_json["summary_stepbe"]["03_All_NonCR"]),
        ("V01b_Ctrl_W1_NonCR|StepBE", r155_json["summary_stepbe"]["01b_W1_NonCR"]),
        ("V01_Base_All_NonCR|Wait3R", r155_json["summary_wait3r_sensitivity"]["03_All_NonCR"]["Wait3R"]),
    ):
        vid_only, mode = r157_vid.split("|")
        got = res_all9["summary_stepbe"][vid_only] if mode == "StepBE" else res_all9["summary_wait3r"][vid_only]["Wait3R"]
        raw_d = int(got["raw_n"]) - int(r155_ev["raw_n"])
        k1_d = int(got["k1"]["n_trades"]) - int(r155_ev["k1"]["n_trades"])
        n2_d = round(float(got["k1"]["net2t_sum_r"]) - float(r155_ev["k1"]["net2t_sum_r"]), 4)
        d57_d = round(float(got["k1"]["d57_sum_r"]) - float(r155_ev["k1"]["d57_sum_r"]), 4)
        if raw_d != 0 or k1_d != 0 or abs(n2_d) > 0.01 or abs(d57_d) > 0.01:
            parity_ok = False
        parity_checks[r157_vid] = {
            "raw_n": int(got["raw_n"]),
            "ref_raw_n": int(r155_ev["raw_n"]),
            "raw_diff": raw_d,
            "k1_n": int(got["k1"]["n_trades"]),
            "ref_k1_n": int(r155_ev["k1"]["n_trades"]),
            "k1_diff": k1_d,
            "net2t_sum_diff": n2_d,
            "d57_sum_diff": d57_d,
        }
    p0["run155_parity_ok"] = bool(parity_ok)
    p0["run155_parity"] = parity_checks
    print(f"[Parity vs Run155] ok={parity_ok} {parity_checks}", flush=True)
    if not parity_ok:
        raise RuntimeError(f"Run 155 parity failed: {json.dumps(parity_checks)}")

    # Stage 5: Per-TF 5m..2d breakdown for all 12 variants
    per_tf_stepbe: Dict[str, Dict[str, Any]] = {}
    for vid, grp, lbl, res_txt, flt_fn, sb_fn, _w3, _iflt, rnd_vid, is_so in all12_specs:
        per_tf_stepbe[vid] = {}
        eval_tfs = ge30_tfs = pos_d57 = pos_2t = beat_rand = 0
        for tf in TFS:
            sub_tf = [t for t in all_zc_trades if t["tf"] == tf and flt_fn(t)]
            ev_tf, acc_tf = _eval_subset(sub_tf, exit_key_fn=sb_fn)
            r_fn = _make_rand_filter_fn(vid, small_only=is_so, src_flt_vid=rnd_vid)
            r_tf = _eval_rand_20seeds(
                rand_by_st, acc_tf, rand_filter_fn=r_fn, rand_exit_key_fn=sb_fn,
                seed_salt=157600 + zlib.crc32(f"{vid}|{tf}".encode()) % 10000,
            )
            r155._attach_rand_delta(ev_tf, acc_tf, r_tf)
            nk = int(ev_tf["k1"].get("n_trades", 0))
            if nk > 0:
                eval_tfs += 1
                if nk >= 30:
                    ge30_tfs += 1
                if ev_tf["k1"]["d57_sum_r"] > 0.0:
                    pos_d57 += 1
                if ev_tf["k1"]["net2t_sum_r"] > 0.0:
                    pos_2t += 1
                if (ev_tf.get("delta_vs_rand") or {}).get("delta_2t_avg_r", 0.0) > 0.0:
                    beat_rand += 1
            per_tf_stepbe[vid][tf] = ev_tf
        per_tf_stepbe[vid]["_summary"] = {
            "eval_tfs": eval_tfs,
            "ge30_tfs": ge30_tfs,
            "pos_d57_tfs": pos_d57,
            "pos_2t_tfs": pos_2t,
            "beat_rand_tfs": beat_rand,
        }

    # Stage 6: Char1 pair attribution (5,10) vs (10,20) breakdown
    def _pair_slice(fn_510: Callable[[Dict[str, Any]], bool], fn_1020: Callable[[Dict[str, Any]], bool], name_p: str) -> Dict[str, Any]:
        out_s: Dict[str, Any] = {}
        for sk, trs in (("All9TF", all_zc_trades), ("Small_5m_30m", small_trades), ("Big_60m_2d", big_trades)):
            p5 = [float(t["exits"]["StepBE"]["net_2t_r"]) for t in trs if fn_510(t)]
            p10 = [float(t["exits"]["StepBE"]["net_2t_r"]) for t in trs if fn_1020(t)]
            pboth = [float(t["exits"]["StepBE"]["net_2t_r"]) for t in trs if (fn_510(t) or fn_1020(t))]
            out_s[sk] = {
                "name": name_p,
                "pair_5_10_n": len(p5),
                "pair_5_10_2t_sum_r": round(sum(p5), 2),
                "pair_5_10_2t_avg_r": round(float(np.mean(p5)), 4) if p5 else 0.0,
                "pair_10_20_n": len(p10),
                "pair_10_20_2t_sum_r": round(sum(p10), 2),
                "pair_10_20_2t_avg_r": round(float(np.mean(p10)), 4) if p10 else 0.0,
                "union_n": len(pboth),
                "union_2t_sum_r": round(sum(pboth), 2),
                "union_2t_avg_r": round(float(np.mean(pboth)), 4) if pboth else 0.0,
            }
        return out_s

    char1_pair_breakdown = {
        "v3a_wave_med": _pair_slice(lambda t: t["char1_v3a_510"], lambda t: t["char1_v3a_1020"], "v3a_wave_med"),
        "char1_v1": _pair_slice(lambda t: t["char1_v1_510"], lambda t: t["char1_v1_1020"], "char1_v1"),
    }

    tf_spans_yrs = {
        tf: round((CUTOFF_TS - min(s[0] for s in lst)) / (365.25 * 86400.0), 2)
        for tf, lst in tf_span_acc.items()
        if lst
    }

    elapsed = round(time.time() - t0, 2)
    results = {
        "run_id": 157,
        "run_date": {"iso": "2026-11-19", "year": 2026, "month": 11, "day": 19},
        "cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "script_sha256": script_sha256,
        "script_sha12": script_sha12,
        "elapsed_sec": elapsed,
        "config": {
            "symbols_n": 15,
            "tfs_n": 9,
            "small_tfs_n": 4,
            "big_tfs_n": 5,
            "tfs": list(TFS),
            "small_tfs": ["5m", "10m", "15m", "30m"],
            "big_tfs": ["60m", "120m", "240m", "1d", "2d"],
            "small_tfs_min_stop_ticks": 14.0,
            "stop_atr_cap": 2.5,
            "risk_floor_atr": 0.5,
            "river_mas": [120, 168, 300],
            "river_lookback": 3,
            "river_tol_atr": 0.02,
            "orbit_pairs": [[20, 35], [35, 50], [50, 60]],
            "orbit_min_run": 5,
            "char1_v1_bf_atr": 0.05,
            "char1_v1_pk_atr": 1.2,
            "char1_v1_ret_ratio": 0.65,
            "x1d_mfe_lo": 1.5,
            "x1d_mfe_hi": 3.0,
            "x1d_min_bars": 3,
            "x1d_tight_bars": 2,
            "stepbe_stage1_r": 1.4,
            "stepbe_stage1_sl_r": -0.35,
            "stepbe_stage2_r": 2.0,
            "stepbe_stage2_sl_r": 0.15,
            "stepbe_stage2_sl_ticks": 2,
            "chandelier_trigger_r": 3.0,
            "chandelier_atr_mult": 3.0,
            "timeout_bars": 48,
            "rand_seeds": 20,
            "account_init_rmb": 1000000,
            "risk_pct": 0.5,
            "one_r_rmb": 5000,
            "min_trades_threshold": 30,
            "fat_tail_retain_min_pct": 80.0,
            "eq_dd_ref_pct": 15,
            "pct_base": 100,
            "design_year_start": 2025,
            "design_year_end": 2026,
            "pre_gate_zc510_all_n": pre_gate_tot,
            "counter_river_dropped_n": cr_drop_tot,
            "gated_noncr_zc510_all_n": len(all_zc_trades),
        },
        "universe": {
            "symbols_n": 15,
            "tfs": list(TFS),
            "design_bars_by_tf": dict(design_bars_by_tf),
            "design_bars_total": int(sum(design_bars_by_tf.values())),
            "tf_spans_years": tf_spans_yrs,
        },
        "p0_selfchecks": p0,
        "small_only_best_selection": {
            "selected_vid": best_small_vid,
            "selected_strict_pass": best_small_strict_pass,
            "passing_candidates_on_small": passing_cands,
            "ft_ge80_candidates_on_small": ft80_cands,
        },
        "scopes": {
            "All9TF": res_all9,
            "Small_5m_30m": res_small,
            "Big_60m_2d": res_big,
        },
        "small_only_matrix": res_small_only_matrix,
        "per_tf_stepbe": per_tf_stepbe,
        "char1_pair_breakdown": char1_pair_breakdown,
    }

    res_path = RUN_DIR / "results_run157.json"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"[DONE] Run 157 elapsed={elapsed}s small_best={best_small_vid} "
        f"(strict_pass={best_small_strict_pass}, passing={passing_cands}) -> {res_path}",
        flush=True,
    )


if __name__ == "__main__":
    main()
