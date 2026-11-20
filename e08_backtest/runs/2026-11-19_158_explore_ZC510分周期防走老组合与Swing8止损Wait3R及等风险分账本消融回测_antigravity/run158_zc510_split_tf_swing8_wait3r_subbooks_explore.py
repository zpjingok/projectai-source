#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 158 Explore (`2026-11-19`):
  Split-timeframe anti-aging composition (`Small B2_Aged_OnlyW1 + Big A2_Drop_WithRiver_W2Plus`),
  `Swing8 + Wait3R` independent stop/exit clue anatomy, and equal-risk sub-book accounting
  (`All9TF_Split5050` [0.5R Small + 0.5R Big] vs `All9TF_SharedK1` [1.0R shared])
  across ALL 15 domestic futures (`KQ.i@*`) x ALL 9 timeframes (`5m..2d`) in `Design_2025_2026` ONLY:

  - Baseline entry: `ZC510_Curv_All + NonCR` + gate `G_14t_W25` (ATR <= 2.5; 5m..30m >= 14t)
  - 8 fixed variants (zero new magic numbers), each evaluated under BOTH `StepBE` and `Wait3R`:
      * M01_Base_pb                          : pb stop + pb_ok
      * M02_SmallB2_only_pb                  : pb + pb_ok + drop Small(5m..30m) Pool1_Aged & wave>=2
      * M03_BigA2_only_pb                    : pb + pb_ok + drop Big(60m..2d) WithRiver & wave>=2
      * M04_Split_SmallB2_BigA2_pb           : pb + pb_ok + Small B2 + Big A2 (2x2 main candidate)
      * M05_Split_SmallB2_BigW1_pb           : pb + pb_ok + Small B2 + Big drop ALL wave>=2 (W1 only)
      * M06_Base_Swing8_Paired               : Swing8 stop on IDENTICAL `pb_ok` entry set as M01
      * M07_Base_Swing8_OwnGate              : Swing8 stop on `Swing8` own `G_14t_W25` gate (`sw_ok`)
      * M08_Split_SmallB2_BigA2_Swing8_OwnGate: M07 + Small B2 + Big A2 (transfer check)
  - Strictly obeys D-61, D-70 & AGENTS.md:
      * `DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
      * `DESIGN_START = "2025-01-01T00:00:00+08:00"`
      * `val_look_count_increment = 0`, `mt4_look_count_increment = 0` (Val_Pre2025 & MT4 untouched).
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
from collections import defaultdict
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

for p in (PROJECT_ROOT, RUN134_DIR, RUN147_DIR, RUN154_DIR, RUN155_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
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

EXIT_MODES: Tuple[str, ...] = ("StepBE", "Wait3R")
SPLIT_W = 0.5


# =====================================================================
# Mirror-Safe Causal Exit Wrapper
# =====================================================================
def _sim_exit(
    ch: Dict[str, Any],
    j_e: int,
    max_idx: int,
    side: int,
    sl_p: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    exit_mode: str,
    dummy_false: np.ndarray,
) -> Dict[str, Any]:
    res = r147.sim_worktype_b_causal(
        ch,
        j_e,
        max_idx,
        side,
        sl_p,
        risk,
        cost_info,
        times_c,
        exit_mode=exit_mode,
        danger_mask_side=dummy_false,
        macro_big_mask_side=dummy_false,
    )
    tick = float(cost_info["tick"])
    rk = max(float(res["risk_pts"]), tick)
    entry_p = float(ch["c"][j_e])
    return {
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
        "entry_p": entry_p,
        "stop_pct": float(rk / max(abs(entry_p), 1e-9)),
        "one_lot_risk_rmb": float(res["one_lot_risk_rmb"]),
        "busy_idx": int(res["breakeven_idx"]) if res.get("breakeven_idx") is not None else int(res["exit_idx"]),
    }


# =====================================================================
# P0 Hard Self-Checks (2d audit, 30-pt truncation, mirror symmetry, core_v1)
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

    # 2) Collect all entry signals, river states, Pool1 masks, and Swing8 stop tuples
    def _collect_all(bars_x: Sequence[Dict[str, Any]], tick_x: float) -> Dict[int, Dict[str, Any]]:
        prep_x = core.prepare_series(bars_x, include_long_mas=True)
        ch_x, prep_x = r147._prepare_full_ch(bars_x, prep_x)
        r134._ensure_ma50(ch_x)
        n_x = len(bars_x)
        by_sd: Dict[int, Dict[str, Any]] = {}
        for sd in (1, -1):
            zc_hits = r154.scan_zc510_variants(ch_x, tick_x, sd, min_j=65, resets=prep_x["resets"])["ZC510_Curv_All"]
            zc_set = {(int(s["j"]), int(s["wave_ord"]), round(float(s["sl_p"]), 6)) for s in zc_hits}
            rv_vec = [r123.compute_river_state_ch(ch_x, ii, sd) for ii in range(n_x)]
            hold_m, youth_m = r134.compute_pool1_state_series(ch_x, sd)
            aged_m = hold_m & (~youth_m)
            sw_vec = []
            for ii in range(n_x):
                sl_sw, rk_sw, st_t = r124.causal_swing_stop(ch_x, ii, sd, tick_x, atr_floor=0.5)
                sw_vec.append((round(float(sl_sw), 6), round(float(rk_sw), 6), round(float(st_t), 6)))
            by_sd[sd] = {
                "zc": zc_set,
                "rv": rv_vec,
                "p1_hold": hold_m,
                "p1_youth": youth_m,
                "p1_aged": aged_m,
                "sw": sw_vec,
            }
        return by_sd

    bars_br = r155.load_bars_strict("KQ.i@SHFE.br", "10m", CUTOFF_TS)[-900:]
    cinfo_br = cost_table["SHFE.br"]
    tick_br = float(cinfo_br["tick"])
    bars_jm2d = r155.load_bars_strict("KQ.i@DCE.jm", "2d", CUTOFF_TS)
    tick_jm = float(cost_table["DCE.jm"]["tick"])

    full_br = _collect_all(bars_br, tick_br)
    full_jm2d = _collect_all(bars_jm2d, tick_jm)

    rng = np.random.default_rng(158)
    trunc_diffs = 0
    for b_src, tk_src, fl_src in (
        (bars_br, tick_br, full_br),
        (bars_jm2d, tick_jm, full_jm2d),
    ):
        ks = sorted(int(k) for k in rng.choice(np.arange(320, len(b_src) - 10), size=15, replace=False))
        for k in ks:
            sub_d = _collect_all(b_src[: k + 1], tk_src)
            for sd in (1, -1):
                if {x for x in fl_src[sd]["zc"] if x[0] <= k} != sub_d[sd]["zc"]:
                    trunc_diffs += 1
                if fl_src[sd]["rv"][: k + 1] != sub_d[sd]["rv"]:
                    trunc_diffs += 1
                if fl_src[sd]["sw"][: k + 1] != sub_d[sd]["sw"]:
                    trunc_diffs += 1
                for ak in ("p1_hold", "p1_youth", "p1_aged"):
                    if not np.array_equal(fl_src[sd][ak][: k + 1], sub_d[sd][ak]):
                        trunc_diffs += 1

    # 3) Price-negation mirror symmetry including causal_swing_stop
    sym_diffs = 0
    for b_src, tk_src, fl_src in (
        (bars_br, tick_br, full_br),
        (bars_jm2d, tick_jm, full_jm2d),
    ):
        mir_b = r155._mirror_bars_preserve(b_src)
        m_d = _collect_all(mir_b, tk_src)
        for sd in (1, -1):
            flipped_zc = {(j, wo, round(-slp, 6)) for j, wo, slp in fl_src[sd]["zc"]}
            if flipped_zc != m_d[-sd]["zc"] or fl_src[sd]["rv"] != m_d[-sd]["rv"]:
                sym_diffs += 1
            flipped_sw = [(round(-slp, 6), rk, st) for slp, rk, st in fl_src[sd]["sw"]]
            if flipped_sw != m_d[-sd]["sw"]:
                sym_diffs += 1
            for ak in ("p1_hold", "p1_youth", "p1_aged"):
                if not np.array_equal(fl_src[sd][ak], m_d[-sd][ak]):
                    sym_diffs += 1

    # 4) Simulator symmetry on BOTH pb stop and Swing8 stop under StepBE & Wait3R
    mir_br = r155._mirror_bars_preserve(bars_br)
    prep_o = core.prepare_series(bars_br, include_long_mas=True)
    ch_o, prep_o = r147._prepare_full_ch(bars_br, prep_o)
    prep_m = core.prepare_series(mir_br, include_long_mas=True)
    ch_m, prep_m = r147._prepare_full_ch(mir_br, prep_m)
    tc_br = np.array([r155.bar_close_ts_strict(b, "10m") for b in bars_br], dtype=np.int64)
    dummy_br = np.zeros(len(bars_br), dtype=bool)
    sim_sym_max_diff = 0.0
    sample_hits = r154.scan_zc510_variants(ch_o, tick_br, 1, min_j=65, resets=prep_o["resets"])["ZC510_Curv_All"][:12]
    for sh in sample_hits:
        je = int(sh["j"])
        sl_sw_p, rk_sw_p, _ = r124.causal_swing_stop(ch_o, je, 1, tick_br, atr_floor=0.5)
        sl_sw_m, rk_sw_m, _ = r124.causal_swing_stop(ch_m, je, -1, tick_br, atr_floor=0.5)
        for exm in EXIT_MODES:
            for (sl1, rk1, sl2, rk2) in (
                (float(sh["sl_p"]), float(sh["risk"]), -float(sh["sl_p"]), float(sh["risk"])),
                (float(sl_sw_p), float(rk_sw_p), float(sl_sw_m), float(rk_sw_m)),
            ):
                r1 = _sim_exit(ch_o, je, len(bars_br) - 1, 1, sl1, rk1, cinfo_br, tc_br, exm, dummy_br)
                r2 = _sim_exit(ch_m, je, len(bars_br) - 1, -1, sl2, rk2, cinfo_br, tc_br, exm, dummy_br)
                sim_sym_max_diff = max(
                    sim_sym_max_diff,
                    abs(r1["net_2t_r"] - r2["net_2t_r"]),
                    abs(r1["net_d57_r"] - r2["net_d57_r"]),
                    abs(r1["stop_pct"] - r2["stop_pct"]),
                    abs(r1["bars_held"] - r2["bars_held"]),
                    abs((r1["breakeven_close_ts"] or 0) - (r2["breakeven_close_ts"] or 0)),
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
        "sim_symmetry_max_diff_4modes": float(sim_sym_max_diff),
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
    pb_cr_dropped_cnt = 0
    sw_cr_dropped_cnt = 0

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
        is_small = tf in SMALL_TFS_SET

        prep = core.prepare_series(bars, include_long_mas=True)
        ch, prep = r147._prepare_full_ch(bars, prep)
        r134._ensure_ma50(ch)
        tf_loc = r147._build_entry_loc_tags(ch, n)
        p1_map = {sd: r134.compute_pool1_state_series(ch, sd) for sd in (1, -1)}

        dummy_false = np.zeros(n, dtype=bool)
        sim_cache: Dict[Tuple[int, int, int, int, str], Dict[str, Any]] = {}
        min_j_design = max(65, first_des)

        def _get_sim(je: int, sd: int, slp: float, rk: float, exm: str) -> Dict[str, Any]:
            k = (je, sd, int(round(slp * 10000.0)), int(round(rk * 10000.0)), exm)
            val = sim_cache.get(k)
            if val is None:
                val = _sim_exit(ch, je, n - 1, sd, slp, rk, cost_info, times_c, exm, dummy_false)
                sim_cache[k] = val
            return val

        for side in (1, -1):
            hold_m, youth_m = p1_map[side]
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

                pb_ticks = float(sig["stop_ticks"])
                pb_atr = float(sig["stop_atr"])
                pb_ok = r155._pass_g_14t_w25(pb_ticks, pb_atr, tf)

                sl_sw, rk_sw, sw_ticks_raw = r124.causal_swing_stop(ch, je, side, tick, atr_floor=0.5)
                sw_ticks = float(sw_ticks_raw)
                sw_atr = float(sw_ticks * tick / aj)
                sw_ok = r155._pass_g_14t_w25(sw_ticks, sw_atr, tf)

                rv = str(r123.compute_river_state_ch(ch, je, side))
                if rv == "counter_river_headwind":
                    if pb_ok:
                        pb_cr_dropped_cnt += 1
                    if sw_ok:
                        sw_cr_dropped_cnt += 1
                    continue

                if not (pb_ok or sw_ok):
                    continue

                p1_aged = bool(hold_m[je] and not youth_m[je])
                zone = r147._zone_tag(tf_loc, je, side)

                exits: Dict[str, Dict[str, Any]] = {}
                if pb_ok:
                    for exm in EXIT_MODES:
                        exits[f"pb_{exm}"] = _get_sim(je, side, float(sig["sl_p"]), float(sig["risk"]), exm)
                # Always compute sw_* on BOTH (pb_ok or sw_ok) so M06 (pb_ok) and M07/M08 (sw_ok) work cleanly
                for exm in EXIT_MODES:
                    exits[f"sw_{exm}"] = _get_sim(je, side, float(sl_sw), float(rk_sw), exm)

                zc_trades.append({
                    "sym": sym,
                    "symbol": sym,
                    "root": code,
                    "name": name,
                    "sector": sector,
                    "tf": tf,
                    "micro_tf": tf,
                    "is_small": bool(is_small),
                    "pair": f"ZC510_Curv:{tf}",
                    "side": int(side),
                    "j": je,
                    "entry_ts": int(bars[je]["time"]),
                    "entry_close_ts": int(times_c[je]),
                    "pb_ok": bool(pb_ok),
                    "sw_ok": bool(sw_ok),
                    "pb_ticks": pb_ticks,
                    "pb_atr": pb_atr,
                    "sw_ticks": sw_ticks,
                    "sw_atr": sw_atr,
                    "wave_ord": int(sig["wave_ord"]),
                    "river_state": rv,
                    "p1_aged": p1_aged,
                    "zone": zone,
                    "exits": exits,
                })

            # Matched-filter NonCR causal random carrier pool (uses Swing8 stop + G_14t_W25)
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

                r_exits = {
                    exm: _get_sim(jr, side, float(sl_r), float(rk_r), exm)
                    for exm in EXIT_MODES
                }
                rand_pool.append({
                    "sym": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "is_small": bool(is_small),
                    "pair": f"Rand:{tf}",
                    "side": int(side),
                    "j": int(jr),
                    "entry_close_ts": int(times_c[jr]),
                    "river_state": rv_r,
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
        "pb_cr_dropped_cnt": pb_cr_dropped_cnt,
        "sw_cr_dropped_cnt": sw_cr_dropped_cnt,
    }


# =====================================================================
# 8-Variant Matrix Definition
# =====================================================================
def _pass_small_b2(t: Dict[str, Any]) -> bool:
    return not (t["is_small"] and t["p1_aged"] and t["wave_ord"] >= 2)


def _pass_big_a2(t: Dict[str, Any]) -> bool:
    return not ((not t["is_small"]) and t["river_state"] == "all_aligned_with_river" and t["wave_ord"] >= 2)


def _pass_big_w1(t: Dict[str, Any]) -> bool:
    return not ((not t["is_small"]) and t["wave_ord"] >= 2)


# Tuple: (vid, group, label, stop_prefix, base_vid, filter_fn)
VARIANT_SPECS: Tuple[Tuple[str, str, str, str, Optional[str], Callable[[Dict[str, Any]], bool]], ...] = (
    (
        "M01_Base_pb",
        "2x2基线",
        "ZC510_All + NonCR + pb (基准)",
        "pb",
        None,
        lambda t: bool(t["pb_ok"]),
    ),
    (
        "M02_SmallB2_only_pb",
        "2x2单边",
        "仅小周期(5m..30m)启用 Pool1_Aged 仅留 W1",
        "pb",
        "M01_Base_pb",
        lambda t: bool(t["pb_ok"]) and _pass_small_b2(t),
    ),
    (
        "M03_BigA2_only_pb",
        "2x2单边",
        "仅大周期(60m..2d)剔除 WithRiver W2+",
        "pb",
        "M01_Base_pb",
        lambda t: bool(t["pb_ok"]) and _pass_big_a2(t),
    ),
    (
        "M04_Split_SmallB2_BigA2_pb",
        "2x2主候选",
        "分周期防走老组合: 小B2 + 大A2",
        "pb",
        "M01_Base_pb",
        lambda t: bool(t["pb_ok"]) and _pass_small_b2(t) and _pass_big_a2(t),
    ),
    (
        "M05_Split_SmallB2_BigW1_pb",
        "2x2结构对照",
        "对照: 小B2 + 大周期纯 W1 (全关>=2)",
        "pb",
        "M01_Base_pb",
        lambda t: bool(t["pb_ok"]) and _pass_small_b2(t) and _pass_big_w1(t),
    ),
    (
        "M06_Base_Swing8_Paired",
        "Swing8配对",
        "与 M01 完全同入场集, 仅换 Swing8 止损",
        "sw",
        "M01_Base_pb",
        lambda t: bool(t["pb_ok"]),
    ),
    (
        "M07_Base_Swing8_OwnGate",
        "Swing8独立",
        "ZC510_All + NonCR + Swing8 自身门控",
        "sw",
        None,
        lambda t: bool(t["sw_ok"]),
    ),
    (
        "M08_Split_SmallB2_BigA2_Swing8_OwnGate",
        "Swing8迁移",
        "Swing8 自身门控 + 小B2 + 大A2",
        "sw",
        "M07_Base_Swing8_OwnGate",
        lambda t: bool(t["sw_ok"]) and _pass_small_b2(t) and _pass_big_a2(t),
    ),
)
SPEC_MAP = {s[0]: s for s in VARIANT_SPECS}


def _materialize(raw_trades: Sequence[Dict[str, Any]], stop_prefix: str, exit_mode: str) -> List[Dict[str, Any]]:
    ek = f"{stop_prefix}_{exit_mode}"
    ticks_k = "pb_ticks" if stop_prefix == "pb" else "sw_ticks"
    atr_k = "pb_atr" if stop_prefix == "pb" else "sw_atr"
    out: List[Dict[str, Any]] = []
    for t in raw_trades:
        ex = t["exits"][ek]
        out.append({
            "sym": t["sym"],
            "symbol": t["symbol"],
            "root": t["root"],
            "name": t["name"],
            "sector": t["sector"],
            "tf": t["tf"],
            "micro_tf": t["micro_tf"],
            "is_small": t["is_small"],
            "pair": t["pair"],
            "side": t["side"],
            "j": t["j"],
            "entry_ts": t["entry_ts"],
            "entry_close_ts": t["entry_close_ts"],
            "stop_ticks": float(t[ticks_k]),
            "stop_atr": float(t[atr_k]),
            "wave_ord": t["wave_ord"],
            "river_state": t["river_state"],
            "zone": t["zone"],
            **ex,
            "orig_net_2t_r": float(ex["net_2t_r"]),
            "orig_net_d57_r": float(ex["net_d57_r"]),
        })
    return out


# =====================================================================
# Shared Account Evaluator (works identically for 1.0R K1 and Split5050)
# =====================================================================
def _eval_accepted_account(
    acc_sorted: Sequence[Dict[str, Any]],
    *,
    weight_r: float = 1.0,
) -> Tuple[Dict[str, Any], float]:
    """Evaluate standalone account metrics directly matching r123.evaluate_standalone_account."""
    n_t = len(acc_sorted)
    if n_t == 0:
        return {"n_trades": 0}, 0.0

    # Ensure sorted by exit_close_ts, entry_close_ts
    acc_ord = sorted(acc_sorted, key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])))
    span_start = max(DESIGN_START_TS, min(int(t["entry_close_ts"]) for t in acc_ord))
    span_yrs = max(0.05, float(CUTOFF_TS - span_start) / (365.25 * 86400.0))

    def _curve_stats(r_key: str) -> Tuple[Dict[str, Any], List[float]]:
        cum_r = peak_r = max_dd_r = 0.0
        wins: List[float] = []
        losses: List[float] = []
        vals: List[float] = []
        for t in acc_ord:
            rv = float(t[r_key])
            vals.append(rv)
            if rv > 0.0:
                wins.append(rv)
            elif rv < 0.0:
                losses.append(abs(rv))
            cum_r += rv
            if cum_r > peak_r:
                peak_r = cum_r
            dd_r = peak_r - cum_r
            if dd_r > max_dd_r:
                max_dd_r = dd_r
        ret_pct = cum_r * r123.RISK_PCT_PER_TRADE * 100.0
        dd_pct = max_dd_r * r123.RISK_PCT_PER_TRADE * 100.0
        ann_simple = ret_pct / span_yrs
        cagr = (((1.0 + max(-0.99, ret_pct / 100.0)) ** (1.0 / span_yrs)) - 1.0) * 100.0
        eq15 = ann_simple * (15.0 / dd_pct) if dd_pct > 0.1 else ann_simple
        avg_r = cum_r / n_t
        wr = len(wins) / n_t * 100.0
        avg_w = float(np.mean(wins)) if wins else 0.0
        avg_l = float(np.mean(losses)) if losses else 1.0
        payoff = avg_w / max(avg_l, 1e-6)
        pf = sum(wins) / max(sum(losses), 1e-6)
        return {
            "sum_r": round(cum_r, 2),
            "avg_r": round(avg_r, 4),
            "max_dd_r": round(max_dd_r, 2),
            "net_ret_pct": round(ret_pct, 2),
            "ann_ret_pct": round(ann_simple, 2),
            "cagr_pct": round(cagr, 2),
            "max_dd_pct": round(dd_pct, 2),
            "eq15_ann_pct": round(eq15, 2),
            "ret_dd_ratio": round(ret_pct / max(dd_pct, 0.1), 2),
            "win_rate_pct": round(wr, 1),
            "payoff_ratio": round(payoff, 2),
            "profit_factor": round(pf, 2),
        }, vals

    s2t, vals_2t = _curve_stats("net_2t_r")
    sd57, _ = _curve_stats("net_d57_r")

    events: List[Tuple[int, int, float]] = []
    for t in acc_ord:
        m_rmb = (weight_r * r123.ONE_R_RMB / max(float(t["stop_pct"]), 1e-6)) * r123.MARGIN_RATE
        events.append((int(t["entry_close_ts"]), 1, m_rmb))
        events.append((int(t["exit_close_ts"]), -1, -m_rmb))
    events.sort(key=lambda x: (x[0], x[1]))
    cur_pos = peak_pos = 0
    cur_m = peak_m = tw_pos = tw_m = 0.0
    last_ts = events[0][0] if events else span_start
    total_dur = max(1, (events[-1][0] - events[0][0]) if len(events) >= 2 else 1)
    for ts_e, dp, dm in events:
        dt_s = max(0, ts_e - last_ts)
        tw_pos += cur_pos * dt_s
        tw_m += cur_m * dt_s
        cur_pos = max(0, cur_pos + dp)
        cur_m = max(0.0, cur_m + dm)
        peak_pos = max(peak_pos, cur_pos)
        peak_m = max(peak_m, cur_m)
        last_ts = ts_e

    avg_pos = tw_pos / total_dur
    avg_margin_pct = (tw_m / total_dur) / r123.INIT_EQUITY_RMB * 100.0
    peak_margin_pct = peak_m / r123.INIT_EQUITY_RMB * 100.0

    se_sw = r155._cluster_se(acc_ord, float(s2t["avg_r"]))
    z0 = round(float(s2t["avg_r"]) / se_sw, 2) if se_sw > 1e-9 else None
    bars_k1 = [int(t["bars_held"]) for t in acc_ord]

    ev_strip = {
        "n_trades": n_t,
        "span_years": round(span_yrs, 2),
        "d57_ann_pct": sd57["ann_ret_pct"],
        "d57_cagr_pct": sd57["cagr_pct"],
        "d57_sum_r": sd57["sum_r"],
        "d57_avg_r": sd57["avg_r"],
        "d57_dd_pct": sd57["max_dd_pct"],
        "d57_eq15_pct": sd57["eq15_ann_pct"],
        "d57_pf": sd57["profit_factor"],
        "d57_wr_pct": sd57["win_rate_pct"],
        "net2t_ann_pct": s2t["ann_ret_pct"],
        "net2t_cagr_pct": s2t["cagr_pct"],
        "net2t_sum_r": s2t["sum_r"],
        "net2t_avg_r": s2t["avg_r"],
        "net2t_dd_pct": s2t["max_dd_pct"],
        "net2t_eq15_pct": s2t["eq15_ann_pct"],
        "net2t_pf": s2t["profit_factor"],
        "net2t_wr_pct": s2t["win_rate_pct"],
        "avg_pos": round(avg_pos, 2),
        "peak_pos": int(peak_pos),
        "avg_margin_pct": round(avg_margin_pct, 1),
        "peak_margin_pct": round(peak_margin_pct, 1),
        "se_sw": round(float(se_sw), 6),
        "z_vs_zero": z0,
        "bars_held_med": round(float(np.median(bars_k1)), 1),
        "r_per_100_bars_d57": round(float(sd57["sum_r"]) / max(sum(bars_k1), 1) * 100.0, 4),
    }
    return ev_strip, float(se_sw)


def _summarize_trades_1r(sim_trades: Sequence[Dict[str, Any]], acc: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not sim_trades or not acc:
        return {"raw_n": len(sim_trades), "k1": {"n_trades": 0}, "zones": r155._zone_stats([])}
    k1_d, se_sw = _eval_accepted_account(acc, weight_r=1.0)
    raw_2t = [float(t["net_2t_r"]) for t in sim_trades]
    raw_d57 = [float(t["net_d57_r"]) for t in sim_trades]
    raw_wr = sum(1 for v in raw_2t if v > 0.0) / len(raw_2t) * 100.0
    ge3r_k1 = [float(t["net_2t_r"]) for t in acc if float(t["orig_net_2t_r"]) >= 3.0]
    giveback_k1 = sum(1 for t in acc if float(t["mfe_r"]) >= 2.0 and float(t["orig_net_2t_r"]) < 0.0)
    return {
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
        "_se_sw": se_sw,
    }


def _scale_trades_for_split5050(acc_small: Sequence[Dict[str, Any]], acc_big: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in (*acc_small, *acc_big):
        out.append({
            **t,
            "net_2t_r": float(t["orig_net_2t_r"]) * SPLIT_W,
            "net_d57_r": float(t["orig_net_d57_r"]) * SPLIT_W,
            "weight_r": SPLIT_W,
        })
    return out


# =====================================================================
# Matched 20-Seed Causal Random Evaluator (Supports Both 1R and Split5050)
# =====================================================================
def _sample_20seeds_by_counts(
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]],
    counts: Dict[Tuple[str, str], int],
    *,
    exit_mode: str,
    seed_salt: int,
) -> List[List[Dict[str, Any]]]:
    seed_trades: List[List[Dict[str, Any]]] = [[] for _ in range(20)]
    for (sym, tf), target_n in sorted(counts.items()):
        pool_raw = rand_by_st.get((sym, tf), [])
        if not pool_raw or target_n <= 0:
            continue
        pool_recs: List[Dict[str, Any]] = []
        for r in sorted(pool_raw, key=lambda x: (int(x["j"]), int(x["side"]))):
            ex = r["exits"][exit_mode]
            pool_recs.append({
                "sym": r["sym"],
                "tf": r["tf"],
                "micro_tf": r["micro_tf"],
                "is_small": r["is_small"],
                "pair": r["pair"],
                "side": r["side"],
                "j": r["j"],
                "entry_close_ts": r["entry_close_ts"],
                "river_state": r["river_state"],
                "zone": r["zone"],
                **ex,
                "orig_net_2t_r": float(ex["net_2t_r"]),
                "orig_net_d57_r": float(ex["net_d57_r"]),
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
    return seed_trades


def _aggregate_seed_evals(
    seed_evals: Sequence[Dict[str, Any]],
    seed_zones: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    if not seed_evals:
        return {"n_med": 0}
    avg_2t_list = [float(e["net2t_avg_r"]) for e in seed_evals]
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
        "d57_ann_med": round(float(np.median([e["d57_ann_pct"] for e in seed_evals])), 2),
        "net2t_sum_med": round(float(np.median([e["net2t_sum_r"] for e in seed_evals])), 2),
        "net2t_avg_med": round(float(np.median(avg_2t_list)), 4),
        "net2t_avg_mean": round(float(np.mean(avg_2t_list)), 4),
        "net2t_avg_sd": round(float(np.std(avg_2t_list, ddof=1)) if len(avg_2t_list) > 1 else 0.0, 4),
        "dd_med": round(float(np.median([e["d57_dd_pct"] for e in seed_evals])), 2),
        "eq15_med": round(float(np.median([e["d57_eq15_pct"] for e in seed_evals])), 2),
        "pf_med": round(float(np.median([e["d57_pf"] for e in seed_evals])), 2),
        "avg_2t_list": [round(x, 4) for x in avg_2t_list],
        "zones": out_zones,
    }


def _eval_rand_1r(
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]],
    target_k1_trades: Sequence[Dict[str, Any]],
    *,
    exit_mode: str,
    seed_salt: int,
) -> Dict[str, Any]:
    if not target_k1_trades:
        return {"n_med": 0}
    counts: Dict[Tuple[str, str], int] = defaultdict(int)
    for t in target_k1_trades:
        counts[(str(t["sym"]), str(t["tf"]))] += 1
    seed_trades = _sample_20seeds_by_counts(rand_by_st, counts, exit_mode=exit_mode, seed_salt=seed_salt)
    seed_evals: List[Dict[str, Any]] = []
    seed_zones: List[Dict[str, Any]] = []
    for s_idx in range(20):
        if seed_trades[s_idx]:
            acc_s = r147._k1_select(seed_trades[s_idx])
            if acc_s:
                ev_s, _ = _eval_accepted_account(acc_s, weight_r=1.0)
                seed_evals.append(ev_s)
                seed_zones.append(r155._zone_stats(acc_s))
    return _aggregate_seed_evals(seed_evals, seed_zones)


def _eval_rand_split5050(
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]],
    target_small_k1: Sequence[Dict[str, Any]],
    target_big_k1: Sequence[Dict[str, Any]],
    *,
    exit_mode: str,
    seed_salt: int,
) -> Dict[str, Any]:
    if not (target_small_k1 or target_big_k1):
        return {"n_med": 0}
    counts_s: Dict[Tuple[str, str], int] = defaultdict(int)
    counts_b: Dict[Tuple[str, str], int] = defaultdict(int)
    for t in target_small_k1:
        counts_s[(str(t["sym"]), str(t["tf"]))] += 1
    for t in target_big_k1:
        counts_b[(str(t["sym"]), str(t["tf"]))] += 1
    seeds_s = _sample_20seeds_by_counts(rand_by_st, counts_s, exit_mode=exit_mode, seed_salt=seed_salt)
    seeds_b = _sample_20seeds_by_counts(rand_by_st, counts_b, exit_mode=exit_mode, seed_salt=seed_salt + 50000)

    seed_evals: List[Dict[str, Any]] = []
    seed_zones: List[Dict[str, Any]] = []
    for s_idx in range(20):
        acc_s = r147._k1_select(seeds_s[s_idx]) if seeds_s[s_idx] else []
        acc_b = r147._k1_select(seeds_b[s_idx]) if seeds_b[s_idx] else []
        merged = _scale_trades_for_split5050(acc_s, acc_b)
        if merged:
            ev_s, _ = _eval_accepted_account(merged, weight_r=SPLIT_W)
            seed_evals.append(ev_s)
            seed_zones.append(r155._zone_stats(merged))
    return _aggregate_seed_evals(seed_evals, seed_zones)


def _attach_rand(ev: Dict[str, Any], rand_d: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(ev)
    se_sw = float(out.pop("_se_sw", 0.0))
    k1 = out["k1"]
    if k1.get("n_trades", 0) == 0 or not rand_d or rand_d.get("n_med", 0) == 0:
        out["rand"] = rand_d
        out["delta_vs_rand"] = {}
        return out
    avg_k1 = float(k1["net2t_avg_r"])
    rand_med = float(rand_d["net2t_avg_med"])
    rand_mean = float(rand_d["net2t_avg_mean"])
    rand_sd = float(rand_d["net2t_avg_sd"])
    avg_list = rand_d.pop("avg_2t_list", [])
    delta_2t = avg_k1 - rand_med
    denom = math.sqrt(se_sw * se_sw + rand_sd * rand_sd)
    z_comb = (avg_k1 - rand_mean) / denom if denom > 1e-9 else 0.0
    z_seeds = (avg_k1 - rand_mean) / rand_sd if rand_sd > 1e-9 else 0.0
    beat_cnt = sum(1 for x in avg_list if avg_k1 > x)
    out["rand"] = rand_d
    out["delta_vs_rand"] = {
        "delta_d57_ann": round(float(k1["d57_ann_pct"]) - float(rand_d["d57_ann_med"]), 2),
        "delta_2t_avg_r": round(delta_2t, 4),
        "delta_eq15_pct": round(float(k1["d57_eq15_pct"]) - float(rand_d["eq15_med"]), 2),
        "z_vs_rand": round(z_comb, 2),
        "z_vs_rand_seeds": round(z_seeds, 2),
        "beat_seeds_cnt": int(beat_cnt),
        "seeds_n": int(len(avg_list)),
    }
    return out


# =====================================================================
# Dropped Decomposition & Verdict Helper
# =====================================================================
def _dropped_with_verdict(
    base_raw_mat: Optional[Sequence[Dict[str, Any]]],
    kept_raw_mat: Sequence[Dict[str, Any]],
    base_acc: Optional[Sequence[Dict[str, Any]]],
    kept_acc: Sequence[Dict[str, Any]],
    base_ev: Optional[Dict[str, Any]],
    kept_ev: Dict[str, Any],
    *,
    is_filter_test: bool,
) -> Dict[str, Any]:
    if base_raw_mat is None or base_acc is None or base_ev is None:
        return {"n_base": len(kept_raw_mat), "n_kept": len(kept_raw_mat), "n_dropped": 0, "dropped_pct": 0.0, "verdict": "BASE", "k1_fat_tail_retain_pct": 100.0}
    dec = r155._dropped_decomp(base_raw_mat, kept_raw_mat, base_acc, kept_acc)
    ft = float(dec["k1_fat_tail_retain_pct"])
    base_d57_eq15 = float(base_ev["k1"].get("d57_eq15_pct", 0.0))
    kept_d57_eq15 = float(kept_ev["k1"].get("d57_eq15_pct", 0.0))
    base_2t_eq15 = float(base_ev["k1"].get("net2t_eq15_pct", 0.0))
    kept_2t_eq15 = float(kept_ev["k1"].get("net2t_eq15_pct", 0.0))
    delta_d57_eq15 = round(kept_d57_eq15 - base_d57_eq15, 2)
    delta_2t_eq15 = round(kept_2t_eq15 - base_2t_eq15, 2)
    delta_d57_sum = round(float(kept_ev["k1"].get("d57_sum_r", 0.0)) - float(base_ev["k1"].get("d57_sum_r", 0.0)), 2)
    delta_2t_sum = round(float(kept_ev["k1"].get("net2t_sum_r", 0.0)) - float(base_ev["k1"].get("net2t_sum_r", 0.0)), 2)
    kept_drnd = float((kept_ev.get("delta_vs_rand") or {}).get("delta_2t_avg_r") or 0.0)

    if is_filter_test:
        fail_d57 = float(dec.get("dropped_d57_sum_r", 0.0)) > 0.0
        fail_2t = float(dec.get("dropped_2t_sum_r", 0.0)) > 0.0
        fail_ft = ft < 80.0
        strict_pass = (not fail_d57) and (not fail_2t) and (not fail_ft) and (delta_d57_eq15 > 0.0) and (kept_drnd > 0.0)
        borderline = (not strict_pass) and (not fail_2t) and (not fail_ft) and (delta_d57_eq15 > 0.0) and (kept_drnd > 0.0)
        verdict = "PASS" if strict_pass else "FAIL"
    else:
        fail_d57 = fail_2t = False
        fail_ft = ft < 80.0
        verdict = "INFO"
        borderline = False

    dec.update({
        "delta_k1_d57_eq15_vs_base": delta_d57_eq15,
        "delta_k1_2t_eq15_vs_base": delta_2t_eq15,
        "delta_k1_d57_sum_r_vs_base": delta_d57_sum,
        "delta_k1_2t_sum_r_vs_base": delta_2t_sum,
        "fail_dropped_pos_d57": fail_d57,
        "fail_dropped_pos_2t": fail_2t,
        "fail_ft_lt80": fail_ft,
        "borderline_2t_neg_only": borderline,
        "verdict": verdict,
    })
    return dec


# =====================================================================
# Swing8 Paired Stop Anatomy & OwnGate Set Anatomy
# =====================================================================
def _compute_paired_swing8_vs_pb(trades: Sequence[Dict[str, Any]], exit_mode: str) -> Dict[str, Any]:
    pb_ok_tr = [t for t in trades if t["pb_ok"]]
    if not pb_ok_tr:
        return {"n": 0}
    pb_k = f"pb_{exit_mode}"
    sw_k = f"sw_{exit_mode}"
    diffs_2t: List[float] = []
    diffs_d57: List[float] = []
    improved_n = hurt_n = same_n = 0
    improved_sum = hurt_sum = 0.0
    pb_ticks_list: List[float] = []
    sw_ticks_list: List[float] = []
    pb_atr_list: List[float] = []
    sw_atr_list: List[float] = []
    for t in pb_ok_tr:
        d2 = float(t["exits"][sw_k]["net_2t_r"]) - float(t["exits"][pb_k]["net_2t_r"])
        d5 = float(t["exits"][sw_k]["net_d57_r"]) - float(t["exits"][pb_k]["net_d57_r"])
        diffs_2t.append(d2)
        diffs_d57.append(d5)
        pb_ticks_list.append(float(t["pb_ticks"]))
        sw_ticks_list.append(float(t["sw_ticks"]))
        pb_atr_list.append(float(t["pb_atr"]))
        sw_atr_list.append(float(t["sw_atr"]))
        if abs(d2) <= 1e-6:
            same_n += 1
        elif d2 > 0.0:
            improved_n += 1
            improved_sum += d2
        else:
            hurt_n += 1
            hurt_sum += d2
    arr2 = np.asarray(diffs_2t, dtype=np.float64)
    sd2 = float(np.std(arr2, ddof=1)) if len(arr2) > 1 else 0.0
    se2 = sd2 / math.sqrt(len(arr2)) if len(arr2) > 0 else 0.0
    pz = float(np.mean(arr2) / se2) if se2 > 1e-9 else 0.0
    return {
        "n": len(pb_ok_tr),
        "changed_n": int(improved_n + hurt_n),
        "same_n": int(same_n),
        "improved_n": int(improved_n),
        "improved_2t_sum_r": round(improved_sum, 2),
        "hurt_n": int(hurt_n),
        "hurt_2t_sum_r": round(hurt_sum, 2),
        "pb_raw_2t_sum_r": round(sum(float(t["exits"][pb_k]["net_2t_r"]) for t in pb_ok_tr), 2),
        "sw_raw_2t_sum_r": round(sum(float(t["exits"][sw_k]["net_2t_r"]) for t in pb_ok_tr), 2),
        "delta_2t_sum_r": round(float(np.sum(arr2)), 2),
        "delta_2t_avg_r": round(float(np.mean(arr2)), 4),
        "delta_d57_sum_r": round(float(sum(diffs_d57)), 2),
        "delta_d57_avg_r": round(float(np.mean(diffs_d57)), 4),
        "paired_z": round(pz, 2),
        "pb_mean_ticks": round(float(np.mean(pb_ticks_list)), 1),
        "sw_mean_ticks": round(float(np.mean(sw_ticks_list)), 1),
        "pb_mean_atr": round(float(np.mean(pb_atr_list)), 2),
        "sw_mean_atr": round(float(np.mean(sw_atr_list)), 2),
    }


def _compute_gate_diff_anatomy(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    buckets = {
        "both_ok": [t for t in trades if t["pb_ok"] and t["sw_ok"]],
        "sw_only": [t for t in trades if t["sw_ok"] and not t["pb_ok"]],
        "pb_only": [t for t in trades if t["pb_ok"] and not t["sw_ok"]],
    }
    out: Dict[str, Any] = {}
    for bname, sub in buckets.items():
        if not sub:
            out[bname] = {"n": 0}
            continue
        use_pref = "pb" if bname == "pb_only" else "sw"
        ticks_k = f"{use_pref}_ticks"
        atr_k = f"{use_pref}_atr"
        rec: Dict[str, Any] = {
            "n": len(sub),
            "mean_ticks": round(float(np.mean([float(t[ticks_k]) for t in sub])), 1),
            "mean_atr": round(float(np.mean([float(t[atr_k]) for t in sub])), 2),
        }
        for exm in EXIT_MODES:
            ek = f"{use_pref}_{exm}"
            r2t = [float(t["exits"][ek]["net_2t_r"]) for t in sub]
            rd57 = [float(t["exits"][ek]["net_d57_r"]) for t in sub]
            ge3 = sum(1 for x in r2t if x >= 3.0)
            rec[exm] = {
                "2t_sum_r": round(sum(r2t), 2),
                "2t_avg_r": round(float(np.mean(r2t)), 4),
                "d57_sum_r": round(sum(rd57), 2),
                "d57_avg_r": round(float(np.mean(rd57)), 4),
                "wr_pct": round(sum(1 for x in r2t if x > 0.0) / len(r2t) * 100.0, 1),
                "ge3r_n": int(ge3),
            }
            if bname == "both_ok":
                r2t_pb = [float(t["exits"][f"pb_{exm}"]["net_2t_r"]) for t in sub]
                rd57_pb = [float(t["exits"][f"pb_{exm}"]["net_d57_r"]) for t in sub]
                rec[f"pb_{exm}"] = {
                    "2t_sum_r": round(sum(r2t_pb), 2),
                    "2t_avg_r": round(float(np.mean(r2t_pb)), 4),
                    "d57_sum_r": round(sum(rd57_pb), 2),
                    "d57_avg_r": round(float(np.mean(rd57_pb)), 4),
                }
        out[bname] = rec
    return out


# =====================================================================
# Scope Evaluation + 2x2 Interaction Breakdown + Parity Checks
# =====================================================================
def _evaluate_exit_mode(
    zc_trades: Sequence[Dict[str, Any]],
    rand_pool: Sequence[Dict[str, Any]],
    exit_mode: str,
) -> Dict[str, Any]:
    small_raw = [t for t in zc_trades if t["is_small"]]
    big_raw = [t for t in zc_trades if not t["is_small"]]

    rand_all: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    rand_small: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    rand_big: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    for r in rand_pool:
        st_k = (str(r["sym"]), str(r["tf"]))
        rand_all[st_k].append(r)
        if r["is_small"]:
            rand_small[st_k].append(r)
        else:
            rand_big[st_k].append(r)

    scopes_res: Dict[str, Any] = {
        "All9TF_SharedK1": {"summary": {}, "dropped_decomp": {}},
        "All9TF_Split5050": {"summary": {}, "dropped_decomp": {}},
        "Small_5m_30m": {"summary": {}, "dropped_decomp": {}},
        "Big_60m_2d": {"summary": {}, "dropped_decomp": {}},
    }

    cache_artifacts: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for idx_v, (vid, grp, lbl, stop_pref, base_vid, flt_fn) in enumerate(VARIANT_SPECS):
        # Evaluate All9TF_SharedK1, Small_5m_30m, Big_60m_2d
        for sc_name, raw_src, rand_src, s_salt in (
            ("All9TF_SharedK1", zc_trades, rand_all, 158000 + idx_v * 100 + (0 if exit_mode == "StepBE" else 50)),
            ("Small_5m_30m", small_raw, rand_small, 258000 + idx_v * 100 + (0 if exit_mode == "StepBE" else 50)),
            ("Big_60m_2d", big_raw, rand_big, 358000 + idx_v * 100 + (0 if exit_mode == "StepBE" else 50)),
        ):
            sub_raw = [t for t in raw_src if flt_fn(t)]
            mat = _materialize(sub_raw, stop_pref, exit_mode)
            acc = r147._k1_select(mat)
            ev0 = _summarize_trades_1r(mat, acc)
            rnd = _eval_rand_1r(rand_src, acc, exit_mode=exit_mode, seed_salt=s_salt)
            ev = _attach_rand(ev0, rnd)
            ev.update({
                "group": grp,
                "label": lbl,
                "stop_mode": stop_pref,
                "exit_mode": exit_mode,
                "base_vid": base_vid,
            })
            cache_artifacts[(sc_name, vid)] = {"mat": mat, "acc": acc, "ev": ev}

            is_flt_test = base_vid is not None and vid != "M06_Base_Swing8_Paired"
            if base_vid is None or vid == "M06_Base_Swing8_Paired":
                dd = _dropped_with_verdict(None, mat, None, acc, None, ev, is_filter_test=False)
                if vid == "M06_Base_Swing8_Paired":
                    b_ev = cache_artifacts[(sc_name, "M01_Base_pb")]["ev"]
                    dd = _dropped_with_verdict(
                        cache_artifacts[(sc_name, "M01_Base_pb")]["mat"],
                        mat,
                        cache_artifacts[(sc_name, "M01_Base_pb")]["acc"],
                        acc,
                        b_ev,
                        ev,
                        is_filter_test=False,
                    )
            else:
                b_art = cache_artifacts[(sc_name, base_vid)]
                dd = _dropped_with_verdict(
                    b_art["mat"], mat, b_art["acc"], acc, b_art["ev"], ev, is_filter_test=is_flt_test
                )

            ev["k1_fat_tail_retain_pct"] = dd.get("k1_fat_tail_retain_pct", 100.0)
            ev["verdict"] = dd["verdict"]
            scopes_res[sc_name]["summary"][vid] = ev
            scopes_res[sc_name]["dropped_decomp"][vid] = dd

        # Evaluate All9TF_Split5050 combining independent Small K1 (0.5R) + Big K1 (0.5R)
        sml_art = cache_artifacts[("Small_5m_30m", vid)]
        big_art = cache_artifacts[("Big_60m_2d", vid)]
        acc_merged = _scale_trades_for_split5050(sml_art["acc"], big_art["acc"])
        mat_all_unw = cache_artifacts[("All9TF_SharedK1", vid)]["mat"]
        if acc_merged:
            k1_s50, se_s50 = _eval_accepted_account(acc_merged, weight_r=SPLIT_W)
            ge3r_w = [float(t["net_2t_r"]) for t in acc_merged if float(t["orig_net_2t_r"]) >= 3.0]
            gb_s50 = sum(1 for t in acc_merged if float(t["mfe_r"]) >= 2.0 and float(t["orig_net_2t_r"]) < 0.0)
            ev50_0 = {
                "raw_n": len(mat_all_unw),
                "mean_stop_ticks": cache_artifacts[("All9TF_SharedK1", vid)]["ev"]["mean_stop_ticks"],
                "mean_stop_atr": cache_artifacts[("All9TF_SharedK1", vid)]["ev"]["mean_stop_atr"],
                "k1": k1_s50,
                "k1_ge3r_n": len(ge3r_w),
                "k1_ge3r_sum_r": round(sum(ge3r_w), 2),
                "k1_ge2r_giveback_loss_n": int(gb_s50),
                "small_k1_n": len(sml_art["acc"]),
                "big_k1_n": len(big_art["acc"]),
                "small_2t_sum_r_w": round(sum(float(t["orig_net_2t_r"]) * SPLIT_W for t in sml_art["acc"]), 2),
                "big_2t_sum_r_w": round(sum(float(t["orig_net_2t_r"]) * SPLIT_W for t in big_art["acc"]), 2),
                "small_d57_sum_r_w": round(sum(float(t["orig_net_d57_r"]) * SPLIT_W for t in sml_art["acc"]), 2),
                "big_d57_sum_r_w": round(sum(float(t["orig_net_d57_r"]) * SPLIT_W for t in big_art["acc"]), 2),
                "zones": r155._zone_stats(acc_merged),
                "_se_sw": se_s50,
            }
            rnd50 = _eval_rand_split5050(
                rand_all,
                sml_art["acc"],
                big_art["acc"],
                exit_mode=exit_mode,
                seed_salt=458000 + idx_v * 100 + (0 if exit_mode == "StepBE" else 50),
            )
            ev50 = _attach_rand(ev50_0, rnd50)
        else:
            ev50 = {"raw_n": 0, "k1": {"n_trades": 0}, "rand": {"n_med": 0}, "delta_vs_rand": {}}

        ev50.update({
            "group": grp,
            "label": lbl,
            "stop_mode": stop_pref,
            "exit_mode": exit_mode,
            "base_vid": base_vid,
        })
        cache_artifacts[("All9TF_Split5050", vid)] = {"mat": mat_all_unw, "acc": acc_merged, "ev": ev50}

        if base_vid is None:
            dd50 = _dropped_with_verdict(None, mat_all_unw, None, acc_merged, None, ev50, is_filter_test=False)
        else:
            b50 = cache_artifacts[("All9TF_Split5050", base_vid)]
            dd50 = _dropped_with_verdict(
                b50["mat"],
                mat_all_unw,
                b50["acc"],
                acc_merged,
                b50["ev"],
                ev50,
                is_filter_test=(vid != "M06_Base_Swing8_Paired"),
            )
        ev50["k1_fat_tail_retain_pct"] = dd50.get("k1_fat_tail_retain_pct", 100.0)
        ev50["verdict"] = dd50["verdict"]
        scopes_res["All9TF_Split5050"]["summary"][vid] = ev50
        scopes_res["All9TF_Split5050"]["dropped_decomp"][vid] = dd50

    # Compute SharedK1 vs Split5050 head-to-head comparison and 2x2 interaction breakdown
    head_to_head: Dict[str, Any] = {}
    for vid, _, _, _, _, _ in VARIANT_SPECS:
        e_sh = scopes_res["All9TF_SharedK1"]["summary"][vid]
        e_sp = scopes_res["All9TF_Split5050"]["summary"][vid]
        sh_k1, sp_k1 = e_sh["k1"], e_sp["k1"]
        head_to_head[vid] = {
            "shared_k1_n": sh_k1["n_trades"],
            "split_k1_n": sp_k1["n_trades"],
            "shared_d57_sum_r": sh_k1["d57_sum_r"],
            "split_d57_sum_r": sp_k1["d57_sum_r"],
            "split_minus_shared_d57_sum_r": round(float(sp_k1["d57_sum_r"]) - float(sh_k1["d57_sum_r"]), 2),
            "shared_2t_sum_r": sh_k1["net2t_sum_r"],
            "split_2t_sum_r": sp_k1["net2t_sum_r"],
            "split_minus_shared_2t_sum_r": round(float(sp_k1["net2t_sum_r"]) - float(sh_k1["net2t_sum_r"]), 2),
            "shared_d57_dd_pct": sh_k1["d57_dd_pct"],
            "split_d57_dd_pct": sp_k1["d57_dd_pct"],
            "shared_2t_dd_pct": sh_k1["net2t_dd_pct"],
            "split_2t_dd_pct": sp_k1["net2t_dd_pct"],
            "shared_d57_eq15_pct": sh_k1["d57_eq15_pct"],
            "split_d57_eq15_pct": sp_k1["d57_eq15_pct"],
            "split_minus_shared_d57_eq15_pp": round(float(sp_k1["d57_eq15_pct"]) - float(sh_k1["d57_eq15_pct"]), 2),
            "shared_2t_eq15_pct": sh_k1["net2t_eq15_pct"],
            "split_2t_eq15_pct": sp_k1["net2t_eq15_pct"],
            "split_minus_shared_2t_eq15_pp": round(float(sp_k1["net2t_eq15_pct"]) - float(sh_k1["net2t_eq15_pct"]), 2),
            "shared_z_rand": e_sh["delta_vs_rand"].get("z_vs_rand"),
            "split_z_rand": e_sp["delta_vs_rand"].get("z_vs_rand"),
        }

    interaction_2x2: Dict[str, Any] = {}
    for sc_name in ("All9TF_SharedK1", "All9TF_Split5050", "Small_5m_30m", "Big_60m_2d"):
        sm = scopes_res[sc_name]["summary"]
        m1, m2, m3, m4, m5 = (
            sm["M01_Base_pb"]["k1"],
            sm["M02_SmallB2_only_pb"]["k1"],
            sm["M03_BigA2_only_pb"]["k1"],
            sm["M04_Split_SmallB2_BigA2_pb"]["k1"],
            sm["M05_Split_SmallB2_BigW1_pb"]["k1"],
        )
        m7, m8 = sm["M07_Base_Swing8_OwnGate"]["k1"], sm["M08_Split_SmallB2_BigA2_Swing8_OwnGate"]["k1"]

        def _blk(k_key: str) -> Dict[str, float]:
            d_b2 = float(m2[k_key]) - float(m1[k_key])
            d_a2 = float(m3[k_key]) - float(m1[k_key])
            d_comb = float(m4[k_key]) - float(m1[k_key])
            return {
                "m01": round(float(m1[k_key]), 2),
                "m02_minus_m01": round(d_b2, 2),
                "m03_minus_m01": round(d_a2, 2),
                "m04_minus_m01": round(d_comb, 2),
                "interaction_excess": round(d_comb - (d_b2 + d_a2), 2),
                "m04_minus_m05": round(float(m4[k_key]) - float(m5[k_key]), 2),
                "m08_minus_m07": round(float(m8[k_key]) - float(m7[k_key]), 2),
            }

        interaction_2x2[sc_name] = {
            "d57_sum_r": _blk("d57_sum_r"),
            "net2t_sum_r": _blk("net2t_sum_r"),
            "d57_eq15_pct": _blk("d57_eq15_pct"),
            "net2t_eq15_pct": _blk("net2t_eq15_pct"),
        }

    # Per-TF breakdown across all 9 TFs and all 8 variants
    per_tf: Dict[str, Any] = {}
    for idx_v, (vid, _, _, stop_pref, _, flt_fn) in enumerate(VARIANT_SPECS):
        per_tf[vid] = {}
        pos_d57_cnt = pos_2t_cnt = ge30_cnt = beat_cnt = 0
        for tf_i, tf in enumerate(TFS):
            sub_tf = [t for t in zc_trades if t["tf"] == tf and flt_fn(t)]
            mat_tf = _materialize(sub_tf, stop_pref, exit_mode)
            acc_tf = r147._k1_select(mat_tf)
            ev_tf0 = _summarize_trades_1r(mat_tf, acc_tf)
            rnd_tf = _eval_rand_1r(
                {(k[0], k[1]): v for k, v in rand_all.items() if k[1] == tf},
                acc_tf,
                exit_mode=exit_mode,
                seed_salt=558000 + idx_v * 100 + tf_i + (0 if exit_mode == "StepBE" else 50),
            )
            ev_tf = _attach_rand(ev_tf0, rnd_tf)
            per_tf[vid][tf] = ev_tf
            k1_tf = ev_tf["k1"]
            if k1_tf.get("n_trades", 0) >= 30:
                ge30_cnt += 1
            if float(k1_tf.get("d57_sum_r", 0.0)) > 0.0:
                pos_d57_cnt += 1
            if float(k1_tf.get("net2t_sum_r", 0.0)) > 0.0:
                pos_2t_cnt += 1
            if float((ev_tf.get("delta_vs_rand") or {}).get("delta_2t_avg_r") or -1.0) > 0.0:
                beat_cnt += 1
        per_tf[vid]["_summary"] = {
            "eval_tfs": len(TFS),
            "ge30_tfs": ge30_cnt,
            "pos_d57_tfs": pos_d57_cnt,
            "pos_2t_tfs": pos_2t_cnt,
            "beat_rand_tfs": beat_cnt,
        }

    paired_swing8 = {
        "All9TF": _compute_paired_swing8_vs_pb(zc_trades, exit_mode),
        "Small_5m_30m": _compute_paired_swing8_vs_pb(small_raw, exit_mode),
        "Big_60m_2d": _compute_paired_swing8_vs_pb(big_raw, exit_mode),
        "per_tf": {tf: _compute_paired_swing8_vs_pb([t for t in zc_trades if t["tf"] == tf], exit_mode) for tf in TFS},
    }

    return {
        "scopes": scopes_res,
        "head_to_head_shared_vs_split5050": head_to_head,
        "interaction_2x2": interaction_2x2,
        "per_tf": per_tf,
        "paired_swing8_vs_pb": paired_swing8,
    }


def _check_baseline_parity(by_exit: Dict[str, Any]) -> Tuple[bool, Dict[str, Any]]:
    targets = (
        ("StepBE", "All9TF_SharedK1", "M01_Base_pb", 9319, 3167, 572.28, 516.16),
        ("Wait3R", "All9TF_SharedK1", "M01_Base_pb", 9319, 2341, 545.13, 501.64),
        ("StepBE", "All9TF_SharedK1", "M02_SmallB2_only_pb", 9041, 3121, 576.01, 520.62),
        ("StepBE", "Small_5m_30m", "M02_SmallB2_only_pb", 6312, 3771, 603.89, 533.32),
        ("StepBE", "Big_60m_2d", "M03_BigA2_only_pb", 2458, 1044, 138.80, 120.28),
    )
    rep: Dict[str, Any] = {}
    ok_all = True
    for exm, sc, vid, exp_raw, exp_k1, exp_d57, exp_2t in targets:
        ev = by_exit[exm]["scopes"][sc]["summary"][vid]
        raw_n = int(ev["raw_n"])
        k1_n = int(ev["k1"]["n_trades"])
        d57 = float(ev["k1"]["d57_sum_r"])
        n2t = float(ev["k1"]["net2t_sum_r"])
        d_raw = raw_n - exp_raw
        d_k1 = k1_n - exp_k1
        d_d57 = round(d57 - exp_d57, 4)
        d_2t = round(n2t - exp_2t, 4)
        ok_one = (d_raw == 0) and (d_k1 == 0) and (abs(d_d57) <= 0.02) and (abs(d_2t) <= 0.02)
        if not ok_one:
            ok_all = False
        rep[f"{vid}|{exm}|{sc}"] = {
            "raw_n": raw_n,
            "ref_raw_n": exp_raw,
            "raw_diff": d_raw,
            "k1_n": k1_n,
            "ref_k1_n": exp_k1,
            "k1_diff": d_k1,
            "d57_sum": d57,
            "ref_d57_sum": exp_d57,
            "d57_diff": d_d57,
            "net2t_sum": n2t,
            "ref_net2t_sum": exp_2t,
            "net2t_diff": d_2t,
            "ok": ok_one,
        }
    return ok_all, rep


def main() -> None:
    t0 = time.time()
    script_bytes = Path(__file__).read_bytes()
    script_sha256 = hashlib.sha256(script_bytes).hexdigest()
    script_sha12 = script_sha256[:12]
    cost_table = r123.load_full_cost_table()

    p0 = run_p0_selfchecks(cost_table)
    print(
        f"[P0] pass={p0['p0_pass']} trunc={p0['truncation_diffs']} sym={p0['symmetry_diffs']} "
        f"sim_sym={p0['sim_symmetry_max_diff_4modes']:.2e} d2_leaks={p0['d2_audit']['strict_close_ts_leaks']} "
        f"core_v1={p0['core_v1_unittest']['ran']}/{p0['core_v1_unittest']['ok']}",
        flush=True,
    )
    if not p0["p0_pass"]:
        raise SystemExit(f"P0 selfcheck failed: {p0}")

    n_workers = max(1, min(os.cpu_count() or 4, 8))
    tasks = [(code, cost_table[code]) for code, _, _ in core.UNIVERSE_INSTRUMENTS]
    all_zc: List[Dict[str, Any]] = []
    all_rand: List[Dict[str, Any]] = []
    tf_bars_sum: Dict[str, int] = defaultdict(int)
    tf_spans: Dict[str, Tuple[int, int]] = {}
    pre_gate_total = pb_cr_total = sw_cr_total = 0

    with Pool(processes=n_workers) as pool:
        for res in pool.imap_unordered(_process_symbol, tasks):
            all_zc.extend(res["zc_trades"])
            all_rand.extend(res["rand_pool"])
            pre_gate_total += int(res["pre_gate_cnt"])
            pb_cr_total += int(res["pb_cr_dropped_cnt"])
            sw_cr_total += int(res["sw_cr_dropped_cnt"])
            for tf, cnt in res["tf_bars_meta"].items():
                tf_bars_sum[tf] += int(cnt)
            for tf, (ts0, ts1) in res["tf_design_span"].items():
                if tf not in tf_spans:
                    tf_spans[tf] = (ts0, ts1)
                else:
                    tf_spans[tf] = (min(tf_spans[tf][0], ts0), max(tf_spans[tf][1], ts1))
            print(f"  done {res['sym']} (trades={len(res['zc_trades'])}, rand={len(res['rand_pool'])}, +{time.time()-t0:.1f}s)")

    by_exit: Dict[str, Any] = {}
    for exm in EXIT_MODES:
        by_exit[exm] = _evaluate_exit_mode(all_zc, all_rand, exm)

    # Exit comparison (StepBE - Wait3R) across all 4 scopes x 8 variants
    exit_comp: Dict[str, Dict[str, Any]] = {}
    for sc in ("All9TF_SharedK1", "All9TF_Split5050", "Small_5m_30m", "Big_60m_2d"):
        exit_comp[sc] = {}
        for vid, _, _, _, _, _ in VARIANT_SPECS:
            s_ev = by_exit["StepBE"]["scopes"][sc]["summary"][vid]["k1"]
            w_ev = by_exit["Wait3R"]["scopes"][sc]["summary"][vid]["k1"]
            exit_comp[sc][vid] = {
                "stepbe_d57_sum_r": s_ev["d57_sum_r"],
                "wait3r_d57_sum_r": w_ev["d57_sum_r"],
                "wait3r_minus_stepbe_d57_sum_r": round(float(w_ev["d57_sum_r"]) - float(s_ev["d57_sum_r"]), 2),
                "stepbe_2t_sum_r": s_ev["net2t_sum_r"],
                "wait3r_2t_sum_r": w_ev["net2t_sum_r"],
                "wait3r_minus_stepbe_2t_sum_r": round(float(w_ev["net2t_sum_r"]) - float(s_ev["net2t_sum_r"]), 2),
                "stepbe_d57_eq15_pct": s_ev["d57_eq15_pct"],
                "wait3r_d57_eq15_pct": w_ev["d57_eq15_pct"],
                "wait3r_minus_stepbe_d57_eq15_pp": round(float(w_ev["d57_eq15_pct"]) - float(s_ev["d57_eq15_pct"]), 2),
                "stepbe_2t_eq15_pct": s_ev["net2t_eq15_pct"],
                "wait3r_2t_eq15_pct": w_ev["net2t_eq15_pct"],
                "wait3r_minus_stepbe_2t_eq15_pp": round(float(w_ev["net2t_eq15_pct"]) - float(s_ev["net2t_eq15_pct"]), 2),
            }

    gate_anatomy = {
        "All9TF": _compute_gate_diff_anatomy(all_zc),
        "Small_5m_30m": _compute_gate_diff_anatomy([t for t in all_zc if t["is_small"]]),
        "Big_60m_2d": _compute_gate_diff_anatomy([t for t in all_zc if not t["is_small"]]),
    }

    parity_ok, parity_rep = _check_baseline_parity(by_exit)
    p0["run155_157_parity_ok"] = bool(parity_ok)
    p0["run155_157_parity"] = parity_rep
    print(f"[Parity vs Run155/157] ok={parity_ok} {parity_rep}")
    if not parity_ok:
        raise SystemExit(f"Baseline parity failed: {parity_rep}")

    tf_spans_years = {
        tf: round(float(tf_spans[tf][1] - tf_spans[tf][0]) / (365.25 * 86400.0), 2)
        for tf in TFS
        if tf in tf_spans
    }

    out = {
        "run_id": 158,
        "run_date": {"iso": "2026-11-19", "year": 2026, "month": 11, "day": 19},
        "cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "script_sha256": script_sha256,
        "script_sha12": script_sha12,
        "elapsed_sec": round(time.time() - t0, 2),
        "config": {
            "symbols_n": 15,
            "tfs_n": len(TFS),
            "small_tfs_n": len(SMALL_TFS_SET),
            "big_tfs_n": len(BIG_TFS_SET),
            "tfs": list(TFS),
            "small_tfs": [tf for tf in TFS if tf in SMALL_TFS_SET],
            "big_tfs": [tf for tf in TFS if tf in BIG_TFS_SET],
            "small_tfs_min_stop_ticks": 14.0,
            "stop_atr_cap": 2.5,
            "risk_floor_atr": 0.5,
            "swing8_lookback": 8,
            "river_mas": [120, 168, 300],
            "river_lookback": 3,
            "river_tol_atr": 0.02,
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
            "split_weight_small": 0.5,
            "split_weight_big": 0.5,
            "split_risk_pct_each": 0.25,
            "split_label_pct": 50,
            "fat_tail_retain_min_pct": 80.0,
            "eq_dd_ref_pct": 15,
            "min_trades_threshold": 30,
            "truncation_points": 30,
            "core_v1_tests": 17,
            "pre_gate_zc510_all_n": pre_gate_total,
            "pb_counter_river_dropped_n": pb_cr_total,
            "sw_counter_river_dropped_n": sw_cr_total,
            "pb_noncr_gated_n": sum(1 for t in all_zc if t["pb_ok"]),
            "sw_noncr_gated_n": sum(1 for t in all_zc if t["sw_ok"]),
        },
        "universe": {
            "symbols_n": 15,
            "tfs": list(TFS),
            "design_bars_by_tf": {tf: int(tf_bars_sum[tf]) for tf in TFS},
            "design_bars_total": int(sum(tf_bars_sum.values())),
            "tf_spans_years": tf_spans_years,
        },
        "p0_selfchecks": p0,
        "by_exit": by_exit,
        "exit_comparison_stepbe_vs_wait3r": exit_comp,
        "swing8_gate_diff_anatomy": gate_anatomy,
    }

    res_path = RUN_DIR / "results_run158.json"
    res_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Run 158 elapsed={out['elapsed_sec']}s -> {res_path}")


if __name__ == "__main__":
    main()
