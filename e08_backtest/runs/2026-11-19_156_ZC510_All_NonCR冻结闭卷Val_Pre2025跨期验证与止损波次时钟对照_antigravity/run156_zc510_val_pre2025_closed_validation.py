#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 156 Closed-Book Validation (`2026-11-19`, formal D-61 check):
  Closed-book out-of-sample `Val_Pre2025` validation of frozen `ZC510_Curv_All + NonCR`
  across ALL 15 domestic futures (`KQ.i@*`) x ALL 9 timeframes (`5m..2d`), strictly obeying
  D-61, D-64, D-70, and AGENTS.md:
    - `DATA_CUTOFF = "2026-11-20T02:00:00+08:00"`
    - `VAL_2023_START = "2023-01-01T00:00:00+08:00"`
    - `DESIGN_START = "2025-01-01T00:00:00+08:00"` (`VAL_END_TS = DESIGN_START_TS - 1`)
    - Strict physical barrier during `Val_Pre2025` simulation: `max_idx = first_des - 1`
      so NO Val trade or random sample physically touches any bar with `close_ts >= 2025-01-01`.
    - `Core6TF = ("30m", "60m", "120m", "240m", "1d", "2d")` has full 15/15 pre-2025 coverage;
      sparse `15m` (`3/15`, >=2024-07-15) is reported strictly separately (`5m/10m = 0/15`).
    - Strictly separate `Val_Pre2025_Core6TF`, `Val_2023_2024_Core6TF` (MT4 H3+C1 exact calendar twin,
      with `INE.sc` vs `All15_Excl_SC` breakdown), `Val_Pre2023_Core6TF`, and `Design_2025_2026`
      (0-diff parity verified against Run 155).
    - `Val_Look_Count_Increment = 1`, `MT4_Look_Count_Increment = 0`.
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

for p in (PROJECT_ROOT, RUN147_DIR, RUN154_DIR, RUN155_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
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
VAL_END_TS = DESIGN_START_TS - 1
VAL_2023_START = "2023-01-01T00:00:00+08:00"
VAL_2023_START_TS = core.epoch_shanghai_wall_clock(VAL_2023_START)
PRE2023_END_TS = VAL_2023_START_TS - 1

TFS: Tuple[str, ...] = r155.TFS
CORE6_TFS: Tuple[str, ...] = ("30m", "60m", "120m", "240m", "1d", "2d")
CORE6_SET = frozenset(CORE6_TFS)
ROOT_TO_NAME = r155.ROOT_TO_NAME
ROOT_TO_SECTOR = r155.ROOT_TO_SECTOR

EXIT_MODES_5: Tuple[str, ...] = ("StepBE", "Wait3R", "StepBE_No48", "Wait3R_No48", "TP2R")


# =====================================================================
# Causal Exit Simulator (exact parity with r147 + No48 & TP2R controls)
# =====================================================================
def sim_exit_control_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    exit_mode: str,
) -> Dict[str, Any]:
    """
    Strictly causal single-leg exit simulator supporting:
      - `StepBE` / `Wait3R`: identical to `r147.sim_worktype_b_causal`
      - `StepBE_No48` / `Wait3R_No48`: removes the 48-bar `<2R` timeout rule
      - `TP2R`: fixed `+2.0R` take-profit target, no StepBE/chandelier, keeps `48`-bar timeout,
        conservative same-bar ordering (`sl_gap -> tp_gap -> sl_normal -> tp_normal`).
    """
    if exit_mode in ("StepBE", "Wait3R"):
        dummy_false = np.zeros(len(times_c), dtype=bool)
        return r147.sim_worktype_b_causal(
            ch,
            j_entry,
            max_idx,
            side,
            sl_price,
            risk_denom,
            cost_info,
            times_c,
            exit_mode=exit_mode,
            danger_mask_side=dummy_false,
            macro_big_mask_side=dummy_false,
        )

    o, h, l, c, atr, _ma = r132._mirror_chart_arrays(ch, side)
    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c[j_entry])
    atr_j = float(atr[j_entry]) if np.isfinite(atr[j_entry]) and atr[j_entry] > 0.0 else 1.0
    sl_p = float(sl_price) if side == 1 else -float(sl_price)
    sl_init_mir = sl_p
    tp_p = entry_p + 2.0 * r_denom

    use_clock48 = exit_mode == "TP2R"
    use_stepbe = exit_mode == "StepBE_No48"
    use_chandelier = exit_mode in ("StepBE_No48", "Wait3R_No48")
    use_tp2r = exit_mode == "TP2R"

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o[cur_i]), float(h[cur_i]), float(l[cur_i]), float(c[cur_i])
        at_cur = float(atr[cur_i]) if np.isfinite(atr[cur_i]) and atr[cur_i] > 0.0 else atr_j

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if use_tp2r and om >= tp_p:
            final_p, final_i, reason = om, cur_i, "tp_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break
        if use_tp2r and hm >= tp_p:
            final_p, final_i, reason = tp_p, cur_i, "tp_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i

        if use_clock48 and best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            reason = "stagnant_no2r_48"
            break

        if use_stepbe:
            if best_fav >= 2.0 * r_denom:
                cand_be = entry_p + max(0.15 * r_denom, 2.0 * tick)
                if cand_be > sl_p:
                    sl_p = cand_be
                    if be_i is None:
                        be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p:
                    sl_p = cand_half

        if use_chandelier and best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

    gross_pts = final_p - entry_p
    gross_r = gross_pts / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    d57_p = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"])
    c_d57_r = d57_p / r_denom
    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "promoted_hits": 0,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "stop_ticks": float(abs(entry_p - sl_init_mir) / tick),
        "risk_pts": float(r_denom),
        "entry_p": float(entry_p if side == 1 else -entry_p),
        "stop_pct": float(r_denom / max(abs(entry_p), 1e-9)),
        "one_lot_risk_rmb": float(r_denom * float(cost_info["multiplier"])),
    }


def _sim_cached(
    sim_cache: Dict[Tuple[int, int, int, int, str], Dict[str, Any]],
    ch: Dict[str, Any],
    j_e: int,
    max_idx: int,
    side: int,
    sl_p: float,
    risk: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    exit_mode: str,
    stop_ticks: float,
    stop_atr: float,
) -> Dict[str, Any]:
    sl_key = int(round(sl_p * 10000.0))
    k = (int(j_e), int(max_idx), int(side), sl_key, exit_mode)
    res = sim_cache.get(k)
    if res is None:
        raw = sim_exit_control_causal(
            ch, j_e, max_idx, side, sl_p, risk, cost_info, times_c, exit_mode=exit_mode
        )
        res = {
            "exit_idx": raw["exit_idx"],
            "exit_close_ts": raw["exit_close_ts"],
            "breakeven_idx": raw["breakeven_idx"],
            "breakeven_close_ts": raw["breakeven_close_ts"],
            "bars_held": raw["bars_held"],
            "exit_reason": raw["exit_reason"],
            "mfe_r": raw["mfe_r"],
            "gross_r": raw["gross_r"],
            "net_2t_r": raw["net_2t_r"],
            "net_d57_r": raw["net_d57_r"],
            "stop_ticks": float(stop_ticks),
            "stop_atr": float(stop_atr),
            "risk_pts": raw["risk_pts"],
            "entry_p": raw["entry_p"],
            "stop_pct": raw["stop_pct"],
            "one_lot_risk_rmb": raw["one_lot_risk_rmb"],
            "busy_idx": int(raw["breakeven_idx"]) if raw["breakeven_idx"] is not None else int(raw["exit_idx"]),
        }
        sim_cache[k] = res
    return res


# =====================================================================
# P0 Hard Self-Checks
# =====================================================================
def run_p0_selfchecks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    # 1) 2d close timestamp audit across all 15 symbols
    d2_total = 0
    d2_naive_leaks_prevented = 0
    d2_strict_leaks = 0
    d2_non_mono = 0
    d2_missing_meta = 0
    for code, _, _ in core.UNIVERSE_INSTRUMENTS:
        sym = f"KQ.i@{code}"
        bs2 = r155.load_bars_strict(sym, "2d", CUTOFF_TS)
        prev_c = -1
        for b in bs2:
            d2_total += 1
            be = b.get("bar_end")
            td = b.get("trading_date")
            if not be or not td:
                d2_missing_meta += 1
                continue
            be_ts = core.epoch_shanghai_wall_clock(str(be))
            t_naive = int(b["time"]) + core.TF_SECONDS["2d"]
            t_strict = r155.bar_close_ts_strict(b, "2d")
            if t_naive < be_ts:
                d2_naive_leaks_prevented += 1
            if t_strict < be_ts:
                d2_strict_leaks += 1
            if t_strict <= prev_c:
                d2_non_mono += 1
            prev_c = t_strict

    # 2) 30-pt causal truncation on DCE.jm 30m (covers Val_Pre2025 & Design) & DCE.p 240m
    def _collect_features(bars_x: Sequence[Dict[str, Any]], tick_x: float) -> Dict[int, Any]:
        prep_x = core.prepare_series(bars_x, include_long_mas=True)
        ch_x, prep_x = r147._prepare_full_ch(bars_x, prep_x)
        n_x = len(bars_x)
        out_sd: Dict[int, Any] = {}
        for sd in (1, -1):
            zc_hits = r154.scan_zc510_variants(ch_x, tick_x, sd, min_j=65, resets=prep_x["resets"])["ZC510_Curv_All"]
            zc_set = {(int(s["j"]), int(s["wave_ord"]), round(float(s["sl_p"]), 6)) for s in zc_hits}
            rv_vec = [r123.compute_river_state_ch(ch_x, ii, sd) for ii in range(n_x)]
            dr_vec = [r154._drawer_ma60_side(ch_x, ii, sd) for ii in range(n_x)]
            sw_vec = [
                tuple(round(float(v), 6) for v in r124.causal_swing_stop(ch_x, ii, sd, tick_x, atr_floor=0.5))
                if ii >= 65 and prep_x["valid"][ii]
                else None
                for ii in range(n_x)
            ]
            out_sd[sd] = {"zc": zc_set, "rv": rv_vec, "dr": dr_vec, "sw": sw_vec}
        return out_sd

    bars_jm30 = r155.load_bars_strict("KQ.i@DCE.jm", "30m", CUTOFF_TS)[-1400:]
    tick_jm = float(cost_table["DCE.jm"]["tick"])
    bars_p240 = r155.load_bars_strict("KQ.i@DCE.p", "240m", CUTOFF_TS)[-1200:]
    tick_p = float(cost_table["DCE.p"]["tick"])

    full_jm30 = _collect_features(bars_jm30, tick_jm)
    full_p240 = _collect_features(bars_p240, tick_p)

    rng = np.random.default_rng(156)
    trunc_diffs = 0
    for bs_src, tk_src, fl_src in (
        (bars_jm30, tick_jm, full_jm30),
        (bars_p240, tick_p, full_p240),
    ):
        ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bs_src) - 10), size=15, replace=False))
        for k in ks:
            sub_d = _collect_features(bs_src[: k + 1], tk_src)
            for sd in (1, -1):
                if {x for x in fl_src[sd]["zc"] if x[0] <= k} != sub_d[sd]["zc"]:
                    trunc_diffs += 1
                if fl_src[sd]["rv"][: k + 1] != sub_d[sd]["rv"]:
                    trunc_diffs += 1
                if fl_src[sd]["dr"][: k + 1] != sub_d[sd]["dr"]:
                    trunc_diffs += 1
                if fl_src[sd]["sw"][: k + 1] != sub_d[sd]["sw"]:
                    trunc_diffs += 1

    # 3) Price-negation mirror symmetry + r147 parity + 5 exit-mode symmetry
    sym_diffs = 0
    mir_jm30 = r155._mirror_bars_preserve(bars_jm30)
    mir_d = _collect_features(mir_jm30, tick_jm)
    for sd in (1, -1):
        flipped_zc = {(j, wo, round(-slp, 6)) for j, wo, slp in full_jm30[sd]["zc"]}
        if flipped_zc != mir_d[-sd]["zc"] or full_jm30[sd]["rv"] != mir_d[-sd]["rv"] or full_jm30[sd]["dr"] != mir_d[-sd]["dr"]:
            sym_diffs += 1
        for s_o, s_m in zip(full_jm30[sd]["sw"], mir_d[-sd]["sw"]):
            if (s_o is None) != (s_m is None):
                sym_diffs += 1
            elif s_o is not None and s_m is not None:
                if abs(-s_o[0] - s_m[0]) > 1e-5 or abs(s_o[1] - s_m[1]) > 1e-5 or abs(s_o[2] - s_m[2]) > 1e-4:
                    sym_diffs += 1

    prep_o = core.prepare_series(bars_jm30, include_long_mas=True)
    ch_o, prep_o = r147._prepare_full_ch(bars_jm30, prep_o)
    prep_m = core.prepare_series(mir_jm30, include_long_mas=True)
    ch_m, prep_m = r147._prepare_full_ch(mir_jm30, prep_m)
    tc_jm30 = np.array([r155.bar_close_ts_strict(b, "30m") for b in bars_jm30], dtype=np.int64)
    dummy_jm = np.zeros(len(bars_jm30), dtype=bool)
    cinfo_jm = cost_table["DCE.jm"]

    sim_sym_max_diff = 0.0
    hits_sample = r154.scan_zc510_variants(ch_o, tick_jm, 1, min_j=65, resets=prep_o["resets"])["ZC510_Curv_All"][:15]
    for sh in hits_sample:
        je = int(sh["j"])
        for exm in EXIT_MODES_5:
            r1 = sim_exit_control_causal(ch_o, je, len(bars_jm30) - 1, 1, float(sh["sl_p"]), float(sh["risk"]), cinfo_jm, tc_jm30, exit_mode=exm)
            r2 = sim_exit_control_causal(ch_m, je, len(bars_jm30) - 1, -1, -float(sh["sl_p"]), float(sh["risk"]), cinfo_jm, tc_jm30, exit_mode=exm)
            sim_sym_max_diff = max(
                sim_sym_max_diff,
                abs(r1["net_2t_r"] - r2["net_2t_r"]),
                abs(r1["net_d57_r"] - r2["net_d57_r"]),
                abs(r1["bars_held"] - r2["bars_held"]),
                abs((r1["breakeven_close_ts"] or 0) - (r2["breakeven_close_ts"] or 0)),
            )

    # 4) Verify sim_exit_control_causal StepBE_No48 matches StepBE on all non-48-timeout trades
    non_48_parity_diffs = 0
    for sh in hits_sample:
        je = int(sh["j"])
        sb_ref = r147.sim_worktype_b_causal(ch_o, je, len(bars_jm30) - 1, 1, float(sh["sl_p"]), float(sh["risk"]), cinfo_jm, tc_jm30, exit_mode="StepBE", danger_mask_side=dummy_jm, macro_big_mask_side=dummy_jm)
        sb_no48 = sim_exit_control_causal(ch_o, je, len(bars_jm30) - 1, 1, float(sh["sl_p"]), float(sh["risk"]), cinfo_jm, tc_jm30, exit_mode="StepBE_No48")
        if sb_ref["exit_reason"] != "stagnant_no2r_48":
            if abs(sb_ref["net_2t_r"] - sb_no48["net_2t_r"]) > 1e-9 or sb_ref["exit_idx"] != sb_no48["exit_idx"]:
                non_48_parity_diffs += 1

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
        and d2_missing_meta == 0
        and trunc_diffs == 0
        and sym_diffs == 0
        and sim_sym_max_diff <= 1e-9
        and non_48_parity_diffs == 0
        and ut_ok
        and ut_ran >= 17
    )
    return {
        "p0_pass": bool(p0_pass),
        "d2_audit": {
            "total_2d_bars_15syms": int(d2_total),
            "naive_open_plus_172800_leaks_prevented": int(d2_naive_leaks_prevented),
            "strict_close_ts_leaks": int(d2_strict_leaks),
            "strict_non_monotonic": int(d2_non_mono),
            "missing_metadata": int(d2_missing_meta),
        },
        "truncation_points": 30,
        "truncation_diffs": int(trunc_diffs),
        "symmetry_diffs": int(sym_diffs),
        "sim_symmetry_max_diff_5modes": float(sim_sym_max_diff),
        "non48_parity_diffs": int(non_48_parity_diffs),
        "core_v1_unittest": {"ran": int(ut_ran), "ok": bool(ut_ok)},
    }


# =====================================================================
# Per-Symbol Scanner (Strict Hard Isolation between Val_Pre2025 & Design)
# =====================================================================
def _process_symbol(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    code, cost_info = args
    sym = f"KQ.i@{code}"
    name = ROOT_TO_NAME[code]
    sector = ROOT_TO_SECTOR[code]
    tick = float(cost_info["tick"])

    val_trades: List[Dict[str, Any]] = []
    des_trades: List[Dict[str, Any]] = []
    val_rand_pool: List[Dict[str, Any]] = []
    des_rand_pool: List[Dict[str, Any]] = []
    val_bars_meta: Dict[str, int] = {}
    des_bars_meta: Dict[str, int] = {}
    val_tf_span: Dict[str, Tuple[int, int]] = {}
    val_2324_bars_meta: Dict[str, int] = {}
    pre_gate_val = 0
    pre_gate_des = 0

    for tf in TFS:
        bars = r155.load_bars_strict(sym, tf, CUTOFF_TS)
        n = len(bars)
        if n < 100:
            continue
        times_c = np.array([r155.bar_close_ts_strict(b, tf) for b in bars], dtype=np.int64)
        first_des = int(np.searchsorted(times_c, DESIGN_START_TS, side="left"))
        val_end_idx = first_des - 1  # Hard physical upper bar index for all Val simulations

        if first_des > 0:
            val_bars_meta[tf] = int(first_des)
            val_tf_span[tf] = (int(times_c[0]), int(times_c[val_end_idx]))
            n2324 = int(np.sum((times_c[:first_des] >= VAL_2023_START_TS) & (times_c[:first_des] <= VAL_END_TS)))
            val_2324_bars_meta[tf] = n2324
        if first_des < n:
            des_bars_meta[tf] = int(n - first_des)

        prep = core.prepare_series(bars, include_long_mas=True)
        ch, prep = r147._prepare_full_ch(bars, prep)
        tf_loc = r147._build_entry_loc_tags(ch, n)
        sim_cache: Dict[Tuple[int, int, int, int, str], Dict[str, Any]] = {}

        def _scan_segment(is_val: bool) -> None:
            nonlocal pre_gate_val, pre_gate_des
            if is_val:
                if first_des < 68:
                    return
                min_j_seg = 65
                lim_entry_j = val_end_idx  # j_e strictly < val_end_idx so at least 1 exit bar < DESIGN_START_TS
                sim_max_idx = val_end_idx
            else:
                if first_des >= n - 1:
                    return
                min_j_seg = max(65, first_des)
                lim_entry_j = n - 1
                sim_max_idx = n - 1

            dst_trades = val_trades if is_val else des_trades
            dst_rand = val_rand_pool if is_val else des_rand_pool

            for side in (1, -1):
                zc_hits = r154.scan_zc510_variants(
                    ch, tick, side, min_j=min_j_seg, resets=prep["resets"]
                )["ZC510_Curv_All"]
                for sig in zc_hits:
                    je = int(sig["j"])
                    if je >= lim_entry_j:
                        continue
                    aj = float(ch["atr_eff"][je])
                    if not (np.isfinite(aj) and aj > 0.0):
                        continue
                    if is_val:
                        pre_gate_val += 1
                    else:
                        pre_gate_des += 1

                    pb_ticks = float(sig["stop_ticks"])
                    pb_atr = float(sig["stop_atr"])
                    pb_ok = r155._pass_g_14t_w25(pb_ticks, pb_atr, tf)

                    sl_sw, rk_sw, sw_ticks = r124.causal_swing_stop(ch, je, side, tick, atr_floor=0.5)
                    sw_atr = float(sw_ticks * tick / aj)
                    sw_ok = r155._pass_g_14t_w25(float(sw_ticks), sw_atr, tf)

                    if not (pb_ok or sw_ok):
                        continue

                    rv = str(r123.compute_river_state_ch(ch, je, side))
                    drawer = str(sig.get("drawer") or r154._drawer_ma60_side(ch, je, side))
                    zone = r147._zone_tag(tf_loc, je, side)

                    exits: Dict[str, Dict[str, Any]] = {}
                    if pb_ok:
                        for exm in EXIT_MODES_5:
                            exits[f"pb_{exm}"] = _sim_cached(
                                sim_cache, ch, je, sim_max_idx, side, float(sig["sl_p"]), float(sig["risk"]),
                                cost_info, times_c, exm, pb_ticks, pb_atr,
                            )
                        # Paired Swing8 on pb-gated entry
                        exits["sw_StepBE"] = _sim_cached(
                            sim_cache, ch, je, sim_max_idx, side, float(sl_sw), float(rk_sw),
                            cost_info, times_c, "StepBE", float(sw_ticks), sw_atr,
                        )
                    if sw_ok:
                        if "sw_StepBE" not in exits:
                            exits["sw_StepBE"] = _sim_cached(
                                sim_cache, ch, je, sim_max_idx, side, float(sl_sw), float(rk_sw),
                                cost_info, times_c, "StepBE", float(sw_ticks), sw_atr,
                            )
                        exits["sw_Wait3R"] = _sim_cached(
                            sim_cache, ch, je, sim_max_idx, side, float(sl_sw), float(rk_sw),
                            cost_info, times_c, "Wait3R", float(sw_ticks), sw_atr,
                        )

                    dst_trades.append({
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
                        "wave_ord": int(sig["wave_ord"]),
                        "river_state": rv,
                        "drawer": drawer,
                        "zone": zone,
                        "pb_ok": bool(pb_ok),
                        "sw_ok": bool(sw_ok),
                        "exits": exits,
                    })

                # Same-gate causal random carrier pool (retain CounterRiver so NonCR/NoRiver filter exact match)
                o_m, _, _, c_m, atr_m, ma_m = r132._mirror_chart_arrays(ch, side)
                m5_m, m10_m, m20_m = ma_m[5], ma_m[10], ma_m[20]
                for jr in range(min_j_seg, lim_entry_j):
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
                    sl_r, rk_r, st_ticks_r = r124.causal_swing_stop(ch, jr, side, tick, atr_floor=0.5)
                    st_atr_r = float(st_ticks_r * tick / aj)
                    if not r155._pass_g_14t_w25(float(st_ticks_r), st_atr_r, tf):
                        continue

                    rv_r = str(r123.compute_river_state_ch(ch, jr, side))
                    zone_r = r147._zone_tag(tf_loc, jr, side)
                    r_exits: Dict[str, Dict[str, Any]] = {}
                    for exm in EXIT_MODES_5:
                        r_exits[exm] = _sim_cached(
                            sim_cache, ch, jr, sim_max_idx, side, float(sl_r), float(rk_r),
                            cost_info, times_c, exm, float(st_ticks_r), st_atr_r,
                        )
                    dst_rand.append({
                        "sym": sym,
                        "tf": tf,
                        "micro_tf": tf,
                        "pair": f"Rand:{tf}",
                        "side": int(side),
                        "j": int(jr),
                        "entry_close_ts": int(times_c[jr]),
                        "river_state": rv_r,
                        "zone": zone_r,
                        "exits": r_exits,
                    })

        _scan_segment(is_val=True)
        _scan_segment(is_val=False)

    return {
        "root": code,
        "sym": sym,
        "val_trades": val_trades,
        "des_trades": des_trades,
        "val_rand_pool": val_rand_pool,
        "des_rand_pool": des_rand_pool,
        "val_bars_meta": val_bars_meta,
        "val_2324_bars_meta": val_2324_bars_meta,
        "des_bars_meta": des_bars_meta,
        "val_tf_span": val_tf_span,
        "pre_gate_val": pre_gate_val,
        "pre_gate_des": pre_gate_des,
    }


# =====================================================================
# 10 Pre-Registered Variants
# =====================================================================
# (vid, label, flt_fn, stop_exit_key, rand_exit_key, is_main_frozen)
VARIANT_SPECS: Tuple[Tuple[str, str, Callable[[Dict[str, Any]], bool], str, str, bool], ...] = (
    ("V01_Main_All_NonCR_PB_StepBE", "冻结主选: ZC510_All + NonCR + PB + StepBE", lambda t: t["pb_ok"] and t["river_state"] != "counter_river_headwind", "pb_StepBE", "StepBE", True),
    ("V02_Main_All_NonCR_PB_Wait3R", "并列离场轨: ZC510_All + NonCR + PB + Wait3R", lambda t: t["pb_ok"] and t["river_state"] != "counter_river_headwind", "pb_Wait3R", "Wait3R", True),
    ("V03_Ctrl_All_NonCR_Swing8_Paired_StepBE", "止损配对对照: 同V01入场换 Swing8 + StepBE", lambda t: t["pb_ok"] and t["river_state"] != "counter_river_headwind", "sw_StepBE", "StepBE", False),
    ("V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE", "止损独立对照: Swing8 自身门控 + StepBE", lambda t: t["sw_ok"] and t["river_state"] != "counter_river_headwind", "sw_StepBE", "StepBE", False),
    ("V05_Ctrl_All_NonCR_Swing8_OwnGate_Wait3R", "止损独立对照: Swing8 自身门控 + Wait3R", lambda t: t["sw_ok"] and t["river_state"] != "counter_river_headwind", "sw_Wait3R", "Wait3R", False),
    ("V06_Ctrl_W1_NonCR_PB_StepBE", "波次对照: 仅首波 W1 + NonCR + PB + StepBE", lambda t: t["pb_ok"] and int(t["wave_ord"]) == 1 and t["river_state"] != "counter_river_headwind", "pb_StepBE", "StepBE", False),
    ("V07_Ctrl_All_NonCR_PB_StepBE_No48", "去48根对照: All + NonCR + StepBE_No48", lambda t: t["pb_ok"] and t["river_state"] != "counter_river_headwind", "pb_StepBE_No48", "StepBE_No48", False),
    ("V08_Ctrl_All_NonCR_PB_Wait3R_No48", "去48根对照: All + NonCR + Wait3R_No48", lambda t: t["pb_ok"] and t["river_state"] != "counter_river_headwind", "pb_Wait3R_No48", "Wait3R_No48", False),
    ("V09_Ctrl_All_NonCR_PB_TP2R", "短线止盈对照: All + NonCR + 固定 TP2R", lambda t: t["pb_ok"] and t["river_state"] != "counter_river_headwind", "pb_TP2R", "TP2R", False),
    ("V10_Ctrl_All_NoRiver_PB_StepBE", "大河消融对照: All + NoRiver + PB + StepBE", lambda t: t["pb_ok"], "pb_StepBE", "StepBE", False),
)


def _materialize_trades(trades: Sequence[Dict[str, Any]], exit_key: str) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in trades:
        ex = t["exits"][exit_key]
        d = {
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
            "wave_ord": t["wave_ord"],
            "river_state": t["river_state"],
            "drawer": t["drawer"],
            "zone": t["zone"],
            **ex,
        }
        out.append(d)
    return out


def _eval_subset(
    raw_trades: Sequence[Dict[str, Any]],
    *,
    exit_key: str,
    t_start: int,
    t_end: int,
) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    win_trades = [t for t in raw_trades if t_start <= int(t["entry_close_ts"]) <= t_end]
    if not win_trades:
        return {"raw_n": 0, "k1": {"n_trades": 0}, "zones": r155._zone_stats([])}, []

    sim_trades = _materialize_trades(win_trades, exit_key)
    acc = r147._k1_select(sim_trades)
    ev = r123.evaluate_standalone_account(sim_trades, t_start, t_end)
    se_sw = r155._cluster_se(acc, float(ev["net2t"]["avg_r"])) if ev.get("n_trades", 0) > 0 else 0.0
    raw_2t = [float(t["net_2t_r"]) for t in sim_trades]
    raw_d57 = [float(t["net_d57_r"]) for t in sim_trades]
    raw_wr = sum(1 for v in raw_2t if v > 0.0) / len(raw_2t) * 100.0
    ge3r_k1 = [float(t["net_2t_r"]) for t in acc if float(t["net_2t_r"]) >= 3.0]
    bars_acc = [int(t["bars_held"]) for t in acc]
    sum_bars_k1 = max(sum(bars_acc), 1)
    end_hor_n = sum(1 for t in acc if t.get("exit_reason") == "end_horizon")
    timeout48_n = sum(1 for t in acc if t.get("exit_reason") == "stagnant_no2r_48")

    k1_d = r155._strip_ev(ev, se_sw)
    if k1_d.get("n_trades", 0) > 0:
        k1_d["bars_held_mean"] = round(float(np.mean(bars_acc)), 1)
        k1_d["bars_held_med"] = round(float(np.median(bars_acc)), 1)
        k1_d["r_per_100_bars_2t"] = round(float(k1_d["net2t_sum_r"]) / sum_bars_k1 * 100.0, 4)
        k1_d["r_per_100_bars_d57"] = round(float(k1_d["d57_sum_r"]) / sum_bars_k1 * 100.0, 4)
        k1_d["end_horizon_n"] = int(end_hor_n)
        k1_d["end_horizon_pct"] = round(end_hor_n / len(acc) * 100.0, 1)
        k1_d["timeout48_n"] = int(timeout48_n)
        k1_d["timeout48_pct"] = round(timeout48_n / len(acc) * 100.0, 1)

    res = {
        "raw_n": len(sim_trades),
        "raw_2t_sum_r": round(sum(raw_2t), 2),
        "raw_2t_avg_r": round(float(np.mean(raw_2t)), 4),
        "raw_d57_sum_r": round(sum(raw_d57), 2),
        "raw_d57_avg_r": round(float(np.mean(raw_d57)), 4),
        "raw_wr_pct": round(raw_wr, 1),
        "mean_stop_ticks": round(float(np.mean([float(t["stop_ticks"]) for t in sim_trades])), 1),
        "mean_stop_atr": round(float(np.mean([float(t["stop_atr"]) for t in sim_trades])), 2),
        "med_stop_ticks": round(float(np.median([float(t["stop_ticks"]) for t in sim_trades])), 1),
        "med_stop_atr": round(float(np.median([float(t["stop_atr"]) for t in sim_trades])), 2),
        "k1": k1_d,
        "k1_ge3r_n": len(ge3r_k1),
        "k1_ge3r_sum_r": round(sum(ge3r_k1), 2),
        "zones": r155._zone_stats(acc),
    }
    return res, acc


def _eval_rand_20seeds(
    rand_by_sym_tf: Dict[Tuple[str, str], List[Dict[str, Any]]],
    target_k1_trades: Sequence[Dict[str, Any]],
    *,
    rand_filter_fn: Callable[[Dict[str, Any]], bool],
    rand_exit_key: str,
    t_start: int,
    t_end: int,
    seed_salt: int,
) -> Dict[str, Any]:
    if not target_k1_trades:
        return {"n_med": 0}
    counts: Dict[Tuple[str, str], int] = defaultdict(int)
    for t in target_k1_trades:
        counts[(str(t["sym"]), str(t["tf"]))] += 1

    seed_trades: List[List[Dict[str, Any]]] = [[] for _ in range(20)]
    for (sym, tf), target_n in sorted(counts.items()):
        pool_raw = [
            r for r in rand_by_sym_tf.get((sym, tf), [])
            if t_start <= int(r["entry_close_ts"]) <= t_end and rand_filter_fn(r)
        ]
        if not pool_raw or target_n <= 0:
            continue
        pool_recs: List[Dict[str, Any]] = []
        for r in sorted(pool_raw, key=lambda x: (int(x["j"]), int(x["side"]))):
            ex = r["exits"][rand_exit_key]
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
            ev_s = r123.evaluate_standalone_account(seed_trades[s_idx], t_start, t_end)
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


def _evaluate_window_table(
    trades_src: Sequence[Dict[str, Any]],
    rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]],
    *,
    t_start: int,
    t_end: int,
    salt_base: int,
) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for vid, vlabel, flt_fn, exit_key, rand_exm, is_main in VARIANT_SPECS:
        raw_v = [t for t in trades_src if flt_fn(t)]
        ev, acc = _eval_subset(raw_v, exit_key=exit_key, t_start=t_start, t_end=t_end)
        # Apply matching River filter to random pool (NonCR vs NoRiver)
        is_no_river = vid == "V10_Ctrl_All_NoRiver_PB_StepBE"
        rnd_fn = (lambda r: True) if is_no_river else (lambda r: r["river_state"] != "counter_river_headwind")
        r_stat = _eval_rand_20seeds(
            rand_by_st,
            acc,
            rand_filter_fn=rnd_fn,
            rand_exit_key=rand_exm,
            t_start=t_start,
            t_end=t_end,
            seed_salt=salt_base + zlib.crc32(vid.encode()) % 10000,
        )
        r155._attach_rand_delta(ev, acc, r_stat)
        ev["label"] = vlabel
        ev["is_main_frozen"] = bool(is_main)
        out[vid] = ev
    return out


def _compute_paired_pb_vs_swing8(
    trades_src: Sequence[Dict[str, Any]],
    *,
    t_start: int,
    t_end: int,
) -> Dict[str, Any]:
    sub = [
        t for t in trades_src
        if t_start <= int(t["entry_close_ts"]) <= t_end
        and t["pb_ok"]
        and t["river_state"] != "counter_river_headwind"
    ]
    n = len(sub)
    if n == 0:
        return {"n_paired": 0}
    pb_2t = [float(t["exits"]["pb_StepBE"]["net_2t_r"]) for t in sub]
    sw_2t = [float(t["exits"]["sw_StepBE"]["net_2t_r"]) for t in sub]
    pb_d57 = [float(t["exits"]["pb_StepBE"]["net_d57_r"]) for t in sub]
    sw_d57 = [float(t["exits"]["sw_StepBE"]["net_d57_r"]) for t in sub]
    diffs = [s - p for s, p in zip(sw_2t, pb_2t)]
    sd_d = float(np.std(diffs, ddof=1)) if n > 1 else 0.0
    pz = float(np.mean(diffs)) / (sd_d / math.sqrt(n)) if sd_d > 1e-9 and n > 1 else 0.0

    pb_stopped = [i for i, t in enumerate(sub) if "sl" in str(t["exits"]["pb_StepBE"]["exit_reason"]) and pb_2t[i] < 0.0]
    saved_pos = [i for i in pb_stopped if sw_2t[i] > 0.0]
    saved_ge2 = [i for i in pb_stopped if sw_2t[i] >= 2.0]
    saved_ge3 = [i for i in pb_stopped if sw_2t[i] >= 3.0]
    sw_worse = [i for i in range(n) if sw_2t[i] < pb_2t[i] - 1e-6]
    sw_better = [i for i in range(n) if sw_2t[i] > pb_2t[i] + 1e-6]

    return {
        "n_paired": n,
        "pb_2t_sum_r": round(sum(pb_2t), 2),
        "pb_2t_avg_r": round(float(np.mean(pb_2t)), 4),
        "sw_2t_sum_r": round(sum(sw_2t), 2),
        "sw_2t_avg_r": round(float(np.mean(sw_2t)), 4),
        "pb_d57_sum_r": round(sum(pb_d57), 2),
        "sw_d57_sum_r": round(sum(sw_d57), 2),
        "delta_sw_minus_pb_2t_sum_r": round(sum(diffs), 2),
        "delta_sw_minus_pb_2t_avg_r": round(float(np.mean(diffs)), 4),
        "delta_sw_minus_pb_d57_sum_r": round(sum(sw_d57) - sum(pb_d57), 2),
        "paired_z": round(pz, 2),
        "pb_stop_ticks_mean": round(float(np.mean([t["exits"]["pb_StepBE"]["stop_ticks"] for t in sub])), 1),
        "sw_stop_ticks_mean": round(float(np.mean([t["exits"]["sw_StepBE"]["stop_ticks"] for t in sub])), 1),
        "pb_stop_atr_mean": round(float(np.mean([t["exits"]["pb_StepBE"]["stop_atr"] for t in sub])), 2),
        "sw_stop_atr_mean": round(float(np.mean([t["exits"]["sw_StepBE"]["stop_atr"] for t in sub])), 2),
        "pb_stopped_loss_n": len(pb_stopped),
        "pb_stopped_saved_to_pos_n": len(saved_pos),
        "pb_stopped_saved_to_ge2r_n": len(saved_ge2),
        "pb_stopped_saved_to_ge3r_n": len(saved_ge3),
        "sw_better_n": len(sw_better),
        "sw_worse_n": len(sw_worse),
    }


def _compute_wave_anatomy(
    trades_src: Sequence[Dict[str, Any]],
    *,
    t_start: int,
    t_end: int,
) -> Dict[str, Any]:
    sub = [
        t for t in trades_src
        if t_start <= int(t["entry_close_ts"]) <= t_end
        and t["pb_ok"]
        and t["river_state"] != "counter_river_headwind"
    ]
    tf_groups = (
        ("Core6_All", lambda tf: tf in CORE6_SET),
        ("TF_30m", lambda tf: tf == "30m"),
        ("Big_60m_2d", lambda tf: tf in ("60m", "120m", "240m", "1d", "2d")),
        ("Small_5m_30m", lambda tf: tf in ("5m", "10m", "15m", "30m")),
    )
    bgs = (
        ("All_NonCR", lambda t: True),
        ("WithRiver", lambda t: t["river_state"] == "all_aligned_with_river"),
        ("Tangle", lambda t: t["river_state"] == "inside_river_tangle"),
        ("DrawerA_MA60", lambda t: t["drawer"] == "DrawerA_MA60"),
        ("DrawerB_NonMA60", lambda t: t["drawer"] == "DrawerB_NonMA60"),
    )
    out: Dict[str, Any] = {}
    for gname, gfn in tf_groups:
        g_tr = [t for t in sub if gfn(t["tf"])]
        if not g_tr:
            continue
        out[gname] = {}
        for bname, bfn in bgs:
            b_tr = [t for t in g_tr if bfn(t)]
            w1_vals = [float(t["exits"]["pb_StepBE"]["net_2t_r"]) for t in b_tr if int(t["wave_ord"]) == 1]
            w2_vals = [float(t["exits"]["pb_StepBE"]["net_2t_r"]) for t in b_tr if int(t["wave_ord"]) >= 2]
            w1_avg = round(float(np.mean(w1_vals)), 4) if w1_vals else 0.0
            w2_avg = round(float(np.mean(w2_vals)), 4) if w2_vals else 0.0
            w1_wr = round(sum(1 for v in w1_vals if v > 0.0) / len(w1_vals) * 100.0, 1) if w1_vals else 0.0
            w2_wr = round(sum(1 for v in w2_vals if v > 0.0) / len(w2_vals) * 100.0, 1) if w2_vals else 0.0
            out[gname][bname] = {
                "w1_n": len(w1_vals),
                "w1_2t_sum_r": round(sum(w1_vals), 2),
                "w1_2t_avg_r": w1_avg,
                "w1_wr_pct": w1_wr,
                "w2p_n": len(w2_vals),
                "w2p_2t_sum_r": round(sum(w2_vals), 2),
                "w2p_2t_avg_r": w2_avg,
                "w2p_wr_pct": w2_wr,
                "delta_w2p_minus_w1_avg": round(w2_avg - w1_avg, 4) if (w1_vals and w2_vals) else None,
            }
    return out


def _compute_paired_no48(
    trades_src: Sequence[Dict[str, Any]],
    *,
    t_start: int,
    t_end: int,
    base_exit_key: str,
    no48_exit_key: str,
) -> Dict[str, Any]:
    sub = [
        t for t in trades_src
        if t_start <= int(t["entry_close_ts"]) <= t_end
        and t["pb_ok"]
        and t["river_state"] != "counter_river_headwind"
    ]
    n = len(sub)
    if n == 0:
        return {"n": 0}
    b_2t = [float(t["exits"][base_exit_key]["net_2t_r"]) for t in sub]
    n_2t = [float(t["exits"][no48_exit_key]["net_2t_r"]) for t in sub]
    b_bh = [int(t["exits"][base_exit_key]["bars_held"]) for t in sub]
    n_bh = [int(t["exits"][no48_exit_key]["bars_held"]) for t in sub]
    diffs = [nv - bv for nv, bv in zip(n_2t, b_2t)]
    sd_d = float(np.std(diffs, ddof=1)) if n > 1 else 0.0
    pz = float(np.mean(diffs)) / (sd_d / math.sqrt(n)) if sd_d > 1e-9 and n > 1 else 0.0
    changed = sum(1 for x in diffs if abs(x) > 1e-6)
    return {
        "n": n,
        "changed_n": int(changed),
        "base_2t_sum_r": round(sum(b_2t), 2),
        "base_2t_avg_r": round(float(np.mean(b_2t)), 4),
        "no48_2t_sum_r": round(sum(n_2t), 2),
        "no48_2t_avg_r": round(float(np.mean(n_2t)), 4),
        "delta_no48_minus_base_2t_sum_r": round(sum(diffs), 2),
        "delta_no48_minus_base_2t_avg_r": round(float(np.mean(diffs)), 4),
        "paired_z": round(pz, 2),
        "base_bars_held_med": round(float(np.median(b_bh)), 1),
        "no48_bars_held_med": round(float(np.median(n_bh)), 1),
        "base_bars_held_mean": round(float(np.mean(b_bh)), 1),
        "no48_bars_held_mean": round(float(np.mean(n_bh)), 1),
        "base_r_per_100_bars": round(sum(b_2t) / max(sum(b_bh), 1) * 100.0, 4),
        "no48_r_per_100_bars": round(sum(n_2t) / max(sum(n_bh), 1) * 100.0, 4),
    }


def _evaluate_verdict(
    sum_val_full: Dict[str, Any],
    sum_val_2324: Dict[str, Any],
    ptf_val_full: Dict[str, Any],
    vid: str,
) -> Dict[str, Any]:
    ev_f = sum_val_full[vid]
    ev_2324 = sum_val_2324[vid]
    k_f = ev_f["k1"]
    k_2324 = ev_2324["k1"]
    sm = ptf_val_full[vid]["_summary"]
    dv_f = ev_f.get("delta_vs_rand") or {}

    cond_n = int(k_f.get("n_trades", 0)) >= 30 and int(k_2324.get("n_trades", 0)) >= 30
    cond_prof_full = float(k_f.get("d57_sum_r", 0.0)) > 0.0 and float(k_f.get("net2t_sum_r", 0.0)) > 0.0 and float(k_f.get("net2t_pf", 0.0)) > 1.05
    cond_prof_2324 = float(k_2324.get("d57_sum_r", 0.0)) > 0.0 and float(k_2324.get("net2t_sum_r", 0.0)) > 0.0 and float(k_2324.get("net2t_pf", 0.0)) > 1.05
    cond_dd = float(k_f.get("net2t_dd_pct", 999.0)) <= 45.0
    cond_tfs = int(sm.get("pos_2t_tfs", 0)) >= 4
    cond_rand = float(dv_f.get("delta_2t_avg_r", 0.0)) > 0.0 and int(dv_f.get("beat_seeds_cnt", 0)) >= 14

    if not cond_prof_full:
        status = "FAIL"
    elif cond_n and cond_prof_full and cond_prof_2324 and cond_dd and cond_tfs:
        status = "PASS_STRONG" if cond_rand else "PASS_ACCOUNT_ONLY"
    else:
        status = "MIXED"

    return {
        "verdict": status,
        "cond_n_ge30": cond_n,
        "cond_prof_full": cond_prof_full,
        "cond_prof_2023_2024": cond_prof_2324,
        "cond_dd_le45": cond_dd,
        "cond_pos_2t_tfs_ge4of6": cond_tfs,
        "cond_beat_rand_14of20": cond_rand,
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
        f"sim_sym={p0['sim_symmetry_max_diff_5modes']:.2e} no48_eq={p0['non48_parity_diffs']} "
        f"d2_leaks={p0['d2_audit']['strict_close_ts_leaks']} core_v1={p0['core_v1_unittest']['ran']}/{p0['core_v1_unittest']['ok']}",
        flush=True,
    )
    if not p0["p0_pass"]:
        raise RuntimeError(f"P0 self-check failed: {json.dumps(p0, ensure_ascii=False)}")

    # Stage 1: Parallel 15x9 Strict Separated Scan (Val_Pre2025 vs Design_2025_2026)
    tasks = [(code, cost_table[code]) for code, _, _ in core.UNIVERSE_INSTRUMENTS]
    n_workers = min(8, os.cpu_count() or 4)
    val_trades_all: List[Dict[str, Any]] = []
    des_trades_all: List[Dict[str, Any]] = []
    val_rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    des_rand_by_st: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    val_bars_by_tf: Counter = Counter()
    val_2324_bars_by_tf: Counter = Counter()
    des_bars_by_tf: Counter = Counter()
    val_tf_spans: Dict[str, List[Tuple[int, int]]] = defaultdict(list)
    tf_cov_val: Counter = Counter()
    pre_gate_val_tot = 0
    pre_gate_des_tot = 0

    with Pool(processes=n_workers) as pool:
        for res in pool.imap_unordered(_process_symbol, tasks):
            sym = res["sym"]
            for tf, cnt in res["val_bars_meta"].items():
                val_bars_by_tf[tf] += cnt
                tf_cov_val[tf] += 1
            for tf, cnt in res["val_2324_bars_meta"].items():
                val_2324_bars_by_tf[tf] += cnt
            for tf, cnt in res["des_bars_meta"].items():
                des_bars_by_tf[tf] += cnt
            for tf, sp in res["val_tf_span"].items():
                val_tf_spans[tf].append(sp)
            pre_gate_val_tot += int(res["pre_gate_val"])
            pre_gate_des_tot += int(res["pre_gate_des"])
            val_trades_all.extend(res["val_trades"])
            des_trades_all.extend(res["des_trades"])
            for r in res["val_rand_pool"]:
                val_rand_by_st[(sym, str(r["tf"]))].append(r)
            for r in res["des_rand_pool"]:
                des_rand_by_st[(sym, str(r["tf"]))].append(r)
            print(f"  done {sym} (val={len(res['val_trades'])}, des={len(res['des_trades'])}, +{time.time()-t0:.1f}s)", flush=True)

    # Hard physical zero-leakage assertion on ALL Val trades across every exit mode
    val_leak_cnt = 0
    for t in val_trades_all:
        if int(t["entry_close_ts"]) >= DESIGN_START_TS:
            val_leak_cnt += 1
        for ex in t["exits"].values():
            if int(ex["exit_close_ts"]) >= DESIGN_START_TS:
                val_leak_cnt += 1
    for lst in val_rand_by_st.values():
        for r in lst:
            if int(r["entry_close_ts"]) >= DESIGN_START_TS:
                val_leak_cnt += 1
            for ex in r["exits"].values():
                if int(ex["exit_close_ts"]) >= DESIGN_START_TS:
                    val_leak_cnt += 1
    p0["val_zero_2025_leak_cnt"] = int(val_leak_cnt)
    if val_leak_cnt != 0:
        raise RuntimeError(f"CRITICAL: Detected {val_leak_cnt} Val_Pre2025 -> 2025+ leaks!")

    val_trades_all.sort(key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), str(t["tf"]), int(t["side"])))
    des_trades_all.sort(key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), str(t["tf"]), int(t["side"])))

    # Strict pools by TF scope
    val_core6_trades = [t for t in val_trades_all if t["tf"] in CORE6_SET]
    val_15m_trades = [t for t in val_trades_all if t["tf"] == "15m"]
    des_core6_trades = [t for t in des_trades_all if t["tf"] in CORE6_SET]

    # Stage 2: Check Design_2025_2026 0-diff parity against Run 155 results_run155.json
    r155_json = json.loads((RUN155_DIR / "results_run155.json").read_text(encoding="utf-8"))
    summary_des_all9 = _evaluate_window_table(des_trades_all, des_rand_by_st, t_start=DESIGN_START_TS, t_end=CUTOFF_TS, salt_base=156900)
    summary_des_core6 = _evaluate_window_table(des_core6_trades, des_rand_by_st, t_start=DESIGN_START_TS, t_end=CUTOFF_TS, salt_base=156800)

    parity_checks = {}
    parity_pairs = (
        ("V01_Main_All_NonCR_PB_StepBE", r155_json["summary_stepbe"]["03_All_NonCR"]),
        ("V02_Main_All_NonCR_PB_Wait3R", r155_json["summary_wait3r_sensitivity"]["03_All_NonCR"]["Wait3R"]),
        ("V06_Ctrl_W1_NonCR_PB_StepBE", r155_json["summary_stepbe"]["01b_W1_NonCR"]),
        ("V10_Ctrl_All_NoRiver_PB_StepBE", r155_json["summary_stepbe"]["02_All_NoRiver"]),
    )
    parity_ok = True
    for vid, ref in parity_pairs:
        got = summary_des_all9[vid]
        raw_diff = int(got["raw_n"]) - int(ref["raw_n"])
        k1_diff = int(got["k1"]["n_trades"]) - int(ref["k1"]["n_trades"])
        sum2t_diff = round(float(got["k1"]["net2t_sum_r"]) - float(ref["k1"]["net2t_sum_r"]), 4)
        sumd57_diff = round(float(got["k1"]["d57_sum_r"]) - float(ref["k1"]["d57_sum_r"]), 4)
        if raw_diff != 0 or k1_diff != 0 or abs(sum2t_diff) > 0.01 or abs(sumd57_diff) > 0.01:
            parity_ok = False
        parity_checks[vid] = {
            "raw_n": int(got["raw_n"]),
            "ref_raw_n": int(ref["raw_n"]),
            "raw_diff": raw_diff,
            "k1_n": int(got["k1"]["n_trades"]),
            "ref_k1_n": int(ref["k1"]["n_trades"]),
            "k1_diff": k1_diff,
            "net2t_sum_diff": sum2t_diff,
            "d57_sum_diff": sumd57_diff,
        }
    p0["run155_design_parity_ok"] = bool(parity_ok)
    p0["run155_design_parity"] = parity_checks
    print(f"[Parity vs Run155] ok={parity_ok} {parity_checks}", flush=True)
    if not parity_ok:
        raise RuntimeError(f"Run 155 parity failed: {json.dumps(parity_checks)}")

    # Stage 3: Evaluate Val_Pre2025 Closed-Book Summaries Across 3 Val Windows
    summary_val_full_core6 = _evaluate_window_table(val_core6_trades, val_rand_by_st, t_start=0, t_end=VAL_END_TS, salt_base=156100)
    summary_val_2324_core6 = _evaluate_window_table(val_core6_trades, val_rand_by_st, t_start=VAL_2023_START_TS, t_end=VAL_END_TS, salt_base=156200)
    summary_val_pre23_core6 = _evaluate_window_table(val_core6_trades, val_rand_by_st, t_start=0, t_end=PRE2023_END_TS, salt_base=156300)

    # Stage 4: Per-TF Breakdown (Core6TF 30m..2d + Separate Sparse 15m [3/15]) on Val_Full & Val_2023_2024
    per_tf_vids = (
        "V01_Main_All_NonCR_PB_StepBE",
        "V02_Main_All_NonCR_PB_Wait3R",
        "V03_Ctrl_All_NonCR_Swing8_Paired_StepBE",
        "V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE",
        "V06_Ctrl_W1_NonCR_PB_StepBE",
        "V07_Ctrl_All_NonCR_PB_StepBE_No48",
        "V09_Ctrl_All_NonCR_PB_TP2R",
    )
    vid_spec_map = {s[0]: s for s in VARIANT_SPECS}

    def _build_per_tf(t_start: int, t_end: int, salt_base: int) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        ptf_core6: Dict[str, Any] = {}
        ptf_15m: Dict[str, Any] = {}
        for vid in per_tf_vids:
            _, vlabel, flt_fn, exit_key, rand_exm, _ = vid_spec_map[vid]
            rnd_fn = (lambda r: True) if vid == "V10_Ctrl_All_NoRiver_PB_StepBE" else (lambda r: r["river_state"] != "counter_river_headwind")
            ptf_core6[vid] = {}
            eval_tfs = pos_d57 = pos_2t = beat_rand = ge30_tfs = 0
            for tf in CORE6_TFS:
                sub_tf = [t for t in val_core6_trades if t["tf"] == tf and flt_fn(t)]
                ev_tf, acc_tf = _eval_subset(sub_tf, exit_key=exit_key, t_start=t_start, t_end=t_end)
                r_tf = _eval_rand_20seeds(
                    val_rand_by_st, acc_tf, rand_filter_fn=rnd_fn, rand_exit_key=rand_exm,
                    t_start=t_start, t_end=t_end, seed_salt=salt_base + zlib.crc32(f"{vid}|{tf}".encode()) % 10000,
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
                    dv = ev_tf.get("delta_vs_rand") or {}
                    if dv.get("delta_2t_avg_r", 0.0) > 0.0:
                        beat_rand += 1
                ptf_core6[vid][tf] = ev_tf
            ptf_core6[vid]["_summary"] = {
                "eval_tfs": eval_tfs,
                "ge30_tfs": ge30_tfs,
                "pos_d57_tfs": pos_d57,
                "pos_2t_tfs": pos_2t,
                "beat_rand_tfs": beat_rand,
            }
            # Sparse 15m (3/15 symbols) strictly separate
            sub_15 = [t for t in val_15m_trades if flt_fn(t)]
            ev_15, acc_15 = _eval_subset(sub_15, exit_key=exit_key, t_start=t_start, t_end=t_end)
            r_15 = _eval_rand_20seeds(
                val_rand_by_st, acc_15, rand_filter_fn=rnd_fn, rand_exit_key=rand_exm,
                t_start=t_start, t_end=t_end, seed_salt=salt_base + 500 + zlib.crc32(f"{vid}|15m".encode()) % 10000,
            )
            r155._attach_rand_delta(ev_15, acc_15, r_15)
            ev_15["label"] = vlabel
            ptf_15m[vid] = ev_15
        return ptf_core6, ptf_15m

    ptf_val_full_core6, sparse_15m_val_full = _build_per_tf(0, VAL_END_TS, 156400)
    ptf_val_2324_core6, _ = _build_per_tf(VAL_2023_START_TS, VAL_END_TS, 156500)

    # Pre-registered Verdict for V01 & V02
    verdict_v01 = _evaluate_verdict(summary_val_full_core6, summary_val_2324_core6, ptf_val_full_core6, "V01_Main_All_NonCR_PB_StepBE")
    verdict_v02 = _evaluate_verdict(summary_val_full_core6, summary_val_2324_core6, ptf_val_full_core6, "V02_Main_All_NonCR_PB_Wait3R")

    # Stage 5: Per-Symbol Breakdown in Val_2023_2024 & Val_Pre2025_Full (highlighting INE.sc vs Excl_SC!)
    def _build_per_symbol(t_start: int, t_end: int) -> Dict[str, Any]:
        per_sym: Dict[str, Any] = {}
        for vid in (
            "V01_Main_All_NonCR_PB_StepBE",
            "V02_Main_All_NonCR_PB_Wait3R",
            "V04_Ctrl_All_NonCR_Swing8_OwnGate_StepBE",
        ):
            _, _, flt_fn, exit_key, _, _ = vid_spec_map[vid]
            raw_v = [t for t in val_core6_trades if flt_fn(t)]
            smap: Dict[str, Any] = {}
            pos_2t = pos_d57 = 0
            for code, cname, _ in core.UNIVERSE_INSTRUMENTS:
                sym = f"KQ.i@{code}"
                sub_s = [t for t in raw_v if t["sym"] == sym]
                ev_s, _ = _eval_subset(sub_s, exit_key=exit_key, t_start=t_start, t_end=t_end)
                k1s = ev_s["k1"]
                if k1s.get("n_trades", 0) > 0:
                    if k1s["net2t_sum_r"] > 0.0:
                        pos_2t += 1
                    if k1s["d57_sum_r"] > 0.0:
                        pos_d57 += 1
                smap[code] = {
                    "name": cname,
                    "raw_n": ev_s["raw_n"],
                    "k1_n": k1s.get("n_trades", 0),
                    "d57_sum_r": k1s.get("d57_sum_r", 0.0),
                    "net2t_sum_r": k1s.get("net2t_sum_r", 0.0),
                    "net2t_avg_r": k1s.get("net2t_avg_r", 0.0),
                    "net2t_pf": k1s.get("net2t_pf", 0.0),
                    "net2t_wr_pct": k1s.get("net2t_wr_pct", 0.0),
                }
            # Excl INE.sc summary
            excl_sc_sub = [t for t in raw_v if t["root"] != "INE.sc"]
            ev_excl, _ = _eval_subset(excl_sc_sub, exit_key=exit_key, t_start=t_start, t_end=t_end)
            smap["All15_Excl_SC"] = ev_excl["k1"]
            smap["_pos_2t_syms"] = pos_2t
            smap["_pos_d57_syms"] = pos_d57
            per_sym[vid] = smap
        return per_sym

    per_sym_val_2324 = _build_per_symbol(VAL_2023_START_TS, VAL_END_TS)
    per_sym_val_full = _build_per_symbol(0, VAL_END_TS)

    # Stage 6: 4 Pre-Registered Attribution Diagnostics
    paired_stop = {
        "val_full_core6": _compute_paired_pb_vs_swing8(val_core6_trades, t_start=0, t_end=VAL_END_TS),
        "val_2023_2024_core6": _compute_paired_pb_vs_swing8(val_core6_trades, t_start=VAL_2023_START_TS, t_end=VAL_END_TS),
        "val_pre2023_core6": _compute_paired_pb_vs_swing8(val_core6_trades, t_start=0, t_end=PRE2023_END_TS),
        "design_core6": _compute_paired_pb_vs_swing8(des_core6_trades, t_start=DESIGN_START_TS, t_end=CUTOFF_TS),
    }

    wave_anatomy = {
        "val_full_core6": _compute_wave_anatomy(val_core6_trades, t_start=0, t_end=VAL_END_TS),
        "val_2023_2024_core6": _compute_wave_anatomy(val_core6_trades, t_start=VAL_2023_START_TS, t_end=VAL_END_TS),
        "design_all9": _compute_wave_anatomy(des_trades_all, t_start=DESIGN_START_TS, t_end=CUTOFF_TS),
    }

    paired_no48 = {
        "val_full_stepbe": _compute_paired_no48(val_core6_trades, t_start=0, t_end=VAL_END_TS, base_exit_key="pb_StepBE", no48_exit_key="pb_StepBE_No48"),
        "val_full_wait3r": _compute_paired_no48(val_core6_trades, t_start=0, t_end=VAL_END_TS, base_exit_key="pb_Wait3R", no48_exit_key="pb_Wait3R_No48"),
        "val_2324_stepbe": _compute_paired_no48(val_core6_trades, t_start=VAL_2023_START_TS, t_end=VAL_END_TS, base_exit_key="pb_StepBE", no48_exit_key="pb_StepBE_No48"),
        "design_core6_stepbe": _compute_paired_no48(des_core6_trades, t_start=DESIGN_START_TS, t_end=CUTOFF_TS, base_exit_key="pb_StepBE", no48_exit_key="pb_StepBE_No48"),
    }

    # CounterRiver dropped decomposition (V10 minus V01)
    def _cr_dropped(trades_src: Sequence[Dict[str, Any]], t_start: int, t_end: int) -> Dict[str, Any]:
        cr = [
            t for t in trades_src
            if t_start <= int(t["entry_close_ts"]) <= t_end
            and t["pb_ok"]
            and t["river_state"] == "counter_river_headwind"
        ]
        if not cr:
            return {"n": 0}
        r2 = [float(t["exits"]["pb_StepBE"]["net_2t_r"]) for t in cr]
        rd = [float(t["exits"]["pb_StepBE"]["net_d57_r"]) for t in cr]
        return {
            "n": len(cr),
            "d57_sum_r": round(sum(rd), 2),
            "d57_avg_r": round(float(np.mean(rd)), 4),
            "net2t_sum_r": round(sum(r2), 2),
            "net2t_avg_r": round(float(np.mean(r2)), 4),
            "wr_pct": round(sum(1 for v in r2 if v > 0.0) / len(r2) * 100.0, 1),
        }

    counter_river_dropped = {
        "val_full_core6": _cr_dropped(val_core6_trades, 0, VAL_END_TS),
        "val_2023_2024_core6": _cr_dropped(val_core6_trades, VAL_2023_START_TS, VAL_END_TS),
        "val_pre2023_core6": _cr_dropped(val_core6_trades, 0, PRE2023_END_TS),
        "design_all9": _cr_dropped(des_trades_all, DESIGN_START_TS, CUTOFF_TS),
    }

    # Spans summary
    val_tf_earliest = {
        tf: dt.datetime.fromtimestamp(min(s[0] for s in lst), tz=dt.timezone.utc).strftime("%Y-%m-%d")
        for tf, lst in val_tf_spans.items()
        if lst
    }
    val_tf_spans_yrs = {
        tf: round((VAL_END_TS - min(s[0] for s in lst)) / (365.25 * 86400.0), 2)
        for tf, lst in val_tf_spans.items()
        if lst
    }

    elapsed = round(time.time() - t0, 2)
    results = {
        "run_id": 156,
        "run_date": {"iso": "2026-11-19", "year": 2026, "month": 11, "day": 19},
        "cutoff": DATA_CUTOFF,
        "val_2023_start": VAL_2023_START,
        "design_start": DESIGN_START,
        "val_look_count_increment": 1,
        "mt4_look_count_increment": 0,
        "prior_val_look_context": {"run122_d61_unlock": 1, "runs143_144_146_quasi_oos_15m30m": 3},
        "script_sha256": script_sha256,
        "script_sha12": script_sha12,
        "elapsed_sec": elapsed,
        "config": {
            "symbols_n": 15,
            "tfs_n": 9,
            "core6_tfs_n": 6,
            "core6_tfs": list(CORE6_TFS),
            "tfs": list(TFS),
            "small_tfs_min_stop_ticks": 14.0,
            "stop_atr_cap": 2.5,
            "risk_floor_atr": 0.5,
            "swing_lookback_bars": 8,
            "river_mas": [120, 168, 300],
            "river_slope_lookback": 3,
            "river_slope_tol_atr": 0.02,
            "stepbe_stage1_r": 1.4,
            "stepbe_stage1_sl_r": -0.35,
            "stepbe_stage2_r": 2.0,
            "stepbe_stage2_sl_r": 0.15,
            "stepbe_stage2_sl_ticks": 2,
            "chandelier_trigger_r": 3.0,
            "chandelier_atr_mult": 3.0,
            "timeout_bars": 48,
            "tp2r_target_r": 2.0,
            "rand_seeds": 20,
            "account_init_rmb": 1000000,
            "risk_pct": 0.5,
            "one_r_rmb": 5000,
            "min_trades_threshold": 30,
            "pass_dd_limit_pct": 45.0,
            "pass_pf_min": 1.05,
            "pass_tfs_min": 4,
            "pass_rand_seeds_min": 14,
            "eq_dd_ref_pct": 15,
            "pct_base": 100,
            "year_2023": 2023,
            "year_2024": 2024,
            "year_2025": 2025,
            "year_2026": 2026,
            "pre_gate_val_all_n": pre_gate_val_tot,
            "pre_gate_des_all_n": pre_gate_des_tot,
        },
        "universe": {
            "symbols_n": 15,
            "core6_tfs": list(CORE6_TFS),
            "val_symbol_coverage_by_tf": {tf: int(tf_cov_val.get(tf, 0)) for tf in TFS},
            "val_bars_by_tf": {tf: int(val_bars_by_tf.get(tf, 0)) for tf in TFS},
            "val_bars_core6_total": int(sum(val_bars_by_tf.get(tf, 0) for tf in CORE6_TFS)),
            "val_2324_bars_by_tf": {tf: int(val_2324_bars_by_tf.get(tf, 0)) for tf in TFS},
            "des_bars_by_tf": {tf: int(des_bars_by_tf.get(tf, 0)) for tf in TFS},
            "val_tf_earliest": val_tf_earliest,
            "val_tf_spans_years": val_tf_spans_yrs,
        },
        "p0_selfchecks": p0,
        "verdict": {
            "V01_Main_All_NonCR_PB_StepBE": verdict_v01,
            "V02_Main_All_NonCR_PB_Wait3R": verdict_v02,
        },
        "summary_val_full_core6": summary_val_full_core6,
        "summary_val_2023_2024_core6": summary_val_2324_core6,
        "summary_val_pre2023_core6": summary_val_pre23_core6,
        "summary_design_core6": summary_des_core6,
        "summary_design_all9": summary_des_all9,
        "per_tf_val_full_core6": ptf_val_full_core6,
        "per_tf_val_2023_2024_core6": ptf_val_2324_core6,
        "sparse_15m_val_full_separate": sparse_15m_val_full,
        "per_symbol_val_2023_2024_core6": per_sym_val_2324,
        "per_symbol_val_full_core6": per_sym_val_full,
        "paired_pb_vs_swing8": paired_stop,
        "wave_anatomy_w1_vs_w2p": wave_anatomy,
        "paired_no48_vs_clock48": paired_no48,
        "counter_river_dropped": counter_river_dropped,
    }

    res_path = RUN_DIR / "results_run156.json"
    res_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[DONE] Run 156 elapsed={elapsed}s -> {res_path}", flush=True)
    print(f"[VERDICT] V01={verdict_v01} | V02={verdict_v02}", flush=True)


if __name__ == "__main__":
    main()
