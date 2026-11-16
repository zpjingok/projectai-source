#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 111: D-61 Zero-PnL Trade-Count & Independent Event Dry-Run (`Val_Look_Count = 0`).

Strictly obeys `BACKTEST_PLAN_D61.md` (v1.9) and `PLAN.md`:
  - Scans all 15 domestic Tianqin futures symbols across all 11 timeframes:
    `3m, 5m, 10m, 15m, 30m, s60m, 60m, s120m, 120m, 240m, 1d`
  - Pinned data cutoff: `2026-11-10T15:00:00+08:00` (closing time <= CUTOFF_TS).
  - ZERO lookahead, ZERO future price inspection, ZERO PnL computation (`Val_Look_Count = 0`).
  - Evaluates all Experiment Group A entry variants:
      1. `E0_Simple5`        : Fixed 3 pairs [(5,10),(10,20),(20,35)], 5-param intrinsic bulge (`Scale_SqrtS`)
      2. `E1_SoftScore`      : `score_s_trend_signal(ruler="intrinsic")` (`morph_score>=0.55 & entry_score>=0.50`)
      3. `E2_V2_Main`        : `check_s_trend_signal(mode="either", ruler="intrinsic")`
      4. `E2_V2_Main_Pixel`  : `check_s_trend_signal(mode="either", ruler="pixel")`
      5. `E3_V2_WithM2`      : `check_s_trend_signal(mode="any_with_m2", ruler="intrinsic")`
      6. `E4_V2_WithKBar`    : `E2_V2_Main` AND D-62 `M6 v2.2_no_step5_6`
      7. `E5a_H25_Base`      : `H-25` 5 pairs [(5,10)..(50,60)] shallowest uncrossed (`sqrt_s` + `scaled_f`)
      8. `E5b_H25_WithM6`    : `E5a_H25_Base` AND D-62 `M6 v2.2_no_step5_6` (also decomposes Single / Multi_Only & Layer-② 1L/2L/3L)
      9. `E5c_H25_ScaleDiff` : `E5b` with `sqrt((s-f)/10)` scaling instead of `sqrt(s/10)`
  - Also counts Idea #20 (`[body>0 & R1<=0.10 & R4>=0.35]` + `MA10 downward arc`) and Idea #21
    (`MA3/5/10 speed inversion |v3|<|v5|<|v10| & g3_5<=0.25 & g5_10>=1.10`) frequencies.
  - Performs a random-sample causality truncation check (asserting 0 difference when bars > J are truncated).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
R102_DIR = ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"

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
    check_m6_single_entry_k,
    check_m6_multi_entry_k,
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

TF_SEC = {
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

SEEN_HEAVY_6 = {"DCE.p", "CZCE.SA", "CZCE.OI", "GFEX.lc", "SHFE.ru", "CFFEX.IM", "SSE.000852"}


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
    # Passing p_base_eff so that p_base_eff * sqrt(s / 10) == p_base * sqrt((s - f) / 10)
    p_base_eff = p_base * float(np.sqrt(max(1.0, float(s - f)) / float(s)))
    return scan_pair_simple5(
        ch, f, s, side, scale_mode="sqrt_s", win_mode="scaled_f", k_contract=k_contract, p_base=p_base_eff
    )


def dedup_physical_events(events: List[Tuple[str, int, int, str]], merge_window_sec: int = 21600) -> int:
    """
    Deduplicate signals into physical wave events (strictly causal, using only entry close timestamps):
      - Same symbol root (`sym`), same direction (`side`),
      - Entry close timestamps within `max(6 * tf_sec, merge_window_sec)` of the previous event in the cluster
        are merged into a single physical wave event.
    """
    if not events:
        return 0
    by_key: Dict[Tuple[str, int], List[Tuple[int, int]]] = defaultdict(list)
    for sym, side, close_ts, tf in events:
        by_key[(sym, side)].append((close_ts, TF_SEC.get(tf, 3600)))
    total_ev = 0
    for _, lst in by_key.items():
        lst.sort(key=lambda x: x[0])
        total_ev += 1
        last_ts, last_tf_sec = lst[0]
        for ts, tf_sec in lst[1:]:
            win = max(6 * max(last_tf_sec, tf_sec), merge_window_sec)
            if ts - last_ts > win:
                total_ev += 1
            last_ts = ts
            last_tf_sec = max(last_tf_sec, tf_sec)
    return total_ev


def main() -> None:
    t0 = time.time()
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

    # Store raw triggered signals (with 5-bar per-(symbol, tf, side) cooldown to mimic K=1 active lock)
    # Each signal entry: (sym_root, tf, side, close_ts, pair_str, extra_dict)
    signals_by_var: Dict[str, List[Dict[str, Any]]] = {v: [] for v in variants}

    # Idea #20 & #21 pure descriptive counts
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

    # Causality truncation check samples
    trunc_samples: List[Tuple[Dict[str, Any], List[Dict[str, Any]], int, int]] = []

    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}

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
            tf_sec = TF_SEC[tf_name]
            # Filter strictly by close_ts <= CUTOFF_TS (zero lookahead past cutoff)
            valid_bar_mask = [(int(t) + tf_sec) <= CUTOFF_TS for t in times_open]
            bars_cut = [b for b, ok in zip(bars_raw, valid_bar_mask) if ok]
            if len(bars_cut) < 80:
                continue

            # Rebuild series strictly on cutoff-filtered bars
            ser_cut = r87.build_series(bars_cut, all_mas)
            n = ser_cut["n"]
            times_c = np.array([int(t) + tf_sec for t in ser_cut["times"]], dtype=np.int64)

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

            # Precompute PairViews for FIXED3_PAIRS on ser_cut
            pvs: Dict[Tuple[int, int, int], Any] = {}
            for (f, s_p) in FIXED3_PAIRS:
                for side in (1, -1):
                    pvs[(f, s_p, side)] = r87.PairView(ser_cut, f, s_p, side)

            # Idea #20 & #21 descriptive scan
            o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
            m3, m5, m10, m20 = ch["ma"][3], ch["ma"][5], ch["ma"][10], ch["ma"][20]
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

                    # Idea #21 check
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

                # 1. H-25 scans (E0, E5a, E5b, E5c)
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

                # Helper to record signals with 5-bar cooldown per (sym, tf, side)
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
                        if not mask[j]:
                            continue
                        # Allow M6 match on bar j or j-1 (within 1 bar of hook, strictly <= j)
                        if require_m6 and not (m6_any[j] or m6_any[j - 1]):
                            continue
                        if j - last_j < 5:
                            continue
                        last_j = j
                        # Identify firing pair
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
                            "pair": f"{fired_p[0]}/{fired_p[1]}",
                            "bg_layers": bg_l,
                            "is_single": is_s,
                            "is_multi_only": is_mo,
                        })
                        if vname == "E5b_H25_WithM6" and len(trunc_samples) < 40 and j < n - 5:
                            trunc_samples.append((ch, bars_cut, int(j), int(side)))

                record_from_mask("E0_Simple5", e0_mask, scans_sqrt_fixed3, FIXED3_PAIRS, require_m6=False)
                record_from_mask("E5a_H25_Base", e5a_mask, scans_h25_5p, H25_FIVE_PAIRS, require_m6=False)
                record_from_mask("E5b_H25_WithM6", e5a_mask, scans_h25_5p, H25_FIVE_PAIRS, require_m6=True, with_bg=True)
                record_from_mask("E5c_H25_ScaleDiff", e5c_base_mask, scans_h25_diff, H25_FIVE_PAIRS, require_m6=True)

                # 2. Frozen v2 detector variants (E1_SoftScore, E2_V2_Main, E2_V2_Main_Pixel, E3_V2_WithM2, E4_V2_WithKBar)
                last_j_map = {k: -999 for k in ("E1_SoftScore", "E2_V2_Main", "E2_V2_Main_Pixel", "E3_V2_WithM2", "E4_V2_WithKBar")}
                for j in range(65, n):
                    # Fast pre-filter: at least one pair in FIXED3_PAIRS has g > 0 and vs > 0 (or m2 fractal check)
                    any_pos = any(float(pvs[(f, s_p, side)].g[j]) > 0.0 for (f, s_p) in FIXED3_PAIRS)
                    if not any_pos:
                        continue

                    # E2_V2_Main (intrinsic) & E4_V2_WithKBar
                    if j - last_j_map["E2_V2_Main"] >= 5:
                        for (f, s_p) in FIXED3_PAIRS:
                            pv = pvs[(f, s_p, side)]
                            if float(pv.g[j]) <= 0.0:
                                continue
                            ev_int, _ = check_s_trend_signal(ser_cut, pv, j, f, s_p, side, mode="either", ruler="intrinsic")
                            if ev_int is not None:
                                last_j_map["E2_V2_Main"] = j
                                bg_res = score_s_background(
                                    ser_cut, j, f, s_p, side, ev_int["tc"], ev_int["t_peak"], ev_int["t_trough"], atr_arr=pv.A
                                )
                                signals_by_var["E2_V2_Main"].append({
                                    "sym": root,
                                    "tf": tf_name,
                                    "side": side,
                                    "j": int(j),
                                    "close_ts": int(times_c[j]),
                                    "pair": f"{f}/{s_p}",
                                    "bg_layers": int(bg_res.get("layers", 1)),
                                })
                                if (m6_any[j] or m6_any[j - 1]) and (j - last_j_map["E4_V2_WithKBar"] >= 5):
                                    last_j_map["E4_V2_WithKBar"] = j
                                    signals_by_var["E4_V2_WithKBar"].append({
                                        "sym": root,
                                        "tf": tf_name,
                                        "side": side,
                                        "j": int(j),
                                        "close_ts": int(times_c[j]),
                                        "pair": f"{f}/{s_p}",
                                        "bg_layers": int(bg_res.get("layers", 1)),
                                    })
                                break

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
                                    "pair": f"{f}/{s_p}",
                                })
                                break

                    # E3_V2_WithM2 (intrinsic)
                    if j - last_j_map["E3_V2_WithM2"] >= 5:
                        for (f, s_p) in FIXED3_PAIRS:
                            pv = pvs[(f, s_p, side)]
                            if float(pv.g[j]) <= 0.0:
                                continue
                            ev_m2, _ = check_s_trend_signal(ser_cut, pv, j, f, s_p, side, mode="any_with_m2", ruler="intrinsic")
                            if ev_m2 is not None:
                                last_j_map["E3_V2_WithM2"] = j
                                signals_by_var["E3_V2_WithM2"].append({
                                    "sym": root,
                                    "tf": tf_name,
                                    "side": side,
                                    "j": int(j),
                                    "close_ts": int(times_c[j]),
                                    "pair": f"{f}/{s_p}",
                                })
                                break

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
                                    "pair": f"{f}/{s_p}",
                                })
                                break

    # Causality truncation check on sampled E5b signals
    trunc_diffs = 0
    for _, bars_full, j_idx, side_val in trunc_samples:
        bars_tr = bars_full[: j_idx + 1]
        ch_tr = prepare_chart_arrays(bars_tr)
        kser_tr = kbar_frozen.prepare_kbar_series(ch_tr["o"], ch_tr["h"], ch_tr["l"], ch_tr["c"])
        scans_tr = {
            p: scan_pair_simple5(ch_tr, p[0], p[1], side_val, scale_mode="sqrt_s", win_mode="scaled_f")
            for p in H25_FIVE_PAIRS
        }
        mask_tr = select_shallowest_uncrossed_fires(scans_tr, H25_FIVE_PAIRS)
        m6_j = check_m6_goodk_v22_no_step5_6(kser_tr, j_idx, side_val)["passed"]
        m6_jm1 = check_m6_goodk_v22_no_step5_6(kser_tr, j_idx - 1, side_val)["passed"]
        if not (mask_tr[j_idx] and (m6_j or m6_jm1)):
            trunc_diffs += 1

    # Summarize counts by variant, split, merged row, and per-timeframe
    summary_by_var: Dict[str, Any] = {}
    for vname in variants:
        sigs = signals_by_var[vname]
        # 1. Big/Mid TFs (30m ~ 1d): Val_Pre2025 vs Design_2025_2026
        val_30m_1d = [s for s in sigs if s["tf"] not in SMALL_TFS and s["close_ts"] < SPLIT_2025_TS]
        des_30m_1d = [s for s in sigs if s["tf"] not in SMALL_TFS and s["close_ts"] >= SPLIT_2025_TS]

        # 2. Section 1.2 Merged Rows:
        #    - Mid (30m, s60m, 60m, s120m, 120m) in Val_Pre2025 and Design_2025_2026
        mid_val = [s for s in sigs if s["tf"] in MID_TFS and s["close_ts"] < SPLIT_2025_TS]
        mid_des = [s for s in sigs if s["tf"] in MID_TFS and s["close_ts"] >= SPLIT_2025_TS]
        #    - Small (3m, 5m, 10m, 15m) in Seen_Heavy_6 and Light_Unseen_9
        small_all = [s for s in sigs if s["tf"] in SMALL_TFS]
        small_heavy6 = [s for s in small_all if is_seen_heavy(s["sym"])]
        small_light9 = [s for s in small_all if not is_seen_heavy(s["sym"])]

        per_tf: Dict[str, Any] = {}
        for tf in ALL_TFS:
            tf_sigs = [s for s in sigs if s["tf"] == tf]
            if tf in SMALL_TFS:
                h6 = [s for s in tf_sigs if is_seen_heavy(s["sym"])]
                l9 = [s for s in tf_sigs if not is_seen_heavy(s["sym"])]
                per_tf[tf] = {
                    "total_signals": len(tf_sigs),
                    "total_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in tf_sigs]),
                    "heavy6_signals": len(h6),
                    "heavy6_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in h6]),
                    "light9_signals": len(l9),
                    "light9_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in l9]),
                }
            else:
                v_s = [s for s in tf_sigs if s["close_ts"] < SPLIT_2025_TS]
                d_s = [s for s in tf_sigs if s["close_ts"] >= SPLIT_2025_TS]
                per_tf[tf] = {
                    "total_signals": len(tf_sigs),
                    "total_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in tf_sigs]),
                    "val_pre2025_signals": len(v_s),
                    "val_pre2025_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in v_s]),
                    "design_2025_2026_signals": len(d_s),
                    "design_2025_2026_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in d_s]),
                }

        pair_counts = defaultdict(int)
        for s in sigs:
            pair_counts[s["pair"]] += 1

        extra_breakdown = {}
        if vname in ("E5b_H25_WithM6", "E2_V2_Main", "E4_V2_WithKBar"):
            bg_counts = {1: 0, 2: 0, 3: 0}
            for s in sigs:
                bg_counts[int(s.get("bg_layers", 1))] = bg_counts.get(int(s.get("bg_layers", 1)), 0) + 1
            extra_breakdown["bg_layer_Buckets"] = bg_counts
        if vname == "E5b_H25_WithM6":
            n_single = sum(1 for s in sigs if s.get("is_single"))
            n_multi_only = sum(1 for s in sigs if s.get("is_multi_only"))
            extra_breakdown["m6_single_vs_multi_only"] = {
                "single": n_single,
                "multi_only": n_multi_only,
                "single_pct": round(100.0 * n_single / max(1, len(sigs)), 1),
                "multi_only_pct": round(100.0 * n_multi_only / max(1, len(sigs)), 1),
            }

        summary_by_var[vname] = {
            "total_signals": len(sigs),
            "total_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in sigs]),
            "val_pre2025_30m_1d": {
                "signals": len(val_30m_1d),
                "events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in val_30m_1d]),
            },
            "design_2025_2026_30m_1d": {
                "signals": len(des_30m_1d),
                "events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in des_30m_1d]),
            },
            "merged_Mid_30m_120m": {
                "val_pre2025_signals": len(mid_val),
                "val_pre2025_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in mid_val]),
                "design_signals": len(mid_des),
                "design_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in mid_des]),
            },
            "merged_Small_3m_15m": {
                "all_signals": len(small_all),
                "all_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in small_all]),
                "seen_heavy6_signals": len(small_heavy6),
                "seen_heavy6_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in small_heavy6]),
                "light_unseen9_signals": len(small_light9),
                "light_unseen9_events": dedup_physical_events([(s["sym"], s["side"], s["close_ts"], s["tf"]) for s in small_light9]),
            },
            "by_pair": dict(sorted(pair_counts.items())),
            "extra": extra_breakdown,
            "by_tf": per_tf,
        }

    out_json = {
        "run_id": "Run 111",
        "kind": "D-61 Zero-PnL Trade-Count & Independent Event Dry-Run",
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "data_cutoff": "2026-11-10T15:00:00+08:00",
        "elapsed_sec": round(time.time() - t0, 2),
        "causality_truncation_check": {
            "tested_points": len(trunc_samples),
            "differences": trunc_diffs,
        },
        "summary_by_variant": summary_by_var,
        "idea20_shaved_long_upper_wick_counts": idea20_stats,
        "idea21_ma3_5_10_speed_inversion_counts": idea21_stats,
    }

    res_path = OUT / "results.json"
    res_path.write_text(json.dumps(out_json, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {res_path} in {out_json['elapsed_sec']}s (trunc_diffs={trunc_diffs}/{len(trunc_samples)})")
    print("\n=== SUMMARY TABLE across Entry Variants ===")
    print(f"{'Variant':20s} | {'Tot_Sig(Ev)':14s} | {'Val_Pre25_30m..1d':18s} | {'Mid_Val_Pre25':15s} | {'Small_Heavy6':14s} | {'Small_Light9':14s}")
    print("-" * 108)
    for v in variants:
        sv = summary_by_var[v]
        t_str = f"{sv['total_signals']}({sv['total_events']})"
        v_str = f"{sv['val_pre2025_30m_1d']['signals']}({sv['val_pre2025_30m_1d']['events']})"
        m_str = f"{sv['merged_Mid_30m_120m']['val_pre2025_signals']}({sv['merged_Mid_30m_120m']['val_pre2025_events']})"
        sh_str = f"{sv['merged_Small_3m_15m']['seen_heavy6_signals']}({sv['merged_Small_3m_15m']['seen_heavy6_events']})"
        sl_str = f"{sv['merged_Small_3m_15m']['light_unseen9_signals']}({sv['merged_Small_3m_15m']['light_unseen9_events']})"
        print(f"{v:20s} | {t_str:14s} | {v_str:18s} | {m_str:15s} | {sh_str:14s} | {sl_str:14s}")


if __name__ == "__main__":
    main()
