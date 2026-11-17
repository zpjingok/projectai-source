#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 116 Part 4 — Full 15-Symbol Design-Split Verification of Locked Step1+Step2 Dual-Track S-Trend.
Strictly locks Val_Pre2025 (Val_Look_Count = 0).
Reports:
  - All 15 symbols overall
  - Explore_3 (CZCE.SH, DCE.p, CZCE.SA) vs HeldOut_12 (12 symbols untouched in Run 116)
  - Per-timeframe breakdown across all 11 non-overlapping timeframes (3m, 5m, 10m, 15m + 30m, 60m, 120m, 240m, 1d, 2d, 4d)
  - Per-symbol breakdown across all 15 symbols
  - Matched random entry control (z_vs_rand), opposite-side entry, and 1t / 2t net R.
"""
from __future__ import annotations

import json
import math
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

import run115_d61_backtest_engine_v2 as r115
import run116_adaptive_dualtrack_fast as r116
import s_kbar_recognizers_v2_final_frozen as kbar_frozen
from s_background_scorer_v2_frozen import BG_MAS
from s_curve_detector_v2_1_h25 import (
    H25_FIVE_PAIRS,
    compute_h25_cluster_stop,
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)
from s_m6_goodk_v22_no_step5_6 import check_m6_multi_entry_k, check_m6_single_entry_k

OUT = ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"
EXPLORE_3_SET = {"CZCE.SH", "DCE.p", "CZCE.SA"}
ALL_11_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d")

ENTRY_MODES = (
    "E0_H25_Base",
    "E5b_Old_H25_WithM6",
    "E3b_Step2_StrongBulge_1x2x",
    "E4_Step2_DualTier_1x2x",
    "E4L_Step2_LightSwing_Only",
)

EXIT_MODES = (
    "X0_Clock48_XCH3",
    "DX_DynTrend_NoClock",
    "DX_Track1_PulsePocket",
)

# Which (entry, exit) pairs to evaluate & report
EVAL_PAIRS = (
    ("E0_H25_Base", "X0_Clock48_XCH3"),
    ("E0_H25_Base", "DX_DynTrend_NoClock"),
    ("E5b_Old_H25_WithM6", "X0_Clock48_XCH3"),
    ("E5b_Old_H25_WithM6", "DX_DynTrend_NoClock"),
    ("E3b_Step2_StrongBulge_1x2x", "X0_Clock48_XCH3"),
    ("E3b_Step2_StrongBulge_1x2x", "DX_DynTrend_NoClock"),
    ("E3b_Step2_StrongBulge_1x2x", "DX_Track1_PulsePocket"),
    ("E4_Step2_DualTier_1x2x", "X0_Clock48_XCH3"),
    ("E4_Step2_DualTier_1x2x", "DX_DynTrend_NoClock"),
    ("E4_Step2_DualTier_1x2x", "DX_Track1_PulsePocket"),
    ("E4L_Step2_LightSwing_Only", "DX_Track1_PulsePocket"),
)


def main() -> None:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    all_symbols = tuple(sorted(cost_table.keys()))
    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}

    trades_store: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    gated_rand_pools: Dict[Tuple[str, str, int], List[int]] = defaultdict(list)
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
    blocked_val_pre2025 = 0

    for sym_idx, root in enumerate(all_symbols, 1):
        cid = f"tianqin:KQ.i@{root}"
        cost_info = cost_table[root]
        t_sym = time.time()
        for tf in ALL_11_TFS:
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
                if len(raw_pool) > 50:
                    stride = max(1, len(raw_pool) // 50)
                    raw_pool = raw_pool[::stride][:50]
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
                scans_e0 = {p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f") for p in H25_FIVE_PAIRS}
                scans_dt = {p: r116.scan_pair_dual_tier(ch, p[0], p[1], side, er15, min_j=first_design_idx) for p in H25_FIVE_PAIRS}

                mask_e0 = select_shallowest_uncrossed_fires(scans_e0, H25_FIVE_PAIRS)
                mask_strong = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_strong"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_shallow = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_shallow"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_light = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_light"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )

                sim_cache: Dict[Tuple[int, int, Tuple[int, int], float, float], Tuple[Dict[str, Any], Dict[str, Any]]] = {}

                for emode, xmode in EVAL_PAIRS:
                    active_exit = -1
                    for j in range(45, n - 2):
                        if j < first_design_idx:
                            blocked_val_pre2025 += 1
                            continue
                        if j <= active_exit:
                            continue

                        fired_p = None
                        weight = 1.0
                        scan_ref = scans_dt
                        atr_j = max(float(ch["atr_eff"][j]), 1e-9)
                        bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / atr_j
                        dist_m10_atr = abs(float(ch["c"][j] - ch["ma"][10][j])) / atr_j
                        body_atr = side * float(ch["c"][j] - ch["o"][j]) / atr_j

                        if emode == "E0_H25_Base":
                            if not mask_e0[j]:
                                continue
                            fired_p = next(p for p in H25_FIVE_PAIRS if scans_e0[p]["fire"][j])
                            scan_ref = scans_e0
                        elif emode == "E5b_Old_H25_WithM6":
                            if not mask_e0[j]:
                                continue
                            if not (get_m6(side, j) or get_m6(side, j - 1)):
                                continue
                            fired_p = next(p for p in H25_FIVE_PAIRS if scans_e0[p]["fire"][j])
                            scan_ref = scans_e0
                        elif emode == "E3b_Step2_StrongBulge_1x2x":
                            if not (mask_strong[j] or mask_shallow[j]):
                                continue
                            m6_now = get_m6(side, j)
                            non_climax_m6_now = m6_now and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
                            if not (body_atr >= 0.20 or non_climax_m6_now):
                                continue
                            if mask_strong[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_strong"][j])
                                weight = 2.0 if non_climax_m6_now else 1.0
                            else:
                                if not non_climax_m6_now:
                                    continue
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_shallow"][j])
                                weight = 1.0
                        elif emode == "E4_Step2_DualTier_1x2x":
                            if not (mask_strong[j] or mask_shallow[j] or mask_light[j]):
                                continue
                            m6_now = get_m6(side, j)
                            non_climax_m6_now = m6_now and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
                            if not (body_atr >= 0.20 or non_climax_m6_now):
                                continue
                            if mask_strong[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_strong"][j])
                                weight = 2.0 if non_climax_m6_now else 1.0
                            elif mask_shallow[j]:
                                if not non_climax_m6_now:
                                    continue
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_shallow"][j])
                                weight = 1.0
                            else:
                                m20_j, m35_j = float(ch["ma"][20][j]), float(ch["ma"][35][j])
                                outer_ok = np.isfinite(m20_j) and np.isfinite(m35_j) and side * (m20_j - m35_j) > 0
                                if not (non_climax_m6_now and outer_ok):
                                    continue
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_light"][j])
                                weight = 1.0
                        elif emode == "E4L_Step2_LightSwing_Only":
                            if not mask_light[j]:
                                continue
                            m6_now = get_m6(side, j)
                            non_climax_m6_now = m6_now and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
                            m20_j, m35_j = float(ch["ma"][20][j]), float(ch["ma"][35][j])
                            outer_ok = np.isfinite(m20_j) and np.isfinite(m35_j) and side * (m20_j - m35_j) > 0
                            if not (non_climax_m6_now and outer_ok):
                                continue
                            fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_light"][j])
                            weight = 1.0

                        pk_i = int(scan_ref[fired_p]["pk_idx"][j])
                        stop_info = compute_h25_cluster_stop(ch, fired_p[0], fired_p[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                        sl_box = float(stop_info["sl_box_price"])
                        stop_dist = max(abs(float(ch["c"][j]) - sl_box), cost_info["tick"])

                        if emode not in ("E0_H25_Base", "E5b_Old_H25_WithM6") and stop_dist > 2.8 * atr_j:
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

                        active_exit = int(ex_suite[xmode]["exit_idx"])
                        trades_store[(emode, xmode, sp_group)].append({
                            "root": root,
                            "tf": tf,
                            "side": side,
                            "j": int(j),
                            "pair": f"{fired_p[0]}/{fired_p[1]}",
                            "weight": float(weight),
                            "ex": ex_suite[xmode],
                            "opp_ex": opp_suite[xmode],
                            "slot_xmode": xmode,
                        })
        print(f"[{sym_idx:2d}/15] {root:10s} finished in {time.time() - t_sym:.1f}s")

    rng = np.random.default_rng(20261116)
    summary_rows: List[Dict[str, Any]] = []

    def eval_list(sp_group: str, emode: str, xmode: str, tr_list: List[Dict[str, Any]]) -> Dict[str, Any]:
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
        for _ in range(25):
            r_vals = []
            for t in tr_list:
                pool = gated_rand_pools[(t["root"], t["tf"], t["side"])]
                if not pool:
                    continue
                rj = int(pool[int(rng.integers(0, len(pool)))])
                sctx = series_cache[(t["root"], t["tf"])]
                rcache = sctx.setdefault("rand_cache", {})
                if (t["side"], rj) not in rcache:
                    ch_r = sctx["ch"]
                    atr_r = float(ch_r["atr_eff"][rj]) if np.isfinite(ch_r["atr_eff"][rj]) and ch_r["atr_eff"][rj] > 0 else 1.0
                    sl_r = float(ch_r["c"][rj]) - t["side"] * atr_r
                    rcache[(t["side"], rj)] = r116.simulate_adaptive_exits(
                        ch_r, sctx["kser"], sctx["dk_lazy"], rj, sctx["n"] - 1, t["side"], 10, 20, sl_r, atr_r, sctx["cost_info"], True, sctx["is_small"]
                    )
                r_vals.append(float(rcache[(t["side"], rj)][t["slot_xmode"]]["net_2t_r"]))
            if r_vals:
                rand_means.append(float(np.mean(r_vals)))
        rand_p50 = float(np.median(rand_means)) if rand_means else 0.0
        z_vs_rand = (mean_2t - rand_p50) / max(se_2t, 1e-9)

        # Split by Explore_3 vs HeldOut_12
        exp3_r = [r_2t[i] for i, t in enumerate(tr_list) if t["root"] in EXPLORE_3_SET]
        held12_r = [r_2t[i] for i, t in enumerate(tr_list) if t["root"] not in EXPLORE_3_SET]

        by_sym = {}
        for sym in all_symbols:
            sub = [r_2t[idx] for idx, t in enumerate(tr_list) if t["root"] == sym]
            by_sym[sym] = {
                "n": len(sub),
                "wr": round(float(np.mean(np.array(sub) > 0)), 4) if sub else 0.0,
                "mean_net2t_r": round(float(np.mean(sub)), 4) if sub else 0.0,
                "sum_net2t_r": round(float(np.sum(sub)), 1) if sub else 0.0,
            }

        tfs_group = ("30m", "60m", "120m", "240m", "1d", "2d", "4d") if sp_group == "Design_30m_4d" else ("3m", "5m", "10m", "15m")
        by_tf = {}
        for tf_k in tfs_group:
            sub_1t = [r_1t[idx] for idx, t in enumerate(tr_list) if t["tf"] == tf_k]
            sub_2t = [r_2t[idx] for idx, t in enumerate(tr_list) if t["tf"] == tf_k]
            by_tf[tf_k] = {
                "n": len(sub_2t),
                "wr": round(float(np.mean(np.array(sub_2t) > 0)), 4) if sub_2t else 0.0,
                "mean_net1t_r": round(float(np.mean(sub_1t)), 4) if sub_1t else 0.0,
                "mean_net2t_r": round(float(np.mean(sub_2t)), 4) if sub_2t else 0.0,
                "sum_net2t_r": round(float(np.sum(sub_2t)), 1) if sub_2t else 0.0,
            }

        pos_syms = sum(1 for sym in all_symbols if by_sym[sym]["n"] > 0 and by_sym[sym]["mean_net2t_r"] > 0)

        return {
            "split": sp_group,
            "entry": emode,
            "exit": xmode,
            "n": len(tr_list),
            "wr": round(win_rate, 4),
            "net_1t_r": round(mean_1t, 4),
            "net_2t_r": round(mean_2t, 4),
            "tot_2t_r": round(float(np.sum(r_2t)), 1),
            "rand_p50": round(rand_p50, 4),
            "z": round(z_vs_rand, 2),
            "opp_r": round(mean_opp, 4),
            "explore3_n": len(exp3_r),
            "explore3_mean_2t_r": round(float(np.mean(exp3_r)), 4) if exp3_r else 0.0,
            "explore3_sum_2t_r": round(float(np.sum(exp3_r)), 1) if exp3_r else 0.0,
            "heldout12_n": len(held12_r),
            "heldout12_mean_2t_r": round(float(np.mean(held12_r)), 4) if held12_r else 0.0,
            "heldout12_sum_2t_r": round(float(np.sum(held12_r)), 1) if held12_r else 0.0,
            "positive_symbols_count": pos_syms,
            "by_sym": by_sym,
            "by_tf": by_tf,
        }

    print("\n====================================================================================================")
    print("=== 15-SYMBOL DESIGN SPLIT VERIFICATION SUMMARY (Val_Look_Count = 0) ===")
    print("====================================================================================================")
    for sp_group in ("Design_30m_4d", "SmallTF_3m_15m"):
        for emode, xmode in EVAL_PAIRS:
            tr_list = trades_store[(emode, xmode, sp_group)]
            if not tr_list:
                continue
            r = eval_list(sp_group, emode, xmode, tr_list)
            summary_rows.append(r)
            print(
                f"{sp_group:14s} | {emode:28s} | {xmode:22s} | n={r['n']:4d} | wr={r['wr']*100:4.1f}% | "
                f"1t={r['net_1t_r']:+.4f}R | 2t={r['net_2t_r']:+.4f}R ({r['tot_2t_r']:+7.1f}R) | "
                f"rand={r['rand_p50']:+.4f}R | z={r['z']:+5.2f} | opp={r['opp_r']:+.3f}R | "
                f"Exp3={r['explore3_mean_2t_r']:+.3f}R({r['explore3_sum_2t_r']:+.1f}R) | "
                f"HeldOut12={r['heldout12_mean_2t_r']:+.3f}R({r['heldout12_sum_2t_r']:+.1f}R) | PosSyms={r['positive_symbols_count']}/15"
            )

        # Also evaluate the Two Independent Sub-Slots Portfolio
        slot_a = trades_store[("E3b_Step2_StrongBulge_1x2x", "DX_DynTrend_NoClock", sp_group)]
        slot_b = trades_store[("E4L_Step2_LightSwing_Only", "DX_Track1_PulsePocket", sp_group)]
        if slot_a and slot_b:
            r = eval_list(sp_group, "E5_Step2_TwoSubSlots_Combined", "SlotA_DynTrend+SlotB_Pulse", slot_a + slot_b)
            summary_rows.append(r)
            print(
                f"{sp_group:14s} | {r['entry']:28s} | {r['exit']:22s} | n={r['n']:4d} | wr={r['wr']*100:4.1f}% | "
                f"1t={r['net_1t_r']:+.4f}R | 2t={r['net_2t_r']:+.4f}R ({r['tot_2t_r']:+7.1f}R) | "
                f"rand={r['rand_p50']:+.4f}R | z={r['z']:+5.2f} | opp={r['opp_r']:+.3f}R | "
                f"Exp3={r['explore3_mean_2t_r']:+.3f}R({r['explore3_sum_2t_r']:+.1f}R) | "
                f"HeldOut12={r['heldout12_mean_2t_r']:+.3f}R({r['heldout12_sum_2t_r']:+.1f}R) | PosSyms={r['positive_symbols_count']}/15"
            )

    elapsed = round(time.time() - t0, 2)
    out_p = OUT / "results_all15_design_verify.json"
    out_p.write_text(
        json.dumps(
            {
                "elapsed_sec": elapsed,
                "val_look_count": 0,
                "blocked_val_pre2025": blocked_val_pre2025,
                "symbols": all_symbols,
                "tfs": ALL_11_TFS,
                "rows": summary_rows,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"=== Saved to {out_p.name} in {elapsed}s (blocked_val_pre2025={blocked_val_pre2025}) ===")


if __name__ == "__main__":
    main()
