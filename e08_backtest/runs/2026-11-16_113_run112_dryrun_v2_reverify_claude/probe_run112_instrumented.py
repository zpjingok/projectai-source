#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 112: D-61 Zero-PnL Trade-Count & Independent Event Dry-Run v2 (`Val_Look_Count = 0`).

Fixes all 5 issues identified in Claude's review of Run 111
(`claude_session_logs/2026-11-16_run111-dryrun-review.md`) and aligns with `BACKTEST_PLAN_D61.md` (v2.0):
  1. Rewrites physical wave event deduplication (`assign_physical_event_ids`):
     - Each signal i gets a strictly time-based footprint `[close_ts(J_i), close_ts(min(J_i + H, n - 1))]`
       using ONLY its own timeframe's bar timestamps (H = 20 primary, H = 48 sensitivity).
     - Returns per-signal `event_id`s (for cSE clustering and >= 30 event check) and event counts
       under both non-chaining anchor mode (`H20_anchor`, `H48_anchor`) and interval-union mode (`H20_union`, `H48_union`),
       plus ISO calendar-week block counts (`calendar_weeks`).
     - Includes synthetic unit tests verifying that a `1d` signal never permanently widens subsequent `3m`/`120m` windows
       and that anchor mode prevents 30-day chaining.
  2. Separates `E4_V2_WithKBar` cooldown completely from `E2_V2_Main` cooldown (so an `E2` fire without `M6` at bar j
     never locks out `E4` at bars j+1..j+4).
  3. Replaces the first-40 truncation check with a stratified random sample (`seed = 20261116`) of 200 points
     (100 positive signals + 100 negative non-signals across symbols, timeframes, directions, and 4 variants
     `E5b_H25_WithM6`, `E2_V2_Main`, `E3_V2_WithM2`, `E4_V2_WithKBar` + Layer-② `score_s_background`),
     tampering all bars `t > J` to extreme values (`10x` / `0.1x`) and asserting 0 differences, plus a 200-point
     intentional `+1 bar` lookahead probe asserting 200/200 caught.
  4. Fixes `s60m` / `s120m` closing timestamps to `time + 900` (`build_software_cut_bars` sets `time` to the
     open timestamp of the last `15m` sub-bar).
  5. Asserts `sha256[:12]` of all 20 dependency files at startup and records them in `results.json`.
"""
from __future__ import annotations

import copy
import datetime as dt
import hashlib
import importlib.util
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
R102_DIR = ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"

EXPECTED_DEP_HASHES: Dict[str, str] = {
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md": "f0c770e6f725",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_curve_detector_v2_frozen.py": "cc1851520002",
    "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity/s_curve_detector_v2_1_h25.py": "8b802317b89e",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_background_scorer_v2_frozen.py": "3263db65d77c",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_fan_relay_v2_frozen.py": "0fc81bdda547",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_m6_goodk_v22_no_step5_6.py": "43066c7fb7d2",
    "e08_backtest/runs/2026-11-15_108_kbar_v22_step_ablation_claude/m6_goodk_v2.2_no_step5_6.json": "d751bef5e2ec",
    "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity/s_kbar_recognizers_v2_final_frozen.py": "d35d7df6fd17",
    "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py": "c1a9ef2dd6ce",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/make_round7.py": "fc592deba42e",
    "research-ui/data_adapter.py": "1b85ea9b8d16",
    "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json": "5007268568fb",
    "e08_backtest/core_v1/__init__.py": "6841054e96d5",
    "e08_backtest/core_v1/baselines.py": "f093621b6096",
    "e08_backtest/core_v1/data.py": "c94209a73d19",
    "e08_backtest/core_v1/features.py": "cfed0c0662be",
    "e08_backtest/core_v1/portfolio.py": "2a36cfa7fdba",
    "e08_backtest/core_v1/report.py": "73a71a2cdda8",
    "e08_backtest/core_v1/sim.py": "3f14436bfb27",
    "e08_backtest/core_v1/timeline.py": "10ebfef0647d",
}


def verify_all_dependency_hashes() -> Dict[str, str]:
    verified: Dict[str, str] = {}
    for rel_path, expected_sha in EXPECTED_DEP_HASHES.items():
        full_p = ROOT / rel_path
        assert full_p.exists(), f"Missing dependency file: {full_p}"
        actual_sha = hashlib.sha256(full_p.read_bytes()).hexdigest()[:12]
        assert actual_sha == expected_sha, (
            f"Dependency hash mismatch for {rel_path}: expected {expected_sha}, got {actual_sha}"
        )
        verified[rel_path] = actual_sha
    return verified


sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R93_DIR))
sys.path.insert(0, str(R99_DIR))
sys.path.insert(0, str(R102_DIR))

spec87 = importlib.util.spec_from_file_location(
    "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
)
assert spec87 is not None and spec87.loader is not None
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)
core = r87.core

from make_round7 import build_software_cut_bars
from s_background_scorer_v2_frozen import BG_MAS, score_s_background
from s_curve_detector_v2_frozen import check_s_trend_signal, score_s_trend_signal
from s_m6_goodk_v22_no_step5_6 import (
    check_m6_goodk_v22_no_step5_6,
    check_m6_multi_entry_k,
    check_m6_single_entry_k,
    kbar_frozen,
)
from s_curve_detector_v2_1_h25 import (
    FIXED3_PAIRS,
    H25_FIVE_PAIRS,
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)

# Pinned timestamps (UTC-encoded Beijing wall clock, matching r87.load_series convention)
CUTOFF_TS = int(dt.datetime(2026, 11, 10, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
SPLIT_2025_TS = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())

ALL_TFS = ("3m", "5m", "10m", "15m", "30m", "s60m", "60m", "s120m", "120m", "240m", "1d")
NATIVE_LOAD_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
SMALL_TFS = {"3m", "5m", "10m", "15m"}
MID_TFS = {"30m", "s60m", "60m", "s120m", "120m"}
BIG_TFS = {"240m", "1d"}

# Fix #4: build_software_cut_bars sets `time` to the open timestamp of the LAST 15m sub-bar in the group,
# so the true closing timestamp of s60m and s120m is `time + 900` (+15 minutes).
TF_CLOSE_OFFSET = {
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "s60m": 900,
    "60m": 3600,
    "s120m": 900,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

# Nominal bar duration in seconds (used only when extrapolating footprint past the end of series `j + H >= n` or in synthetic tests)
TF_BAR_SEC = {
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "s60m": 3600,
    "60m": 3600,
    "s120m": 7200,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

SEEN_HEAVY_6 = {"DCE.p", "CZCE.SA", "CZCE.OI", "GFEX.lc", "SHFE.ru", "CFFEX.IM"}


def is_seen_heavy(root: str) -> bool:
    return root in SEEN_HEAVY_6


def scan_pair_simple5_scale_diff(
    ch: Dict[str, Any],
    f: int,
    s: int,
    side: int,
    k_contract: float = 0.60,
    p_base: float = 0.65,
) -> Dict[str, np.ndarray]:
    """Single-variable variant E5c: scale bulge peak threshold by sqrt((s - f) / 10.0) instead of sqrt(s / 10.0)."""
    p_base_eff = p_base * float(np.sqrt(max(1.0, float(s - f)) / float(s)))
    return scan_pair_simple5(
        ch, f, s, side, scale_mode="sqrt_s", win_mode="scaled_f", k_contract=k_contract, p_base=p_base_eff
    )


def assign_physical_event_ids(
    footprints: List[Tuple[str, int, int, int]],
    chain_union: bool = False,
) -> Tuple[List[int], int]:
    """
    Assign a physical wave `event_id` to each signal using purely time-based bar footprints:
      - `footprints`: list of `(sym, side, start_ts, end_ts)` where `start_ts = close_ts(J)` and
        `end_ts = close_ts(min(J + H, n - 1))` on the signal's own timeframe.
      - Signals on the same `(sym, side)` are sorted by `(start_ts, -end_ts)` so that if a slower
        timeframe and a faster timeframe trigger at the exact same timestamp, the wider footprint
        anchors the event.
      - When `chain_union=False` (default anchor mode): a new event starts when `start_ts > anchor_end`,
        and `anchor_end` is fixed to the opening signal of the event (preventing 30-day daisy-chaining
        when a signal fires every few hours).
      - When `chain_union=True` (interval-union mode): `cur_end = max(cur_end, end_ts)` merges any
        transitively overlapping intervals.
      - Returns `(event_ids, num_events)` where `len(event_ids) == len(footprints)`.
    """
    if not footprints:
        return [], 0
    by_key: Dict[Tuple[str, int], List[Tuple[int, int, int]]] = defaultdict(list)
    for idx, (sym, side, s_ts, e_ts) in enumerate(footprints):
        by_key[(sym, side)].append((int(s_ts), int(e_ts), idx))

    event_ids = [-1] * len(footprints)
    next_ev_id = 0
    for key in sorted(by_key.keys()):
        lst = by_key[key]
        # Sort by start_ts ascending, and for ties by end_ts descending
        lst.sort(key=lambda x: (x[0], -x[1], x[2]))
        cur_end = -1
        cur_id = -1
        for s_ts, e_ts, orig_idx in lst:
            if cur_id < 0 or s_ts > cur_end:
                cur_id = next_ev_id
                next_ev_id += 1
                cur_end = e_ts
            else:
                if chain_union:
                    cur_end = max(cur_end, e_ts)
            event_ids[orig_idx] = cur_id
    return event_ids, next_ev_id


def count_calendar_weeks(sigs: List[Dict[str, Any]]) -> int:
    """Count distinct ISO calendar weeks across all symbols combined (for weekly block bootstrap)."""
    if not sigs:
        return 0
    weeks = set()
    for s in sigs:
        d = dt.datetime.fromtimestamp(int(s["close_ts"]), tz=dt.timezone.utc)
        iso_y, iso_w, _ = d.isocalendar()
        weeks.add((iso_y, iso_w))
    return len(weeks)


def run_dedup_unit_tests() -> Dict[str, Any]:
    """
    Unit tests for `assign_physical_event_ids` covering all synthetic cases from Claude's review:
      1. 60 `3m` signals spaced 2 days apart -> 60 events.
      2a. 1 `1d` signal placed before (day -25) + 60 `3m` signals spaced 2 days apart -> 61 events.
      2b. 1 `1d` signal at day 0 (H=20d footprint) + 60 `3m` signals at day 0, 2, ..., 118 -> 50 events
          (never collapses to 1 as in Run 111's un-reset `last_tf_sec` bug).
      3. 1 `1d` signal at day 0 (H=20d footprint) + 50 `120m` signals at day 0, 2, ..., 98 -> 40 events
          (never collapses to 1).
      4. Chaining test: 144 `60m` signals every 5 hours for 30 days (each with H=20h footprint) ->
          anchor mode (`chain_union=False`) gives 29 events (does NOT chain into 1 giant 30-day event).
    """
    H = 20
    # Case 1: 60 3m signals, 1 every 2 days
    c1 = [("DCE.p", 1, i * 2 * 86400, i * 2 * 86400 + H * TF_BAR_SEC["3m"]) for i in range(60)]
    ids1_a, n1_a = assign_physical_event_ids(c1, chain_union=False)
    ids1_u, n1_u = assign_physical_event_ids(c1, chain_union=True)
    assert n1_a == 60 and n1_u == 60 and len(set(ids1_a)) == 60

    # Case 2a: 1 1d signal at day -25 (footprint [-25d, -5d]) + 60 3m signals at day 0..118d
    c2a = [("DCE.p", 1, -25 * 86400, -5 * 86400)] + c1
    _, n2a_a = assign_physical_event_ids(c2a, chain_union=False)
    _, n2a_u = assign_physical_event_ids(c2a, chain_union=True)
    assert n2a_a == 61 and n2a_u == 61

    # Case 2b: 1 1d signal at day 0 (footprint [0, 20d]) + 60 3m signals at day 0, 2d, ..., 118d
    c2b = [("DCE.p", 1, 0, H * TF_BAR_SEC["1d"])] + c1
    _, n2b_a = assign_physical_event_ids(c2b, chain_union=False)
    _, n2b_u = assign_physical_event_ids(c2b, chain_union=True)
    assert n2b_a == 50 and n2b_u == 50  # First 11 3m signals (days 0..20) overlap [0, 20d], remaining 49 are independent

    # Case 3: 1 1d signal at day 0 (footprint [0, 20d]) + 50 120m signals at day 0, 2d, ..., 98d
    c3 = [("DCE.p", 1, 0, H * TF_BAR_SEC["1d"])] + [
        ("DCE.p", 1, i * 2 * 86400, i * 2 * 86400 + H * TF_BAR_SEC["120m"]) for i in range(50)
    ]
    _, n3_a = assign_physical_event_ids(c3, chain_union=False)
    _, n3_u = assign_physical_event_ids(c3, chain_union=True)
    assert n3_a == 40 and n3_u == 40  # First 11 120m signals (days 0..20) overlap [0, 20d], remaining 39 are independent

    # Case 4: 144 60m signals every 5h for 30 days
    c4 = [("DCE.p", 1, i * 5 * 3600, i * 5 * 3600 + H * TF_BAR_SEC["60m"]) for i in range(144)]
    _, n4_a = assign_physical_event_ids(c4, chain_union=False)
    _, n4_u = assign_physical_event_ids(c4, chain_union=True)
    assert n4_a == 29 and n4_u == 1

    return {
        "all_passed": True,
        "case1_60x3m_every_2d": {"anchor": n1_a, "union": n1_u, "expected": 60},
        "case2a_1d_before_plus_60x3m": {"anchor": n2a_a, "union": n2a_u, "expected": 61},
        "case2b_1d_at0_plus_60x3m": {"anchor": n2b_a, "union": n2b_u, "expected": 50},
        "case3_1d_at0_plus_50x120m": {"anchor": n3_a, "union": n3_u, "expected": 40},
        "case4_30d_every5h_60m_chain_test": {"anchor": n4_a, "union": n4_u, "expected_anchor": 29},
    }


def eval_single_point_for_tamper_check(
    bars_list: List[Dict[str, Any]],
    all_mas: set,
    j_idx: int,
    side: int,
    vname: str,
) -> Dict[str, Any]:
    """
    Evaluate a single point `(j_idx, side, vname)` from scratch on `bars_list`
    (used for the 200-point extreme tamper check).
    Returns `{"fired": bool, "pair": str, "bg_layers": int}`.
    """
    ch = prepare_chart_arrays(bars_list)
    kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])

    if vname == "E5b_H25_WithM6":
        scans = {
            p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f")
            for p in H25_FIVE_PAIRS
        }
        mask = select_shallowest_uncrossed_fires(scans, H25_FIVE_PAIRS)
        m6_j = bool(check_m6_goodk_v22_no_step5_6(kser, j_idx, side)["passed"])
        m6_jm1 = bool(check_m6_goodk_v22_no_step5_6(kser, j_idx - 1, side)["passed"])
        fired = bool(mask[j_idx] and (m6_j or m6_jm1))
        if not fired:
            return {"fired": False, "pair": "", "bg_layers": 0}
        fired_p = next((p for p in H25_FIVE_PAIRS if scans[p]["fire"][j_idx]), H25_FIVE_PAIRS[0])
        tc_i = int(scans[fired_p]["tc_idx"][j_idx])
        pk_i = int(scans[fired_p]["pk_idx"][j_idx])
        tr_i = int(scans[fired_p]["tr_idx"][j_idx])
        bg_l = 1
        if tc_i >= 0 and pk_i > tc_i and j_idx > pk_i:
            bg_res = score_s_background(
                kser, j_idx, fired_p[0], fired_p[1], side, tc_i, pk_i, tr_i, atr_arr=ch["atr_eff"]
            )
            bg_l = int(bg_res.get("layers", 1))
        return {"fired": True, "pair": f"{fired_p[0]}/{fired_p[1]}", "bg_layers": bg_l}

    ser_obj = r87.build_series(bars_list, all_mas)
    if vname in ("E2_V2_Main", "E4_V2_WithKBar"):
        if vname == "E4_V2_WithKBar":
            m6_j = bool(check_m6_goodk_v22_no_step5_6(kser, j_idx, side)["passed"])
            m6_jm1 = bool(check_m6_goodk_v22_no_step5_6(kser, j_idx - 1, side)["passed"])
            if not (m6_j or m6_jm1):
                return {"fired": False, "pair": "", "bg_layers": 0}
        for (f, s_p) in FIXED3_PAIRS:
            pv = r87.PairView(ser_obj, f, s_p, side)
            if float(pv.g[j_idx]) <= 0.0:
                continue
            ev_int, _ = check_s_trend_signal(ser_obj, pv, j_idx, f, s_p, side, mode="either", ruler="intrinsic")
            if ev_int is not None:
                bg_res = score_s_background(
                    ser_obj, j_idx, f, s_p, side, ev_int["tc"], ev_int["t_peak"], ev_int["t_trough"], atr_arr=pv.A
                )
                return {"fired": True, "pair": f"{f}/{s_p}", "bg_layers": int(bg_res.get("layers", 1))}
        return {"fired": False, "pair": "", "bg_layers": 0}

    if vname == "E3_V2_WithM2":
        for (f, s_p) in FIXED3_PAIRS:
            pv = r87.PairView(ser_obj, f, s_p, side)
            if float(pv.g[j_idx]) <= 0.0:
                continue
            ev_m2, _ = check_s_trend_signal(ser_obj, pv, j_idx, f, s_p, side, mode="any_with_m2", ruler="intrinsic")
            if ev_m2 is not None:
                bg_res = score_s_background(
                    ser_obj, j_idx, f, s_p, side, ev_m2["tc"], ev_m2["t_peak"], ev_m2["t_trough"], atr_arr=pv.A
                )
                return {"fired": True, "pair": f"{f}/{s_p}", "bg_layers": int(bg_res.get("layers", 1))}
        return {"fired": False, "pair": "", "bg_layers": 0}

    raise ValueError(f"Unknown variant for tamper check: {vname}")


def eval_deliberate_1bar_lookahead_probe(
    bars_list: List[Dict[str, Any]],
    j_idx: int,
    side: int,
) -> bool:
    """
    Deliberately buggy lookahead probe that peeks 1 bar into the future (`j_idx + 1`):
    returns True iff `side * (close[j_idx + 1] - close[j_idx]) > 0`.
    When bars `t > j_idx` are tampered in the opposite direction, this probe MUST flip!
    """
    c_now = float(bars_list[j_idx]["close"])
    c_nxt = float(bars_list[j_idx + 1]["close"])
    return bool(side * (c_nxt - c_now) > 0.0)


def main() -> None:
    t0 = time.time()
    verified_hashes = verify_all_dependency_hashes()
    dedup_test_res = run_dedup_unit_tests()
    PROBE_MODULES = {m: getattr(sys.modules.get(m), '__file__', None) for m in (
        'make_round7', 's_background_scorer_v2_frozen', 's_curve_detector_v2_frozen',
        's_m6_goodk_v22_no_step5_6', 's_curve_detector_v2_1_h25', 's_kbar_recognizers_v2_final_frozen', 'r87')}
    PROBE_MODULES['kbar_frozen_obj'] = getattr(kbar_frozen, '__file__', None)
    PROBE_MODULES['r87_core'] = getattr(core, '__file__', None)
    PROBE_TAMPER = []

    variants = [
        "E0_Simple5",
        "E1_SoftScore",
        "E2_V2_Main",
        "E2_V2_Main_Pixel",
        "E3_V2_WithM2",
        "E4_V2_WithKBar",
        "E5a_H25_Base",
        "E5b_H25_WithM6",
        "E5c_H25_ScaleDiff",
    ]

    signals_by_var: Dict[str, List[Dict[str, Any]]] = {v: [] for v in variants}

    idea20_stats = {
        "total_with_trend_bars": 0,
        "shaved_long_upper_wick_bars": 0,
        "with_ma10_down_arc": 0,
        "with_ext10_ge_15atr": 0,
        "with_either_danger_ctx": 0,
    }
    idea21_stats = {
        "total_trend_bars": 0,
        "speed_inv_and_pinch35_hang510": 0,
        "h25_35_raw_fires": 0,
        "h25_35_blocked_by_hang510": 0,
    }

    # Store cutoff-filtered series for the stratified 200-point tamper check
    series_bars_store: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    # Stratified candidate pools for tamper check: key = vname, value = list of (root, tf_name, side, j_idx, expected_dict)
    pos_candidates_by_var: Dict[str, List[Tuple[str, str, int, int, Dict[str, Any]]]] = defaultdict(list)
    neg_candidates_by_var: Dict[str, List[Tuple[str, str, int, int, Dict[str, Any]]]] = defaultdict(list)

    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}
    rng_neg = np.random.default_rng(20261116)

    for u_item in core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        sym = f"KQ.i@{root}" if root != "SSE.000852" else "SSE.000852"
        cid = f"tianqin:{sym}"

        tf_series_list: List[Tuple[str, Dict[str, Any]]] = []
        for tf in NATIVE_LOAD_TFS:
            ser = r87.load_series(cid, tf, all_mas)
            if ser is not None:
                tf_series_list.append((tf, ser))
            if tf == "15m" and ser is not None:
                b15 = ser["prep"]["_bars"]
                for stf, grp in (("s60m", 4), ("s120m", 8)):
                    sbars = build_software_cut_bars(b15, grp)
                    if len(sbars) >= 120:
                        tf_series_list.append((stf, r87.build_series(sbars, all_mas)))

        for tf_name, ser in tf_series_list:
            bars_raw = ser["prep"]["_bars"]
            times_open = ser["times"]
            close_off = TF_CLOSE_OFFSET[tf_name]
            step_sec = TF_BAR_SEC[tf_name]

            # Filter strictly by close_ts <= CUTOFF_TS (zero lookahead past cutoff)
            valid_bar_mask = [(int(t) + close_off) <= CUTOFF_TS for t in times_open]
            bars_cut = [b for b, ok in zip(bars_raw, valid_bar_mask) if ok]
            if len(bars_cut) < 80:
                continue

            series_bars_store[(root, tf_name)] = bars_cut
            ser_cut = r87.build_series(bars_cut, all_mas)
            n = ser_cut["n"]
            times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)

            def get_fp_end(j_idx: int, horizon_bars: int) -> int:
                target_idx = j_idx + horizon_bars
                if target_idx < n:
                    return int(times_c[target_idx])
                return int(times_c[-1]) + (target_idx - (n - 1)) * step_sec

            ch = prepare_chart_arrays(bars_cut)
            kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
            kser["M"] = dict(ch["ma"])

            # Precompute M6 (`v2.2_no_step5_6`) for all bars in both directions
            m6_cache: Dict[int, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
            for side in (1, -1):
                s_pass = np.zeros(n, dtype=bool)
                m_pass = np.zeros(n, dtype=bool)
                for j in range(35, n):
                    rs = check_m6_single_entry_k(kser, j, side, return_features_on_fail=False)
                    rm = check_m6_multi_entry_k(kser, j, side, box_len=4, return_features_on_fail=False)
                    s_pass[j] = bool(rs["passed"])
                    m_pass[j] = bool(rm["passed"])
                m6_cache[side] = (s_pass | m_pass, s_pass, m_pass & (~s_pass))

            pvs: Dict[Tuple[int, int, int], Any] = {}
            for (f, s_p) in FIXED3_PAIRS:
                for side in (1, -1):
                    pvs[(f, s_p, side)] = r87.PairView(ser_cut, f, s_p, side)

            # Idea #20 & #21 descriptive scan
            o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
            m3, m5, m10 = ch["ma"][3], ch["ma"][5], ch["ma"][10]
            for side in (1, -1):
                sc35 = scan_pair_simple5(ch, 3, 5, side, scale_mode="sqrt_s", win_mode="scaled_f")
                for j in range(65, n):
                    at = float(at_a[j]) if np.isfinite(at_a[j]) and at_a[j] > 0 else 1.0
                    body = side * (c_a[j] - o_a[j])
                    rng = max(float(h_a[j] - l_a[j]), 1e-9)
                    if body > 0:
                        idea20_stats["total_with_trend_bars"] += 1
                        r1 = ((min(o_a[j], c_a[j]) - l_a[j]) if side == 1 else (h_a[j] - max(o_a[j], c_a[j]))) / rng
                        r4 = ((h_a[j] - max(o_a[j], c_a[j])) if side == 1 else (min(o_a[j], c_a[j]) - l_a[j])) / rng
                        if r1 <= 0.10 and r4 >= 0.35:
                            idea20_stats["shaved_long_upper_wick_bars"] += 1
                            v10_now = side * (m10[j] - m10[j - 1]) / at
                            v10_prv = side * (m10[j - 1] - m10[j - 2]) / at
                            dv10 = v10_now - v10_prv
                            ext10 = side * (c_a[j] - m10[j]) / at
                            c_arc = bool(v10_now <= 0.0 and dv10 <= 0.0)
                            c_ext = bool(ext10 >= 1.50)
                            if c_arc:
                                idea20_stats["with_ma10_down_arc"] += 1
                            if c_ext:
                                idea20_stats["with_ext10_ge_15atr"] += 1
                            if c_arc or c_ext:
                                idea20_stats["with_either_danger_ctx"] += 1

                    g35 = side * (m3[j] - m5[j]) / at
                    g510 = side * (m5[j] - m10[j]) / at
                    v3 = side * (m3[j] - m3[j - 1]) / at
                    v3_prv = side * (m3[j - 1] - m3[j - 2]) / at
                    v5 = side * (m5[j] - m5[j - 1]) / at
                    v10 = side * (m10[j] - m10[j - 1]) / at
                    if g510 > 0 and v10 > 0:
                        idea21_stats["total_trend_bars"] += 1
                        if (0.0 <= v3 < v5 < v10) and (v3 - v3_prv < 0.0) and (0.0 <= g35 <= 0.25) and (g510 >= 1.10):
                            idea21_stats["speed_inv_and_pinch35_hang510"] += 1
                    if sc35["fire"][j]:
                        idea21_stats["h25_35_raw_fires"] += 1
                        if g510 >= 1.00:
                            idea21_stats["h25_35_blocked_by_hang510"] += 1

            # Scan Group A Entry Variants per side
            for side in (1, -1):
                m6_any, m6_single, m6_multi_only = m6_cache[side]

                scans_sqrt_fixed3 = {
                    p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="fixed")
                    for p in FIXED3_PAIRS
                }
                scans_h25_5p = {
                    p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f")
                    for p in H25_FIVE_PAIRS
                }
                scans_h25_diff = {
                    p: scan_pair_simple5_scale_diff(ch, p[0], p[1], side)
                    for p in H25_FIVE_PAIRS
                }

                e0_mask = select_shallowest_uncrossed_fires(scans_sqrt_fixed3, FIXED3_PAIRS)
                e5a_mask = select_shallowest_uncrossed_fires(scans_h25_5p, H25_FIVE_PAIRS)
                e5c_base_mask = select_shallowest_uncrossed_fires(scans_h25_diff, H25_FIVE_PAIRS)

                def record_from_mask(
                    vname: str,
                    mask: np.ndarray,
                    scans_dict: Dict[Tuple[int, int], Dict[str, np.ndarray]],
                    pairs_seq: Tuple[Tuple[int, int], ...],
                    require_m6: bool = False,
                    with_bg: bool = False,
                ) -> None:
                    last_j = -999
                    for j in range(65, n):
                        has_m6 = bool(m6_any[j] or m6_any[j - 1])
                        raw_pass = bool(mask[j] and (has_m6 if require_m6 else True))
                        if vname == "E5b_H25_WithM6" and 75 <= j < n - 5:
                            if raw_pass:
                                fired_p_tmp = next((p for p in pairs_seq if scans_dict[p]["fire"][j]), pairs_seq[0])
                                tc_i = int(scans_dict[fired_p_tmp]["tc_idx"][j])
                                pk_i = int(scans_dict[fired_p_tmp]["pk_idx"][j])
                                tr_i = int(scans_dict[fired_p_tmp]["tr_idx"][j])
                                bg_l_tmp = 1
                                if tc_i >= 0 and pk_i > tc_i and j > pk_i:
                                    bg_res_tmp = score_s_background(
                                        kser, j, fired_p_tmp[0], fired_p_tmp[1], side, tc_i, pk_i, tr_i, atr_arr=ch["atr_eff"]
                                    )
                                    bg_l_tmp = int(bg_res_tmp.get("layers", 1))
                                pos_candidates_by_var[vname].append(
                                    (root, tf_name, side, int(j), {"fired": True, "pair": f"{fired_p_tmp[0]}/{fired_p_tmp[1]}", "bg_layers": bg_l_tmp})
                                )
                            elif rng_neg.random() < 0.002:
                                neg_candidates_by_var[vname].append(
                                    (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                )
                        if not raw_pass:
                            continue
                        if j - last_j < 5:
                            continue
                        last_j = j
                        fired_p = next((p for p in pairs_seq if scans_dict[p]["fire"][j]), pairs_seq[0])
                        bg_l = 1
                        if with_bg:
                            tc_i = int(scans_dict[fired_p]["tc_idx"][j])
                            pk_i = int(scans_dict[fired_p]["pk_idx"][j])
                            tr_i = int(scans_dict[fired_p]["tr_idx"][j])
                            if tc_i >= 0 and pk_i > tc_i and j > pk_i:
                                bg_res = score_s_background(
                                    kser, j, fired_p[0], fired_p[1], side, tc_i, pk_i, tr_i, atr_arr=ch["atr_eff"]
                                )
                                bg_l = int(bg_res.get("layers", 1))
                        is_s = bool(m6_single[j] or m6_single[j - 1])
                        is_mo = bool((not is_s) and (m6_multi_only[j] or m6_multi_only[j - 1]))
                        signals_by_var[vname].append({
                            "sym": root,
                            "tf": tf_name,
                            "side": side,
                            "j": int(j),
                            "close_ts": int(times_c[j]),
                            "fp20_end_ts": get_fp_end(j, 20),
                            "fp48_end_ts": get_fp_end(j, 48),
                            "pair": f"{fired_p[0]}/{fired_p[1]}",
                            "bg_layers": bg_l,
                            "is_single": is_s,
                            "is_multi_only": is_mo,
                        })

                record_from_mask("E0_Simple5", e0_mask, scans_sqrt_fixed3, FIXED3_PAIRS, require_m6=False)
                record_from_mask("E5a_H25_Base", e5a_mask, scans_h25_5p, H25_FIVE_PAIRS, require_m6=False)
                record_from_mask("E5b_H25_WithM6", e5a_mask, scans_h25_5p, H25_FIVE_PAIRS, require_m6=True, with_bg=True)
                record_from_mask("E5c_H25_ScaleDiff", e5c_base_mask, scans_h25_diff, H25_FIVE_PAIRS, require_m6=True)

                # 2. Frozen v2 detector variants — Fix #2: E4_V2_WithKBar has its own completely independent cooldown!
                last_j_map = {
                    k: -999
                    for k in ("E1_SoftScore", "E2_V2_Main", "E2_V2_Main_Pixel", "E3_V2_WithM2", "E4_V2_WithKBar")
                }
                for j in range(65, n):
                    any_pos = any(float(pvs[(f, s_p, side)].g[j]) > 0.0 for (f, s_p) in FIXED3_PAIRS)
                    if not any_pos:
                        if 75 <= j < n - 5 and rng_neg.random() < 0.0005:
                            for vn in ("E2_V2_Main", "E3_V2_WithM2", "E4_V2_WithKBar"):
                                neg_candidates_by_var[vn].append(
                                    (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                )
                        continue

                    has_m6_bar = bool(m6_any[j] or m6_any[j - 1])
                    need_e2_eval = (j - last_j_map["E2_V2_Main"] >= 5) or (
                        has_m6_bar and (j - last_j_map["E4_V2_WithKBar"] >= 5)
                    )
                    if need_e2_eval:
                        matched_e2 = None
                        for (f, s_p) in FIXED3_PAIRS:
                            pv = pvs[(f, s_p, side)]
                            if float(pv.g[j]) <= 0.0:
                                continue
                            ev_int, _ = check_s_trend_signal(
                                ser_cut, pv, j, f, s_p, side, mode="either", ruler="intrinsic"
                            )
                            if ev_int is not None:
                                bg_res = score_s_background(
                                    ser_cut,
                                    j,
                                    f,
                                    s_p,
                                    side,
                                    ev_int["tc"],
                                    ev_int["t_peak"],
                                    ev_int["t_trough"],
                                    atr_arr=pv.A,
                                )
                                matched_e2 = (f, s_p, int(bg_res.get("layers", 1)))
                                break

                        if matched_e2 is not None:
                            f_m, s_m, bg_m = matched_e2
                            if 75 <= j < n - 5:
                                pos_candidates_by_var["E2_V2_Main"].append(
                                    (root, tf_name, side, int(j), {"fired": True, "pair": f"{f_m}/{s_m}", "bg_layers": bg_m})
                                )
                                if has_m6_bar:
                                    pos_candidates_by_var["E4_V2_WithKBar"].append(
                                        (root, tf_name, side, int(j), {"fired": True, "pair": f"{f_m}/{s_m}", "bg_layers": bg_m})
                                    )
                            # Record E2_V2_Main under its own cooldown
                            if j - last_j_map["E2_V2_Main"] >= 5:
                                last_j_map["E2_V2_Main"] = j
                                signals_by_var["E2_V2_Main"].append({
                                    "sym": root,
                                    "tf": tf_name,
                                    "side": side,
                                    "j": int(j),
                                    "close_ts": int(times_c[j]),
                                    "fp20_end_ts": get_fp_end(j, 20),
                                    "fp48_end_ts": get_fp_end(j, 48),
                                    "pair": f"{f_m}/{s_m}",
                                    "bg_layers": bg_m,
                                })
                            # Record E4_V2_WithKBar under its OWN independent cooldown
                            if has_m6_bar and (j - last_j_map["E4_V2_WithKBar"] >= 5):
                                last_j_map["E4_V2_WithKBar"] = j
                                is_s = bool(m6_single[j] or m6_single[j - 1])
                                is_mo = bool((not is_s) and (m6_multi_only[j] or m6_multi_only[j - 1]))
                                signals_by_var["E4_V2_WithKBar"].append({
                                    "sym": root,
                                    "tf": tf_name,
                                    "side": side,
                                    "j": int(j),
                                    "close_ts": int(times_c[j]),
                                    "fp20_end_ts": get_fp_end(j, 20),
                                    "fp48_end_ts": get_fp_end(j, 48),
                                    "pair": f"{f_m}/{s_m}",
                                    "bg_layers": bg_m,
                                    "is_single": is_s,
                                    "is_multi_only": is_mo,
                                })
                        elif 75 <= j < n - 5 and rng_neg.random() < 0.001:
                            neg_candidates_by_var["E2_V2_Main"].append(
                                (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                            )
                            if has_m6_bar:
                                neg_candidates_by_var["E4_V2_WithKBar"].append(
                                    (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                )

                    # E2_V2_Main_Pixel
                    if j - last_j_map["E2_V2_Main_Pixel"] >= 5:
                        for (f, s_p) in FIXED3_PAIRS:
                            pv = pvs[(f, s_p, side)]
                            if float(pv.g[j]) <= 0.0:
                                continue
                            ev_px, _ = check_s_trend_signal(ser_cut, pv, j, f, s_p, side, mode="either", ruler="pixel")
                            if ev_px is not None:
                                last_j_map["E2_V2_Main_Pixel"] = j
                                signals_by_var["E2_V2_Main_Pixel"].append({
                                    "sym": root,
                                    "tf": tf_name,
                                    "side": side,
                                    "j": int(j),
                                    "close_ts": int(times_c[j]),
                                    "fp20_end_ts": get_fp_end(j, 20),
                                    "fp48_end_ts": get_fp_end(j, 48),
                                    "pair": f"{f}/{s_p}",
                                })
                                break

                    # E3_V2_WithM2 (intrinsic)
                    if j - last_j_map["E3_V2_WithM2"] >= 5:
                        matched_e3 = False
                        for (f, s_p) in FIXED3_PAIRS:
                            pv = pvs[(f, s_p, side)]
                            if float(pv.g[j]) <= 0.0:
                                continue
                            ev_m2, _ = check_s_trend_signal(
                                ser_cut, pv, j, f, s_p, side, mode="any_with_m2", ruler="intrinsic"
                            )
                            if ev_m2 is not None:
                                matched_e3 = True
                                last_j_map["E3_V2_WithM2"] = j
                                bg_res3 = score_s_background(
                                    ser_cut,
                                    j,
                                    f,
                                    s_p,
                                    side,
                                    ev_m2["tc"],
                                    ev_m2["t_peak"],
                                    ev_m2["t_trough"],
                                    atr_arr=pv.A,
                                )
                                bg_l3 = int(bg_res3.get("layers", 1))
                                signals_by_var["E3_V2_WithM2"].append({
                                    "sym": root,
                                    "tf": tf_name,
                                    "side": side,
                                    "j": int(j),
                                    "close_ts": int(times_c[j]),
                                    "fp20_end_ts": get_fp_end(j, 20),
                                    "fp48_end_ts": get_fp_end(j, 48),
                                    "pair": f"{f}/{s_p}",
                                    "bg_layers": bg_l3,
                                })
                                if 75 <= j < n - 5:
                                    pos_candidates_by_var["E3_V2_WithM2"].append(
                                        (root, tf_name, side, int(j), {"fired": True, "pair": f"{f}/{s_p}", "bg_layers": bg_l3})
                                    )
                                break
                        if (not matched_e3) and 75 <= j < n - 5 and rng_neg.random() < 0.001:
                            neg_candidates_by_var["E3_V2_WithM2"].append(
                                (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                            )

                    # E1_SoftScore (intrinsic)
                    if j - last_j_map["E1_SoftScore"] >= 5:
                        for (f, s_p) in FIXED3_PAIRS:
                            pv = pvs[(f, s_p, side)]
                            if float(pv.g[j]) <= 0.0 or float(pv.vs[j]) <= 0.0:
                                continue
                            sc_res, _ = score_s_trend_signal(ser_cut, pv, j, f, s_p, side)
                            if sc_res is not None and sc_res["morph_score"] >= 0.55 and sc_res["entry_score"] >= 0.50:
                                last_j_map["E1_SoftScore"] = j
                                signals_by_var["E1_SoftScore"].append({
                                    "sym": root,
                                    "tf": tf_name,
                                    "side": side,
                                    "j": int(j),
                                    "close_ts": int(times_c[j]),
                                    "fp20_end_ts": get_fp_end(j, 20),
                                    "fp48_end_ts": get_fp_end(j, 48),
                                    "pair": f"{f}/{s_p}",
                                })
                                break

    # Fix #3: Stratified 200-point Extreme Tamper Check (100 positive signals + 100 negative non-signals)
    # + 200-point Intentional +1-Bar Lookahead Probe Check
    rng_sample = np.random.default_rng(20261116)
    test_variants = ("E5b_H25_WithM6", "E2_V2_Main", "E3_V2_WithM2", "E4_V2_WithKBar")

    def sample_stratified(
        pool: List[Tuple[str, str, int, int, Dict[str, Any]]], target_n: int
    ) -> List[Tuple[str, str, int, int, Dict[str, Any]]]:
        # Group by (sym, tf, side) so all symbols/TFs/sides are spread evenly
        by_stratum: Dict[Tuple[str, str, int], List[Tuple[str, str, int, int, Dict[str, Any]]]] = defaultdict(list)
        for item in pool:
            by_stratum[(item[0], item[1], item[2])].append(item)
        strata_keys = sorted(by_stratum.keys())
        rng_sample.shuffle(strata_keys)
        for k in strata_keys:
            rng_sample.shuffle(by_stratum[k])
        picked: List[Tuple[str, str, int, int, Dict[str, Any]]] = []
        round_idx = 0
        while len(picked) < target_n:
            added_any = False
            for k in strata_keys:
                if round_idx < len(by_stratum[k]):
                    picked.append(by_stratum[k][round_idx])
                    added_any = True
                    if len(picked) >= target_n:
                        break
            if not added_any:
                break
            round_idx += 1
        return picked

    sampled_200: List[Tuple[str, str, str, int, int, Dict[str, Any]]] = []
    for vn in test_variants:
        pos_25 = sample_stratified(pos_candidates_by_var[vn], 25)
        neg_25 = sample_stratified(neg_candidates_by_var[vn], 25)
        for (r_sym, tf_n, sd, j_i, exp_d) in pos_25 + neg_25:
            sampled_200.append((vn, r_sym, tf_n, sd, j_i, exp_d))

    tamper_diffs = 0
    lookahead_probe_caught = 0
    strata_summary = {
        "total_points": len(sampled_200),
        "positive_points": sum(1 for x in sampled_200 if x[5]["fired"]),
        "negative_points": sum(1 for x in sampled_200 if not x[5]["fired"]),
        "distinct_symbols": len(set(x[1] for x in sampled_200)),
        "distinct_timeframes": len(set(x[2] for x in sampled_200)),
        "by_variant": {vn: sum(1 for x in sampled_200 if x[0] == vn) for vn in test_variants},
        "by_side": {
            "long_1": sum(1 for x in sampled_200 if x[3] == 1),
            "short_-1": sum(1 for x in sampled_200 if x[3] == -1),
        },
    }

    for idx_pt, (vn, r_sym, tf_n, sd, j_i, exp_d) in enumerate(sampled_200):
        bars_orig = series_bars_store[(r_sym, tf_n)]
        # Verify baseline matches expected_dict on untampered bars
        base_eval = eval_single_point_for_tamper_check(bars_orig, all_mas, j_i, sd, vn)
        assert base_eval == exp_d, f"Baseline mismatch at {vn} {r_sym} {tf_n} j={j_i}: {base_eval} vs {exp_d}"

        # Tamper all bars t > j_i to extreme values:
        # Also force bar j_i + 1 to move violently against the original 1-bar lookahead direction so the probe flips!
        probe_orig = eval_deliberate_1bar_lookahead_probe(bars_orig, j_i, sd)
        bars_tampered = list(bars_orig[: j_i + 1]) + [copy.copy(b) for b in bars_orig[j_i + 1 :]]
        c_j = float(bars_orig[j_i]["close"])
        for t_k in range(j_i + 1, len(bars_tampered)):
            b_t = bars_tampered[t_k]
            if probe_orig:
                # Original j_i+1 moved in direction +sd; tamper t > j_i to crash in direction -sd!
                new_c = c_j - sd * (abs(c_j) * 0.8 + 5000.0)
            else:
                # Original j_i+1 did not move in +sd; tamper t > j_i to skyrocket in direction +sd!
                new_c = c_j + sd * (abs(c_j) * 9.0 + 5000.0)
            b_t["open"] = new_c - 100.0
            b_t["high"] = new_c + 2000.0
            b_t["low"] = new_c - 2000.0
            b_t["close"] = new_c

        tampered_eval = eval_single_point_for_tamper_check(bars_tampered, all_mas, j_i, sd, vn)
        if tampered_eval != exp_d:
            tamper_diffs += 1

        probe_tampered = eval_deliberate_1bar_lookahead_probe(bars_tampered, j_i, sd)
        if probe_tampered != probe_orig:
            lookahead_probe_caught += 1
        _rec = {'vn': vn, 'sym': r_sym, 'tf': tf_n, 'side': sd, 'j': j_i, 'n': len(bars_orig),
                'pos': bool(exp_d['fired']), 'tamper_same': tampered_eval == exp_d}
        if j_i + 1 < len(bars_orig):
            _la_o = eval_single_point_for_tamper_check(bars_orig, all_mas, j_i + 1, sd, vn)
            _la_t = eval_single_point_for_tamper_check(bars_tampered, all_mas, j_i + 1, sd, vn)
            _rec['leakA_orig_fired'] = bool(_la_o['fired'])
            _rec['leakA_caught'] = bool(_la_o != _la_t)
            def _leakb(bl):
                bl2 = list(bl)
                bj = dict(bl2[j_i])
                cn = float(bl2[j_i + 1]['close'])
                bj['close'] = cn
                bj['high'] = max(float(bj['high']), cn)
                bj['low'] = min(float(bj['low']), cn)
                bl2[j_i] = bj
                return bl2
            _lb_o = eval_single_point_for_tamper_check(_leakb(bars_orig), all_mas, j_i, sd, vn)
            _lb_t = eval_single_point_for_tamper_check(_leakb(bars_tampered), all_mas, j_i, sd, vn)
            _rec['leakB_orig_fired'] = bool(_lb_o['fired'])
            _rec['leakB_caught'] = bool(_lb_o != _lb_t)
        if vn != 'E5b_H25_WithM6' and not exp_d['fired']:
            _so = r87.build_series(bars_orig, all_mas)
            _rec['neg_trivial_all_g_le0'] = not any(
                float(r87.PairView(_so, f, s_p, sd).g[j_i]) > 0.0 for (f, s_p) in FIXED3_PAIRS)
        PROBE_TAMPER.append(_rec)

    assert tamper_diffs == 0, f"CRITICAL: Future tamper check failed with {tamper_diffs} differences!"
    assert lookahead_probe_caught == len(sampled_200), (
        f"Lookahead probe only caught {lookahead_probe_caught}/{len(sampled_200)}"
    )

    # Helper to compute event counts for a subset of signals
    def subset_event_stats(sub_sigs: List[Dict[str, Any]]) -> Dict[str, int]:
        fp20 = [(s["sym"], s["side"], s["close_ts"], s["fp20_end_ts"]) for s in sub_sigs]
        fp48 = [(s["sym"], s["side"], s["close_ts"], s["fp48_end_ts"]) for s in sub_sigs]
        _, ev_h20_anchor = assign_physical_event_ids(fp20, chain_union=False)
        _, ev_h20_union = assign_physical_event_ids(fp20, chain_union=True)
        _, ev_h48_anchor = assign_physical_event_ids(fp48, chain_union=False)
        _, ev_h48_union = assign_physical_event_ids(fp48, chain_union=True)
        return {
            "signals": len(sub_sigs),
            "events": ev_h20_anchor,
            "events_H20_anchor": ev_h20_anchor,
            "events_H20_union": ev_h20_union,
            "events_H48_anchor": ev_h48_anchor,
            "events_H48_union": ev_h48_union,
            "calendar_weeks": count_calendar_weeks(sub_sigs),
        }

    summary_by_var: Dict[str, Any] = {}
    monotonicity_checks: Dict[str, bool] = {}

    for vname in variants:
        sigs = signals_by_var[vname]
        # Assign global event_id per signal (H=20 anchor & union)
        fp20_all = [(s["sym"], s["side"], s["close_ts"], s["fp20_end_ts"]) for s in sigs]
        ev_ids_all, tot_ev_h20 = assign_physical_event_ids(fp20_all, chain_union=False)
        for s, eid in zip(sigs, ev_ids_all):
            s["event_id_H20"] = int(eid)

        tot_stats = subset_event_stats(sigs)
        val_30m_1d = [s for s in sigs if s["tf"] not in SMALL_TFS and s["close_ts"] < SPLIT_2025_TS]
        des_30m_1d = [s for s in sigs if s["tf"] not in SMALL_TFS and s["close_ts"] >= SPLIT_2025_TS]
        mid_val = [s for s in sigs if s["tf"] in MID_TFS and s["close_ts"] < SPLIT_2025_TS]
        mid_des = [s for s in sigs if s["tf"] in MID_TFS and s["close_ts"] >= SPLIT_2025_TS]
        small_all = [s for s in sigs if s["tf"] in SMALL_TFS]
        small_heavy6 = [s for s in small_all if is_seen_heavy(s["sym"])]
        small_light9 = [s for s in small_all if not is_seen_heavy(s["sym"])]

        st_val_30m_1d = subset_event_stats(val_30m_1d)
        st_des_30m_1d = subset_event_stats(des_30m_1d)
        st_mid_val = subset_event_stats(mid_val)
        st_mid_des = subset_event_stats(mid_des)
        st_sm_all = subset_event_stats(small_all)
        st_sm_h6 = subset_event_stats(small_heavy6)
        st_sm_l9 = subset_event_stats(small_light9)

        # Check monotonicity: Val_Pre2025 (30m~1d) events vs Mid (30m~120m) Val_Pre2025 events
        mono_info = {
            "H20_anchor": bool(st_val_30m_1d["events_H20_anchor"] >= st_mid_val["events_H20_anchor"]),
            "H20_union": bool(st_val_30m_1d["events_H20_union"] >= st_mid_val["events_H20_union"]),
            "H48_anchor": bool(st_val_30m_1d["events_H48_anchor"] >= st_mid_val["events_H48_anchor"]),
        }
        monotonicity_checks[vname] = mono_info
        if vname == "E5b_H25_WithM6":
            assert mono_info["H20_anchor"], f"Monotonicity failed for E5b: 30m~1d={st_val_30m_1d} vs Mid={st_mid_val}"

        per_tf: Dict[str, Any] = {}
        for tf in ALL_TFS:
            tf_sigs = [s for s in sigs if s["tf"] == tf]
            st_tf = subset_event_stats(tf_sigs)
            if tf in SMALL_TFS:
                h6 = [s for s in tf_sigs if is_seen_heavy(s["sym"])]
                l9 = [s for s in tf_sigs if not is_seen_heavy(s["sym"])]
                st_h6 = subset_event_stats(h6)
                st_l9 = subset_event_stats(l9)
                per_tf[tf] = {
                    "total_signals": st_tf["signals"],
                    "total_events": st_tf["events_H20_anchor"],
                    "total_events_H48": st_tf["events_H48_anchor"],
                    "heavy6_signals": st_h6["signals"],
                    "heavy6_events": st_h6["events_H20_anchor"],
                    "heavy6_events_H48": st_h6["events_H48_anchor"],
                    "light9_signals": st_l9["signals"],
                    "light9_events": st_l9["events_H20_anchor"],
                    "light9_events_H48": st_l9["events_H48_anchor"],
                }
            else:
                v_s = [s for s in tf_sigs if s["close_ts"] < SPLIT_2025_TS]
                d_s = [s for s in tf_sigs if s["close_ts"] >= SPLIT_2025_TS]
                st_vs = subset_event_stats(v_s)
                st_ds = subset_event_stats(d_s)
                per_tf[tf] = {
                    "total_signals": st_tf["signals"],
                    "total_events": st_tf["events_H20_anchor"],
                    "total_events_H48": st_tf["events_H48_anchor"],
                    "val_pre2025_signals": st_vs["signals"],
                    "val_pre2025_events": st_vs["events_H20_anchor"],
                    "val_pre2025_events_H48": st_vs["events_H48_anchor"],
                    "design_2025_2026_signals": st_ds["signals"],
                    "design_2025_2026_events": st_ds["events_H20_anchor"],
                    "design_2025_2026_events_H48": st_ds["events_H48_anchor"],
                }

        pair_counts = defaultdict(int)
        for s in sigs:
            pair_counts[s["pair"]] += 1

        extra_breakdown: Dict[str, Any] = {}
        if vname in ("E5b_H25_WithM6", "E2_V2_Main", "E4_V2_WithKBar"):
            bg_counts = {1: 0, 2: 0, 3: 0}
            for s in sigs:
                bg_counts[int(s.get("bg_layers", 1))] = bg_counts.get(int(s.get("bg_layers", 1)), 0) + 1
            extra_breakdown["bg_layer_Buckets"] = bg_counts
        if vname in ("E5b_H25_WithM6", "E4_V2_WithKBar"):
            n_single = sum(1 for s in sigs if s.get("is_single"))
            n_multi_only = sum(1 for s in sigs if s.get("is_multi_only"))
            extra_breakdown["m6_single_vs_multi_only"] = {
                "single": n_single,
                "multi_only": n_multi_only,
                "single_pct": round(100.0 * n_single / max(1, len(sigs)), 1),
                "multi_only_pct": round(100.0 * n_multi_only / max(1, len(sigs)), 1),
            }

        summary_by_var[vname] = {
            "total_signals": tot_stats["signals"],
            "total_events": tot_stats["events_H20_anchor"],
            "total_events_H20_union": tot_stats["events_H20_union"],
            "total_events_H48_anchor": tot_stats["events_H48_anchor"],
            "total_events_H48_union": tot_stats["events_H48_union"],
            "val_pre2025_30m_1d": st_val_30m_1d,
            "design_2025_2026_30m_1d": st_des_30m_1d,
            "merged_Mid_30m_120m": {
                "val_pre2025_signals": st_mid_val["signals"],
                "val_pre2025_events": st_mid_val["events_H20_anchor"],
                "val_pre2025_events_H20_union": st_mid_val["events_H20_union"],
                "val_pre2025_events_H48_anchor": st_mid_val["events_H48_anchor"],
                "val_pre2025_events_H48_union": st_mid_val["events_H48_union"],
                "val_pre2025_calendar_weeks": st_mid_val["calendar_weeks"],
                "design_signals": st_mid_des["signals"],
                "design_events": st_mid_des["events_H20_anchor"],
                "design_events_H20_union": st_mid_des["events_H20_union"],
                "design_events_H48_anchor": st_mid_des["events_H48_anchor"],
                "design_events_H48_union": st_mid_des["events_H48_union"],
            },
            "merged_Small_3m_15m": {
                "all_signals": st_sm_all["signals"],
                "all_events": st_sm_all["events_H20_anchor"],
                "all_events_H48": st_sm_all["events_H48_anchor"],
                "seen_heavy6_signals": st_sm_h6["signals"],
                "seen_heavy6_events": st_sm_h6["events_H20_anchor"],
                "seen_heavy6_events_H20_union": st_sm_h6["events_H20_union"],
                "seen_heavy6_events_H48_anchor": st_sm_h6["events_H48_anchor"],
                "light_unseen9_signals": st_sm_l9["signals"],
                "light_unseen9_events": st_sm_l9["events_H20_anchor"],
                "light_unseen9_events_H20_union": st_sm_l9["events_H20_union"],
                "light_unseen9_events_H48_anchor": st_sm_l9["events_H48_anchor"],
            },
            "by_pair": dict(sorted(pair_counts.items())),
            "extra": extra_breakdown,
            "by_tf": per_tf,
        }

    out_json = {
        "run_id": "Run 112",
        "kind": "D-61 Zero-PnL Trade-Count & Independent Event Dry-Run v2 (Post-Claude Review Fixes)",
        "plan_version": "BACKTEST_PLAN_D61.md v2.0",
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "data_cutoff": "2026-11-10T15:00:00+08:00",
        "s60m_s120m_close_offset_sec": 900,
        "elapsed_sec": round(time.time() - t0, 2),
        "verified_dependency_hashes": verified_hashes,
        "dedup_unit_tests": dedup_test_res,
        "subset_monotonicity_30m1d_ge_mid": monotonicity_checks,
        "stratified_tamper_and_lookahead_check": {
            "seed": 20261116,
            "tested_points": len(sampled_200),
            "tamper_differences": tamper_diffs,
            "lookahead_probe_caught": lookahead_probe_caught,
            "strata_summary": strata_summary,
        },
        "summary_by_variant": summary_by_var,
        "idea20_shaved_long_upper_wick_counts": idea20_stats,
        "idea21_ma3_5_10_speed_inversion_counts": idea21_stats,
    }

    import gzip as _gz
    (OUT / 'probe_signals.json.gz').write_bytes(_gz.compress(json.dumps(signals_by_var).encode('utf-8')))
    (OUT / 'probe_tamper.json').write_text(json.dumps({'modules': PROBE_MODULES, 'points': PROBE_TAMPER},
        ensure_ascii=False, indent=1, default=str), encoding='utf-8')
    res_path = OUT / "probe_results.json"
    res_path.write_text(json.dumps(out_json, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        f"Saved {res_path} in {out_json['elapsed_sec']}s "
        f"(tamper_diffs={tamper_diffs}/{len(sampled_200)}, probe_caught={lookahead_probe_caught}/{len(sampled_200)})"
    )
    print("\n=== SUMMARY TABLE across Entry Variants (H=20 anchor / H=48 anchor events) ===")
    print(
        f"{'Variant':20s} | {'Tot_Sig(Ev20/48)':20s} | {'Val_30m..1d(Ev20/48)':22s} | {'Mid_Val(Ev20/48)':18s} | {'Sm_H6(Ev20)':13s} | {'Sm_L9(Ev20)':13s}"
    )
    print("-" * 120)
    for v in variants:
        sv = summary_by_var[v]
        t_str = f"{sv['total_signals']}({sv['total_events']}/{sv['total_events_H48_anchor']})"
        vv = sv["val_pre2025_30m_1d"]
        v_str = f"{vv['signals']}({vv['events_H20_anchor']}/{vv['events_H48_anchor']})"
        mv = sv["merged_Mid_30m_120m"]
        m_str = f"{mv['val_pre2025_signals']}({mv['val_pre2025_events']}/{mv['val_pre2025_events_H48_anchor']})"
        sh_str = f"{sv['merged_Small_3m_15m']['seen_heavy6_signals']}({sv['merged_Small_3m_15m']['seen_heavy6_events']})"
        sl_str = f"{sv['merged_Small_3m_15m']['light_unseen9_signals']}({sv['merged_Small_3m_15m']['light_unseen9_events']})"
        print(f"{v:20s} | {t_str:20s} | {v_str:22s} | {m_str:18s} | {sh_str:13s} | {sl_str:13s}")


if __name__ == "__main__":
    main()
