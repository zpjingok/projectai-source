#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 116 Part 3 — Step-by-Step Ablation of the 4 False-Signal Fixes (One Variable at a Time, AGENTS.md Rule #4).
Tests Step0 -> Step1 -> Step2 -> Step3 -> Step4 across:
  - 3 representative symbols (CZCE.SH, DCE.p, CZCE.SA)
  - 11 non-overlapping timeframes (3m, 5m, 10m, 15m + 30m, 60m, 120m, 240m, 1d, 2d, 4d)
  - 3 fixed exits (X0_Clock48_XCH3, DX_DynTrend_NoClock, DX_Track1_PulsePocket)
  - 12 positive samples (STR-V2-0012/S-0468 .. S-0378)
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research").resolve()
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看板_antigravity"))
sys.path.insert(0, str(ROOT / "e08_backtest/runs/2026-11-14_97_K线形态识别器加精校准与回测准备_antigravity"))
sys.path.insert(0, str(ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"))
sys.path.insert(0, str(ROOT / "e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity"))
sys.path.insert(0, str(ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"))

import frozen_datasets
import run115_d61_backtest_engine_v2 as r115
import run116_adaptive_dualtrack_fast as r116
import run116_dynamic_strend_explore as r116_p1
import s_kbar_recognizers_v2_final_frozen as kbar_frozen
from s_background_scorer_v2_frozen import BG_MAS
from s_curve_detector_v2_1_h25 import (
    H25_FIVE_PAIRS,
    compute_h25_cluster_stop,
    prepare_chart_arrays,
    select_shallowest_uncrossed_fires,
)
from s_m6_goodk_v22_no_step5_6 import check_m6_multi_entry_k, check_m6_single_entry_k

OUT = ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"
EXPLORE_SYMBOLS = ("CZCE.SH", "DCE.p", "CZCE.SA")
EXPLORE_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d")
LE_30M_TFS = {"3m", "5m", "10m", "15m", "30m"}

STEP_MODES = (
    "Step0_Base_E3b",
    "Step1_FixM6_NowOnly",
    "Step2_PlusTrendBar",
    "Step3_PlusNoCollapse",
    "Step4_PlusWithRiver",
)
EXIT_MODES = (
    "X0_Clock48_XCH3",
    "DX_DynTrend_NoClock",
    "DX_Track1_PulsePocket",
)


def check_step_pass(
    step_mode: str,
    tf: str,
    side: int,
    j: int,
    fired_p: Tuple[int, int],
    is_shallow: bool,
    ch: Dict[str, Any],
    m6_now: bool,
    m6_prev: bool,
) -> Tuple[bool, float]:
    """
    Evaluate whether candidate bar `j` passes `step_mode` and return `(passed, weight)`.
    """
    atr_j = max(float(ch["atr_eff"][j]), 1e-9)
    bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / atr_j
    dist_m10_atr = abs(float(ch["c"][j] - ch["ma"][10][j])) / atr_j

    if step_mode == "Step0_Base_E3b":
        has_m6 = m6_now or m6_prev
        non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
        if is_shallow and not non_climax_m6:
            return False, 0.0
        w = 1.0 if is_shallow else (2.0 if non_climax_m6 else 1.0)
        return True, w

    # Step 1+: Fix M6 to ONLY recognize current bar j (no lagged j-1 double-weight!)
    non_climax_m6_now = m6_now and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
    if is_shallow and not non_climax_m6_now:
        return False, 0.0
    w = 1.0 if is_shallow else (2.0 if non_climax_m6_now else 1.0)
    if step_mode == "Step1_FixM6_NowOnly":
        return True, w

    # Step 2+: Require trend-colored body >= 0.20 ATR OR current bar M6 Good K
    body_atr = side * float(ch["c"][j] - ch["o"][j]) / atr_j
    if not (body_atr >= 0.20 or non_climax_m6_now):
        return False, 0.0
    if step_mode == "Step2_PlusTrendBar":
        return True, w

    # Step 3+: On <=30m, prohibit entering while carrier (f_p, s_p) is still collapsing (unless strong M6_now above f_p)
    if tf in LE_30M_TFS:
        f_p, s_p = fired_p
        mf, ms = ch["ma"][f_p], ch["ma"][s_p]
        vf_1 = side * float(mf[j] - mf[j - 1]) / atr_j
        dg_1 = side * float((mf[j] - ms[j]) - (mf[j - 1] - ms[j - 1])) / atr_j
        c_above_mf = side * float(ch["c"][j] - mf[j]) > 0
        carrier_expanding = (vf_1 > 0.0) and (dg_1 >= -0.02) and c_above_mf
        m6_reclaim = non_climax_m6_now and c_above_mf and (dg_1 >= -0.10)
        if not (carrier_expanding or m6_reclaim):
            return False, 0.0
    if step_mode == "Step3_PlusNoCollapse":
        return True, w

    # Step 4+: On <=30m, require outer river alignment (MA20 vs MA60 & v60 >= 0)
    if tf in LE_30M_TFS:
        m20, m60 = ch["ma"][20], ch["ma"][60]
        if np.isfinite(m20[j]) and np.isfinite(m60[j]) and j >= 5 and np.isfinite(m60[j - 5]):
            river_ok = (side * float(m20[j] - m60[j]) > 0) and (side * float(m60[j] - m60[j - 5]) / (5.0 * atr_j) >= 0.0)
            if not river_ok:
                return False, 0.0
    return True, w


def eval_12_samples_across_steps(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}
    hits_by_step: Dict[str, List[str]] = {sm: [] for sm in STEP_MODES}

    for sid in r116.SAMPLE_12_IDS:
        d = json.loads((base / f"{sid}.json").read_text())
        cid = d.get("contract_id", "")
        s_clean = cid.split(":")[-1].split("@")[-1]
        ex, sym_part = s_clean.split(".")
        root = f"{ex}.{re.match(r'^[A-Za-z]+', sym_part).group(0)}"
        tf = d.get("timeframe", "")
        ds = frozen_datasets.read_dataset_file(ROOT, ROOT / d["snapshot_path"], ROOT / "strategy-research-v2")
        raw_bars = [b for b in ds["bars"] if b.get("is_complete", True)]
        pad_n = 30 if len(raw_bars) < 90 else 0
        pad_bars = [
            {
                "time": int(raw_bars[0]["time"]) - (pad_n - k) * 86400,
                "open": float(raw_bars[0]["open"]),
                "high": float(raw_bars[0]["high"]),
                "low": float(raw_bars[0]["low"]),
                "close": float(raw_bars[0]["close"]),
                "gap_before": False,
                "source_time": f"PAD_{k}",
            }
            for k in range(pad_n)
        ]
        bars_r87 = pad_bars + [
            {
                "time": int(b["time"]),
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
                "gap_before": bool(b.get("gap_before", False)),
                "source_time": "",
            }
            for b in raw_bars
        ]
        segs = d.get("ma_segments") or []
        w0 = min(s["start_time"] for s in segs)
        pje_list = [s.get("pre_judgment_end_time") for s in segs if s.get("pre_judgment_end_time")]
        mjt = d.get("main_judgment_time") or (max(pje_list) if pje_list else None)
        pb_ends = [s["end_time"] for s in segs if s.get("semantic_role") == "pullback_end_evidence"]
        tc_segs = [s for s in segs if s.get("semantic_role") == "trend_context"]
        pts0 = (tc_segs[0] if tc_segs else segs[0]).get("research_points") or (tc_segs[0] if tc_segs else segs[0]).get("display_points")
        side = 1 if pts0[-1]["value"] > pts0[0]["value"] else -1

        ser = r115.r87.build_series(bars_r87, all_mas)
        ch = prepare_chart_arrays(bars_r87)
        for pm in (3, 60):
            if pm not in ch["ma"]:
                ch["ma"][pm] = np.array([x if x is not None else np.nan for x in ser["prep"]["M"][pm]], dtype=float)
        kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        er15 = r116.compute_er15(ch["c"])
        times = [b["time"] for b in bars_r87]
        t_to_j = {int(t): idx for idx, t in enumerate(times)}
        j_w0 = next((idx for idx, t in enumerate(times) if t >= w0), pad_n)
        j_mjt = t_to_j.get(int(mjt)) if mjt else (t_to_j.get(int(min(pb_ends))) if pb_ends else j_w0)
        scans_dyn = {p: r116_p1.scan_pair_dynamic_swing(ch, p[0], p[1], side, er15, min_j=max(38, j_w0 - 5)) for p in H25_FIVE_PAIRS}

        search_lo = max(38, (j_mjt - 1) if mjt else (j_mjt - 5))
        search_hi = min(len(bars_r87) - 2, (j_mjt + 3) if mjt else (j_mjt + 2))
        search_order = sorted(range(search_lo, search_hi + 1), key=lambda x: (0 if x >= j_mjt else 1, abs(x - j_mjt)))

        cost_info = cost_table.get(root, {"tick": 1.0})
        is_small = tf in r116.SMALL_TFS

        for sm in STEP_MODES:
            for j in search_order:
                m6_now = bool(check_m6_single_entry_k(kser, j, side)["passed"] or check_m6_multi_entry_k(kser, j, side, box_len=4)["passed"])
                m6_prev = bool(check_m6_single_entry_k(kser, j - 1, side)["passed"] or check_m6_multi_entry_k(kser, j - 1, side, box_len=4)["passed"])
                hit = False
                for p in H25_FIVE_PAIRS:
                    is_str = bool(scans_dyn[p]["fire_e2_all"][j])
                    is_shl = bool(scans_dyn[p]["fire_shallow"][j])
                    if not (is_str or is_shl):
                        continue
                    ok, _ = check_step_pass(sm, tf, side, j, p, is_shl and not is_str, ch, m6_now, m6_prev)
                    if not ok:
                        continue
                    pk_i = int(scans_dyn[p]["pk_idx"][j])
                    stop_info = compute_h25_cluster_stop(ch, p[0], p[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                    stop_dist = max(abs(float(ch["c"][j]) - float(stop_info["sl_box_price"])), cost_info["tick"])
                    if is_small and (stop_dist / cost_info["tick"]) < 12.0:
                        continue
                    hit = True
                    break
                if hit:
                    hits_by_step[sm].append(sid)
                    break

    return {sm: {"count": len(v), "samples": v} for sm, v in hits_by_step.items()}


def main() -> None:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}

    sample_check = eval_12_samples_across_steps(cost_table)
    print("=== 12 Positive Samples Recognition Across Steps ===")
    for sm, sc in sample_check.items():
        print(f"  {sm:24s}: {sc['count']}/12 -> {sc['samples']}")

    trades_store: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    gated_rand_pools: Dict[Tuple[str, str, int], List[int]] = defaultdict(list)
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for root in EXPLORE_SYMBOLS:
        cid = f"tianqin:KQ.i@{root}"
        cost_info = cost_table[root]
        for tf in EXPLORE_TFS:
            ser = r115.r87.load_series(cid, tf, all_mas)
            if ser is None:
                continue
            bars_raw = ser["prep"]["_bars"]
            close_off = r116.TF_CLOSE_OFFSET[tf]
            valid_mask = [(int(t) + close_off) <= r116.CUTOFF_TS for t in ser["times"]]
            bars_cut = [b for b, ok in zip(bars_raw, valid_mask) if ok]
            if len(bars_cut) < 80:
                continue

            ser_cut = r115.r87.build_series(bars_cut, all_mas)
            n = ser_cut["n"]
            times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)
            is_small = bool(tf in r116.SMALL_TFS)

            if is_small:
                first_design_idx = 45
                sp_group = "SmallTF_3m_15m"
            else:
                idx_ge_2025 = np.where(times_c >= r116.SPLIT_2025_TS)[0]
                if len(idx_ge_2025) == 0:
                    continue
                first_design_idx = int(idx_ge_2025[0])
                sp_group = "Design_30m_4d"

            ch = prepare_chart_arrays(bars_cut)
            for pm in (3, 60):
                if pm not in ch["ma"]:
                    ch["ma"][pm] = np.array([x if x is not None else np.nan for x in ser_cut["prep"]["M"][pm]], dtype=float)
            kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
            kser["M"] = dict(ch["ma"])
            er15 = r116.compute_er15(ch["c"])

            m6_lazy: Dict[Tuple[int, int], bool] = {}
            dk_lazy: Dict[Tuple[int, int], bool] = {}

            def get_m6(side_v: int, idx_v: int) -> bool:
                if idx_v < 35:
                    return False
                key = (side_v, idx_v)
                if key not in m6_lazy:
                    s_ok = bool(check_m6_single_entry_k(kser, idx_v, side_v)["passed"])
                    m_ok = bool(check_m6_multi_entry_k(kser, idx_v, side_v, box_len=4)["passed"])
                    m6_lazy[key] = s_ok or m_ok
                return m6_lazy[key]

            for side in (1, -1):
                mf10, ms20 = ch["ma"][10], ch["ma"][20]
                raw_pool = []
                for j in range(max(45, first_design_idx), n - 5):
                    if np.isfinite(mf10[j]) and np.isfinite(ms20[j]) and np.isfinite(ms20[j - 1]):
                        if side * (mf10[j] - ms20[j]) > 0 and side * (ms20[j] - ms20[j - 1]) > 0:
                            raw_pool.append(j)
                if len(raw_pool) > 60:
                    stride = max(1, len(raw_pool) // 60)
                    raw_pool = raw_pool[::stride][:60]
                gated_rand_pools[(root, tf, side)] = raw_pool

            series_cache[(root, tf)] = {
                "ch": ch,
                "kser": kser,
                "dk_lazy": dk_lazy,
                "cost_info": cost_info,
                "n": n,
                "is_small": is_small,
            }

            for side in (1, -1):
                scans_dt = {p: r116.scan_pair_dual_tier(ch, p[0], p[1], side, er15, min_j=first_design_idx) for p in H25_FIVE_PAIRS}
                mask_strong = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_strong"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_shallow = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_shallow"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )

                sim_cache: Dict[Tuple[int, int, Tuple[int, int], float, float], Tuple[Dict[str, Any], Dict[str, Any]]] = {}

                for sm in STEP_MODES:
                    active_exit_by_x: Dict[str, int] = {xm: -1 for xm in EXIT_MODES}
                    for j in range(max(45, first_design_idx), n - 2):
                        if not (mask_strong[j] or mask_shallow[j]):
                            continue
                        is_shl = bool(mask_shallow[j] and not mask_strong[j])
                        fired_p = next(
                            p for p in H25_FIVE_PAIRS if (scans_dt[p]["fire_strong"][j] if mask_strong[j] else scans_dt[p]["fire_shallow"][j])
                        )
                        m6_now = get_m6(side, j)
                        m6_prev = get_m6(side, j - 1)
                        passed, weight = check_step_pass(sm, tf, side, j, fired_p, is_shl, ch, m6_now, m6_prev)
                        if not passed:
                            continue

                        pk_i = int(scans_dt[fired_p]["pk_idx"][j])
                        stop_info = compute_h25_cluster_stop(ch, fired_p[0], fired_p[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                        sl_box = float(stop_info["sl_box_price"])
                        atr_j = float(ch["atr_eff"][j]) if np.isfinite(ch["atr_eff"][j]) and ch["atr_eff"][j] > 0 else 1.0
                        stop_dist = max(abs(float(ch["c"][j]) - sl_box), cost_info["tick"])

                        if stop_dist > 2.8 * atr_j:
                            sl_clust = float(stop_info["sl_cluster_price"])
                            clust_dist = max(abs(float(ch["c"][j]) - sl_clust), cost_info["tick"])
                            if clust_dist <= 2.8 * atr_j:
                                stop_dist = clust_dist
                                sl_box = float(ch["c"][j]) - side * stop_dist
                            else:
                                continue

                        if is_small and (stop_dist / cost_info["tick"]) < 12.0:
                            continue

                        risk_s1 = max(stop_dist, 0.5 * atr_j)
                        ckey = (side, j, fired_p, round(sl_box, 4), round(risk_s1, 4))
                        if ckey not in sim_cache:
                            ex_s = r116.simulate_adaptive_exits(
                                ch, kser, dk_lazy, j, n - 1, side, fired_p[0], fired_p[1], sl_box, risk_s1, cost_info, True, is_small
                            )
                            opp_sl = float(ch["c"][j]) + side * stop_dist
                            opp_s = r116.simulate_adaptive_exits(
                                ch, kser, dk_lazy, j, n - 1, -side, fired_p[0], fired_p[1], opp_sl, risk_s1, cost_info, True, is_small
                            )
                            sim_cache[ckey] = (ex_s, opp_s)
                        ex_suite, opp_suite = sim_cache[ckey]

                        for xm in EXIT_MODES:
                            if j <= active_exit_by_x[xm]:
                                continue
                            active_exit_by_x[xm] = int(ex_suite[xm]["exit_idx"])
                            trades_store[(sm, xm, sp_group)].append({
                                "root": root,
                                "tf": tf,
                                "side": side,
                                "j": int(j),
                                "pair": f"{fired_p[0]}/{fired_p[1]}",
                                "weight": float(weight),
                                "ex": ex_suite[xm],
                                "opp_ex": opp_suite[xm],
                            })

    rng = np.random.default_rng(20261116)
    summary_rows: List[Dict[str, Any]] = []

    for sp_group in ("Design_30m_4d", "SmallTF_3m_15m"):
        tfs_group = ("30m", "60m", "120m", "240m", "1d", "2d", "4d") if sp_group == "Design_30m_4d" else ("3m", "5m", "10m", "15m")
        for xm in ("DX_DynTrend_NoClock", "DX_Track1_PulsePocket", "X0_Clock48_XCH3"):
            for sm in STEP_MODES:
                tr_list = trades_store[(sm, xm, sp_group)]
                if not tr_list:
                    continue
                w_arr = np.array([t["weight"] for t in tr_list], dtype=float)
                w_norm = w_arr / np.mean(w_arr)
                r_1t = np.array([t["ex"]["net_1t_r"] for t in tr_list], dtype=float) * w_norm
                r_2t = np.array([t["ex"]["net_2t_r"] for t in tr_list], dtype=float) * w_norm
                r_opp = np.array([t["opp_ex"]["net_2t_r"] for t in tr_list], dtype=float) * w_norm

                mean_1t = float(np.mean(r_1t))
                mean_2t = float(np.mean(r_2t))
                mean_opp = float(np.mean(r_opp))
                win_rate = float(np.mean(r_2t > 0))
                se_2t = float(np.std(r_2t, ddof=1) / math.sqrt(len(r_2t))) if len(r_2t) > 1 else 1.0

                rand_means = []
                for _ in range(30):
                    r_vals = []
                    for t in tr_list:
                        pool = gated_rand_pools[(t["root"], t["tf"], t["side"])]
                        if not pool:
                            continue
                        rj = int(pool[int(rng.integers(0, len(pool)))])
                        sctx = series_cache[(t["root"], t["tf"])]
                        rcache = sctx.setdefault("rand_cache", {})
                        rkey = (t["side"], rj)
                        if rkey not in rcache:
                            ch_r = sctx["ch"]
                            atr_r = float(ch_r["atr_eff"][rj]) if np.isfinite(ch_r["atr_eff"][rj]) and ch_r["atr_eff"][rj] > 0 else 1.0
                            sl_r = float(ch_r["c"][rj]) - t["side"] * atr_r
                            rcache[rkey] = r116.simulate_adaptive_exits(
                                ch_r, sctx["kser"], sctx["dk_lazy"], rj, sctx["n"] - 1, t["side"], 10, 20, sl_r, atr_r, sctx["cost_info"], True, sctx["is_small"]
                            )
                        r_vals.append(float(rcache[rkey][xm]["net_2t_r"]))
                    if r_vals:
                        rand_means.append(float(np.mean(r_vals)))
                rand_p50 = float(np.median(rand_means)) if rand_means else 0.0
                z_vs_rand = (mean_2t - rand_p50) / max(se_2t, 1e-9)

                by_sym = {}
                for sym in EXPLORE_SYMBOLS:
                    sub = [r_2t[idx] for idx, t in enumerate(tr_list) if t["root"] == sym]
                    by_sym[sym] = {"n": len(sub), "mean_net2t_r": round(float(np.mean(sub)), 4) if sub else 0.0}

                by_tf = {}
                for tf_k in tfs_group:
                    sub_2t = [r_2t[idx] for idx, t in enumerate(tr_list) if t["tf"] == tf_k]
                    by_tf[tf_k] = {
                        "n": len(sub_2t),
                        "wr": round(float(np.mean(np.array(sub_2t) > 0)), 4) if sub_2t else 0.0,
                        "mean_net2t_r": round(float(np.mean(sub_2t)), 4) if sub_2t else 0.0,
                        "sum_net2t_r": round(float(np.sum(sub_2t)), 1) if sub_2t else 0.0,
                    }

                row = {
                    "split": sp_group,
                    "exit": xm,
                    "step": sm,
                    "n": len(tr_list),
                    "wr": round(win_rate, 4),
                    "net_1t_r": round(mean_1t, 4),
                    "net_2t_r": round(mean_2t, 4),
                    "tot_2t_r": round(float(np.sum(r_2t)), 1),
                    "rand_p50": round(rand_p50, 4),
                    "z": round(z_vs_rand, 2),
                    "opp_r": round(mean_opp, 4),
                    "by_sym": by_sym,
                    "by_tf": by_tf,
                }
                summary_rows.append(row)
                bs = by_sym
                tf_30_or_5 = by_tf.get("30m") if sp_group == "Design_30m_4d" else by_tf.get("5m")
                tf_lbl = "30m" if sp_group == "Design_30m_4d" else "5m"
                print(
                    f"{sp_group:14s} | {xm:22s} | {sm:22s} | n={row['n']:3d} | wr={row['wr']*100:4.1f}% | "
                    f"1t={row['net_1t_r']:+.4f}R | 2t={row['net_2t_r']:+.4f}R ({row['tot_2t_r']:+6.1f}R) | "
                    f"rand={row['rand_p50']:+.4f}R | z={row['z']:+5.2f} | opp={row['opp_r']:+.3f}R | "
                    f"SH={bs['CZCE.SH']['mean_net2t_r']:+.3f}({bs['CZCE.SH']['n']}) P={bs['DCE.p']['mean_net2t_r']:+.3f}({bs['DCE.p']['n']}) SA={bs['CZCE.SA']['mean_net2t_r']:+.3f}({bs['CZCE.SA']['n']}) | "
                    f"{tf_lbl}={tf_30_or_5['mean_net2t_r']:+.3f}R({tf_30_or_5['n']}笔,{tf_30_or_5['wr']*100:.0f}%)"
                )

    elapsed = round(time.time() - t0, 2)
    out_p = OUT / "results_step_ablation_4fixes.json"
    out_p.write_text(
        json.dumps({"elapsed_sec": elapsed, "val_look_count": 0, "sample_12_check": sample_check, "rows": summary_rows}, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    print(f"=== Saved to {out_p.name} in {elapsed}s ===")


if __name__ == "__main__":
    main()
