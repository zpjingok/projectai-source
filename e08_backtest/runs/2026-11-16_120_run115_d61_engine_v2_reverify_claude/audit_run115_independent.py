#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 120: Independent Audit & Causal Re-verification of Run 115 (`run115_d61_backtest_engine_v2.py`).
Strictly read-only on Run 115 directory and strictly locked to Design_2025_2026 / SmallTF_All (Val_Look_Count = 0).
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

R120_DIR = Path(__file__).resolve().parent
ROOT = R120_DIR.parents[2]
R114_DIR = ROOT / "e08_backtest/runs/2026-11-16_114_D61正式回测引擎设计段调通与冻结_antigravity"
R115_DIR = ROOT / "e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity"
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"


def sha12(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def compare_nested(a: Any, b: Any, path: str = "", diffs: Optional[List[str]] = None) -> Tuple[int, List[str]]:
    if diffs is None:
        diffs = []
    if isinstance(a, dict) and isinstance(b, dict):
        leaves = 0
        ka, kb = set(a.keys()), set(b.keys())
        if ka != kb:
            diffs.append(f"{path}: key mismatch {sorted(ka - kb)} vs {sorted(kb - ka)}")
        for k in sorted(ka & kb):
            sub_leaves, _ = compare_nested(a[k], b[k], f"{path}.{k}" if path else str(k), diffs)
            leaves += sub_leaves
        return leaves, diffs
    if isinstance(a, list) and isinstance(b, list):
        leaves = 0
        if len(a) != len(b):
            diffs.append(f"{path}: len mismatch {len(a)} != {len(b)}")
        for idx, (va, vb) in enumerate(zip(a, b)):
            sub_leaves, _ = compare_nested(va, vb, f"{path}[{idx}]", diffs)
            leaves += sub_leaves
        return leaves, diffs
    if a != b:
        diffs.append(f"{path}: {a!r} != {b!r}")
    return 1, diffs


def run_layer23_and_short_truncation_checks(m: Any) -> Dict[str, Any]:
    """
    Independently test causal truncation on Layer 1/2/3 (`score_s_background`, `evaluate_fan_relay`,
    `simulate_layer3_pyramid_variants`) and Section 1.2 short-term 14-exit grid in Design_2025_2026 ONLY.
    Never evaluates or computes PnL for any trade with close_ts < SPLIT_2025_TS.
    """
    cost_table = m.load_cost_table()
    all_mas = set(m.BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}
    sample_specs = [
        ("DCE.p", "30m"),
        ("CZCE.SA", "60m"),
        ("CZCE.OI", "120m"),
        ("SHFE.ru", "30m"),
        ("INE.sc", "60m"),
        ("SHFE.sn", "120m"),
        ("GFEX.lc", "30m"),
        ("DCE.jm", "60m"),
    ]

    collected: List[Dict[str, Any]] = []
    series_mem: Dict[Tuple[str, str], Dict[str, Any]] = {}

    for root, tf_name in sample_specs:
        cid = f"tianqin:KQ.i@{root}"
        ser = m.r87.load_series(cid, tf_name, all_mas)
        assert ser is not None
        close_off = m.TF_CLOSE_OFFSET[tf_name]
        bars_cut = [b for b, t in zip(ser["prep"]["_bars"], ser["times"]) if int(t) + close_off <= m.CUTOFF_TS]
        ser_cut = m.r87.build_series(bars_cut, all_mas)
        n = ser_cut["n"]
        times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)
        idx_ge_2025 = np.where(times_c >= m.SPLIT_2025_TS)[0]
        first_design_idx = int(idx_ge_2025[0])
        ch = m.prepare_chart_arrays(bars_cut)
        kser = m.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        cost_info = cost_table[root]

        m6_any = {}
        dk_cache = {}
        for side in (1, -1):
            s_pass = np.zeros(n, dtype=bool)
            m_pass = np.zeros(n, dtype=bool)
            dk_pass = np.zeros(n, dtype=bool)
            for j in range(35, n):
                s_pass[j] = bool(m.check_m6_single_entry_k(kser, j, side, return_features_on_fail=False)["passed"])
                m_pass[j] = bool(m.check_m6_multi_entry_k(kser, j, side, box_len=4, return_features_on_fail=False)["passed"])
                dk_pass[j] = bool(m.kbar_frozen.recognize_exit_danger_k(kser, j, side)["passed"])
            m6_any[side] = s_pass | m_pass
            dk_cache[side] = dk_pass

        series_mem[(root, tf_name)] = {
            "bars_cut": bars_cut,
            "ser_cut": ser_cut,
            "ch": ch,
            "kser": kser,
            "dk_cache": dk_cache,
            "cost_info": cost_info,
            "n": n,
        }

        for side in (1, -1):
            scans_h25 = {
                p: m.scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f")
                for p in m.H25_FIVE_PAIRS
            }
            e5a_mask = m.select_shallowest_uncrossed_fires(scans_h25, m.H25_FIVE_PAIRS)
            active_exit_e5b = -1
            for j in range(max(65, first_design_idx), n - 1):
                # Enforce Design_2025_2026 only
                assert int(times_c[j]) >= m.SPLIT_2025_TS
                if e5a_mask[j] and (m6_any[side][j] or m6_any[side][j - 1]) and j > active_exit_e5b:
                    fp = next((p for p in m.H25_FIVE_PAIRS if scans_h25[p]["fire"][j]), m.H25_FIVE_PAIRS[0])
                    tc_i = int(scans_h25[fp]["tc_idx"][j])
                    pk_i = int(scans_h25[fp]["pk_idx"][j])
                    tr_i = int(scans_h25[fp]["tr_idx"][j])
                    stop_info = m.compute_h25_cluster_stop(ch, fp[0], fp[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                    sl_box_p = float(stop_info["sl_box_price"])
                    atr_j = float(ch["atr_eff"][j])
                    risk_s1 = max(max(abs(float(ch["c"][j]) - sl_box_p), cost_info["tick"]), 0.5 * atr_j)
                    bg_res = {"layers": 1, "score": 0}
                    if tc_i >= 0 and pk_i > tc_i and j > pk_i:
                        bg_res = m.score_s_background(kser, j, fp[0], fp[1], side, tc_i, pk_i, tr_i, atr_arr=ch["atr_eff"])
                    bg_l = int(bg_res.get("layers", 1))
                    ma60_j = float(ch["ma"][60][j]) if np.isfinite(ch["ma"][60][j]) else float(ch["c"][j])
                    dist60_j = side * (float(ch["c"][j]) - ma60_j) / atr_j
                    ex_suite = m.simulate_trade_exit_suite(
                        ch, kser, dk_cache[side], j, n - 1, side, fp[0], fp[1], sl_box_p, risk_s1, cost_info, bg_l, dist60_j
                    )
                    active_exit_e5b = int(ex_suite["XCH3_Causal"]["exit_idx"])
                    b2_res = m.simulate_layer3_pyramid_variants(
                        ch, ser_cut, j, n - 1, side, fp[0], fp[1], tc_i, pk_i, bg_res, sl_box_p, risk_s1, cost_info
                    )
                    sg_res = m.simulate_short_term_14_grid_at_bar(
                        ch, dk_cache[side], j, n - 1, side, cost_info, only_t10_s10=False
                    )
                    collected.append({
                        "vname": "E5b_H25_WithM6",
                        "root": root,
                        "tf": tf_name,
                        "side": side,
                        "j": j,
                        "pair": fp,
                        "tc_i": tc_i,
                        "pk_i": pk_i,
                        "tr_i": tr_i,
                        "sl_box_p": sl_box_p,
                        "risk_s1": risk_s1,
                        "bg_res": bg_res,
                        "dist60_j": dist60_j,
                        "ex_suite": ex_suite,
                        "b2_res": b2_res,
                        "sg_res": sg_res,
                    })

            # Also collect E2_V2_Main signals on the same series
            pvs = {p: m.r87.PairView(ser_cut, p[0], p[1], side) for p in m.FIXED3_PAIRS}
            active_exit_e2 = -1
            for j in range(max(65, first_design_idx), n - 1):
                assert int(times_c[j]) >= m.SPLIT_2025_TS
                if j <= active_exit_e2:
                    continue
                for (f_p, s_p) in m.FIXED3_PAIRS:
                    pv = pvs[(f_p, s_p)]
                    if float(pv.g[j]) <= 0.0:
                        continue
                    ev_int, _ = m.check_s_trend_signal(ser_cut, pv, j, f_p, s_p, side, mode="either", ruler="intrinsic")
                    if ev_int is not None:
                        tc_i, pk_i, tr_i = int(ev_int["tc"]), int(ev_int["t_peak"]), int(ev_int["t_trough"])
                        stop_info = m.compute_h25_cluster_stop(ch, f_p, s_p, side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                        sl_box_p = float(stop_info["sl_box_price"])
                        atr_j = float(ch["atr_eff"][j])
                        risk_s1 = max(max(abs(float(ch["c"][j]) - sl_box_p), cost_info["tick"]), 0.5 * atr_j)
                        bg_res = m.score_s_background(kser, j, f_p, s_p, side, tc_i, pk_i, tr_i, atr_arr=ch["atr_eff"])
                        bg_l = int(bg_res.get("layers", 1))
                        ma60_j = float(ch["ma"][60][j]) if np.isfinite(ch["ma"][60][j]) else float(ch["c"][j])
                        dist60_j = side * (float(ch["c"][j]) - ma60_j) / atr_j
                        ex_suite = m.simulate_trade_exit_suite(
                            ch, kser, dk_cache[side], j, n - 1, side, f_p, s_p, sl_box_p, risk_s1, cost_info, bg_l, dist60_j
                        )
                        active_exit_e2 = int(ex_suite["XCH3_Causal"]["exit_idx"])
                        b2_res = m.simulate_layer3_pyramid_variants(
                            ch, ser_cut, j, n - 1, side, f_p, s_p, tc_i, pk_i, bg_res, sl_box_p, risk_s1, cost_info
                        )
                        sg_res = m.simulate_short_term_14_grid_at_bar(
                            ch, dk_cache[side], j, n - 1, side, cost_info, only_t10_s10=False
                        )
                        collected.append({
                            "vname": "E2_V2_Main",
                            "root": root,
                            "tf": tf_name,
                            "side": side,
                            "j": j,
                            "pair": (f_p, s_p),
                            "tc_i": tc_i,
                            "pk_i": pk_i,
                            "tr_i": tr_i,
                            "sl_box_p": sl_box_p,
                            "risk_s1": risk_s1,
                            "bg_res": bg_res,
                            "dist60_j": dist60_j,
                            "ex_suite": ex_suite,
                            "b2_res": b2_res,
                            "sg_res": sg_res,
                        })
                        break

    # Stratified pick >= 60 trades covering E2, TAIL_CAP, L3_SafePyramid add, L3b add, Bucket 1L/2L/3L
    rng = np.random.default_rng(20261116)
    e2_items = [x for x in collected if x["vname"] == "E2_V2_Main"]
    tail_items = [x for x in collected if x["vname"] == "E5b_H25_WithM6" and x["b2_res"]["is_tail_cap"]]
    l3_safe_items = [x for x in collected if x["vname"] == "E5b_H25_WithM6" and x["b2_res"]["L3_SafePyramid"]["add_bar"] is not None]
    l3b_items = [x for x in collected if x["vname"] == "E5b_H25_WithM6" and x["b2_res"]["L3b_Simple05ATR_Add"]["add_bar"] is not None]
    b1_items = [x for x in collected if x["vname"] == "E5b_H25_WithM6" and x["b2_res"]["bg_layers"] == 1]
    b2_items = [x for x in collected if x["vname"] == "E5b_H25_WithM6" and x["b2_res"]["bg_layers"] == 2]
    b3_items = [x for x in collected if x["vname"] == "E5b_H25_WithM6" and x["b2_res"]["bg_layers"] == 3]

    picked_map: Dict[Tuple[str, str, str, int, int], Dict[str, Any]] = {}
    def add_picks(pool: List[Dict[str, Any]], k: int) -> None:
        if not pool:
            return
        idxs = rng.choice(len(pool), size=min(k, len(pool)), replace=False)
        for ii in idxs:
            it = pool[int(ii)]
            key = (it["vname"], it["root"], it["tf"], it["side"], it["j"])
            picked_map[key] = it

    add_picks(e2_items, 12)
    add_picks(tail_items, 15)
    add_picks(l3_safe_items, 15)
    add_picks(l3b_items, 10)
    add_picks(b1_items, 8)
    add_picks(b2_items, 8)
    add_picks(b3_items, 8)
    picked = list(picked_map.values())

    entry_j_diffs = 0
    bg_layer_diffs = 0
    tail_cap_diffs = 0
    exit_8_diffs = 0
    pyramid_6_diffs = 0
    add_bar_trunc_diffs = 0
    short_grid_48_diffs = 0
    short_grid_checked = 0
    add_bar_checked = 0

    exit_names = (
        "XCH3_Causal",
        "X0_Runner",
        "XS_FastAbort_Orig",
        "XS_FastAbort_Idea20_ArcNoResp",
        "XS_ShortSeg_D58",
        "XS_DangerK_H24_All",
        "XS_DangerK_H24_TailOnly",
        "XS_DangerK_Idea20_ShavedWick",
    )
    pyr_names = ("L1_Flat1", "L2_BgOnly_2L3L", "L2_BgTiered", "L3a_BEonly", "L3b_Simple05ATR_Add", "L3_SafePyramid")

    def build_trunc_ctx(bars_tr: List[Dict[str, Any]], side_v: int) -> Tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any], np.ndarray]:
        ser_tr = m.r87.build_series(bars_tr, all_mas)
        ch_tr = m.prepare_chart_arrays(bars_tr)
        kser_tr = m.kbar_frozen.prepare_kbar_series(ch_tr["o"], ch_tr["h"], ch_tr["l"], ch_tr["c"])
        kser_tr["M"] = dict(ch_tr["ma"])
        dk_tr = np.zeros(len(bars_tr), dtype=bool)
        for ti in range(35, len(bars_tr)):
            dk_tr[ti] = bool(m.kbar_frozen.recognize_exit_danger_k(kser_tr, ti, side_v)["passed"])
        return ser_tr, ch_tr, kser_tr, dk_tr

    for it in picked:
        mem = series_mem[(it["root"], it["tf"])]
        bars_cut = mem["bars_cut"]
        cost_info = mem["cost_info"]
        j = it["j"]
        side = it["side"]
        f_p, s_p = it["pair"]

        # 1. Truncate right at entry bar J (`bars_cut[:j+1]`)
        bars_j = list(bars_cut[: j + 1])
        ser_j, ch_j, kser_j, _ = build_trunc_ctx(bars_j, side)
        if it["vname"] == "E5b_H25_WithM6":
            scans_j = {p: m.scan_pair_simple5(ch_j, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f") for p in m.H25_FIVE_PAIRS}
            mask_j = m.select_shallowest_uncrossed_fires(scans_j, m.H25_FIVE_PAIRS)
            m6_now = bool(m.check_m6_goodk_v22_no_step5_6(kser_j, j, side)["passed"] or m.check_m6_goodk_v22_no_step5_6(kser_j, j - 1, side)["passed"])
            fired_j = bool(mask_j[j] and m6_now)
            fp_j = next((p for p in m.H25_FIVE_PAIRS if scans_j[p]["fire"][j]), None)
            if not fired_j or fp_j != (f_p, s_p):
                entry_j_diffs += 1
            tc_j = int(scans_j[(f_p, s_p)]["tc_idx"][j])
            pk_j = int(scans_j[(f_p, s_p)]["pk_idx"][j])
            tr_j = int(scans_j[(f_p, s_p)]["tr_idx"][j])
        else:
            pv_j = m.r87.PairView(ser_j, f_p, s_p, side)
            ev_j, _ = m.check_s_trend_signal(ser_j, pv_j, j, f_p, s_p, side, mode="either", ruler="intrinsic")
            if ev_j is None:
                entry_j_diffs += 1
                tc_j, pk_j, tr_j = it["tc_i"], it["pk_i"], it["tr_i"]
            else:
                tc_j, pk_j, tr_j = int(ev_j["tc"]), int(ev_j["t_peak"]), int(ev_j["t_trough"])

        if (tc_j, pk_j, tr_j) != (it["tc_i"], it["pk_i"], it["tr_i"]):
            entry_j_diffs += 1

        bg_j = {"layers": 1, "score": 0}
        if tc_j >= 0 and pk_j > tc_j and j > pk_j:
            bg_j = m.score_s_background(kser_j, j, f_p, s_p, side, tc_j, pk_j, tr_j, atr_arr=ch_j["atr_eff"])
        if int(bg_j.get("layers", 1)) != it["b2_res"]["bg_layers"] or int(bg_j.get("zpj_bg_pts", 0)) != int(it["bg_res"].get("zpj_bg_pts", 0)):
            bg_layer_diffs += 1

        # TAIL_CAP only uses <= J data (`post_horizon=0`)
        relay_j = m.evaluate_fan_relay(ser_j, j, f_p, s_p, side, tc=tc_j, t_peak=pk_j, bg_info=bg_j, atr_arr=ch_j["atr_eff"], post_horizon=0)
        if bool(relay_j["tail_warning"]) != bool(it["b2_res"]["is_tail_cap"]):
            tail_cap_diffs += 1

        # 2. Truncate at max exit_idx across all 8 exits + 6 pyramid variants (`bars_cut[:max_ex_idx+1]`)
        max_ex_i = max(
            [int(it["ex_suite"][ek]["exit_idx"]) for ek in exit_names]
            + [int(it["b2_res"][pk]["exit_idx"]) for pk in pyr_names]
        )
        bars_ex = list(bars_cut[: max_ex_i + 1])
        ser_ex, ch_ex, kser_ex, dk_ex = build_trunc_ctx(bars_ex, side)
        re_ex = m.simulate_trade_exit_suite(
            ch_ex, kser_ex, dk_ex, j, max_ex_i, side, f_p, s_p, it["sl_box_p"], it["risk_s1"], cost_info, it["b2_res"]["bg_layers"], it["dist60_j"]
        )
        for ek in exit_names:
            o_v, t_v = it["ex_suite"][ek], re_ex[ek]
            if (
                int(o_v["exit_idx"]) != int(t_v["exit_idx"])
                or o_v["exit_reason"] != t_v["exit_reason"]
                or abs(float(o_v["net_2t_r"]) - float(t_v["net_2t_r"])) > 1e-9
            ):
                exit_8_diffs += 1

        re_b2 = m.simulate_layer3_pyramid_variants(
            ch_ex, ser_ex, j, max_ex_i, side, f_p, s_p, tc_j, pk_j, bg_j, it["sl_box_p"], it["risk_s1"], cost_info
        )
        for pk in pyr_names:
            o_v, t_v = it["b2_res"][pk], re_b2[pk]
            if (
                int(o_v["exit_idx"]) != int(t_v["exit_idx"])
                or bool(o_v["triggered_add"]) != bool(t_v["triggered_add"])
                or o_v["add_bar"] != t_v["add_bar"]
                or abs(float(o_v["net_2t_r"]) - float(t_v["net_2t_r"])) > 1e-9
            ):
                pyramid_6_diffs += 1

        # 2a. Also truncate RIGHT AT L3_SafePyramid's own exit_idx (strict per-variant causal check)
        l3_own_ex = int(it["b2_res"]["L3_SafePyramid"]["exit_idx"])
        bars_l3 = list(bars_cut[: l3_own_ex + 1])
        ser_l3, ch_l3, _, _ = build_trunc_ctx(bars_l3, side)
        re_l3 = m.simulate_layer3_pyramid_variants(
            ch_l3, ser_l3, j, l3_own_ex, side, f_p, s_p, tc_j, pk_j, bg_j, it["sl_box_p"], it["risk_s1"], cost_info
        )
        o_l3, t_l3 = it["b2_res"]["L3_SafePyramid"], re_l3["L3_SafePyramid"]
        if (
            int(o_l3["exit_idx"]) != int(t_l3["exit_idx"])
            or bool(o_l3["triggered_add"]) != bool(t_l3["triggered_add"])
            or o_l3["add_bar"] != t_l3["add_bar"]
            or abs(float(o_l3["net_2t_r"]) - float(t_l3["net_2t_r"])) > 1e-9
        ):
            pyramid_6_diffs += 1

        # 2b. If L3_SafePyramid or L3b_Simple05ATR_Add triggered add_bar, truncate RIGHT AT add_bar
        for pk in ("L3_SafePyramid", "L3b_Simple05ATR_Add"):
            ab = it["b2_res"][pk]["add_bar"]
            if ab is not None:
                add_bar_checked += 1
                bars_ab = list(bars_cut[: int(ab) + 1])
                ser_ab, ch_ab, _, _ = build_trunc_ctx(bars_ab, side)
                re_ab = m.simulate_layer3_pyramid_variants(
                    ch_ab, ser_ab, j, int(ab), side, f_p, s_p, tc_j, pk_j, bg_j, it["sl_box_p"], it["risk_s1"], cost_info
                )
                if re_ab[pk]["add_bar"] != ab or not re_ab[pk]["triggered_add"]:
                    add_bar_trunc_diffs += 1

        # 3. Truncate right at J+48 (`bars_cut[:j+49]`) for Section 1.2 short-term 14-exit grid (+ 2 TO baselines)
        if it["sg_res"] is not None and j + 48 < mem["n"]:
            short_grid_checked += 1
            bars_48 = list(bars_cut[: j + 49])
            _, ch_48, _, dk_48 = build_trunc_ctx(bars_48, side)
            re_sg = m.simulate_short_term_14_grid_at_bar(
                ch_48, dk_48, j, j + 48, side, cost_info, only_t10_s10=False
            )
            assert re_sg is not None
            for ck, o_c in it["sg_res"].items():
                t_c = re_sg[ck]
                if (
                    int(o_c["exit_idx"]) != int(t_c["exit_idx"])
                    or o_c["reason"] != t_c["reason"]
                    or abs(float(o_c["e_2t_atr"]) - float(t_c["e_2t_atr"])) > 1e-9
                ):
                    short_grid_48_diffs += 1

    return {
        "total_design_pool_candidates": len(collected),
        "stratified_picked_trades": len(picked),
        "breakdown_picked": {
            "E2_V2_Main": sum(1 for x in picked if x["vname"] == "E2_V2_Main"),
            "E5b_H25_WithM6": sum(1 for x in picked if x["vname"] == "E5b_H25_WithM6"),
            "with_tail_cap": sum(1 for x in picked if x["b2_res"]["is_tail_cap"]),
            "with_L3_SafePyramid_add": sum(1 for x in picked if x["b2_res"]["L3_SafePyramid"]["add_bar"] is not None),
            "with_L3b_05ATR_add": sum(1 for x in picked if x["b2_res"]["L3b_Simple05ATR_Add"]["add_bar"] is not None),
        },
        "entry_and_tctrp_at_J_diffs": entry_j_diffs,
        "layer2_bg_score_at_J_diffs": bg_layer_diffs,
        "layer3_tail_cap_at_J_diffs": tail_cap_diffs,
        "all_8_exits_at_max_exit_diffs": exit_8_diffs,
        "all_6_pyramid_variants_at_max_exit_diffs": pyramid_6_diffs,
        "add_bar_exact_trunc_checked": add_bar_checked,
        "add_bar_exact_trunc_diffs": add_bar_trunc_diffs,
        "short_grid_16cells_at_J48_checked": short_grid_checked,
        "short_grid_16cells_at_J48_diffs": short_grid_48_diffs,
    }


def count_tiny_atr_bars(m: Any) -> Dict[str, Any]:
    """Count bars with atr_eff < 2 ticks across all 15 instruments x 11 TFs (bar counts ONLY, no trade/PnL eval)."""
    cost_table = m.load_cost_table()
    all_mas = set(m.BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}
    rows = []
    pre2025_30m_1d_total = 0
    design_30m_1d_total = 0
    small_tf_total = 0

    for u_item in m.core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        if root == "SSE.000852" or root not in cost_table:
            continue
        cid = f"tianqin:KQ.i@{root}"
        tick = cost_table[root]["tick"]
        ser15 = None
        for tf in m.NATIVE_LOAD_TFS:
            ser = m.r87.load_series(cid, tf, all_mas)
            if tf == "15m":
                ser15 = ser
            if not ser:
                continue
            close_off = m.TF_CLOSE_OFFSET[tf]
            bars_cut = [b for b, t in zip(ser["prep"]["_bars"], ser["times"]) if int(t) + close_off <= m.CUTOFF_TS]
            if len(bars_cut) < 80:
                continue
            ch = m.prepare_chart_arrays(bars_cut)
            at = ch["atr_eff"][65:]
            tc = np.array([int(b["time"]) + close_off for b in bars_cut], dtype=np.int64)[65:]
            tiny = np.isfinite(at) & (at < 2.0 * tick)
            if np.any(tiny):
                n_pre = int(np.sum(tiny & (tc < m.SPLIT_2025_TS))) if tf not in m.SMALL_TFS else 0
                n_des = int(np.sum(tiny & (tc >= m.SPLIT_2025_TS))) if tf not in m.SMALL_TFS else int(np.sum(tiny))
                if tf in m.SMALL_TFS:
                    small_tf_total += n_des
                else:
                    pre2025_30m_1d_total += n_pre
                    design_30m_1d_total += n_des
                rows.append({
                    "sym": root,
                    "tf": tf,
                    "tick": tick,
                    "min_atr_eff": round(float(np.nanmin(at)), 4),
                    "n_lt2t_pre2025": n_pre,
                    "n_lt2t_des_or_small": n_des,
                })
        if ser15 is not None:
            for stf, grp in (("s60m", 4), ("s120m", 8)):
                sbars = m.build_software_cut_bars(ser15["prep"]["_bars"], grp)
                bars_cut = [b for b in sbars if int(b["time"]) + 900 <= m.CUTOFF_TS]
                if len(bars_cut) < 80:
                    continue
                ch = m.prepare_chart_arrays(bars_cut)
                at = ch["atr_eff"][65:]
                tc = np.array([int(b["time"]) + 900 for b in bars_cut], dtype=np.int64)[65:]
                tiny = np.isfinite(at) & (at < 2.0 * tick)
                if np.any(tiny):
                    n_pre = int(np.sum(tiny & (tc < m.SPLIT_2025_TS)))
                    n_des = int(np.sum(tiny & (tc >= m.SPLIT_2025_TS)))
                    pre2025_30m_1d_total += n_pre
                    design_30m_1d_total += n_des
                    rows.append({
                        "sym": root,
                        "tf": stf,
                        "tick": tick,
                        "min_atr_eff": round(float(np.nanmin(at)), 4),
                        "n_lt2t_pre2025": n_pre,
                        "n_lt2t_des_or_small": n_des,
                    })
    return {
        "val_pre2025_30m_1d_lt2tick_bars": pre2025_30m_1d_total,
        "design_30m_1d_lt2tick_bars": design_30m_1d_total,
        "small_tf_3m_15m_lt2tick_bars": small_tf_total,
        "affected_series": rows,
    }


def main() -> None:
    # 1. File fingerprints
    files_to_hash = {
        "r115_script": R115_DIR / "run115_d61_backtest_engine_v2.py",
        "r115_json": R115_DIR / "results_design_only.json",
        "r115_build_report": R115_DIR / "build_report_run115.py",
        "r115_report": R115_DIR / "report.md",
        "r115_plan": R115_DIR / "PLAN.md",
        "backtest_plan_d61_v21": R93_DIR / "BACKTEST_PLAN_D61.md",
        "r120_script_copy": R120_DIR / "run115_d61_backtest_engine_v2.py",
        "r120_repro_json": R120_DIR / "results_design_only.json",
    }
    file_hashes = {k: sha12(p) for k, p in files_to_hash.items()}

    # Load frozen script module from R120 byte-for-byte copy
    spec = importlib.util.spec_from_file_location("r115_copy", R120_DIR / "run115_d61_backtest_engine_v2.py")
    assert spec is not None and spec.loader is not None
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)

    # Verify all 20 EXPECTED_DEP_HASHES independently
    dep_checks = []
    for rel, exp in sorted(m.EXPECTED_DEP_HASHES.items()):
        act = sha12(ROOT / rel)
        dep_checks.append({"file": rel, "expected": exp, "actual": act, "match": (act == exp)})
    assert all(d["match"] for d in dep_checks), "Dependency hash mismatch!"

    r114_res = json.loads((R114_DIR / "results_design_only.json").read_text(encoding="utf-8"))
    r115_res = json.loads((R115_DIR / "results_design_only.json").read_text(encoding="utf-8"))
    r120_res = json.loads((R120_DIR / "results_design_only.json").read_text(encoding="utf-8"))

    # Verify module origins
    mod_origin_checks = []
    for mod_k, mod_info in sorted(r115_res["module_origins"].items()):
        fp = mod_info["file"]
        act_sha = sha12(Path(fp)) if fp and Path(fp).is_file() else None
        mod_origin_checks.append({
            "module": mod_k,
            "file": str(Path(fp).relative_to(ROOT)) if fp else None,
            "logged_sha12": mod_info["sha12"],
            "actual_sha12": act_sha,
            "match": (act_sha == mod_info["sha12"]),
        })

    # Verify invalid token rejection log
    inv_log = (R120_DIR / "invalid_token_test.log").read_text(encoding="utf-8")
    inv_rejected = "RuntimeError: REFUSED: --unlock-val-token 'INVALID_0000' does not match script sha256[:12] '0d94ec7c81cd'!" in inv_log

    # Static source checks on Val_Pre2025 lock & MT4 absence
    src_text = (R115_DIR / "run115_d61_backtest_engine_v2.py").read_text(encoding="utf-8")
    mt4_hits = [ln.strip() for ln in src_text.splitlines() if "mt4" in ln.lower()]

    # Verify all Val_Pre2025 slots are None / absent in r115_res and r120_res
    val_slots_null = True
    for vn, vd in r115_res["group_A_entry_ablation"].items():
        if vd["Val_Pre2025_30m_1d"] is not None or vd["Val_Pre2025_30m_1d_X0_Runner"] is not None:
            val_slots_null = False
        for tf_k, tf_v in vd["by_tf"].items():
            if "Val_Pre2025" in tf_v and tf_v["Val_Pre2025"] is not None:
                val_slots_null = False
        if "Val_Pre2025" in vd.get("m6_single_vs_multi_only", {}):
            val_slots_null = False
    if r115_res["group_A_gated_random_xch3_baseline"]["Val_Pre2025_30m_1d"] is not None:
        val_slots_null = False
    if r115_res["group_A_E5b_K1_both_sides_same_slot_diag"]["Val_Pre2025_30m_1d"] is not None:
        val_slots_null = False
    if "Val_Pre2025" in r115_res["group_A_E6_modular_pool_attribution"]:
        val_slots_null = False
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        if "Val_Pre2025" in r115_res["group_B_sizing_and_layering"][vn]:
            val_slots_null = False
        if "Val_Pre2025" in r115_res["group_C_paired_exit_ablation"][vn]:
            val_slots_null = False
        if r115_res["section_1_2_short_term_exit_grid"][vn]["Mid_Merged_Val_Pre2025"] is not None:
            val_slots_null = False

    # 2. Repro JSON comparison against Run 115
    excluded_keys = {"elapsed_sec", "section_1_2_portfolio_non_conflict"}
    r115_core = {k: v for k, v in r115_res.items() if k not in excluded_keys}
    r120_core = {k: v for k, v in r120_res.items() if k not in excluded_keys}
    core_leaves, core_diffs = compare_nested(r115_core, r120_core)
    nc_leaves, nc_diffs = compare_nested(
        r115_res["section_1_2_portfolio_non_conflict"],
        r120_res["section_1_2_portfolio_non_conflict"],
        "section_1_2_portfolio_non_conflict",
    )

    # Run build_report_run115.py to verify pure JSON generation
    repro_rep_path = R120_DIR / "repro_report_from_r115_json.md"
    subprocess.run(
        [sys.executable, str(R115_DIR / "build_report_run115.py"), "--json", "results_design_only.json", "--out", str(repro_rep_path)],
        check=True,
    )
    repro_rep_sha12 = sha12(repro_rep_path)
    report_bytes_match = (R115_DIR / "report.md").read_bytes() == repro_rep_path.read_bytes()

    # Check PLAN.md D0/D1/D2 verbatim quote in report.md
    plan_txt = (R115_DIR / "PLAN.md").read_text(encoding="utf-8")
    rep_txt = (R115_DIR / "report.md").read_text(encoding="utf-8")
    sec2_block = plan_txt[plan_txt.index("- **预测 D0") :].strip()
    quoted_block = "\n".join(("> " + ln if ln else ">") for ln in sec2_block.splitlines())
    plan_verbatim_in_report = quoted_block in rep_txt

    # Compare Run 114 vs Run 115 unchanged sections
    unchanged_vs_r114 = {}
    for k in (
        "safety_and_anti_cheat_checks",
        "group_A_entry_ablation",
        "group_A_E6_modular_pool_attribution",
        "group_C_paired_exit_ablation",
    ):
        lf, df = compare_nested(r114_res[k], r115_res[k], k)
        unchanged_vs_r114[k] = {"leaves": lf, "diffs": len(df)}

    # 3. Verify Fix 1-4 and independent Holm recalculation
    def recheck_holm(items: List[Tuple[str, float, int, float]], recorded: List[Dict[str, Any]]) -> Dict[str, Any]:
        m_cnt = len(items)
        calc = []
        for lbl, z_v, nev, mr in items:
            p_u = 0.5 * math.erfc(float(z_v) / math.sqrt(2.0))
            calc.append({"label": lbl, "z": round(float(z_v), 3), "n_events": int(nev), "mean_r": round(float(mr), 4), "p_unadj": p_u})
        calc.sort(key=lambda x: x["p_unadj"])
        still = True
        cum_max_p = 0.0
        for idx_r, row in enumerate(calc):
            k_rem = m_cnt - idx_r
            a_step = 0.05 / float(k_rem)
            p_raw_mult = min(1.0, row["p_unadj"] * k_rem)
            cum_max_p = max(cum_max_p, p_raw_mult)
            if row["p_unadj"] > a_step or row["z"] < 2.0 or row["n_events"] < 30 or row["mean_r"] <= 0.0:
                still = False
            row["rank"] = idx_r + 1
            row["alpha_step"] = round(a_step, 5)
            row["p_holm_script"] = round(p_raw_mult, 5)
            row["p_holm_std_cummax"] = round(cum_max_p, 5)
            if still and row["z"] >= 2.0 and row["n_events"] >= 30 and row["mean_r"] > 0.0:
                row["status"] = "PASS"
            elif row["n_events"] < 30:
                row["status"] = "INSUFFICIENT_N"
            elif 30 <= row["n_events"] < 200 and row["mean_r"] > 0.0 and row["z"] > 0.0:
                row["status"] = "INSUFFICIENT_POWER"
            else:
                row["status"] = "FAIL"
        status_match = all(c["status"] == r["status"] and c["rank"] == r["rank"] and c["alpha_step"] == r["alpha_step"] for c, r in zip(calc, recorded))
        return {"status_and_rank_match": status_match, "recalculated": calc}

    ga = r115_res["group_A_entry_ablation"]
    gc = r115_res["group_C_paired_exit_ablation"]
    hb = r115_res["holm_bonferroni_summary"]
    holm_recheck = {
        "primary_3": recheck_holm(
            [(vn, ga[vn]["Design_2025_2026_30m_1d"]["z_cSE_H20_anchor"], ga[vn]["Design_2025_2026_30m_1d"]["events_H20_anchor"], ga[vn]["Design_2025_2026_30m_1d"]["net_2t_r_mean"]) for vn in ("E5b_H25_WithM6", "E1_SoftScore", "E2_V2_Main")],
            hb["primary_3_candidates_holm"],
        ),
        "secondary_6": recheck_holm(
            [(vn, ga[vn]["Design_2025_2026_30m_1d"]["z_cSE_H20_anchor"], ga[vn]["Design_2025_2026_30m_1d"]["events_H20_anchor"], ga[vn]["Design_2025_2026_30m_1d"]["net_2t_r_mean"]) for vn in ("E0_Simple5", "E2_V2_Main_Pixel", "E3_V2_WithM2", "E4_V2_WithKBar", "E5a_H25_Base", "E5c_H25_ScaleDiff")],
            hb["secondary_6_entry_diag_holm"],
        ),
        "family_C_7": recheck_holm(
            [(ex_c, gc["E5b_H25_WithM6"]["Design_2025_2026"][ex_c]["paired_z_affected"], gc["E5b_H25_WithM6"]["Design_2025_2026"][ex_c]["affected_n"], gc["E5b_H25_WithM6"]["Design_2025_2026"][ex_c]["affected_mean_diff_r"]) for ex_c in ("X0_Runner", "XS_FastAbort_Orig", "XS_FastAbort_Idea20_ArcNoResp", "XS_ShortSeg_D58", "XS_DangerK_H24_All", "XS_DangerK_H24_TailOnly", "XS_DangerK_Idea20_ShavedWick")],
            hb["family_C_exit_7_cells"],
        ),
    }

    # Check Fix 3 zero-placeholder elimination
    b2_total = 0
    b2_nonzero = 0
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for sp in ("Design_2025_2026", "SmallTF_All"):
            for bk, bv in r115_res["group_B_sizing_and_layering"][vn][sp]["B2_buckets"].items():
                b2_total += 1
                if bv["n_trades"] > 0 and bv["rand_net2t_p50"] != 0.0:
                    b2_nonzero += 1

    sg_total = 0
    sg_nonzero = 0
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for gk in ("Small_Merged_All", "Small_Seen_Heavy_6", "Small_Light_Unseen_9", "Mid_Merged_Design_2025_2026"):
            for ck, cv in r115_res["section_1_2_short_term_exit_grid"][vn][gk]["cells"].items():
                sg_total += 1
                if cv["rand_e_2t_atr"] != 0.0:
                    sg_nonzero += 1

    b1_total = 0
    b1_populated = 0
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        for sp in ("Design_2025_2026", "SmallTF_All"):
            for sc_k, sc_v in r115_res["group_B_sizing_and_layering"][vn][sp]["B1_sizing_stop"].items():
                b1_total += 1
                if "rand_same_denom_p50" in sc_v and "z_cSE_vs_rand_same_denom" in sc_v and sc_v["rand_same_denom_p50"] != 0.0:
                    b1_populated += 1

    # Check build_report_run115.py hardcoded Design_2025_2026 lines
    br_lines = (R115_DIR / "build_report_run115.py").read_text(encoding="utf-8").splitlines()
    hardcoded_design_lines = [
        {"line": i + 1, "text": ln.strip()}
        for i, ln in enumerate(br_lines)
        if "Design_2025_2026" in ln
    ]

    # Verify exact line numbers for non-blocking code notes in run115_d61_backtest_engine_v2.py
    src_lines = src_text.splitlines()
    b2_ntrades_line = next((i + 1 for i, l in enumerate(src_lines) if "abs(r) > 1e-12" in l), None)
    e6_se_line = next((i + 1 for i, l in enumerate(src_lines) if "se_k = (float(np.std(r_kept, ddof=1))" in l), None)
    b1_s0_skip_line = next((i + 1 for i, l in enumerate(src_lines) if "s0_skip = bool(tf_name in SMALL_TFS" in l), None)
    pos_load_line = next((i + 1 for i, l in enumerate(src_lines) if "live_monitor/state/positions.json" in l), None)
    holm_pholm_line = next((i + 1 for i, l in enumerate(src_lines) if 'p_holm = min(1.0, row["p_unadj"] * k_rem)' in l), None)

    # 4. Run independent Layer 2/3 & Section 1.2 truncation checks (Design_2025_2026 ONLY)
    trunc_checks = run_layer23_and_short_truncation_checks(m)

    # 5. Count tiny ATR (<2 ticks) bars across all 15 symbols x 11 TFs
    tiny_atr_info = count_tiny_atr_bars(m)

    summary = {
        "run_id": "Run 120",
        "target_run": "Run 115",
        "file_hashes": file_hashes,
        "dep_checks_total": len(dep_checks),
        "dep_checks_matched": sum(1 for x in dep_checks if x["match"]),
        "dep_checks": dep_checks,
        "module_origin_checks": mod_origin_checks,
        "hardware_lock_audit": {
            "invalid_token_rejected_with_rc1": inv_rejected,
            "val_pre2025_trades_evaluated": r115_res["safety_and_anti_cheat_checks"]["val_pre2025_trades_evaluated"],
            "blocked_val_pre2025_signals": r115_res["safety_and_anti_cheat_checks"]["blocked_val_pre2025_signals_in_design_mode"],
            "val_look_count_increment": r115_res["val_look_count_increment"],
            "mt4_look_count_increment": r115_res["mt4_look_count_increment"],
            "mt4_source_mentions": mt4_hits,
            "all_val_pre2025_json_slots_null": val_slots_null,
        },
        "full_repro_comparison": {
            "core_leaves_compared": core_leaves,
            "core_diffs_count": len(core_diffs),
            "core_diffs_sample": core_diffs[:20],
            "non_conflict_leaves": nc_leaves,
            "non_conflict_diffs_count": len(nc_diffs),
            "non_conflict_r115": r115_res["section_1_2_portfolio_non_conflict"],
            "non_conflict_r120": r120_res["section_1_2_portfolio_non_conflict"],
            "report_generator_byte_match": report_bytes_match,
            "repro_report_sha12": repro_rep_sha12,
            "plan_d0_d1_d2_verbatim_in_report": plan_verbatim_in_report,
            "unchanged_vs_r114": unchanged_vs_r114,
        },
        "independent_layer23_and_short_truncation": trunc_checks,
        "fixes_verification": {
            "fix1_holm_recheck": holm_recheck,
            "fix2_gated_random_baseline": r115_res["group_A_gated_random_xch3_baseline"],
            "fix3_b2_buckets_nonzero_rand": f"{b2_nonzero}/{b2_total}",
            "fix3_sec12_merged_nonzero_rand": f"{sg_nonzero}/{sg_total}",
            "fix3_b1_same_denom_populated": f"{b1_populated}/{b1_total}",
            "fix4_both_sides_hit_t10_s10_rate": r115_res["group_A_E5b_K1_both_sides_same_slot_diag"]["Design_2025_2026_30m_1d"]["hit_t10_s10_rate"],
            "d2_e6_m6_result": r115_res["group_A_E6_modular_pool_attribution"]["Design_2025_2026"]["modules"]["M6_GoodK_D62"],
        },
        "non_blocking_notes": {
            "build_report_hardcoded_design_lines_count": len(hardcoded_design_lines),
            "build_report_hardcoded_design_lines": hardcoded_design_lines,
            "tiny_atr_lt2tick_scan": tiny_atr_info,
            "code_line_refs": {
                "b2_ntrades_nonzero_check_line": b2_ntrades_line,
                "e6_per_trade_se_line": e6_se_line,
                "b1_s0_smalltf_skip_line": b1_s0_skip_line,
                "positions_json_load_line": pos_load_line,
                "holm_pholm_no_cummax_line": holm_pholm_line,
            },
            "e5b_design_l1_flat1_ntrades": r115_res["group_B_sizing_and_layering"]["E5b_H25_WithM6"]["Design_2025_2026"]["B2_layering_pyramid"]["L1_Flat1"]["n_trades"],
            "e5b_design_total_trades": r115_res["group_A_entry_ablation"]["E5b_H25_WithM6"]["Design_2025_2026_30m_1d"]["n_trades"],
        },
    }

    out_path = R120_DIR / "audit_summary.json"
    out_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {out_path} (sha12={sha12(out_path)})")


if __name__ == "__main__":
    main()
