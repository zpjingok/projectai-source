#!/usr/bin/env python3
"""
MT4-002 v2: Pre-MT4-003 Diagnostic Corrections (`2026-11-18_mt4_001_review.md` §7 & `D-70`)

Fixes the three issues identified in MT4-002 v1 without touching hashed v1 files:
  1. Entry-Location 2-Layer Attribution (Zero PnL tautology):
     Classifies every trade strictly by entry bar & side (`BigTrend_Entry` / `PureSWave_Entry` / `Chop_Entry`),
     retaining all losing trades; cross-checks with `L1_MA60 + L2_SWave` and 2x2 intersection.
  2. Per-Trade AvgR & 20-Seed Count-Matched Same-Exit Random (`Rand_MatchN`) across T1 / T2 / T3:
     Eliminates trade-count confounding in bottleneck diagnosis + tests §7.2 terminal-chase hypothesis
     (`LateHalf%` inside trend & `After1to5%` bars right after a previous same-direction trend ends).
  3. Exit Comparison Minus Same-Exit Random (`Wait3R [X-CH3]` vs `StepBE` vs `X-0`):
     Reports `ΔAvgR_SameExit`, `ΔSumR_SameExit`, `ΔSumR_MatchN_SameExit`, and `Net_ΔΔ` synergy.

Vault Lock: Uses ONLY already-opened `H3 + C1` (`2023-01-01 ~ 2024-12-31`); `H1/H2/C2~C5` locked (0).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"

for p in (PROJECT_ROOT, MT4_001_DIR, RUN_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402

SYMS_ORDER: Tuple[str, ...] = m2.SYMS_ORDER
TFS_ORDER: Tuple[str, ...] = m2.TFS_ORDER
STRAT_ORDER: Tuple[str, ...] = m2.STRAT_ORDER
CTRL_ORDER: Tuple[str, ...] = m2.CTRL_ORDER
ALL_STRATS: Tuple[str, ...] = m2.ALL_STRATS
EXIT_MATCH_BASES = m2.EXIT_MATCH_BASES

TREND_DEFS: Tuple[str, ...] = m2.TREND_DEFS
ALL_REGIMES: Tuple[str, ...] = m2.ALL_REGIMES
MTF_4TF: Tuple[str, ...] = ("30m", "60m", "240m", "1d")

# Exact exit mode of each strategy so every strategy compares against its Same-Exit Random
STRAT_EXIT_MODE: Dict[str, str] = {
    "PG_Orig_XCH3": "XCH3",
    "PG_Tiered_W25": "XCH3",
    "PG_A2_StepBE_W25": "StepBE",
    "PG_A2_Char1v1_R2": "StepBE",
    "PG_A2_Char1v2_R2": "StepBE",
    "NR_P1_B3B_StepBE": "StepBE",
    "NR_P1_B3B_X1d": "StepBE",  # uses step_be=True + blind-band tight
    "NR_P3_Big_StepBE": "StepBE",
    "ZP_SubV_StepBE": "StepBE",
    "ZP_SubV_Skip510": "StepBE",
    "U3_Wave_Tiered": "XCH3",
    "S_B1_StepBE_W25": "StepBE",
    "S_E2_2L3L": "XCH3",
    "M_Fan_Onset": "XCH3",
    "M_Chan_Turn": "XCH3",
    "Ctrl_PG_Orig_X0": "X0",
    "Ctrl_PG_A2_X0": "X0",
    "Ctrl_NR_P1_X0": "X0",
    "Ctrl_ZP_SubV_X0": "X0",
}

UNIVERSES: Dict[str, Tuple[str, ...]] = {
    "XAUUSD": ("XAUUSD",),
    "OILUSD": ("OILUSD",),
    "USDCNH": ("USDCNH",),
    "XAU_OIL": ("XAUUSD", "OILUSD"),
    "All3": ("XAUUSD", "OILUSD", "USDCNH"),
}


# ---------------------------------------------------------------------
# Fast Pre-Simulated Random Pool & Exact Count-Matched Bisection
# ---------------------------------------------------------------------

def _simulate_rand_pool_all_exits(
    ch: Dict[str, Any],
    prep: Dict[str, Any],
    bars: List[Dict[str, Any]],
    tc: np.ndarray,
    sym: str,
    tf: str,
    rand_pool: List[Tuple[int, int, float, float]],
    cost_info: Dict[str, float],
) -> Dict[str, List[Dict[str, Any]]]:
    """Pre-simulate every candidate in rand_pool once per exit mode (XCH3, StepBE, X0)."""
    out: Dict[str, List[Dict[str, Any]]] = {}
    for exm in ("XCH3", "StepBE", "X0"):
        cache: Dict[Tuple[int, int, float, float], Dict[str, Any]] = {}
        lst: List[Dict[str, Any]] = []
        for j_r, sd, sl_r, rk_r in rand_pool:
            ck = (j_r, sd, round(sl_r, 8), round(rk_r, 8))
            ex = cache.get(ck)
            if ex is None:
                ex = m1._sim_mt4_exit(ch, prep, bars, j_r, sd, sl_r, rk_r, cost_info, tc, exm)
                cache[ck] = ex
            busy_idx = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
            lst.append({
                "sym": sym,
                "symbol": sym,
                "tf": tf,
                "micro_tf": tf,
                "pair": f"Rand_{exm}:{tf}",
                "side": sd,
                "j": int(j_r),
                "busy_idx": busy_idx,
                "entry_open_ts": int(bars[j_r]["time"]),
                "entry_close_ts": int(tc[j_r]),
                "tier_weight": 1.0,
                **ex,
            })
        out[exm] = lst
    return out


def _draw_20_seeds_k1(
    pool_recs: Sequence[Dict[str, Any]],
    p_draw: float,
    seed_base: int,
    apply_core_k1: bool = True,
) -> List[List[Dict[str, Any]]]:
    """Simulate 20 sequential K=1 random seeds at draw probability p_draw."""
    seeds: List[List[Dict[str, Any]]] = []
    for s_idx in range(20):
        rng = np.random.default_rng(147000 + seed_base * 100 + s_idx)
        cur: List[Dict[str, Any]] = []
        busy_until = -1
        for rec in pool_recs:
            j_r = rec["j"]
            if j_r < busy_until:
                continue
            if p_draw < 1.0 and rng.random() > p_draw:
                continue
            busy_until = rec["busy_idx"]
            cur.append(rec)
        if apply_core_k1 and cur:
            sub = sorted(cur, key=lambda t: (t["entry_close_ts"], t["side"]))
            acc, _ = m1.core.filter_risk_budget_portfolio(
                sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none"
            )
            seeds.append(acc)
        else:
            seeds.append(cur)
    return seeds


def _calibrate_p_match_n(
    pool_recs: Sequence[Dict[str, Any]],
    target_n: int,
    seed_base: int,
) -> Tuple[float, List[List[Dict[str, Any]]], bool]:
    """
    Find draw probability p* in [0.0002, 1.0] via 12-step bisection so the
    20-seed mean K=1 trade count matches target_n (clamped at p=1.0 capacity if needed).
    """
    if target_n <= 0 or not pool_recs:
        return 0.0, [[] for _ in range(20)], False

    cap_seeds = _draw_20_seeds_k1(pool_recs, 1.0, seed_base, apply_core_k1=True)
    cap_mean = float(np.mean([len(x) for x in cap_seeds]))
    if target_n >= cap_mean - 0.5:
        return 1.0, cap_seeds, True

    lo, hi = 0.0002, 1.0
    best_p = 0.08
    best_diff = 1e12
    for _ in range(12):
        mid = 0.5 * (lo + hi)
        # Fast proxy during bisection without filter_risk_budget_portfolio overhead (within ~0.2% of exact)
        trial = _draw_20_seeds_k1(pool_recs, mid, seed_base, apply_core_k1=False)
        mean_n = float(np.mean([len(x) for x in trial]))
        diff = abs(mean_n - target_n)
        if diff < best_diff:
            best_diff = diff
            best_p = mid
        if mean_n < target_n:
            lo = mid
        else:
            hi = mid
    exact_seeds = _draw_20_seeds_k1(pool_recs, best_p, seed_base, apply_core_k1=True)
    return float(best_p), exact_seeds, False


# ---------------------------------------------------------------------
# Entry-Location Two-Layer Metrics & Per-Trade Trend / Terminal Metrics
# ---------------------------------------------------------------------

def compute_prev_same_end_array(n_bars: int, segs: Sequence[Dict[str, Any]]) -> Dict[int, np.ndarray]:
    """For each bar j and side (+1/-1), store end index of most recent strictly prior (`end < j`) same-side seg (-1 if none)."""
    res: Dict[int, np.ndarray] = {}
    for sd in (1, -1):
        arr = np.full(n_bars, -1, dtype=np.int32)
        ends = sorted([int(sg["end"]) for sg in segs if int(sg["side"]) == sd])
        e_ptr = 0
        last_e = -1
        for j in range(n_bars):
            while e_ptr < len(ends) and ends[e_ptr] < j:
                last_e = ends[e_ptr]
                e_ptr += 1
            arr[j] = last_e
        res[sd] = arr
    return res


def compute_entry_loc_two_layer(
    trades: Sequence[Dict[str, Any]],
    l1_segs: Sequence[Dict[str, Any]],
    l1_map: Sequence[Optional[int]],
    l2_segs: Sequence[Dict[str, Any]],
    l2_map: Sequence[Optional[int]],
) -> Dict[str, Any]:
    """
    Strictly entry-location 2-layer attribution (zero PnL in classification):
      - `BigTrend_Entry`: `j_entry` falls inside same-side `L1_BigTrend` leg (keeps all losers).
      - `PureSWave_Entry`: `j_entry` NOT in same-side `L1`, but inside same-side `L2_SWave` leg.
      - `Chop_Entry`: `j_entry` in neither same-side L1 nor L2.
    Also tracks 2x2 `(InL1, InL2)` cells cleanly.
    """
    buckets = ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry", "L1_and_L2", "L1_only", "SWave_Any", "All")
    acc: Dict[str, Dict[str, Any]] = {
        b: {"n": 0, "losers": 0, "sum_r": 0.0, "pos_r": 0.0}
        for b in buckets
    }
    n_l1_map = len(l1_map)
    n_l2_map = len(l2_map)

    for t in trades:
        j = int(t["j"])
        sd = int(t["side"])
        r2 = float(t["net_2t_r"])
        in_l1 = (0 <= j < n_l1_map and l1_map[j] is not None and l1_segs[l1_map[j]]["side"] == sd)
        in_l2 = (0 <= j < n_l2_map and l2_map[j] is not None and l2_segs[l2_map[j]]["side"] == sd)

        zone = "BigTrend_Entry" if in_l1 else ("PureSWave_Entry" if in_l2 else "Chop_Entry")
        targets = [zone, "All"]
        if in_l1 and in_l2:
            targets.append("L1_and_L2")
        elif in_l1 and not in_l2:
            targets.append("L1_only")
        if in_l2:
            targets.append("SWave_Any")

        for tg in targets:
            acc[tg]["n"] += 1
            if r2 < 0.0:
                acc[tg]["losers"] += 1
            acc[tg]["sum_r"] += r2
            if r2 > 0.0:
                acc[tg]["pos_r"] += r2

    if acc["BigTrend_Entry"]["n"] + acc["PureSWave_Entry"]["n"] + acc["Chop_Entry"]["n"] != acc["All"]["n"]:
        raise AssertionError("Entry-location partition count mismatch")
    return acc


def sum_entry_loc(parts: Sequence[Dict[str, Dict[str, Any]]]) -> Dict[str, Dict[str, Any]]:
    buckets = ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry", "L1_and_L2", "L1_only", "SWave_Any", "All")
    out = {b: {"n": 0, "losers": 0, "sum_r": 0.0, "pos_r": 0.0} for b in buckets}
    for p in parts:
        for b in buckets:
            out[b]["n"] += p[b]["n"]
            out[b]["losers"] += p[b]["losers"]
            out[b]["sum_r"] += p[b]["sum_r"]
            out[b]["pos_r"] += p[b]["pos_r"]
    return out


def finalize_entry_loc(acc: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    tot_n = max(acc["All"]["n"], 1)
    out: Dict[str, Any] = {}
    for b, d in acc.items():
        n = d["n"]
        out[b] = {
            "n": int(n),
            "share_pct": round(n / tot_n * 100.0, 1) if acc["All"]["n"] > 0 else 0.0,
            "losers": int(d["losers"]),
            "lose_pct": round(d["losers"] / n * 100.0, 1) if n > 0 else 0.0,
            "sum_r": round(d["sum_r"], 2),
            "avg_r": round(d["sum_r"] / n, 4) if n > 0 else 0.0,
        }
    return out


def compute_zone_pertrade_and_chase(
    trades: Sequence[Dict[str, Any]],
    segs: Sequence[Dict[str, Any]],
    bar_map: Sequence[Optional[int]],
    prev_end_by_side: Dict[int, np.ndarray],
    u_cell: float,
) -> Dict[str, Any]:
    """
    Additive per-cell accumulator for:
      - InTrend (`with`) vs Outside (`outside`) vs Counter (`counter`) counts & R sums;
      - First-half coverage & Any coverage & Conditional/All capture denominators;
      - Terminal-Chase metrics: `late_half_in` (`rel_pos > 0.5`), `rel_pos_list`,
        and outside distances after previous same-side trend end (`after_1to5`, `after_gt5`).
    """
    n_segs = len(segs)
    all_cap_den = sum(sg["move"] / max(u_cell, 1e-12) for sg in segs) if n_segs > 0 else 0.0
    cov_first = set()
    cov_any = set()
    seg_risks: Dict[int, List[float]] = defaultdict(list)

    acc = {
        "n_segs": int(n_segs),
        "cond_cap_den": 0.0,
        "all_cap_den": float(all_cap_den),
        "with_n": 0, "with_r": 0.0, "late_in_n": 0,
        "out_n": 0, "out_r": 0.0, "out_1to5_n": 0, "out_1to5_r": 0.0, "out_gt5_n": 0, "out_gt5_r": 0.0,
        "cnt_n": 0, "cnt_r": 0.0, "cnt_1to5_n": 0, "cnt_1to5_r": 0.0,
        "tot_n": 0, "tot_r": 0.0,
        "rel_pos_sum": 0.0,  # kept exact; plus list for median at cell/pool level
        "rel_pos_vals": [],
        "dist_after_vals": [],
    }
    n_map = len(bar_map)
    for t in trades:
        j = int(t["j"])
        sd = int(t["side"])
        r2 = float(t["net_2t_r"])
        rk = float(t.get("risk_pts") or 1e-9)
        acc["tot_n"] += 1
        acc["tot_r"] += r2

        s_idx = bar_map[j] if 0 <= j < n_map else None
        if s_idx is not None and segs[s_idx]["side"] == sd:
            sg = segs[s_idx]
            acc["with_n"] += 1
            acc["with_r"] += r2
            cov_any.add(s_idx)
            rp = (j - sg["start"]) / max(1, sg["end"] - sg["start"])
            acc["rel_pos_sum"] += rp
            acc["rel_pos_vals"].append(round(rp, 4))
            if rp > 0.5 + 1e-9:
                acc["late_in_n"] += 1
            else:
                cov_first.add(s_idx)
            seg_risks[s_idx].append(rk)
        else:
            prev_same_e = int(prev_end_by_side[sd][j]) if 0 <= j < len(prev_end_by_side[sd]) else -1
            if prev_same_e >= 0:
                dist = j - prev_same_e
                acc["dist_after_vals"].append(dist)
            else:
                dist = 999999
            if s_idx is None:
                acc["out_n"] += 1
                acc["out_r"] += r2
                if 1 <= dist <= 5:
                    acc["out_1to5_n"] += 1
                    acc["out_1to5_r"] += r2
                elif prev_same_e >= 0:
                    acc["out_gt5_n"] += 1
                    acc["out_gt5_r"] += r2
            else:
                acc["cnt_n"] += 1
                acc["cnt_r"] += r2
                if 1 <= dist <= 5:
                    acc["cnt_1to5_n"] += 1
                    acc["cnt_1to5_r"] += r2

    acc["n_cov_first"] = int(len(cov_first))
    acc["n_cov_any"] = int(len(cov_any))
    acc["cond_cap_den"] = float(sum(
        segs[si]["move"] / max(float(np.mean(seg_risks[si])), 1e-12)
        for si in cov_any
    ))
    return acc


def sum_zone_accs(parts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    num_keys = (
        "n_segs", "n_cov_first", "n_cov_any", "cond_cap_den", "all_cap_den",
        "with_n", "with_r", "late_in_n", "out_n", "out_r", "out_1to5_n", "out_1to5_r",
        "out_gt5_n", "out_gt5_r", "cnt_n", "cnt_r", "cnt_1to5_n", "cnt_1to5_r",
        "tot_n", "tot_r", "rel_pos_sum",
    )
    acc: Dict[str, Any] = {k: 0.0 for k in num_keys}
    acc["rel_pos_vals"] = []
    acc["dist_after_vals"] = []
    for p in parts:
        for k in num_keys:
            acc[k] += p[k]
        acc["rel_pos_vals"].extend(p["rel_pos_vals"])
        acc["dist_after_vals"].extend(p["dist_after_vals"])
    for ik in ("n_segs", "n_cov_first", "n_cov_any", "with_n", "late_in_n", "out_n",
               "out_1to5_n", "out_gt5_n", "cnt_n", "cnt_1to5_n", "tot_n"):
        acc[ik] = int(round(acc[ik]))
    return acc


def finalize_zone_acc(acc: Dict[str, Any]) -> Dict[str, Any]:
    tot_n = acc["tot_n"]
    wn = acc["with_n"]
    on = acc["out_n"]
    cn = acc["cnt_n"]
    nt_n = on + cn
    nt_r = acc["out_r"] + acc["cnt_r"]
    o15_n = acc["out_1to5_n"]
    og5_n = acc["out_gt5_n"]
    o_with_prev = o15_n + og5_n
    n_segs = acc["n_segs"]
    return {
        "n_segs": int(n_segs),
        "tot_n": int(tot_n),
        "tot_r": round(acc["tot_r"], 2),
        "tot_avg_r": round(acc["tot_r"] / tot_n, 4) if tot_n > 0 else 0.0,
        "cov_pct": round(acc["n_cov_first"] / n_segs * 100.0, 1) if n_segs > 0 else 0.0,
        "any_cov_pct": round(acc["n_cov_any"] / n_segs * 100.0, 1) if n_segs > 0 else 0.0,
        "cond_cap_pct": round(acc["with_r"] / acc["cond_cap_den"] * 100.0, 1) if acc["cond_cap_den"] > 1e-9 else 0.0,
        "all_cap_pct": round(acc["with_r"] / acc["all_cap_den"] * 100.0, 1) if acc["all_cap_den"] > 1e-9 else 0.0,
        "with_n": int(wn),
        "with_share_pct": round(wn / tot_n * 100.0, 1) if tot_n > 0 else 0.0,
        "with_r": round(acc["with_r"], 2),
        "with_avg_r": round(acc["with_r"] / wn, 4) if wn > 0 else 0.0,
        "out_n": int(on),
        "out_share_pct": round(on / tot_n * 100.0, 1) if tot_n > 0 else 0.0,
        "out_r": round(acc["out_r"], 2),
        "out_avg_r": round(acc["out_r"] / on, 4) if on > 0 else 0.0,
        "cnt_n": int(cn),
        "cnt_r": round(acc["cnt_r"], 2),
        "cnt_avg_r": round(acc["cnt_r"] / cn, 4) if cn > 0 else 0.0,
        "nontrend_n": int(nt_n),
        "nontrend_r": round(nt_r, 2),
        "nontrend_avg_r": round(nt_r / nt_n, 4) if nt_n > 0 else 0.0,
        "late_half_pct": round(acc["late_in_n"] / wn * 100.0, 1) if wn > 0 else 0.0,
        "med_rel_pos": round(float(np.median(acc["rel_pos_vals"])), 3) if acc["rel_pos_vals"] else 0.0,
        "after_1to5_n": int(o15_n),
        "after_1to5_pct": round(o15_n / o_with_prev * 100.0, 1) if o_with_prev > 0 else 0.0,
        "after_1to5_avg_r": round(acc["out_1to5_r"] / o15_n, 4) if o15_n > 0 else 0.0,
        "after_gt5_avg_r": round(acc["out_gt5_r"] / og5_n, 4) if og5_n > 0 else 0.0,
        "med_dist_after_end": round(float(np.median(acc["dist_after_vals"])), 1) if acc["dist_after_vals"] else 0.0,
    }


def median_final_dict(dicts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not dicts:
        return {}
    out: Dict[str, Any] = {}
    for k in dicts[0].keys():
        vals = [float(d[k]) for d in dicts]
        med = float(np.median(vals))
        if k.endswith("_n") or k in ("n_segs", "losers", "n"):
            out[k] = int(round(med))
        elif k.endswith("_avg_r"):
            out[k] = round(med, 4)
        elif k.endswith("_pos"):
            out[k] = round(med, 3)
        elif k.endswith("_pct") or k.endswith("_end"):
            out[k] = round(med, 1)
        else:
            out[k] = round(med, 2)
    return out


# ---------------------------------------------------------------------
# Worker
# ---------------------------------------------------------------------

def worker_v2(args: Tuple[str, str]) -> Dict[str, Any]:
    m1._patch_h25_exact()
    sym, tf = args
    out_m1 = m1.process_sym_tf_worker((sym, tf))

    bars, idx_2023, _ = m1.load_mt4_bars_locked(sym, tf)
    n = len(bars)
    off = m1.r123.TF_CLOSE_OFFSET[tf]
    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = m1.core.prepare_series(bars, include_long_mas=True)
    m1.core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = m1._prepare_ch(bars, prep)
    tick = float(m1.MT4_SPECS[sym]["tick"])
    cost_info = m1.make_mt4_cost_info(sym)

    # 1. Exact K=1 accepted trades for all 19 strategies
    acc_strats: Dict[str, List[Dict[str, Any]]] = {
        s_key: m2._k1_filter(out_m1["trades"].get(s_key, []))
        for s_key in ALL_STRATS
    }

    # 2. Fixed-entry 5 families under XCH3 / StepBE / X0
    exit_match_acc: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for fam_name, src_key in EXIT_MATCH_BASES:
        raw_src = out_m1["trades"].get(src_key, [])
        for exm in ("XCH3", "StepBE", "X0"):
            re_raw: List[Dict[str, Any]] = []
            for t in raw_src:
                j_e = int(t["j"])
                sd = int(t["side"])
                rk = float(t["risk_pts"])
                ep = float(t["entry_p"])
                sl_p = (ep - rk) if sd == 1 else (ep + rk)
                ex = m1._sim_mt4_exit(ch, prep, bars, j_e, sd, sl_p, rk, cost_info, tc, exm)
                rec = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
                    "pair": str(t["pair"]), "side": sd, "j": j_e,
                    "entry_open_ts": int(t["entry_open_ts"]),
                    "entry_close_ts": int(t["entry_close_ts"]),
                    "tier_weight": 1.0,
                    **ex,
                }
                w = float(t.get("tier_weight", 1.0))
                if w != 1.0:
                    rec = m1._apply_tier_weight_mt4(rec, w)
                re_raw.append(rec)
            exit_match_acc[(fam_name, exm)] = m2._k1_filter(re_raw)

    # 3. Rebuild exact rand_pool & pre-simulate XCH3, StepBE, X0
    is_small = tf in m1.SMALL_TFS_SET
    start_65 = max(idx_2023, 65)
    m20_a, m35_a = ch["ma"][20], ch["ma"][35]
    m35_prev = m1.r124._shift(m35_a, 1)
    rand_pool: List[Tuple[int, int, float, float]] = []
    for sd in (1, -1):
        g_pool_mask = (
            np.isfinite(ch["atr_eff"]) & (ch["atr_eff"] > 0.0)
            & np.isfinite(m20_a) & np.isfinite(m35_a) & np.isfinite(m35_prev)
            & ((sd * (m20_a - m35_a)) > 0.0)
            & ((sd * (m35_a - m35_prev)) > 0.0)
            & ((sd * (ch["c"] - ch["o"])) > 0.0)
        )
        for j_r in (int(x) for x in (np.where(g_pool_mask[start_65 : n - 1])[0] + start_65)):
            if m1.r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                continue
            sl_r, rk_r, st_r = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            if is_small and st_r + 1e-9 < 14.0:
                continue
            rand_pool.append((j_r, sd, sl_r, rk_r))
    rand_pool.sort(key=lambda x: (x[0], x[1]))
    u_cell = float(np.median([x[3] for x in rand_pool])) if rand_pool else float(np.nanmedian(ch["atr_eff"][idx_2023:]))

    seed_base = sum(ord(c) for c in f"{sym}_{tf}")
    pool_by_exit = _simulate_rand_pool_all_exits(ch, prep, bars, tc, sym, tf, rand_pool, cost_info)

    # Standard 8% 20-seed random for each exit mode
    std_rand_seeds: Dict[str, List[List[Dict[str, Any]]]] = {
        "XCH3": [m2._k1_filter(lst) for lst in out_m1["rand_seeds"]],
        "StepBE": _draw_20_seeds_k1(pool_by_exit["StepBE"], 0.08, seed_base, apply_core_k1=True),
        "X0": _draw_20_seeds_k1(pool_by_exit["X0"], 0.08, seed_base, apply_core_k1=True),
    }

    # Count-matched 20-seed random cache per (exit_mode, target_n)
    matched_rand_cache: Dict[Tuple[str, int], Dict[str, Any]] = {}
    unique_targets = set()
    for s_key in ALL_STRATS:
        exm = STRAT_EXIT_MODE[s_key]
        unique_targets.add((exm, len(acc_strats[s_key])))
    for fam, _ in EXIT_MATCH_BASES:
        for exm in ("XCH3", "StepBE", "X0"):
            unique_targets.add((exm, len(exit_match_acc[(fam, exm)])))

    for exm, tgt_n in sorted(unique_targets):
        p_star, s20, sat = _calibrate_p_match_n(pool_by_exit[exm], tgt_n, seed_base)
        matched_rand_cache[(exm, tgt_n)] = {"p": p_star, "seeds": s20, "saturated": sat}

    # 4. Ex-post trend definitions + 2 nested layers (zero PnL inside definitions)
    segs = {
        "T1_SwingATR": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=6.0, min_len=8, min_pace=0.15),
        "T2_EffRatio": m2.label_t2_eff_ratio(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023),
        "T3_SlowMASlope": m2.label_t3_slow_ma_slope(ch["h"], ch["l"], ch["ma"][60], ch["atr_eff"], idx_2023),
        "L1_BigTrend": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=10.0, min_len=15, min_pace=0.12),
        "L2_SWave": m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=4.0, min_len=5, min_pace=0.20),
    }
    maps = {rg: m2.build_bar_to_seg_map(n, segs[rg]) for rg in ALL_REGIMES}
    prev_ends = {rg: compute_prev_same_end_array(n, segs[rg]) for rg in TREND_DEFS}

    # 5. Entry-location 2-layer decomposition (L1_BigTrend+L2_SWave AND T3_SlowMASlope+L2_SWave cross-check)
    el_strats: Dict[str, Any] = {}
    el_ma60_strats: Dict[str, Any] = {}
    el_match_rx: Dict[str, List[Dict[str, Any]]] = {}
    el_std_rand: Dict[str, List[Dict[str, Any]]] = {}
    el_std_ma60_rand: Dict[str, List[Dict[str, Any]]] = {}

    for s_key in ALL_STRATS:
        trs = acc_strats[s_key]
        exm = STRAT_EXIT_MODE[s_key]
        el_strats[s_key] = compute_entry_loc_two_layer(trs, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
        el_ma60_strats[s_key] = compute_entry_loc_two_layer(trs, segs["T3_SlowMASlope"], maps["T3_SlowMASlope"], segs["L2_SWave"], maps["L2_SWave"])
        m_seeds = matched_rand_cache[(exm, len(trs))]["seeds"]
        el_match_rx[s_key] = [
            compute_entry_loc_two_layer(sd_tr, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
            for sd_tr in m_seeds
        ]

    for exm in ("XCH3", "StepBE", "X0"):
        el_std_rand[exm] = [
            compute_entry_loc_two_layer(sd_tr, segs["L1_BigTrend"], maps["L1_BigTrend"], segs["L2_SWave"], maps["L2_SWave"])
            for sd_tr in std_rand_seeds[exm]
        ]
        el_std_ma60_rand[exm] = [
            compute_entry_loc_two_layer(sd_tr, segs["T3_SlowMASlope"], maps["T3_SlowMASlope"], segs["L2_SWave"], maps["L2_SWave"])
            for sd_tr in std_rand_seeds[exm]
        ]

    # 6. Per-trade zone attribution & terminal-chase metrics across T1, T2, T3
    z_strats: Dict[str, Dict[str, Any]] = {td: {} for td in TREND_DEFS}
    z_match_rx: Dict[str, Dict[str, List[Dict[str, Any]]]] = {td: {} for td in TREND_DEFS}
    z_std_rand: Dict[str, Dict[str, List[Dict[str, Any]]]] = {td: {} for td in TREND_DEFS}

    for td in TREND_DEFS:
        sg, bm, pe = segs[td], maps[td], prev_ends[td]
        for s_key in ALL_STRATS:
            trs = acc_strats[s_key]
            exm = STRAT_EXIT_MODE[s_key]
            z_strats[td][s_key] = compute_zone_pertrade_and_chase(trs, sg, bm, pe, u_cell)
            m_seeds = matched_rand_cache[(exm, len(trs))]["seeds"]
            z_match_rx[td][s_key] = [compute_zone_pertrade_and_chase(sd_tr, sg, bm, pe, u_cell) for sd_tr in m_seeds]
        for exm in ("XCH3", "StepBE", "X0"):
            z_std_rand[td][exm] = [compute_zone_pertrade_and_chase(sd_tr, sg, bm, pe, u_cell) for sd_tr in std_rand_seeds[exm]]

    # Also compute L1_BigTrend & L2_SWave independent Cov/CondCap with Count-Matched Same-Exit Random
    l_cov_strats: Dict[str, Dict[str, Any]] = {"L1_BigTrend": {}, "L2_SWave": {}}
    l_cov_match: Dict[str, Dict[str, List[Dict[str, Any]]]] = {"L1_BigTrend": {}, "L2_SWave": {}}
    l_cov_std: Dict[str, Dict[str, List[Dict[str, Any]]]] = {"L1_BigTrend": {}, "L2_SWave": {}}
    dummy_pe = {1: np.full(n, -1, dtype=np.int32), -1: np.full(n, -1, dtype=np.int32)}
    for lr in ("L1_BigTrend", "L2_SWave"):
        sg, bm = segs[lr], maps[lr]
        for s_key in ALL_STRATS:
            trs = acc_strats[s_key]
            exm = STRAT_EXIT_MODE[s_key]
            l_cov_strats[lr][s_key] = compute_zone_pertrade_and_chase(trs, sg, bm, dummy_pe, u_cell)
            m_seeds = matched_rand_cache[(exm, len(trs))]["seeds"]
            l_cov_match[lr][s_key] = [compute_zone_pertrade_and_chase(sd_tr, sg, bm, dummy_pe, u_cell) for sd_tr in m_seeds]
        for exm in ("XCH3", "StepBE", "X0"):
            l_cov_std[lr][exm] = [compute_zone_pertrade_and_chase(sd_tr, sg, bm, dummy_pe, u_cell) for sd_tr in std_rand_seeds[exm]]

    # 7. Fixed-Entry Exit-Match counts/R + matched random for same-exit comparison
    def _tot_nr(lst: Sequence[Dict[str, Any]]) -> Dict[str, float]:
        r2 = sum(float(x["net_2t_r"]) for x in lst)
        rh = sum(float(x["net_d57_r"]) for x in lst)
        return {"n": len(lst), "sum_r": r2, "harsh_r": rh}

    em_stats: Dict[str, Any] = {}
    em_match_seeds: Dict[str, List[Dict[str, float]]] = {}
    for fam, _ in EXIT_MATCH_BASES:
        for exm in ("XCH3", "StepBE", "X0"):
            trs = exit_match_acc[(fam, exm)]
            em_stats[f"{fam}|{exm}"] = _tot_nr(trs)
            m_seeds = matched_rand_cache[(exm, len(trs))]["seeds"]
            em_match_seeds[f"{fam}|{exm}"] = [_tot_nr(sd_tr) for sd_tr in m_seeds]

    std_tot_seeds = {exm: [_tot_nr(sd_tr) for sd_tr in std_rand_seeds[exm]] for exm in ("XCH3", "StepBE", "X0")}

    # 8. Export slim K=1 trade-by-trade rows with pure entry-location tags (`trades_all_v2.jsonl.gz`)
    export_rows: List[Dict[str, Any]] = []
    for s_key in ALL_STRATS:
        for t in acc_strats[s_key]:
            j = int(t["j"])
            sd = int(t["side"])
            in_l1 = (0 <= j < n and maps["L1_BigTrend"][j] is not None and segs["L1_BigTrend"][maps["L1_BigTrend"][j]]["side"] == sd)
            in_l2 = (0 <= j < n and maps["L2_SWave"][j] is not None and segs["L2_SWave"][maps["L2_SWave"][j]]["side"] == sd)
            el_tag = "BigTrend_Entry" if in_l1 else ("PureSWave_Entry" if in_l2 else "Chop_Entry")
            row: Dict[str, Any] = {
                "strat": s_key, "exit_mode": STRAT_EXIT_MODE[s_key], "sym": sym, "tf": tf, "side": sd,
                "j_entry": j, "exit_idx": int(t["exit_idx"]),
                "entry_open_ts": int(t["entry_open_ts"]), "entry_close_ts": int(t["entry_close_ts"]),
                "exit_close_ts": int(t["exit_close_ts"]), "risk_pts": round(float(t["risk_pts"]), 6),
                "stop_ticks": round(float(t["stop_ticks"]), 2), "bars_held": int(t["bars_held"]),
                "gross_r": round(float(t["gross_r"]), 4), "net_2t_r": round(float(t["net_2t_r"]), 4),
                "net_harsh_r": round(float(t["net_d57_r"]), 4),
                "entry_loc_2l": el_tag, "in_l1": bool(in_l1), "in_l2": bool(in_l2),
            }
            for td_idx, td in enumerate(TREND_DEFS, 1):
                sid = maps[td][j] if 0 <= j < n else None
                pe_idx = int(prev_ends[td][sd][j]) if 0 <= j < n else -1
                if sid is not None and segs[td][sid]["side"] == sd:
                    sg = segs[td][sid]
                    row[f"t{td_idx}_zone"] = "with"
                    row[f"t{td_idx}_rel_pos"] = round((j - sg["start"]) / max(1, sg["end"] - sg["start"]), 4)
                else:
                    row[f"t{td_idx}_zone"] = "outside" if sid is None else "counter"
                    row[f"t{td_idx}_dist_prev_end"] = int(j - pe_idx) if pe_idx >= 0 else -1
            export_rows.append(row)

    sat_flags = {
        s_key: bool(matched_rand_cache[(STRAT_EXIT_MODE[s_key], len(acc_strats[s_key]))]["saturated"])
        for s_key in ALL_STRATS
    }

    return {
        "sym": sym, "tf": tf, "sat_flags": sat_flags,
        "el_strats": el_strats, "el_ma60_strats": el_ma60_strats,
        "el_match_rx": el_match_rx, "el_std_rand": el_std_rand, "el_std_ma60_rand": el_std_ma60_rand,
        "z_strats": z_strats, "z_match_rx": z_match_rx, "z_std_rand": z_std_rand,
        "l_cov_strats": l_cov_strats, "l_cov_match": l_cov_match, "l_cov_std": l_cov_std,
        "em_stats": em_stats, "em_match_seeds": em_match_seeds, "std_tot_seeds": std_tot_seeds,
        "export_rows": export_rows,
    }


# ---------------------------------------------------------------------
# Pool Aggregators & Report Renderer
# ---------------------------------------------------------------------

def pool_entry_loc(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for s_key in ALL_STRATS:
        st = finalize_entry_loc(sum_entry_loc([by_cell[(sm, tf)]["el_strats"][s_key] for sm in syms for tf in tfs]))
        st_m = finalize_entry_loc(sum_entry_loc([by_cell[(sm, tf)]["el_ma60_strats"][s_key] for sm in syms for tf in tfs]))
        m_seeds = [
            finalize_entry_loc(sum_entry_loc([by_cell[(sm, tf)]["el_match_rx"][s_key][i] for sm in syms for tf in tfs]))
            for i in range(20)
        ]
        match_med = {b: median_final_dict([sd[b] for sd in m_seeds]) for b in st.keys()}
        out[s_key] = {"strat": st, "strat_ma60": st_m, "match_rand": match_med}
    for exm in ("XCH3", "StepBE", "X0"):
        s20 = [
            finalize_entry_loc(sum_entry_loc([by_cell[(sm, tf)]["el_std_rand"][exm][i] for sm in syms for tf in tfs]))
            for i in range(20)
        ]
        s20_m = [
            finalize_entry_loc(sum_entry_loc([by_cell[(sm, tf)]["el_std_ma60_rand"][exm][i] for sm in syms for tf in tfs]))
            for i in range(20)
        ]
        out[f"Rand_{exm}"] = {
            "L1_Big": {b: median_final_dict([sd[b] for sd in s20]) for b in s20[0].keys()},
            "L1_MA60": {b: median_final_dict([sd[b] for sd in s20_m]) for b in s20_m[0].keys()},
        }
    return out


def pool_zones(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for td in TREND_DEFS:
        out[td] = {}
        for s_key in ALL_STRATS:
            st = finalize_zone_acc(sum_zone_accs([by_cell[(sm, tf)]["z_strats"][td][s_key] for sm in syms for tf in tfs]))
            m_seeds = [
                finalize_zone_acc(sum_zone_accs([by_cell[(sm, tf)]["z_match_rx"][td][s_key][i] for sm in syms for tf in tfs]))
                for i in range(20)
            ]
            out[td][s_key] = {"strat": st, "match_rand": median_final_dict(m_seeds)}
        for exm in ("XCH3", "StepBE", "X0"):
            s20 = [
                finalize_zone_acc(sum_zone_accs([by_cell[(sm, tf)]["z_std_rand"][td][exm][i] for sm in syms for tf in tfs]))
                for i in range(20)
            ]
            out[td][f"Rand_{exm}"] = median_final_dict(s20)
    return out


def pool_layers_cov(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for lr in ("L1_BigTrend", "L2_SWave"):
        out[lr] = {}
        for s_key in ALL_STRATS:
            st = finalize_zone_acc(sum_zone_accs([by_cell[(sm, tf)]["l_cov_strats"][lr][s_key] for sm in syms for tf in tfs]))
            m_seeds = [
                finalize_zone_acc(sum_zone_accs([by_cell[(sm, tf)]["l_cov_match"][lr][s_key][i] for sm in syms for tf in tfs]))
                for i in range(20)
            ]
            out[lr][s_key] = {"strat": st, "match_rand": median_final_dict(m_seeds)}
        for exm in ("XCH3", "StepBE", "X0"):
            s20 = [
                finalize_zone_acc(sum_zone_accs([by_cell[(sm, tf)]["l_cov_std"][lr][exm][i] for sm in syms for tf in tfs]))
                for i in range(20)
            ]
            out[lr][f"Rand_{exm}"] = median_final_dict(s20)
    return out


def pool_exit_match(by_cell: Dict[Tuple[str, str], Dict[str, Any]], syms: Sequence[str], tfs: Sequence[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for exm in ("XCH3", "StepBE", "X0"):
        s20 = []
        for i in range(20):
            nn = sum(by_cell[(sm, tf)]["std_tot_seeds"][exm][i]["n"] for sm in syms for tf in tfs)
            sr = sum(by_cell[(sm, tf)]["std_tot_seeds"][exm][i]["sum_r"] for sm in syms for tf in tfs)
            hr = sum(by_cell[(sm, tf)]["std_tot_seeds"][exm][i]["harsh_r"] for sm in syms for tf in tfs)
            s20.append({"n": nn, "sum_r": sr, "harsh_r": hr, "avg_r": sr / max(nn, 1)})
        out[f"Rand_{exm}"] = {
            "n": int(round(float(np.median([x["n"] for x in s20])))),
            "sum_r": round(float(np.median([x["sum_r"] for x in s20])), 2),
            "harsh_r": round(float(np.median([x["harsh_r"] for x in s20])), 2),
            "avg_r": round(float(np.median([x["avg_r"] for x in s20])), 4),
            "seeds": s20,
        }
    for fam, _ in EXIT_MATCH_BASES:
        for exm in ("XCH3", "StepBE", "X0"):
            nn = sum(by_cell[(sm, tf)]["em_stats"][f"{fam}|{exm}"]["n"] for sm in syms for tf in tfs)
            sr = sum(by_cell[(sm, tf)]["em_stats"][f"{fam}|{exm}"]["sum_r"] for sm in syms for tf in tfs)
            hr = sum(by_cell[(sm, tf)]["em_stats"][f"{fam}|{exm}"]["harsh_r"] for sm in syms for tf in tfs)
            avg = sr / max(nn, 1)
            rx = out[f"Rand_{exm}"]
            m20 = []
            for i in range(20):
                mn = sum(by_cell[(sm, tf)]["em_match_seeds"][f"{fam}|{exm}"][i]["n"] for sm in syms for tf in tfs)
                mr = sum(by_cell[(sm, tf)]["em_match_seeds"][f"{fam}|{exm}"][i]["sum_r"] for sm in syms for tf in tfs)
                m20.append({"n": mn, "sum_r": mr, "avg_r": mr / max(mn, 1)})
            mr_med = float(np.median([x["sum_r"] for x in m20]))
            ma_med = float(np.median([x["avg_r"] for x in m20]))
            mn_med = int(round(float(np.median([x["n"] for x in m20]))))
            out[f"{fam}|{exm}"] = {
                "n": int(nn),
                "sum_r": round(sr, 2),
                "harsh_r": round(hr, 2),
                "avg_r": round(avg, 4),
                "delta_sum_same_std": round(sr - rx["sum_r"], 2),
                "delta_avg_same_std": round(avg - rx["avg_r"], 4),
                "match_rand_n": mn_med,
                "match_rand_sum_r": round(mr_med, 2),
                "delta_sum_same_match": round(sr - mr_med, 2),
                "delta_avg_same_match": round(avg - ma_med, 4),
                "beat_same_match": int(sum(1 for x in m20 if sr > x["sum_r"])),
            }
    return out


def render_report(doc: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# MT4-002 v2 修订报告：按入场位置两层归因（废除 v1 循环论证）、同笔数随机对照下的每笔均 R 瓶颈诊断、追末端检验与离场对比（减同离场随机）",
        "",
        f"- **数据范围与硬件锁**：`{m1.LOCK_START_STR} ~ {m1.LOCK_END_STR}`（弹匣 `H3 + C1` · 沿用已开启样本 `MT4_H3_C1_Look_Count = 2` · `H1/H2/C2~C5` 硬锁 `Look_Count = 0`）",
        f"- **脚本 SHA256**：`{doc['script_sha256']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **逐笔文件**：`trades_all_v2.jsonl.gz`（`{doc['export_trade_count']}` 条 K=1 交易）",
        f"- **自检 (`PASS`)**：与 `MT4-001` 全 19 策略×18 格 `max_trade_diff = {doc['parity_check']['max_trade_diff']}` / `max_sum2t_diff = {doc['parity_check']['max_sum2t_diff']:.6f}`；同笔数随机满池截断格数 `{doc['saturated_cells_count']}`（若存在会在备注注明）。",
        "- **v1 废弃项声明（依据 `2026-11-18_mt4_001_review.md` §7 / `F-84` / `D-70`）**：`report.md`（v1）中“盈利几乎全来自大趋势 `BigTrend`（`0` 笔亏单）”属事后推进门槛导致的循环论证，及三类瓶颈“M_Fan 震荡失血最少”受笔数干扰的判定，**已正式作废**；以下全部结论改用**按入场位置归类 + 同笔数同离场 20 种子随机对照 + 每笔均 R**重建。",
        "",
    ]

    # Section 1: Item 1 - Entry-Location 2-Layer Attribution
    el_xau_oil = doc["pools"]["XAU_OIL|MTF_4TF"]["entry_loc"]
    el_xau = doc["pools"]["XAUUSD|MTF_4TF"]["entry_loc"]
    el_oil = doc["pools"]["OILUSD|MTF_4TF"]["entry_loc"]
    lc_xau_oil = doc["pools"]["XAU_OIL|MTF_4TF"]["layers_cov"]

    # Sanity check aggregate loser rate in BigTrend_Entry across all non-random strategies
    bt_n = sum(el_xau_oil[s]["strat"]["BigTrend_Entry"]["n"] for s in STRAT_ORDER)
    bt_lose = sum(el_xau_oil[s]["strat"]["BigTrend_Entry"]["losers"] for s in STRAT_ORDER)
    sw_n = sum(el_xau_oil[s]["strat"]["PureSWave_Entry"]["n"] for s in STRAT_ORDER)
    sw_lose = sum(el_xau_oil[s]["strat"]["PureSWave_Entry"]["losers"] for s in STRAT_ORDER)
    lines.extend([
        "## 一、修正 1：按入场位置重出两层归因（零自身盈亏污染 · `L1_BigTrend k=10` + `L2_SWave k=4`）",
        "",
        f"- **循环论证消除核验（`XAU_OIL 30m~1d` 15 套非随机策略汇总）**：`BigTrend_Entry` 共 `{bt_n}` 笔，其中**亏单 `{bt_lose}` 笔（`{bt_lose/max(bt_n,1)*100:.1f}%`）**（vs v1 `0` 笔）；`PureSWave_Entry` 共 `{sw_n}` 笔，亏单 `{sw_lose}` 笔（`{sw_lose/max(sw_n,1)*100:.1f}%`）。",
        "",
        "### 1.1 `XAU_OIL`（黄金 + 原油 `30m+60m+240m+1d`）按入场位置两层拆分（对比同笔数同离场 20 种子随机 `MatchN`）",
        "",
        "| 策略 (`离场`) | `BigTrend_Entry` (`笔/占比/亏%/均R/Δ均R/总R/ΔMatchR`) | `PureSWave_Entry` (`笔/占比/亏%/均R/Δ均R/总R/ΔMatchR`) | `Chop_Entry` (`笔/占比/亏%/均R/Δ均R/总R/ΔMatchR`) | `L1` (`ΔCov/ΔCap`) | `L2` (`ΔCov/ΔCap`) |",
        "| :--- | :--- | :--- | :--- | :---: | :---: |",
    ])
    for s_key in STRAT_ORDER:
        exm = STRAT_EXIT_MODE[s_key]
        st = el_xau_oil[s_key]["strat"]
        mr = el_xau_oil[s_key]["match_rand"]
        rb = el_xau_oil[f"Rand_{exm}"]["L1_Big"]
        l1s = lc_xau_oil["L1_BigTrend"][s_key]["strat"]
        l1m = lc_xau_oil["L1_BigTrend"][s_key]["match_rand"]
        l1r = lc_xau_oil["L1_BigTrend"][f"Rand_{exm}"]
        l2s = lc_xau_oil["L2_SWave"][s_key]["strat"]
        l2m = lc_xau_oil["L2_SWave"][s_key]["match_rand"]
        l2r = lc_xau_oil["L2_SWave"][f"Rand_{exm}"]
        cells = []
        for z in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry"):
            a = st[z]; m = mr[z]; r0 = rb[z]
            cells.append(
                f"`{a['n']} ({a['share_pct']:.0f}%, 亏{a['lose_pct']:.0f}%) · {a['avg_r']:+.3f} ({a['avg_r']-r0['avg_r']:+.3f}) · {a['sum_r']:+.1f}R ({a['sum_r']-m['sum_r']:+.1f})`"
            )
        lines.append(
            f"| `{s_key}` (`{exm}`) | {' | '.join(cells)} | "
            f"`{l1s['cov_pct']-l1m['cov_pct']:+.1f}% / {l1s['cond_cap_pct']-l1r['cond_cap_pct']:+.1f}%` | "
            f"`{l2s['cov_pct']-l2m['cov_pct']:+.1f}% / {l2s['cond_cap_pct']-l2r['cond_cap_pct']:+.1f}%` |"
        )
    for r_lbl in ("Rand_XCH3", "Rand_StepBE"):
        rb = el_xau_oil[r_lbl]["L1_Big"]
        cells = [f"`{rb[z]['n']} ({rb[z]['share_pct']:.0f}%, 亏{rb[z]['lose_pct']:.0f}%) · {rb[z]['avg_r']:+.3f} · {rb[z]['sum_r']:+.1f}R`" for z in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry")]
        lines.append(f"| *基准 `{r_lbl}`* | {' | '.join(cells)} | — | — |")

    lines.extend([
        "",
        "### 1.2 独立交叉核验：`XAUUSD` vs `OILUSD` 两层入场均 R 对比 & 慢均线大趋势 (`L1_MA60 + L2_SWave`)",
        "",
        "| 策略 | `XAUUSD Big` (`均R / Δ同离场随机`) | `XAUUSD PureSW` (`均R / Δ`) | `XAUUSD Chop` (`均R / Δ`) | `OILUSD Big` (`均R / Δ`) | `OILUSD PureSW` (`均R / Δ`) | `OILUSD Chop` (`均R / Δ`) | `XAU_OIL MA60-Big / PureSW / Chop` 均 R |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for s_key in ("U3_Wave_Tiered", "PG_Orig_XCH3", "M_Fan_Onset", "ZP_SubV_StepBE", "ZP_SubV_Skip510", "NR_P1_B3B_StepBE", "M_Chan_Turn"):
        exm = STRAT_EXIT_MODE[s_key]
        sx, rx = el_xau[s_key]["strat"], el_xau[f"Rand_{exm}"]["L1_Big"]
        so, ro = el_oil[s_key]["strat"], el_oil[f"Rand_{exm}"]["L1_Big"]
        sm = el_xau_oil[s_key]["strat_ma60"]
        rm = el_xau_oil[f"Rand_{exm}"]["L1_MA60"]
        fmt2 = lambda a, b, z: f"`{a[z]['avg_r']:+.3f} ({a[z]['avg_r']-b[z]['avg_r']:+.3f})`"
        lines.append(
            f"| `{s_key}` | {fmt2(sx, rx, 'BigTrend_Entry')} | {fmt2(sx, rx, 'PureSWave_Entry')} | {fmt2(sx, rx, 'Chop_Entry')} | "
            f"{fmt2(so, ro, 'BigTrend_Entry')} | {fmt2(so, ro, 'PureSWave_Entry')} | {fmt2(so, ro, 'Chop_Entry')} | "
            f"`{sm['BigTrend_Entry']['avg_r']:+.3f}({sm['BigTrend_Entry']['avg_r']-rm['BigTrend_Entry']['avg_r']:+.3f}) / "
            f"{sm['PureSWave_Entry']['avg_r']:+.3f}({sm['PureSWave_Entry']['avg_r']-rm['PureSWave_Entry']['avg_r']:+.3f}) / "
            f"{sm['Chop_Entry']['avg_r']:+.3f}({sm['Chop_Entry']['avg_r']-rm['Chop_Entry']['avg_r']:+.3f})`"
        )

    # Section 2: Item 2 - Per-Trade AvgR & 20-Seed Count-Matched Same-Exit Random across T1/T2/T3 + Terminal Chase Check
    lines.extend([
        "",
        "## 二、修正 2：三类瓶颈改按“每笔均 R + 20 种子同笔数同离场随机对照（`Rand_MatchN`）”与追末端猜测检验",
        "",
        "> 每一策略配对其自身离场口径的随机对照（`20` 个种子中位数）：① `ΔAvgR` 对比同离场 `Rand`；② `ΔCov_MatchN%` 与 `ΔOutsideR_MatchN` 均对比**抽样密度匹配到与该策略完全同笔数**的 `Rand_MatchN`，彻底剔除笔数干扰；③ 最后四列检验 §7.2 猜测：段内后半程入场占比 `LateHalf%`，以及段外入场中**前一段同向趋势结束 `1~5` 根 K 内就紧贴着追入的比例 `After1to5%`** 及其每笔均 R。",
        "",
    ])
    for pool_title, pool_key in (
        ("2.1 `XAU_OIL`（黄金 + 原油 `30m+60m+240m+1d`）三定义 per-trade & 追末端归因", "XAU_OIL|MTF_4TF"),
        ("2.2 `XAUUSD`（黄金 `30m+60m+240m+1d`）per-trade & 追末端归因", "XAUUSD|MTF_4TF"),
        ("2.3 `OILUSD`（原油 `30m+60m+240m+1d`）per-trade & 追末端归因", "OILUSD|MTF_4TF"),
    ):
        pz = doc["pools"][pool_key]["zones"]
        lines.extend([f"### {pool_title}", ""])
        for td in TREND_DEFS:
            rx_x = pz[td]["Rand_XCH3"]
            rx_b = pz[td]["Rand_StepBE"]
            lines.extend([
                f"#### 定义 `{td}`（`{rx_x['n_segs']}` 段 · `Rand_XCH3`: 顺段比例 `{rx_x['with_share_pct']:.1f}%`, 段内 `{rx_x['with_avg_r']:+.3f}R`, 段外 `{rx_x['out_avg_r']:+.3f}R`, 逆 `{rx_x['cnt_avg_r']:+.3f}R`, 后半程 `{rx_x['late_half_pct']:.1f}%`, 1~5根追 `{rx_x['after_1to5_pct']:.1f}% [{rx_x['after_1to5_avg_r']:+.3f}R]`｜`Rand_StepBE`: 顺段 `{rx_b['with_share_pct']:.1f}%`, 段内 `{rx_b['with_avg_r']:+.3f}R`, 段外 `{rx_b['out_avg_r']:+.3f}R`）",
                "",
                "| 策略 (`N`) | 顺向段内比例 (`Δ%`) | 段内均 R (`Δ同离场`) | 段外均 R (`Δ同离场`) | 非趋势总均 R (`Δ同离场`) | `Cov% (ΔMatchN)` | `CondCap% (Δ同离场)` | `MatchN` 失血总 R 差 | 段内后半程% (`Δ`) | 段外1~5根追% (`Δ`) | 1~5根 vs >5根均 R |",
                "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | ---: | :---: | :---: | :---: |",
            ])
            for s_key in STRAT_ORDER:
                exm = STRAT_EXIT_MODE[s_key]
                st = pz[td][s_key]["strat"]
                mr = pz[td][s_key]["match_rand"]
                rb = pz[td][f"Rand_{exm}"]
                lines.append(
                    f"| `{s_key}` (`{st['tot_n']}`) | `{st['with_share_pct']:.1f}% ({st['with_share_pct']-rb['with_share_pct']:+.1f}%)` | "
                    f"`{st['with_avg_r']:+.3f} ({st['with_avg_r']-rb['with_avg_r']:+.3f})` | "
                    f"`{st['out_avg_r']:+.3f} ({st['out_avg_r']-rb['out_avg_r']:+.3f})` | "
                    f"`{st['nontrend_avg_r']:+.3f} ({st['nontrend_avg_r']-rb['nontrend_avg_r']:+.3f})` | "
                    f"`{st['cov_pct']:.1f}% ({st['cov_pct']-mr['cov_pct']:+.1f}%)` | "
                    f"`{st['cond_cap_pct']:.1f}% ({st['cond_cap_pct']-rb['cond_cap_pct']:+.1f}%)` | "
                    f"**`{st['nontrend_r']-mr['nontrend_r']:+.1f}R`** | "
                    f"`{st['late_half_pct']:.1f}% ({st['late_half_pct']-rb['late_half_pct']:+.1f}%)` | "
                    f"`{st['after_1to5_pct']:.1f}% ({st['after_1to5_pct']-rb['after_1to5_pct']:+.1f}%)` | "
                    f"`{st['after_1to5_avg_r']:+.3f} / {st['after_gt5_avg_r']:+.3f}` |"
                )
            lines.append("")

    # 2.4 Key single-TF cells for ZP_SubV_StepBE & M_Fan_Onset (XAUUSD/OILUSD/USDCNH x 15m/30m/60m) on T1_SwingATR
    lines.extend([
        "### 2.4 两大跨市场保留候选关键单格逐格 `T1_SwingATR` 均 R 拆解（`15m / 30m / 60m`）",
        "",
        "| 策略 (`离场`) | 品种 · 周期 (`N`) | 顺向段内% (`Δ`) | 段内均 R (`Δ同离场`) | 段外均 R (`Δ同离场`) | `Cov% (ΔMatchN)` | `MatchN` 失血 R 差 | `1~5根追%` (`均R vs >5根`) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | ---: | :---: |",
    ])
    for s_key in ("ZP_SubV_StepBE", "M_Fan_Onset"):
        exm = STRAT_EXIT_MODE[s_key]
        for sym in SYMS_ORDER:
            for tf in ("15m", "30m", "60m"):
                pz_cell = doc["cells"][f"{sym}|{tf}"]["zones"]["T1_SwingATR"]
                st = pz_cell[s_key]["strat"]
                mr = pz_cell[s_key]["match_rand"]
                rb = pz_cell[f"Rand_{exm}"]
                lines.append(
                    f"| `{s_key}` (`{exm}`) | `{sym} {tf}` (`{st['tot_n']}`) | "
                    f"`{st['with_share_pct']:.1f}% ({st['with_share_pct']-rb['with_share_pct']:+.1f}%)` | "
                    f"`{st['with_avg_r']:+.3f} ({st['with_avg_r']-rb['with_avg_r']:+.3f})` | "
                    f"`{st['out_avg_r']:+.3f} ({st['out_avg_r']-rb['out_avg_r']:+.3f})` | "
                    f"`{st['cov_pct']:.1f}% ({st['cov_pct']-mr['cov_pct']:+.1f}%)` | "
                    f"**`{st['nontrend_r']-mr['nontrend_r']:+.1f}R`** | "
                    f"`{st['after_1to5_pct']:.1f}%` (`{st['after_1to5_avg_r']:+.3f} / {st['after_gt5_avg_r']:+.3f}`) |"
                )

    # Section 3: Item 3 - Exit Comparison Minus Same-Exit Random
    lines.extend([
        "",
        "## 三、修正 3：固定同一批入场离场对照（改报“策略减同离场随机”，剔除大盘单边漂移）",
        "",
        "> 每个离场方式分别减去同离场随机对照：`ΔAvg_Same = 策略均R - 同离场随机均R`、`ΔSum_Match = 策略总R - 同笔数同离场随机总R`；最后一列 `净交互优势 Net_ΔΔ = Wait3R增量 - StepBE增量`，衡量剔除市场单边共性后，策略自身与宽松吊灯 `Wait3R` 是否仍有超额协同。",
        "",
        "| 标的 / 周期 | 入场骨架 | `Rand` 同笔基准 (`XCH3 -> StepBE`) | `Wait3R (XCH3)` (`Sum / Δ同离场Match / Δ均R / Beat`) | `StepBE` (`Sum / Δ同离场Match / Δ均R / Beat`) | `X0` (`Sum / ΔMatch / Δ均R`) | **`Wait3R - StepBE` 净协同 (`ΔΔAvg / ΔΔSum_Match / ΔΔStdSum`)** |",
        "| :--- | :--- | :---: | :--- | :--- | :--- | :--- |",
    ])
    for scope, tf_key in (
        ("XAU_OIL", "30m"), ("XAU_OIL", "60m"), ("XAU_OIL", "240m"), ("XAU_OIL", "MTF_4TF"),
        ("XAUUSD", "30m"), ("XAUUSD", "60m"), ("XAUUSD", "MTF_4TF"),
        ("OILUSD", "30m"), ("OILUSD", "60m"), ("OILUSD", "MTF_4TF"),
    ):
        em = doc["exit_match"][f"{scope}|{tf_key}"]
        rx, rb = em["Rand_XCH3"], em["Rand_StepBE"]
        for fam, _ in EXIT_MATCH_BASES:
            w = em[f"{fam}|XCH3"]
            s = em[f"{fam}|StepBE"]
            x = em[f"{fam}|X0"]
            dd_avg = w["delta_avg_same_std"] - s["delta_avg_same_std"]
            dd_sum_m = w["delta_sum_same_match"] - s["delta_sum_same_match"]
            dd_sum_s = w["delta_sum_same_std"] - s["delta_sum_same_std"]
            tag = "Wait3R协同胜" if dd_avg > 0.01 else ("StepBE协同胜" if dd_avg < -0.01 else "同市场共性")
            lines.append(
                f"| `{scope} {tf_key}` | `{fam}` | `{rx['avg_r']:+.3f} -> {rb['avg_r']:+.3f}` | "
                f"`{w['sum_r']:+.1f}R / {w['delta_sum_same_match']:+.1f}R / {w['delta_avg_same_std']:+.3f}R ({w['beat_same_match']}/20)` | "
                f"`{s['sum_r']:+.1f}R / {s['delta_sum_same_match']:+.1f}R / {s['delta_avg_same_std']:+.3f}R ({s['beat_same_match']}/20)` | "
                f"`{x['sum_r']:+.1f}R / {x['delta_sum_same_match']:+.1f}R / {x['delta_avg_same_std']:+.3f}R` | "
                f"**`{dd_avg:+.3f}R / {dd_sum_m:+.1f}R / {dd_sum_s:+.1f}R`** ({tag}) |"
            )

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    m1._patch_h25_exact()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(worker_v2, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}

    # Exact parity check vs MT4-001
    m1_doc = json.loads((MT4_001_DIR / "results_mt4_001.json").read_text(encoding="utf-8"))
    max_t_diff = 0
    max_r_diff = 0.0
    sat_cnt = 0
    for (sym, tf), o in by_cell.items():
        sat_cnt += sum(1 for v in o["sat_flags"].values() if v)
        for s_key in ALL_STRATS:
            st = o["el_strats"][s_key]["All"]
            ref = m1_doc["eval_table"][f"{s_key}|{sym}|{tf}"]["Full"]
            n_ref = int(ref.get("n_trades", 0))
            r_ref = float(ref["net2t"]["sum_r"]) if n_ref > 0 else 0.0
            max_t_diff = max(max_t_diff, abs(int(st["n"]) - n_ref))
            max_r_diff = max(max_r_diff, abs(round(float(st["sum_r"]), 2) - r_ref))
    print(f"[MT4-002 v2] MT4-001 Parity: max_trade_diff={max_t_diff}, max_sum2t_diff={max_r_diff:.6f}, sat_cells={sat_cnt}")
    if max_t_diff != 0 or max_r_diff > 0.02:
        raise AssertionError("Parity check failed")

    # Export trades_all_v2.jsonl.gz
    gz_path = RUN_DIR / "trades_all_v2.jsonl.gz"
    exp_cnt = 0
    with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                for row in by_cell[(sym, tf)]["export_rows"]:
                    gz.write(json.dumps(row, ensure_ascii=False) + "\n")
                    exp_cnt += 1
    print(f"[MT4-002 v2] Exported {exp_cnt} K=1 trades -> {gz_path.name}")

    # Build pools & cells summaries
    pools: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for pname, tfs in (("MTF_4TF", MTF_4TF), ("15m_60m", ("15m", "30m", "60m"))):
            pools[f"{scope}|{pname}"] = {
                "entry_loc": pool_entry_loc(by_cell, syms, tfs),
                "zones": pool_zones(by_cell, syms, tfs),
                "layers_cov": pool_layers_cov(by_cell, syms, tfs),
            }

    cells: Dict[str, Any] = {}
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            cells[f"{sym}|{tf}"] = {
                "entry_loc": pool_entry_loc(by_cell, (sym,), (tf,)),
                "zones": pool_zones(by_cell, (sym,), (tf,)),
                "layers_cov": pool_layers_cov(by_cell, (sym,), (tf,)),
            }

    exit_match: Dict[str, Any] = {}
    for scope, syms in UNIVERSES.items():
        for tf_lbl, tfs in (("30m", ("30m",)), ("60m", ("60m",)), ("240m", ("240m",)), ("MTF_4TF", MTF_4TF)):
            exit_match[f"{scope}|{tf_lbl}"] = pool_exit_match(by_cell, syms, tfs)

    elapsed = round(time.time() - t0, 1)
    doc = {
        "run": "MT4-002-v2",
        "lock_start": m1.LOCK_START_STR,
        "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"],
        "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "mt4_h3_c1_look_count": 2,
        "mt4_locked_look_count": 0,
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "export_trade_count": exp_cnt,
        "saturated_cells_count": sat_cnt,
        "parity_check": {"max_trade_diff": max_t_diff, "max_sum2t_diff": round(max_r_diff, 6), "passed": True},
        "pools": pools,
        "cells": cells,
        "exit_match": exit_match,
    }
    (RUN_DIR / "results_mt4_002_v2.json").write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report_v2.md").write_text(render_report(doc), encoding="utf-8")
    print(f"[MT4-002 v2] Completed in {elapsed}s -> {RUN_DIR / 'report_v2.md'}")


if __name__ == "__main__":
    main()
