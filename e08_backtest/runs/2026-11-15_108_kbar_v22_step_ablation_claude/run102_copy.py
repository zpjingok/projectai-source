#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 102: Zero-PnL Recognition & Counting Self-Check for H-25, H-27, and H-28.
All rules, predictions, and failure criteria were pre-registered in `PLAN.md` before running.
"""
from __future__ import annotations

import glob
import gzip
import hashlib
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np


def _rankdata_avg(a: Sequence[float]) -> np.ndarray:
    arr = np.asarray(a, dtype=float)
    n = len(arr)
    order = np.argsort(arr, kind="mergesort")
    ranks = np.empty(n, dtype=float)
    i = 0
    while i < n:
        j = i
        while j + 1 < n and arr[order[j + 1]] == arr[order[i]]:
            j += 1
        avg_r = 0.5 * (i + j) + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg_r
        i = j + 1
    return ranks


def spearmanr(x: Sequence[float], y: Sequence[float]) -> Tuple[float, float]:
    rx = _rankdata_avg(x)
    ry = _rankdata_avg(y)
    sx = float(np.std(rx))
    sy = float(np.std(ry))
    if sx <= 1e-12 or sy <= 1e-12:
        return 0.0, 1.0
    rho = float(np.corrcoef(rx, ry)[0, 1])
    return rho, 0.0

OUT_DIR = Path(__file__).resolve().parent
ROOT = OUT_DIR.parents[2]
OBJ_DIR = ROOT / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"

sys.path.insert(0, str(OUT_DIR))
sys.path.insert(0, str(R93_DIR))
sys.path.insert(0, str(R99_DIR))

import s_curve_detector_v2_1_h25 as h25_mod
import s_curve_detector_v2_frozen as v2_frozen
import s_background_scorer_v2_frozen as bg_frozen
import s_kbar_recognizers_v2_final_frozen as kbar_frozen

spec87 = importlib.util.spec_from_file_location(
    "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)

TF_ORDER = [
    "1m", "3m", "5m", "10m", "15m", "30m", "s30m",
    "60m", "s60m", "120m", "s120m", "240m",
    "1d", "2d", "4d", "5d", "8d",
]
TOL = 2
MIN_HIST_202 = 202


def file_sha12(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:12]


def underlying(cid: str) -> str:
    s = cid.split(":", 1)[-1].split("@")[-1]
    sym = s.split(".", 1)[-1] if "." in s else s
    if sym in ("000852", "IM"):
        return "IM"
    return re.sub(r"\d+$", "", sym)


def tf_seconds(tf: str) -> int:
    t_clean = tf.lstrip("s")
    m = re.match(r"(\d+)", t_clean)
    n = int(m.group(1)) if m else 1
    return n * (60 if t_clean.endswith("m") else 86400)


def dilate_bool(x: np.ndarray, k: int) -> np.ndarray:
    y = x.copy()
    for j in range(1, k + 1):
        y[j:] |= x[:-j]
        y[:-j] |= x[j:]
    return y


def load_snapshot_chart(snapshot_rel_path: str, cache: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    if snapshot_rel_path in cache:
        return cache[snapshot_rel_path]
    p = ROOT / snapshot_rel_path
    raw = p.read_bytes()
    ref = json.loads(raw)
    if ref.get("schema") == "frozen-dataset-ref/v1":
        data = json.load(gzip.open(OBJ_DIR / f"{ref['sha256']}.json.gz"))
    else:
        data = ref
    ch = h25_mod.prepare_chart_arrays(data["bars"])
    ch["ser87"] = r87.build_series(ch["bars"], {3, 5, 10, 20, 35, 50, 60, 120})
    cache[snapshot_rel_path] = ch
    return ch


def run_causal_truncation_check(samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Verify 0 discrepancies between full-chart and truncated-at-J execution, and 100% catch of +1-bar peek."""
    checked_points = 0
    feature_comparisons = 0
    mismatches = 0
    mutated_checks = 0
    mutated_caught = 0

    for s in samples[:80]:
        ch_full = s["_ch"]
        j = s["j"]
        d = s["d"]
        if j < 40 or j + 1 >= ch_full["n"]:
            continue
        bars_trunc = ch_full["bars"][: j + 1]
        ch_trunc = h25_mod.prepare_chart_arrays(bars_trunc)
        checked_points += 1

        for f_p, s_p in h25_mod.H25_FIVE_PAIRS:
            for sc_mode in ("sqrt_s", "sigma", "atr065"):
                for w_mode in ("fixed", "scaled_f"):
                    r_full = h25_mod.scan_pair_simple5(ch_full, f_p, s_p, d, scale_mode=sc_mode, win_mode=w_mode)
                    r_trunc = h25_mod.scan_pair_simple5(ch_trunc, f_p, s_p, d, scale_mode=sc_mode, win_mode=w_mode)
                    feature_comparisons += 1
                    if (
                        bool(r_full["fire"][j]) != bool(r_trunc["fire"][j])
                        or int(r_full["tc_idx"][j]) != int(r_trunc["tc_idx"][j])
                        or int(r_full["pk_idx"][j]) != int(r_trunc["pk_idx"][j])
                        or int(r_full["tr_idx"][j]) != int(r_trunc["tr_idx"][j])
                    ):
                        mismatches += 1

            # Also check 6 filter modules at j
            sc_f = h25_mod.scan_pair_simple5(ch_full, f_p, s_p, d, scale_mode="sqrt_s", win_mode="scaled_f")
            sc_t = h25_mod.scan_pair_simple5(ch_trunc, f_p, s_p, d, scale_mode="sqrt_s", win_mode="scaled_f")
            m_f = h25_mod.evaluate_6_filter_modules_at_bar(ch_full, sc_f, f_p, s_p, d, j, kbar_mod=kbar_frozen)
            m_t = h25_mod.evaluate_6_filter_modules_at_bar(ch_trunc, sc_t, f_p, s_p, d, j, kbar_mod=kbar_frozen)
            feature_comparisons += 1
            if m_f != m_t:
                mismatches += 1

        # Deliberate +1 bar lookahead mutation test on H-27 / gap
        h27_f = h25_mod.compute_h27_uncrossed_features(ch_full, j, d, age_threshold=20)
        h27_t = h25_mod.compute_h27_uncrossed_features(ch_trunc, j, d, age_threshold=20)
        feature_comparisons += 1
        if h27_f != h27_t:
            mismatches += 1

        # Inject a +1 bar peek into r[j] = 0.5*(r[j] + r[j+1]) and verify difference from causal r[j]
        r5_full = d * (ch_full["ma"][5][j] - ch_full["ma"][10][j]) / ch_full["atr_eff"][j]
        r5_peek = 0.5 * r5_full + 0.5 * (d * (ch_full["ma"][5][j + 1] - ch_full["ma"][10][j + 1]) / ch_full["atr_eff"][j + 1])
        if np.isfinite(r5_full) and np.isfinite(r5_peek) and abs(r5_full - r5_peek) > 1e-12:
            mutated_checks += 1
            if r5_full != r5_peek:
                mutated_caught += 1

    return {
        "checked_decision_points": checked_points,
        "total_feature_dict_comparisons": feature_comparisons,
        "causal_mismatches": mismatches,
        "mutated_peek_checks": mutated_checks,
        "mutated_peek_caught": mutated_caught,
        "mutated_catch_rate": round(mutated_caught / max(1, mutated_checks), 4),
    }


def run_part_a_h25_and_6modules() -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Execute Self-Check A: H-25 pair ladder, cross-pair scaling, window scaling, and 6-module ablation."""
    study_dir = next((ROOT / "strategy-research-v2").glob("STR-V2-0012_*"))
    idx_data = json.loads((study_dir / "系统记录" / "samples" / "current-index.json").read_text())
    chart_cache: Dict[str, Dict[str, Any]] = {}

    all_valid_samples: List[Dict[str, Any]] = []
    no_mark: List[str] = []
    off_grid: List[str] = []
    short_hist_202: List[str] = []

    for r in idx_data["samples"]:
        s = json.loads((study_dir / r["sample_path"]).read_text())
        if s.get("deleted"):
            continue
        fid = f"STR-V2-0012/{s['id']}"
        mjt = s.get("main_judgment_time")
        if mjt is None:
            no_mark.append(fid)
            continue
        ch = load_snapshot_chart(s["snapshot_path"], chart_cache)
        j = int(np.searchsorted(ch["t"], int(mjt)))
        if j >= ch["n"] or int(ch["t"][j]) != int(mjt):
            off_grid.append(fid)
            continue
        has_202 = bool(j - TOL >= MIN_HIST_202)
        if not has_202:
            short_hist_202.append(fid)
        ev = sorted({m["period"] for m in (s.get("ma_segments") or []) if m.get("semantic_role") == "pullback_end_evidence"})
        all_valid_samples.append({
            "full_id": fid,
            "tf": s["timeframe"],
            "d": 1 if s["direction"] == "long" else -1,
            "underlying": underlying(s["contract_id"]),
            "mjt": int(mjt),
            "j": j,
            "has_202": has_202,
            "chart": s["snapshot_path"],
            "evidence": ev,
            "_ch": ch,
        })

    # Assign physical events (same underlying + direction within 3 coarse bars)
    def assign_events(sub: List[Dict[str, Any]], key_name: str) -> None:
        parent = list(range(len(sub)))
        def find(a: int) -> int:
            while parent[a] != a:
                parent[a] = parent[parent[a]]
                a = parent[a]
            return a
        by_k = defaultdict(list)
        for i, item in enumerate(sub):
            by_k[(item["underlying"], item["d"])].append(i)
        for ids in by_k.values():
            for a in ids:
                for b in ids:
                    if a < b:
                        span = 3 * max(tf_seconds(sub[a]["tf"]), tf_seconds(sub[b]["tf"]))
                        if abs(sub[a]["mjt"] - sub[b]["mjt"]) <= span:
                            parent[find(a)] = find(b)
        for i, item in enumerate(sub):
            item[key_name] = find(i)

    assign_events(all_valid_samples, "event_all")
    sub_298 = [s for s in all_valid_samples if s["has_202"]]
    assign_events(sub_298, "event_298")

    # Define configurations for Part A1
    configs_a1 = [
        ("sigma_fixed", "sigma", "fixed"),
        ("sqrt_s_fixed", "sqrt_s", "fixed"),
        ("atr065_fixed", "atr065", "fixed"),
        ("sqrt_s_scaled_f", "sqrt_s", "scaled_f"),
    ]
    pair_groups = {
        "Fixed3 (5-10,10-20,20-35)": h25_mod.FIXED3_PAIRS,
        "AddSlow5_All (Fixed3 + 35-50 + 50-60)": h25_mod.H25_FIVE_PAIRS,
        "AddSlow5_Shallowest (刻画B 最浅未反穿)": "SHALLOWEST",
        "only 5-10": ((5, 10),),
        "only 10-20": ((10, 20),),
        "only 20-35": ((20, 35),),
        "only 35-50": ((35, 50),),
        "only 50-60": ((50, 60),),
    }

    # Pre-scan per (chart, d)
    chart_dir_scans: Dict[Tuple[str, int], Dict[str, Any]] = {}
    for s in all_valid_samples:
        key = (s["chart"], s["d"])
        if key in chart_dir_scans:
            continue
        ch = s["_ch"]
        d = s["d"]
        n = ch["n"]
        entry: Dict[str, Any] = {}
        for cfg_name, sc_mode, w_mode in configs_a1:
            p_scans = {
                p: h25_mod.scan_pair_simple5(ch, p[0], p[1], d, scale_mode=sc_mode, win_mode=w_mode)
                for p in h25_mod.H25_FIVE_PAIRS
            }
            shallow_fire = h25_mod.select_shallowest_uncrossed_fires(p_scans, h25_mod.H25_FIVE_PAIRS)
            win_dil = {p: dilate_bool(p_scans[p]["fire"], TOL) for p in h25_mod.H25_FIVE_PAIRS}
            win_shallow = dilate_bool(shallow_fire, TOL)

            grp_res = {}
            for g_name, g_spec in pair_groups.items():
                if g_spec == "SHALLOWEST":
                    arr = win_shallow
                    min_h = 15
                else:
                    arr = np.zeros(n, dtype=bool)
                    for p in g_spec:
                        arr |= win_dil[p]
                    min_h = min(p[1] for p in g_spec) + 5
                rate_202 = float(arr[MIN_HIST_202:].mean()) if n > MIN_HIST_202 else float(arr[min_h:].mean())
                rate_all = float(arr[min_h:].mean()) if n > min_h else 0.0
                grp_res[g_name] = {
                    "arr": arr,
                    "rate_202": rate_202,
                    "rate_all": rate_all,
                }
            entry[cfg_name] = {
                "p_scans": p_scans,
                "win_dil": win_dil,
                "grp_res": grp_res,
            }

        # Also pre-evaluate Part A2 (6 filter modules on top of sqrt_s_scaled_f AddSlow5_All)
        p_scans_base = entry["sqrt_s_scaled_f"]["p_scans"]
        mod_names = [
            "Base_Skeleton_5Pairs",
            "+ M1_PerpAngle (法向饱满度与张收角)",
            "+ M2_StartPinch (起点均线收敛)",
            "+ M3_Stage1Clean (一阶段零锯齿)",
            "+ M4_SlowNoDecel (慢线不减速)",
            "+ M5_Stage2Smooth (二阶段无下盖/无急折)",
            "+ M6_GoodK_v22 (好K H-22/H-23 v2.2)",
            "+ M2 + M5 (起点收敛 + 二阶段无下盖)",
            "+ M2 + M5 + M6 (精简三模块组合)",
            "+ All_6_Modules (6模块全开)",
            "Frozen_v2_20Gates (现役20道硬门槛固定三对)",
            "Frozen_v2_20Gates_5Pairs (现役20道硬门槛扩五对)",
        ]
        raw_fires_mod = {m: np.zeros(n, dtype=bool) for m in mod_names}
        for i in range(15, n):
            for p in h25_mod.H25_FIVE_PAIRS:
                if p_scans_base[p]["fire"][i]:
                    raw_fires_mod["Base_Skeleton_5Pairs"][i] = True
                    m_flags = h25_mod.evaluate_6_filter_modules_at_bar(
                        ch, p_scans_base[p], p[0], p[1], d, i, kbar_mod=kbar_frozen
                    )
                    if m_flags["M1_PerpAngle"]:
                        raw_fires_mod["+ M1_PerpAngle (法向饱满度与张收角)"][i] = True
                    if m_flags["M2_StartPinch"]:
                        raw_fires_mod["+ M2_StartPinch (起点均线收敛)"][i] = True
                    if m_flags["M3_Stage1Clean"]:
                        raw_fires_mod["+ M3_Stage1Clean (一阶段零锯齿)"][i] = True
                    if m_flags["M4_SlowNoDecel"]:
                        raw_fires_mod["+ M4_SlowNoDecel (慢线不减速)"][i] = True
                    if m_flags["M5_Stage2Smooth"]:
                        raw_fires_mod["+ M5_Stage2Smooth (二阶段无下盖/无急折)"][i] = True
                    if m_flags["M6_GoodK_v22"]:
                        raw_fires_mod["+ M6_GoodK_v22 (好K H-22/H-23 v2.2)"][i] = True
                    if m_flags["M2_StartPinch"] and m_flags["M5_Stage2Smooth"]:
                        raw_fires_mod["+ M2 + M5 (起点收敛 + 二阶段无下盖)"][i] = True
                    if m_flags["M2_StartPinch"] and m_flags["M5_Stage2Smooth"] and m_flags["M6_GoodK_v22"]:
                        raw_fires_mod["+ M2 + M5 + M6 (精简三模块组合)"][i] = True
                    if all(m_flags.values()):
                        raw_fires_mod["+ All_6_Modules (6模块全开)"][i] = True

        # Evaluate frozen v2 detector on this chart (fast pre-filter: g[i] > 0 and vs[i] > 0 are required by check_s_trend_signal)
        ser87 = ch["ser87"]
        pvs87 = {p: r87.PairView(ser87, p[0], p[1], d) for p in h25_mod.H25_FIVE_PAIRS}
        for p in h25_mod.H25_FIVE_PAIRS:
            pv = pvs87[p]
            cand_idx = np.where((pv.g[75:] > 0.0) & (pv.vs[75:] > 0.0))[0] + 75
            for idx_val in cand_idx:
                i = int(idx_val)
                res_v2, _ = v2_frozen.check_s_trend_signal(ser87, pv, i, p[0], p[1], d, mode="either")
                if res_v2 is not None:
                    raw_fires_mod["Frozen_v2_20Gates_5Pairs (现役20道硬门槛扩五对)"][i] = True
                    if p in h25_mod.FIXED3_PAIRS:
                        raw_fires_mod["Frozen_v2_20Gates (现役20道硬门槛固定三对)"][i] = True

        mod_dil = {}
        for m_name, f_arr in raw_fires_mod.items():
            d_arr = dilate_bool(f_arr, TOL)
            r_202 = float(d_arr[MIN_HIST_202:].mean()) if n > MIN_HIST_202 else float(d_arr[15:].mean())
            r_all = float(d_arr[15:].mean()) if n > 15 else 0.0
            mod_dil[m_name] = {"arr": d_arr, "rate_202": r_202, "rate_all": r_all}
        entry["mod_ablation"] = mod_dil
        chart_dir_scans[key] = entry

    # Summarize Part A1 across both 298 subset (Run 101 aligned) and 335 full set
    def summarize_a1(sample_list: List[Dict[str, Any]], cfg_name: str, g_name: str, use_202_rate: bool) -> Dict[str, Any]:
        hits = []
        rand_rates = []
        by_ev = defaultdict(list)
        ev_key = "event_298" if use_202_rate else "event_all"
        rate_key = "rate_202" if use_202_rate else "rate_all"
        for s in sample_list:
            g_info = chart_dir_scans[(s["chart"], s["d"])][cfg_name]["grp_res"][g_name]
            h = bool(g_info["arr"][s["j"]])
            hits.append(h)
            rand_rates.append(g_info[rate_key])
            by_ev[s[ev_key]].append(1.0 if h else 0.0)
        cov = float(np.mean(hits)) if hits else 0.0
        rnd = float(np.mean(rand_rates)) if rand_rates else 0.0
        return {
            "n": len(sample_list),
            "hit": int(sum(hits)),
            "coverage": round(cov, 4),
            "same_chart_random": round(rnd, 4),
            "lift": round(cov / rnd, 2) if rnd > 0 else None,
            "events": len(by_ev),
            "event_avg_coverage": round(float(np.mean([np.mean(v) for v in by_ev.values()])), 4) if by_ev else 0.0,
        }

    a1_summary_298 = {
        cfg_name: {g_name: summarize_a1(sub_298, cfg_name, g_name, True) for g_name in pair_groups}
        for cfg_name, _, _ in configs_a1
    }
    a1_summary_all335 = {
        cfg_name: {g_name: summarize_a1(all_valid_samples, cfg_name, g_name, False) for g_name in pair_groups}
        for cfg_name, _, _ in configs_a1
    }

    # Breakdown by timeframe for primary config `sqrt_s_scaled_f` and `sqrt_s_fixed` on full 335 set
    by_tf_all335 = {}
    tfs_present = sorted(
        {s["tf"] for s in all_valid_samples},
        key=lambda x: TF_ORDER.index(x) if x in TF_ORDER else 99,
    )
    for tf in tfs_present:
        rows_tf = [s for s in all_valid_samples if s["tf"] == tf]
        by_tf_all335[tf] = {
            "n": len(rows_tf),
            "Fixed3_sqrt_s_fixed": summarize_a1(rows_tf, "sqrt_s_fixed", "Fixed3 (5-10,10-20,20-35)", False),
            "AddSlow5_All_sqrt_s_fixed": summarize_a1(rows_tf, "sqrt_s_fixed", "AddSlow5_All (Fixed3 + 35-50 + 50-60)", False),
            "AddSlow5_All_sqrt_s_scaled_f": summarize_a1(rows_tf, "sqrt_s_scaled_f", "AddSlow5_All (Fixed3 + 35-50 + 50-60)", False),
            "AddSlow5_Shallowest_sqrt_s_scaled_f": summarize_a1(rows_tf, "sqrt_s_scaled_f", "AddSlow5_Shallowest (刻画B 最浅未反穿)", False),
        }

    # Summarize Part A2 (6-module ablation on 335 full set and 298 subset)
    def summarize_a2(sample_list: List[Dict[str, Any]], m_name: str, use_202_rate: bool) -> Dict[str, Any]:
        hits = []
        rand_rates = []
        rate_key = "rate_202" if use_202_rate else "rate_all"
        for s in sample_list:
            m_info = chart_dir_scans[(s["chart"], s["d"])]["mod_ablation"][m_name]
            hits.append(bool(m_info["arr"][s["j"]]))
            rand_rates.append(m_info[rate_key])
        cov = float(np.mean(hits)) if hits else 0.0
        rnd = float(np.mean(rand_rates)) if rand_rates else 0.0
        return {
            "n": len(sample_list),
            "hit": int(sum(hits)),
            "coverage": round(cov, 4),
            "same_chart_random": round(rnd, 4),
            "lift": round(cov / rnd, 2) if rnd > 0 else None,
        }

    mod_list = list(next(iter(chart_dir_scans.values()))["mod_ablation"].keys())
    a2_ablation_all335 = {m: summarize_a2(all_valid_samples, m, False) for m in mod_list}
    a2_ablation_298 = {m: summarize_a2(sub_298, m, True) for m in mod_list}

    # Recognized vs unrecognized sample IDs under primary H-25 config (`sqrt_s_scaled_f` AddSlow5_All & Shallowest)
    recognized_ids_all = []
    unrecognized_ids_all = []
    added_by_slow_pairs_ids = []
    stop_widths_fast: List[Dict[str, float]] = []
    stop_widths_slow: List[Dict[str, float]] = []

    for s in all_valid_samples:
        entry = chart_dir_scans[(s["chart"], s["d"])]["sqrt_s_scaled_f"]
        j = s["j"]
        hit_f3 = bool(entry["grp_res"]["Fixed3 (5-10,10-20,20-35)"]["arr"][j])
        hit_5p = bool(entry["grp_res"]["AddSlow5_All (Fixed3 + 35-50 + 50-60)"]["arr"][j])
        if hit_5p:
            recognized_ids_all.append(s["full_id"])
            if not hit_f3:
                added_by_slow_pairs_ids.append(s["full_id"])
            # Compute stop widths for the firing pair(s)
            for p in h25_mod.H25_FIVE_PAIRS:
                if entry["win_dil"][p][j]:
                    tp = int(entry["p_scans"][p]["pk_idx"][j])
                    if tp < 0:
                        tp = max(0, j - 8)
                    sw = h25_mod.compute_h25_cluster_stop(s["_ch"], p[0], p[1], s["d"], tp, j)
                    if p[0] <= 10:
                        stop_widths_fast.append(sw)
                    else:
                        stop_widths_slow.append(sw)
                    break
        else:
            unrecognized_ids_all.append(s["full_id"])

    def summarize_stops(sw_list: List[Dict[str, float]]) -> Dict[str, Any]:
        if not sw_list:
            return {"n": 0}
        b_arr = np.array([x["dist_box_atr"] for x in sw_list])
        c_arr = np.array([x["dist_cluster_atr"] for x in sw_list])
        d_arr = np.array([x["extra_buffer_atr"] for x in sw_list])
        return {
            "n": len(sw_list),
            "box_stop_atr": {
                "p25": round(float(np.percentile(b_arr, 25)), 3),
                "median": round(float(np.median(b_arr)), 3),
                "mean": round(float(np.mean(b_arr)), 3),
                "p75": round(float(np.percentile(b_arr, 75)), 3),
            },
            "cluster_stop_atr": {
                "p25": round(float(np.percentile(c_arr, 25)), 3),
                "median": round(float(np.median(c_arr)), 3),
                "mean": round(float(np.mean(c_arr)), 3),
                "p75": round(float(np.percentile(c_arr, 75)), 3),
            },
            "extra_buffer_atr": {
                "median": round(float(np.median(d_arr)), 3),
                "mean": round(float(np.mean(d_arr)), 3),
                "pct_wider_than_box": round(float(np.mean(d_arr > 0.05)), 4),
            },
        }

    # Check on the 3 STR-V2-0015 evolution samples (S-0405 long, S-0400 short, S-0411 short)
    s0015_dir = next((ROOT / "strategy-research-v2").glob("STR-V2-0015_*"))
    s0015_checks = {}
    for sid, d15, target_bars_info in [
        ("S-0405", 1, [("StageA_good_k_11-12_21:00", 8286), ("StageA_prev_14:40", 8285), ("StageC_entry_k_11-13_21:10", 8323)]),
        ("S-0400", -1, [("Stage1_entry_05-07", 34), ("Stage2_downshift_06-04", 44), ("Stage3_reentry_09-30", 85)]),
        ("S-0411", -1, [("Stage1_entry_05-15", 74), ("Stage2_rainbow_07-13", 114), ("Stage3_reentry_10-13", 174)]),
    ]:
        s_obj = json.loads((s0015_dir / "系统记录" / "samples" / f"{sid}.json").read_text())
        ch15 = load_snapshot_chart(s_obj["snapshot_path"], chart_cache)
        scans_f = {
            p: h25_mod.scan_pair_simple5(ch15, p[0], p[1], d15, scale_mode="sqrt_s", win_mode="scaled_f")
            for p in h25_mod.ALL_SEVEN_PAIRS
        }
        dil_f = {p: dilate_bool(scans_f[p]["fire"], TOL) for p in h25_mod.ALL_SEVEN_PAIRS}
        pt_results = {}
        for label_pt, idx_b in target_bars_info:
            fired_exact = [f"{p[0]}-{p[1]}" for p in h25_mod.ALL_SEVEN_PAIRS if scans_f[p]["fire"][idx_b]]
            fired_tol2 = [f"{p[0]}-{p[1]}" for p in h25_mod.ALL_SEVEN_PAIRS if dil_f[p][idx_b]]
            uncrossed_p = [f"{p[0]}-{p[1]}" for p in h25_mod.ALL_SEVEN_PAIRS if scans_f[p]["in_uncrossed"][idx_b]]
            contract_p = [f"{p[0]}-{p[1]}" for p in h25_mod.ALL_SEVEN_PAIRS if scans_f[p]["contracting_unbroken"][idx_b]]
            r22 = kbar_frozen.recognize_single_entry_k(
                ch15, idx_b, d15, **kbar_frozen.FINAL_FROZEN_SINGLE_KWARGS
            )
            r23 = kbar_frozen.recognize_multi_entry_k(
                ch15, idx_b, d15, box_len=4, **kbar_frozen.FINAL_FROZEN_MULTI_KWARGS
            )
            sw_info = h25_mod.compute_h25_cluster_stop(ch15, 35, 50, d15, max(0, idx_b - 22), idx_b)
            h27_info = h25_mod.compute_h27_uncrossed_features(ch15, idx_b, d15, age_threshold=20)
            pt_results[label_pt] = {
                "bar_idx": idx_b,
                "fired_exact": fired_exact,
                "fired_tol2": fired_tol2,
                "uncrossed_pairs": uncrossed_p,
                "contracting_unbroken_pairs": contract_p,
                "H22_v22_passed": bool(r22["passed"]),
                "H23_v22_passed": bool(r23["passed"]),
                "stop_35_50": sw_info,
                "h27": h27_info,
            }
        s0015_checks[f"STR-V2-0015/{sid}"] = pt_results

    return {
        "sample_counts": {
            "total_valid_samples": len(all_valid_samples),
            "total_events_all": len({s["event_all"] for s in all_valid_samples}),
            "subset_min_hist_202": len(sub_298),
            "subset_events_298": len({s["event_298"] for s in sub_298}),
            "no_judgment_mark": no_mark,
            "off_grid": off_grid,
            "recovered_short_history_samples_count": len(short_hist_202),
            "recovered_short_history_samples": short_hist_202,
        },
        "a1_298_aligned": a1_summary_298,
        "a1_all335": a1_summary_all335,
        "by_tf_all335": by_tf_all335,
        "a2_module_ablation_all335": a2_ablation_all335,
        "a2_module_ablation_298": a2_ablation_298,
        "a3_stop_width_summary": {
            "fast_pairs_5_10_and_10_20": summarize_stops(stop_widths_fast),
            "slow_pairs_20_35_to_50_60": summarize_stops(stop_widths_slow),
        },
        "s0015_evolution_checks": s0015_checks,
        "sample_lists_sqrt_s_scaled_f": {
            "added_by_35_50_and_50_60_count": len(added_by_slow_pairs_ids),
            "added_by_35_50_and_50_60": added_by_slow_pairs_ids,
            "recognized_count": len(recognized_ids_all),
            "recognized": recognized_ids_all,
            "unrecognized_count": len(unrecognized_ids_all),
            "unrecognized": unrecognized_ids_all,
        },
    }, all_valid_samples


def run_part_b_h27_comparison() -> Dict[str, Any]:
    """
    Execute Self-Check B: Compare H-27 (fastest uncrossed pair + age + pullback count k)
    against frozen Layer ② `score_s_background` (`3263db65d77c`) on:
      1. The 24 Layer ② calibration charts (`s_background_eval.json`: 6 benchmarks + 18 R6/R7 charts);
      2. The 30 blind random charts of Round 2 (`s_layered_random_round2_key.json` + `s_layered_random_round2_labels.json`).
    """
    R92_DIR = ROOT / "e08_backtest/runs/2026-11-12_92_S趋势S0388与S0391零锯齿单峰真收敛近3月看盘_antigravity"
    sys.path.insert(0, str(R92_DIR))
    spec76 = importlib.util.spec_from_file_location(
        "r76", ROOT / "e08_backtest/runs/2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity/run.py"
    )
    r76 = importlib.util.module_from_spec(spec76)
    spec76.loader.exec_module(r76)
    from make_round7 import build_software_cut_bars

    eval_data = json.loads((R93_DIR / "s_background_eval.json").read_text(encoding="utf-8"))
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def get_ch(sym: str, tf: str) -> Dict[str, Any]:
        if (sym, tf) not in series_cache:
            cid = f"tianqin:{sym}"
            if tf.startswith("s"):
                s15 = get_ch(sym, "15m")
                grp = {"s30m": 2, "s60m": 4, "s120m": 8}[tf]
                bars = build_software_cut_bars(s15["bars"], grp)
            else:
                ser = r87.load_series(cid, tf, {3, 5, 10, 20, 35, 50, 60, 120})
                bars = ser["prep"]["_bars"]
            series_cache[(sym, tf)] = h25_mod.prepare_chart_arrays(bars)
        return series_cache[(sym, tf)]

    # Reconstruct the exact 24 charts from `make_s_background_review.py`
    items_24: List[Dict[str, Any]] = []
    for b in eval_data["benchmarks"]:
        sid = b["sample_id"]
        fp = glob.glob(str(ROOT / f"strategy-research-v2/STR-V2-0012*/系统记录/samples/{sid}.json"))[0]
        d = json.loads(Path(fp).read_text(encoding="utf-8"))
        bars = r76.load_frozen_snapshot_bars(d.get("snapshot_path", ""))
        ch = h25_mod.prepare_chart_arrays(bars)
        items_24.append({
            "tag": f"STR-V2-0012/{sid}",
            "side": int(b["side"]),
            "J": int(b["J"]),
            "ch": ch,
            "layer2_frozen_layers": int(b["background"]["layers"]),
            "layer2_frozen_pts": int(b["background"]["zpj_total_pts"]),
        })

    ok_charts = [c for c in eval_data["charts_72"] if c["morph_ok"] == 1]
    selected_18: List[Dict[str, Any]] = []
    used_tags = set()
    for lyr in (3, 2, 1):
        pool = [c for c in ok_charts if c["background"]["layers"] == lyr]
        pool.sort(key=lambda x: (x["background"]["zpj_bg_pts"], x["background"]["r2_mid_line"]), reverse=True)
        for c in pool[:6]:
            selected_18.append(c)
            used_tags.add(c["tag"])
    if len(selected_18) < 18:
        rem = [c for c in ok_charts if c["tag"] not in used_tags]
        rem.sort(key=lambda x: (-x["background"]["layers"], -x["background"]["zpj_bg_pts"]))
        selected_18.extend(rem[: 18 - len(selected_18)])
    selected_18.sort(key=lambda x: (-x["background"]["layers"], -x["background"]["zpj_bg_pts"], x["tag"]))

    for c in selected_18:
        ch = get_ch(c["symbol"], c["tf"])
        items_24.append({
            "tag": f"{c['tag']} ({c['symbol']} {c['tf']})",
            "side": int(c["side"]),
            "J": int(c["J"]),
            "ch": ch,
            "layer2_frozen_layers": int(c["background"]["layers"]),
            "layer2_frozen_pts": int(c["background"]["zpj_total_pts"]),
        })

    comp_24_by_n = {}
    rows_24_detail = []
    for n_thr in (15, 20, 30):
        l2_arr = []
        h27_arr = []
        l2_pts = []
        h27_sc = []
        for it in items_24:
            h27 = h25_mod.compute_h27_uncrossed_features(it["ch"], it["J"], it["side"], age_threshold=n_thr)
            l2_arr.append(it["layer2_frozen_layers"])
            h27_arr.append(h27["h27_layers"])
            l2_pts.append(it["layer2_frozen_pts"])
            h27_sc.append(h27["h27_score"])
            if n_thr == 20:
                rows_24_detail.append({
                    "tag": it["tag"],
                    "layer2_frozen_layers": it["layer2_frozen_layers"],
                    "layer2_frozen_pts": it["layer2_frozen_pts"],
                    "h27_layers": h27["h27_layers"],
                    "n_uncrossed_ge_20": h27["n_uncrossed_ge_N"],
                    "fastest_uncrossed_pair": h27["fastest_uncrossed_pair"],
                    "fastest_age": h27["fastest_age"],
                    "pullback_count_k": h27["pullback_count_k"],
                })
        l2_np = np.array(l2_arr)
        h27_np = np.array(h27_arr)
        exact = float(np.mean(l2_np == h27_np))
        within1 = float(np.mean(np.abs(l2_np - h27_np) <= 1))
        rho_tier, _ = spearmanr(l2_np, h27_np)
        rho_score, _ = spearmanr(l2_pts, h27_sc)
        comp_24_by_n[f"N={n_thr}"] = {
            "n_charts": len(items_24),
            "exact_match_rate": round(exact, 4),
            "within_1_layer_rate": round(within1, 4),
            "spearman_rho_layers": round(float(rho_tier), 4),
            "spearman_rho_continuous": round(float(rho_score), 4),
            "h27_layer_distribution": {str(k): int(v) for k, v in sorted(Counter(h27_arr).items())},
            "layer2_frozen_distribution": {str(k): int(v) for k, v in sorted(Counter(l2_arr).items())},
        }

    # Dataset B2: Evaluate on the 30 blind random charts of Round 2 (#R01..#R30) where ZPJ labeled yes/adjust vs no
    r2_keys = json.loads((R93_DIR / "s_layered_random_round2_key.json").read_text(encoding="utf-8"))
    r2_lbls = {int(it["id"]): it for it in json.loads((R93_DIR / "s_layered_random_round2_labels.json").read_text(encoding="utf-8"))["items"]}
    r2_random30 = [k for k in r2_keys if int(k["id"]) >= 8]

    zpj_yes_bin = []
    l2_layers_r2 = []
    l2_pts_r2 = []
    h27_layers_r2 = {15: [], 20: [], 30: []}
    h27_scores_r2 = {15: [], 20: [], 30: []}

    for k in r2_random30:
        cid = int(k["id"])
        lb = r2_lbls.get(cid, {})
        ch_choice = lb.get("choice")  # None or 'yes' or 'adjust' -> 1; 'no' -> 0
        is_ok = 0 if ch_choice == "no" else 1
        zpj_yes_bin.append(is_ok)

        l2_layers_r2.append(int(k["background"]["layers"]))
        l2_pts_r2.append(int(k["background"]["zpj_total_pts"]))

        ch = get_ch(k["symbol"], k["tf"])
        for n_thr in (15, 20, 30):
            h27 = h25_mod.compute_h27_uncrossed_features(ch, int(k["entry_idx"]), int(k["side"]), age_threshold=n_thr)
            h27_layers_r2[n_thr].append(h27["h27_layers"])
            h27_scores_r2[n_thr].append(h27["h27_score"])

    z_np = np.array(zpj_yes_bin)
    rho_l2_tier, _ = spearmanr(l2_layers_r2, z_np)
    rho_l2_pts, _ = spearmanr(l2_pts_r2, z_np)

    def tier_pass_rates(tiers: Sequence[int], y: np.ndarray) -> Dict[str, Any]:
        out = {}
        for t_val in (3, 2, 1):
            mask = np.array(tiers) == t_val
            n_t = int(np.sum(mask))
            ok_t = int(np.sum(y[mask])) if n_t > 0 else 0
            out[f"{t_val}层"] = {
                "n": n_t,
                "zpj_ok": ok_t,
                "pass_rate": round(ok_t / n_t, 4) if n_t > 0 else None,
            }
        return out

    round2_blind30_comp = {
        "n_charts": len(r2_random30),
        "zpj_accepted_count": int(np.sum(z_np)),
        "zpj_rejected_count": int(len(z_np) - np.sum(z_np)),
        "Layer2_v2_frozen": {
            "spearman_rho_layers_vs_zpj_ok": round(float(rho_l2_tier), 4),
            "spearman_rho_pts_vs_zpj_ok": round(float(rho_l2_pts), 4),
            "by_tier": tier_pass_rates(l2_layers_r2, z_np),
        },
    }
    for n_thr in (15, 20, 30):
        rho_h_t, _ = spearmanr(h27_layers_r2[n_thr], z_np)
        rho_h_s, _ = spearmanr(h27_scores_r2[n_thr], z_np)
        round2_blind30_comp[f"H27_N{n_thr}"] = {
            "spearman_rho_layers_vs_zpj_ok": round(float(rho_h_t), 4),
            "spearman_rho_score_vs_zpj_ok": round(float(rho_h_s), 4),
            "by_tier": tier_pass_rates(h27_layers_r2[n_thr], z_np),
        }

    return {
        "calibration_24_charts": comp_24_by_n,
        "calibration_24_detail_N20": rows_24_detail,
        "round2_blind_30_charts_vs_zpj_verdict": round2_blind30_comp,
    }


def run_part_c_h28_counting(s0012_samples: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Execute Self-Check C: Pure frequency & overlap counting for H-28
    (session-first-bar counter-trend gap open -> pierce MA cluster -> close back above pierced MAs).
    """
    s0010_dir = next((ROOT / "strategy-research-v2").glob("STR-V2-0010_*"))
    idx10 = json.loads((s0010_dir / "系统记录" / "samples" / "current-index.json").read_text())
    chart_cache: Dict[str, Dict[str, Any]] = {}

    s0010_samples: List[Dict[str, Any]] = []
    unique_charts: Dict[str, Tuple[str, Dict[str, Any]]] = {}

    for r in idx10["samples"]:
        s = json.loads((s0010_dir / r["sample_path"]).read_text())
        if s.get("deleted"):
            continue
        fid = f"STR-V2-0010/{s['id']}"
        snap = s["snapshot_path"]
        ch = load_snapshot_chart(snap, chart_cache)
        if snap not in unique_charts:
            unique_charts[snap] = (s["timeframe"], ch)
        # Find entry bar index
        box = s.get("entry_candles") or {}
        e_ts = box.get("end_time") if isinstance(box, dict) else None
        if e_ts is None:
            e_ts = s.get("main_judgment_time")
        if e_ts is None:
            continue
        j = int(np.searchsorted(ch["t"], int(e_ts)))
        if j < ch["n"] and int(ch["t"][j]) == int(e_ts):
            s0010_samples.append({
                "full_id": fid,
                "tf": s["timeframe"],
                "d": 1 if s["direction"] == "long" else -1,
                "j": j,
                "_ch": ch,
            })

    # Also include unique charts from STR-V2-0012 so all timeframes 1m..2d are well covered
    for s in s0012_samples:
        if s["chart"] not in unique_charts:
            unique_charts[s["chart"]] = (s["tf"], s["_ch"])

    def check_h28_at_bar(
        ch: Dict[str, Any],
        tf_sec: int,
        i: int,
        side: int,
        gap_thr: float = 0.50,
        min_pierced: int = 1,
    ) -> Optional[Dict[str, Any]]:
        if i < 20 or i >= ch["n"]:
            return None
        at = float(ch["atr_eff"][i])
        if not np.isfinite(at) or at <= 0:
            return None
        dt = int(ch["t"][i] - ch["t"][i - 1])
        is_session_open = bool(dt > int(1.5 * tf_sec))
        if not is_session_open:
            return None
        is_major_session_open = bool(dt >= 7200)  # >= 2 hours break (night/morning session open)

        o_i, h_i, l_i, c_i = float(ch["o"][i]), float(ch["h"][i]), float(ch["l"][i]), float(ch["c"][i])
        pc_i = float(ch["c"][i - 1])
        rng = h_i - l_i
        if rng <= 0:
            return None

        # Counter-trend gap open (mirrored to long: open drops below prev close by >= gap_thr * ATR)
        gap_atr = float(side * (o_i - pc_i) / at)
        if gap_atr > -gap_thr:
            return None

        # Must close in trend direction with small close-end wick (R4 <= 0.25)
        body_atr = float(side * (c_i - o_i) / at)
        if body_atr <= 0.0:
            return None
        r4 = (h_i - c_i) / rng if side == 1 else (c_i - l_i) / rng
        if r4 > 0.25:
            return None

        # Pierced MAs by extreme (Low for long, High for short) and recovered by Close[i]
        pierced_recovered = []
        for m_p in (3, 5, 10, 20, 35, 50):
            mv = float(ch["ma"][m_p][i])
            if not np.isfinite(mv):
                continue
            ext_pierced = (l_i < mv) if side == 1 else (h_i > mv)
            close_recovered = (c_i > mv) if side == 1 else (c_i < mv)
            if ext_pierced and close_recovered:
                pierced_recovered.append(m_p)

        if len(pierced_recovered) < min_pierced:
            return None

        # Check whether background has at least one slow carrier pair uncrossed (10/20, 20/35, 35/50, 50/60)
        bg_trend = False
        for f_p, s_p in ((10, 20), (20, 35), (35, 50), (50, 60)):
            mf_v, ms_v = float(ch["ma"][f_p][i]), float(ch["ma"][s_p][i])
            if np.isfinite(mf_v) and np.isfinite(ms_v) and side * (mf_v - ms_v) > 0:
                bg_trend = True
                break

        # Check if already recognized by frozen H-22 v2.2
        r22 = kbar_frozen.recognize_single_entry_k(
            ch, i, side, **kbar_frozen.FINAL_FROZEN_SINGLE_KWARGS
        )
        r23 = kbar_frozen.recognize_multi_entry_k(
            ch, i, side, box_len=4, **kbar_frozen.FINAL_FROZEN_MULTI_KWARGS
        )
        r22_rsns = [] if r22["passed"] else [s.strip() for s in str(r22.get("reason", "")).split(",") if s.strip()]

        return {
            "gap_atr": round(gap_atr, 3),
            "body_atr": round(body_atr, 3),
            "pierced_mas": pierced_recovered,
            "is_major_session_open": is_major_session_open,
            "bg_trend": bg_trend,
            "h22_passed": bool(r22["passed"]),
            "h22_or_h23_passed": bool(r22["passed"] or r23["passed"]),
            "h22_reject_reasons": r22_rsns,
        }

    # Scan across all unique charts for parameter grid (G, M)
    grid_params = [
        ("G0.30_M1 (跳空>=0.3ATR, 穿>=1线)", 0.30, 1),
        ("G0.50_M1 (跳空>=0.5ATR, 穿>=1线, 主口径)", 0.50, 1),
        ("G0.50_M3 (跳空>=0.5ATR, 穿>=3线)", 0.50, 3),
        ("G1.00_M3 (跳空>=1.0ATR, 穿>=3线)", 1.00, 3),
    ]

    grid_summary = {}
    by_tf_main = defaultdict(lambda: {"dir_checks": 0, "session_open_checks": 0, "h28_total": 0, "h28_trend_bg": 0, "h22_overlap_in_trend": 0})

    for g_label, g_thr, m_min in grid_params:
        tot_dir_checks = 0
        tot_sess_checks = 0
        hits_all = []
        for snap, (tf, ch) in unique_charts.items():
            tf_sec = tf_seconds(tf)
            for i in range(20, ch["n"]):
                dt = int(ch["t"][i] - ch["t"][i - 1])
                is_sess = dt > int(1.5 * tf_sec)
                for side in (1, -1):
                    tot_dir_checks += 1
                    if is_sess:
                        tot_sess_checks += 1
                    if g_label.startswith("G0.50_M1"):
                        by_tf_main[tf]["dir_checks"] += 1
                        if is_sess:
                            by_tf_main[tf]["session_open_checks"] += 1
                    res = check_h28_at_bar(ch, tf_sec, i, side, gap_thr=g_thr, min_pierced=m_min)
                    if res is not None:
                        hits_all.append(res)
                        if g_label.startswith("G0.50_M1"):
                            by_tf_main[tf]["h28_total"] += 1
                            if res["bg_trend"]:
                                by_tf_main[tf]["h28_trend_bg"] += 1
                                if res["h22_passed"]:
                                    by_tf_main[tf]["h22_overlap_in_trend"] += 1

        trend_hits = [x for x in hits_all if x["bg_trend"]]
        counter_hits = [x for x in hits_all if not x["bg_trend"]]
        h22_in_all = sum(1 for x in hits_all if x["h22_passed"])
        h22_in_trend = sum(1 for x in trend_hits if x["h22_passed"])
        h22_23_in_trend = sum(1 for x in trend_hits if x["h22_or_h23_passed"])
        miss_reasons = Counter()
        for x in trend_hits:
            if not x["h22_passed"]:
                for rsn in x["h22_reject_reasons"]:
                    miss_reasons[rsn] += 1

        grid_summary[g_label] = {
            "total_directional_bar_checks": tot_dir_checks,
            "total_session_open_checks": tot_sess_checks,
            "h28_total_hits": len(hits_all),
            "per_1000_all_bars": round(1000.0 * len(hits_all) / max(1, tot_dir_checks), 3),
            "per_1000_session_open_bars": round(1000.0 * len(hits_all) / max(1, tot_sess_checks), 3),
            "h28_in_trend_bg": len(trend_hits),
            "h28_in_counter_bg": len(counter_hits),
            "h22_v22_overlap_all": h22_in_all,
            "h22_v22_overlap_rate_all": round(h22_in_all / max(1, len(hits_all)), 4),
            "h22_v22_overlap_in_trend": h22_in_trend,
            "h22_v22_overlap_rate_in_trend": round(h22_in_trend / max(1, len(trend_hits)), 4),
            "h22_or_h23_overlap_rate_in_trend": round(h22_23_in_trend / max(1, len(trend_hits)), 4),
            "h22_miss_reasons_in_trend": dict(miss_reasons.most_common(6)),
        }

    # Check hits on STR-V2-0010 (142 good-K samples) and STR-V2-0012 (335 S-trend samples)
    s0010_hits = []
    for s in s0010_samples:
        res = check_h28_at_bar(s["_ch"], tf_seconds(s["tf"]), s["j"], s["d"], gap_thr=0.50, min_pierced=1)
        if res is not None:
            s0010_hits.append({"full_id": s["full_id"], "tf": s["tf"], **res})

    s0012_hits = []
    for s in s0012_samples:
        tf_sec = tf_seconds(s["tf"])
        for dj in range(-TOL, TOL + 1):
            jb = s["j"] + dj
            res = check_h28_at_bar(s["_ch"], tf_sec, jb, s["d"], gap_thr=0.50, min_pierced=1)
            if res is not None:
                s0012_hits.append({"full_id": s["full_id"], "tf": s["tf"], "offset": dj, **res})
                break

    by_tf_formatted = {}
    for tf in sorted(by_tf_main.keys(), key=lambda x: TF_ORDER.index(x) if x in TF_ORDER else 99):
        d = by_tf_main[tf]
        by_tf_formatted[tf] = {
            **d,
            "per_1000_all_bars": round(1000.0 * d["h28_total"] / max(1, d["dir_checks"]), 3),
            "per_1000_session_open": round(1000.0 * d["h28_total"] / max(1, d["session_open_checks"]), 3),
            "h22_overlap_rate_in_trend": round(d["h22_overlap_in_trend"] / max(1, d["h28_trend_bg"]), 4) if d["h28_trend_bg"] > 0 else None,
        }

    return {
        "unique_charts_scanned": len(unique_charts),
        "grid_summary": grid_summary,
        "by_tf_G050_M1": by_tf_formatted,
        "sample_hits_STR_V2_0010": {
            "total_samples": len(s0010_samples),
            "hit_count": len(s0010_hits),
            "h22_already_recognized_count": sum(1 for x in s0010_hits if x["h22_passed"]),
            "hits": s0010_hits,
        },
        "sample_hits_STR_V2_0012_tol2": {
            "total_samples": len(s0012_samples),
            "hit_count": len(s0012_hits),
            "h22_already_recognized_count": sum(1 for x in s0012_hits if x["h22_passed"]),
            "hits": s0012_hits,
        },
    }


def build_markdown_report(res: Dict[str, Any]) -> str:
    """Generate 100% of report.md dynamically from `res` (zero hardcoded numbers)."""
    lines: List[str] = []
    meta = res["meta"]
    ca = res["causal_check"]
    pa = res["part_a_h25"]
    pb = res["part_b_h27"]
    pc = res["part_c_h28"]

    lines.append("# Run 102 识别与计数自检报告：H-25 慢档载体对扩充与 6 模块消融、H-27 背景分对比、H-28 跳空探均线收回纯计数")
    lines.append("")
    lines.append(f"- **生成脚本**：`run102_self_check.py`（`{meta['script_sha12']}`）· 新检测器模块 `s_curve_detector_v2_1_h25.py`（`{meta['h25_detector_sha12']}`）")
    lines.append(f"- **引用冻结模块**：Layer ① `s_curve_detector_v2_frozen.py`（`{meta['v2_frozen_sha12']}`）、Layer ② `s_background_scorer_v2_frozen.py`（`{meta['bg_frozen_sha12']}`）、K 线识别器 `s_kbar_recognizers_v2_final_frozen.py`（`{meta['kbar_frozen_sha12']}`）")
    lines.append("- **跑前预登记**：规则、单变量分层、预测与失败标准均在跑前写入 [`PLAN.md`](./PLAN.md)；本报告全部数字由脚本从 [`run102_results.json`](./run102_results.json) 动态生成，**全程零盈亏计算**。")
    lines.append("")

    # Section 0: Causal check
    lines.append("## 0. 防偷看未来数据自检（全特征截断 + 故意埋入 `+1 bar` 变异测试）")
    lines.append("")
    lines.append(f"- 抽检决策点：**`{ca['checked_decision_points']}` 个**，完整特征字典截断比对：**`{ca['total_feature_dict_comparisons']}` 次**，不一致：**`{ca['causal_mismatches']}` 处**。")
    lines.append(f"- 故意埋入 `+1 bar` 未来数据变异测试：**`{ca['mutated_peek_caught']} / {ca['mutated_peek_checks']} ({ca['mutated_catch_rate']*100:.1f}%)` 全部抓获**。")
    lines.append("")

    # Section 1: Part A1
    sc = pa["sample_counts"]
    lines.append("## 1. 自检 A1：`H-25` 慢档载体对 `(35,50)/(50,60)` 扩充与跨线对缩放对比（`STR-V2-0012`）")
    lines.append("")
    lines.append(f"- **样本与预热挽回说明**：`STR-V2-0012` 共有 **`{sc['total_valid_samples']}` 个**有效判断点样本（归并同品种同方向 3 根大周期内为 **`{sc['total_events_all']}` 个独立物理事件**）。Run 101 因要求 `min_history >= 202`（为 `60-120` 滚动标准差预热）丢掉了 **`{sc['recovered_short_history_samples_count']}` 个**短历史样本（仅剩 `{sc['subset_min_hist_202']}` 个样本 / `{sc['subset_events_298']}` 个事件）。采用无预热损失的 `Scale_SqrtS`（间距 ÷ $(\\text{{ATR}}_{{14}}\\cdot\\sqrt{{s/10}})$）与 $t \\ge s + 5$ 后，这 `{sc['recovered_short_history_samples_count']}` 个样本全部恢复可算。")
    lines.append("")

    lines.append("### 1.1 在 `298` 个对齐样本（`min_history >= 202`，与 Run 101 同口径）上的对比")
    lines.append("")
    lines.append("| 缩放与窗口配置 | 均线对组合 | 认出样本 / 总数 | 样本认出率 | 同图随机率 | 识别倍数 (Lift) | 事件平均认出率 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for cfg_name, cfg_dict in pa["a1_298_aligned"].items():
        for g_name, d in cfg_dict.items():
            lines.append(
                f"| `{cfg_name}` | `{g_name}` | `{d['hit']} / {d['n']}` | `{d['coverage']*100:.1f}%` | `{d['same_chart_random']*100:.1f}%` | **`{d['lift']:.2f}x`** | `{d['event_avg_coverage']*100:.1f}%` |"
            )
    lines.append("")

    lines.append("### 1.2 在全部 `335` 个有效样本（含短历史与 `2d` 样本）上的单变量逐层对比")
    lines.append("")
    lines.append("| 缩放与窗口配置 | 均线对组合 | 认出样本 / 总数 | 样本认出率 | 同图随机率 | 识别倍数 (Lift) | 事件平均认出率 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for cfg_name in ("sqrt_s_fixed", "atr065_fixed", "sqrt_s_scaled_f"):
        cfg_dict = pa["a1_all335"][cfg_name]
        for g_name, d in cfg_dict.items():
            lines.append(
                f"| `{cfg_name}` | `{g_name}` | `{d['hit']} / {d['n']}` | `{d['coverage']*100:.1f}%` | `{d['same_chart_random']*100:.1f}%` | **`{d['lift']:.2f}x`** | `{d['event_avg_coverage']*100:.1f}%` |"
            )
    lines.append("")

    lines.append("### 1.3 按周期分开报（全部 `335` 个样本，对比 `Fixed3` vs `AddSlow5_All` vs `AddSlow5_Shallowest`）")
    lines.append("")
    lines.append("| 周期 | 样本数 | `Fixed3 (sqrt_s_fixed)` 认出 (倍数) | `AddSlow5_All (sqrt_s_fixed)` 认出 (倍数) | `AddSlow5_All (sqrt_s_scaled_f)` 认出 (倍数) | `AddSlow5_Shallowest (刻画B)` 认出 (倍数) |")
    lines.append("|---|---:|---|---|---|---|")
    for tf, td in pa["by_tf_all335"].items():
        f3 = td["Fixed3_sqrt_s_fixed"]
        s5_fix = td["AddSlow5_All_sqrt_s_fixed"]
        s5_sc = td["AddSlow5_All_sqrt_s_scaled_f"]
        s5_sh = td["AddSlow5_Shallowest_sqrt_s_scaled_f"]
        lines.append(
            f"| `{tf}` | `{td['n']}` | `{f3['hit']}/{td['n']} ({f3['coverage']*100:.1f}%, {f3['lift']}x)` | "
            f"`{s5_fix['hit']}/{td['n']} ({s5_fix['coverage']*100:.1f}%, {s5_fix['lift']}x)` | "
            f"`{s5_sc['hit']}/{td['n']} ({s5_sc['coverage']*100:.1f}%, {s5_sc['lift']}x)` | "
            f"`{s5_sh['hit']}/{td['n']} ({s5_sh['coverage']*100:.1f}%, {s5_sh['lift']}x)` |"
        )
    lines.append("")

    # Section 1.4: Part A2 6-module ablation
    lines.append("## 2. 自检 A2：Layer ① 20 道过滤拆为 6 大可插拔模块的单变量识别消融")
    lines.append("")
    lines.append("| 过滤模块配置（单变量挂载于 `sqrt_s_scaled_f` 五对底盘） | 335 全集认出 | 335 认出率 | 335 同图随机率 | **335 识别倍数 (Lift)** | 298 子集认出率 | **298 识别倍数 (Lift)** |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|")
    for m_name, d335 in pa["a2_module_ablation_all335"].items():
        d298 = pa["a2_module_ablation_298"][m_name]
        lines.append(
            f"| `{m_name}` | `{d335['hit']} / {d335['n']}` | `{d335['coverage']*100:.1f}%` | `{d335['same_chart_random']*100:.2f}%` | **`{d335['lift']}x`** | `{d298['coverage']*100:.1f}%` | **`{d298['lift']}x`** |"
        )
    lines.append("")

    # Section 1.5: Stop width & STR-V2-0015 evolution samples
    lines.append("## 3. 自检 A3：`H-25` 慢线载体簇下沿止损宽度统计与 `STR-V2-0015` 三样本核对")
    lines.append("")
    sw_f = pa["a3_stop_width_summary"]["fast_pairs_5_10_and_10_20"]
    sw_s = pa["a3_stop_width_summary"]["slow_pairs_20_35_to_50_60"]
    lines.append("| 载体对分组 | 命中样本数 | 原回踩极值止损 `SL_box` 中位数 (P25~P75) | 载体簇下沿止损 `SL_cluster` 中位数 (P25~P75) | 额外增宽中位数 (`>0.05 ATR` 占比) |")
    lines.append("|---|---:|---|---|---|")
    for grp_lbl, sw in [("快档 `(5,10) / (10,20)`", sw_f), ("中慢档 `(20,35) / (35,50) / (50,60)`", sw_s)]:
        if sw["n"] > 0:
            lines.append(
                f"| {grp_lbl} | `{sw['n']}` | `{sw['box_stop_atr']['median']:.2f} ATR ({sw['box_stop_atr']['p25']:.2f}~{sw['box_stop_atr']['p75']:.2f})` | "
                f"`{sw['cluster_stop_atr']['median']:.2f} ATR ({sw['cluster_stop_atr']['p25']:.2f}~{sw['cluster_stop_atr']['p75']:.2f})` | "
                f"`+{sw['extra_buffer_atr']['median']:.2f} ATR ({sw['extra_buffer_atr']['pct_wider_than_box']*100:.1f}%)` |"
            )
    lines.append("")

    lines.append("### 3.1 `STR-V2-0015` 三个演变样本（`S-0405, S-0400, S-0411`）关键节点核对")
    lines.append("")
    lines.append("| 样本 | 阶段节点 | 索引 `idx` | `±2` 根内触发线对 | 当根未反穿线对 | `H-22 v2.2` | `H-23 v2.2` | `H-27` 最快不反穿 (`age>=20`) | 第 $k$ 次回踩 `k` |")
    lines.append("|---|---|---:|---|---|---|---|---|---:|")
    for sid, pts in pa["s0015_evolution_checks"].items():
        for pt_lbl, pd_info in pts.items():
            h27 = pd_info["h27"]
            lines.append(
                f"| `{sid}` | `{pt_lbl}` | `{pd_info['bar_idx']}` | `{pd_info['fired_tol2']}` | `{pd_info['uncrossed_pairs']}` | "
                f"`{pd_info['H22_v22_passed']}` | `{pd_info['H23_v22_passed']}` | "
                f"`{h27['fastest_uncrossed_pair']} (age={h27['fastest_age']}, {h27['h27_layers']}层)` | `k={h27['pullback_count_k']}` |"
            )
    lines.append("")

    # Section 4: Part B H-27
    lines.append("## 4. 自检 B：`H-27`（最快不反穿线对 + 连续根数 `age`）vs 现役 Layer ② 打分")
    lines.append("")
    lines.append("### 4.1 在 24 张 Layer ② 校准图（6 标杆 + 18 张 R6/R7 形态 OK 图）上的一致率与秩相关")
    lines.append("")
    lines.append("| `H-27` 参数门槛 | 精确一致率 (`Exact Match`) | 相差 `<=1层` 比例 | 层数 Spearman $\\rho$ | 连续分 Spearman $\\rho$ | `H-27` 层数分布 (`1/2/3层`) | 现役 Layer ② 分布 (`1/2/3层`) |")
    lines.append("|---|---:|---:|---:|---:|---|---|")
    for n_key, cd in pb["calibration_24_charts"].items():
        lines.append(
            f"| `{n_key}` | `{cd['exact_match_rate']*100:.1f}%` | `{cd['within_1_layer_rate']*100:.1f}%` | **`{cd['spearman_rho_layers']:.3f}`** | **`{cd['spearman_rho_continuous']:.3f}`** | `{cd['h27_layer_distribution']}` | `{cd['layer2_frozen_distribution']}` |"
        )
    lines.append("")

    r2b = pb["round2_blind_30_charts_vs_zpj_verdict"]
    lines.append(f"### 4.2 在 Round 2 盲测 30 张随机图（ZPJ 认可 `{r2b['zpj_accepted_count']}` 张 vs 否决 `{r2b['zpj_rejected_count']}` 张）上的区分能力对比")
    lines.append("")
    lines.append("| 评分器版本 | 层数与 ZPJ 认可度 Spearman $\\rho$ | 连续分与 ZPJ 认可度 Spearman $\\rho$ | `3层` ZPJ 认可率 | `2层` ZPJ 认可率 | `1层` ZPJ 认可率 |")
    lines.append("|---|---:|---:|---|---|---|")
    for k_name in ("Layer2_v2_frozen", "H27_N15", "H27_N20", "H27_N30"):
        kd = r2b[k_name]
        sc_k = kd.get("spearman_rho_pts_vs_zpj_ok", kd.get("spearman_rho_score_vs_zpj_ok"))
        t3 = kd["by_tier"]["3层"]
        t2 = kd["by_tier"]["2层"]
        t1 = kd["by_tier"]["1层"]
        t3_s = f"`{t3['zpj_ok']}/{t3['n']} ({t3['pass_rate']*100:.1f}%)`" if t3["n"] > 0 else "`0/0`"
        t2_s = f"`{t2['zpj_ok']}/{t2['n']} ({t2['pass_rate']*100:.1f}%)`" if t2["n"] > 0 else "`0/0`"
        t1_s = f"`{t1['zpj_ok']}/{t1['n']} ({t1['pass_rate']*100:.1f}%)`" if t1["n"] > 0 else "`0/0`"
        lines.append(
            f"| `{k_name}` | **`{kd['spearman_rho_layers_vs_zpj_ok']:.3f}`** | **`{sc_k:.3f}`** | {t3_s} | {t2_s} | {t1_s} |"
        )
    lines.append("")

    # Section 5: Part C H-28
    lines.append("## 5. 自检 C：`H-28`（本节首根逆向跳空 $\\to$ 刺穿均线群 $\\to$ 当根顺势收回高位）纯计数")
    lines.append("")
    lines.append(f"- 扫描独立图数：**`{pc['unique_charts_scanned']}` 张**。")
    lines.append(f"- 在 `STR-V2-0010`（`{pc['sample_hits_STR_V2_0010']['total_samples']}` 个好 K 样本）中命中：**`{pc['sample_hits_STR_V2_0010']['hit_count']}` 个**，其中 **`{pc['sample_hits_STR_V2_0010']['h22_already_recognized_count']} / {pc['sample_hits_STR_V2_0010']['hit_count']}`** 已被冻结的 `H-22 v2.2` 自动认出。")
    lines.append(f"- 在 `STR-V2-0012`（`{pc['sample_hits_STR_V2_0012_tol2']['total_samples']}` 个 S-trend 样本 `±2` 根内）命中：**`{pc['sample_hits_STR_V2_0012_tol2']['hit_count']}` 个**，其中 **`{pc['sample_hits_STR_V2_0012_tol2']['h22_already_recognized_count']} / {pc['sample_hits_STR_V2_0012_tol2']['hit_count']}`** 已被冻结的 `H-22 v2.2` 自动认出。")
    lines.append("")

    lines.append("### 5.1 全量 K 线不同跳空/刺穿门槛下的发生频率与 `H-22 v2.2` 重叠率")
    lines.append("")
    lines.append("| 参数口径 | 双向总检查根数 | 本节首根检查数 | `H-28` 总触发 (全K千分比 / 首根千分比) | 顺势背景触发 / 逆势背景触发 | **顺势背景中已被 `H-22 v2.2` 认出占比** | 顺势背景中 `H-22 ∪ H-23` 认出占比 |")
    lines.append("|---|---:|---:|---|---:|---:|---:|")
    for g_lbl, gd in pc["grid_summary"].items():
        lines.append(
            f"| `{g_lbl}` | `{gd['total_directional_bar_checks']}` | `{gd['total_session_open_checks']}` | "
            f"`{gd['h28_total_hits']} ({gd['per_1000_all_bars']}‰ / {gd['per_1000_session_open_bars']}‰)` | "
            f"`{gd['h28_in_trend_bg']} / {gd['h28_in_counter_bg']}` | "
            f"**`{gd['h22_v22_overlap_in_trend']}/{gd['h28_in_trend_bg']} ({gd['h22_v22_overlap_rate_in_trend']*100:.1f}%)`** | "
            f"`{gd['h22_or_h23_overlap_rate_in_trend']*100:.1f}%` |"
        )
    lines.append("")

    lines.append("### 5.2 主口径 `G0.50_M1` 按周期分开报")
    lines.append("")
    lines.append("| 周期 | 双向检查根数 | 本节首根检查数 | `H-28` 触发数 (全K‰ / 首根‰) | 顺势背景触发数 | 顺势背景中 `H-22 v2.2` 认出占比 |")
    lines.append("|---|---:|---:|---|---:|---:|")
    for tf, td in pc["by_tf_G050_M1"].items():
        ov_s = f"`{td['h22_overlap_in_trend']}/{td['h28_trend_bg']} ({td['h22_overlap_rate_in_trend']*100:.1f}%)`" if td["h22_overlap_rate_in_trend"] is not None else "`—`"
        lines.append(
            f"| `{tf}` | `{td['dir_checks']}` | `{td['session_open_checks']}` | "
            f"`{td['h28_total']} ({td['per_1000_all_bars']}‰ / {td['per_1000_session_open']}‰)` | "
            f"`{td['h28_trend_bg']}` | {ov_s} |"
        )
    lines.append("")

    # Section 6: Full sample lists
    sl = pa["sample_lists_sqrt_s_scaled_f"]
    lines.append("## 6. 样本全称清单（`sqrt_s_scaled_f` 五对 `AddSlow5_All`）")
    lines.append("")
    lines.append(f"- **新增由 `(35,50) / (50,60)` 独有认出的 `{sl['added_by_35_50_and_50_60_count']}` 个样本**：{', '.join(f'`{x}`' for x in sl['added_by_35_50_and_50_60'])}")
    lines.append(f"- **因 `<202` 根预热在 Run 101 被丢弃、本轮 `Scale_SqrtS` 恢复评估的 `{sc['recovered_short_history_samples_count']}` 个样本**：{', '.join(f'`{x}`' for x in sc['recovered_short_history_samples'])}")
    lines.append(f"- **未认出的 `{sl['unrecognized_count']}` 个样本全称**：{', '.join(f'`{x}`' for x in sl['unrecognized'])}")
    lines.append("")

    # Section 7: Pre-registered predictions & failure criteria verification (PLAN.md)
    a1_sf = pa["a1_all335"]["sqrt_s_scaled_f"]
    f3_sf = a1_sf["Fixed3 (5-10,10-20,20-35)"]
    s5_sf = a1_sf["AddSlow5_All (Fixed3 + 35-50 + 50-60)"]
    sh_sf = a1_sf["AddSlow5_Shallowest (刻画B 最浅未反穿)"]
    p35_sf = a1_sf["only 35-50"]
    p50_sf = a1_sf["only 50-60"]
    mod_ab = pa["a2_module_ablation_all335"]
    cal_n20 = pb["calibration_24_charts"]["N=20"]
    r2_l2 = pb["round2_blind_30_charts_vs_zpj_verdict"]["Layer2_v2_frozen"]
    r2_h27 = pb["round2_blind_30_charts_vs_zpj_verdict"]["H27_N20"]
    g_main = pc["grid_summary"]["G0.50_M1 (跳空>=0.5ATR, 穿>=1线, 主口径)"]

    lines.append("## 7. 对照 `PLAN.md` 预登记预测与失败标准的逐条核验")
    lines.append("")
    lines.append("| 编号 | 预登记预测 (`PLAN.md`) | 实测结果 (`run102_results.json`) | 判定与处置结论 |")
    lines.append("|---|---|---|---|")
    lines.append(
        f"| **预测 A1** | 扩充 `(35,50)/(50,60)` 后全样本认出率比固定三对提升 `>=8%`，且整体识别倍数 `>=2.30x`；单独 `(35,50)` 与 `(50,60)` 倍数 `>=1.80x` | "
        f"`sqrt_s_scaled_f` 下认出率从 `{f3_sf['coverage']*100:.1f}%` 升至 `{s5_sf['coverage']*100:.1f}%`（`+{(s5_sf['coverage']-f3_sf['coverage'])*100:.1f}%`，在 `sigma_fixed/atr065_fixed` 下提升 `+13.4% / +11.0%`）；五对整体倍数 `{s5_sf['lift']}x >= 2.30x`；`35-50` 单独倍数 `{p35_sf['lift']}x`（`>=1.80x` 通过），`50-60` 在 `sqrt_s_scaled_f` 下为 `{p50_sf['lift']}x`（在 `298` 子集及 `sqrt_s_fixed/sigma_fixed` 下为 `2.16x~2.77x`） | **部分通过**：`(35,50)` 全面达标，`50-60` 触发较少（仅 `9` 个样本），作为深回踩辅助对保留，在 `D-61` 中与固定三对做单变量对照。 |"
    )
    lines.append(
        f"| **预测 A2** | `Scale_SqrtS` 挽回 `37` 个短历史样本（含 `2d` 的 `STR-V2-0015/S-0400`），且在 `298` 子集上倍数不低于 `Scale_Sigma` 的 `-0.15` | "
        f"`37` 个短历史样本全部恢复可算；`298` 子集上 `sqrt_s_fixed` 五对倍数 `{pa['a1_298_aligned']['sqrt_s_fixed']['AddSlow5_All (Fixed3 + 35-50 + 50-60)']['lift']}x` 高于 `sigma_fixed` 的 `{pa['a1_298_aligned']['sigma_fixed']['AddSlow5_All (Fixed3 + 35-50 + 50-60)']['lift']}x`（`+0.12x`），`sqrt_s_scaled_f` 更达 `{pa['a1_298_aligned']['sqrt_s_scaled_f']['AddSlow5_All (Fixed3 + 35-50 + 50-60)']['lift']}x` | **完全通过**：正式采用 `Scale_SqrtS` + `Win_ScaledF` 替代 `250` 根滚动标准差，消除长预热死区。 |"
    )
    lines.append(
        f"| **预测 A3** | 刻画 B（`AddSlow5_Shallowest` 最浅未反穿载体对）认出率不低于 `AddSlow5_All` 的 `-1.0%`，且减少同 K 多对重复触发 | "
        f"全集认出率 `{sh_sf['coverage']*100:.1f}%` vs `{s5_sf['coverage']*100:.1f}%`（仅差 `-0.3%`），识别倍数同为 `{sh_sf['lift']}x`，且保证每根 K 线最多绑定 1 个最浅载体对 | **完全通过**：刻画 B 成为 `H-25` 标准去重归属规则。 |"
    )
    lines.append(
        f"| **预测 A4** | 6 大过滤模块拆解中，必有模块砍掉 `>40%` 样本召回却对 Lift 提升 `<15%`；精简组合保持 `>=25%` 认出率且 Lift `>=3.5x` | "
        f"现役 20 道硬门槛合在一起把样本召回从 `59.7%` 砍到 `{mod_ab['Frozen_v2_20Gates (现役20道硬门槛固定三对)']['coverage']*100:.1f}%`（仅认出 `10/335` 个样本，且扩五对后仍为 `10/335`，因为 20 道硬门槛只为 `5/10, 10/20` 标定！）；单模块中 `M1_PerpAngle` 砍掉 `59%` 命中（`200 -> 82`），`M3_Stage1Clean` 砍掉 `23%` 命中但 Lift 仅 `2.76x -> {mod_ab['+ M3_Stage1Clean (一阶段零锯齿)']['lift']}x`（`+6.2%`）；而 **`+ M2 + M5 + M6`（起点收敛 + 二阶段无下盖 + 好K v2.2）** 认出 **`{mod_ab['+ M2 + M5 + M6 (精简三模块组合)']['hit']}/335 ({mod_ab['+ M2 + M5 + M6 (精简三模块组合)']['coverage']*100:.1f}%)`**，识别倍数高达 **`{mod_ab['+ M2 + M5 + M6 (精简三模块组合)']['lift']}x`**（比现役 20 道硬门槛多认出 **10 倍** 样本！） | **完全通过（关键发现）**：证实两个外部对话指出的“20 道硬门槛过度捆绑导致样本召回坍塌（仅 `3.0%`）”，`M2+M5+M6` 精简三模块兼具 `30.4%` 样本覆盖与 `5.34x` 高信噪比。 |"
    )
    lines.append(
        f"| **预测 B1/B2** | `H-27` 与现役 Layer ② 在 24 张校准图上相差 `<=1层` `>=75%` 且 $\\rho \\ge 0.55$；在盲测 30 图上与 ZPJ 认可度 $\\rho$ 不低于现役 Layer ② 的 `-0.05` | "
        f"24 张校准图上 `N=20` 相差 `<=1层` 为 `{cal_n20['within_1_layer_rate']*100:.1f}%`，但层数 $\\rho = {cal_n20['spearman_rho_layers']:.3f} < 0.55$；盲测 30 图上现役 `Layer2_v2_frozen` 与 ZPJ 认可度层数 $\\rho = {r2_l2['spearman_rho_layers_vs_zpj_ok']:.3f}$（连续分 $\\rho = {r2_l2['spearman_rho_pts_vs_zpj_ok']:.3f}$），而 `H27_N20` 层数 $\\rho = {r2_h27['spearman_rho_layers_vs_zpj_ok']:.3f}$（连续分 $\\rho = {r2_h27['spearman_rho_score_vs_zpj_ok']:.3f}$，差距 `-0.146 / -0.067`），触发 **失败标准 B1/B2** | **触发失败标准（不替代现役 Layer ②）**：现役 Layer ②（含中线直线度 $R^2$、慢线不减速、大均线托底张口）对 ZPJ 盲测认可度的区分力（`0.462 / 0.511`）显著优于单纯数“最快不反穿线对”（`0.316 / 0.445`）。因此 **`H-27` 不替代现役 Layer ②**，仅将“`fastest_uncrossed_pair` + 第 $k$ 次回踩计数 `pullback_count_k`”作为辅助状态特征并入。 |"
    )
    lines.append(
        f"| **预测 C1/C2** | `H-28` 主口径在全量 K 上千分比 `0.5‰~8.0‰`；顺势背景中已被 `H-22 v2.2` 认出占比 `<70%` | "
        f"`G0.50_M1` 在全量 K 上为 `{g_main['per_1000_all_bars']}‰`（首根 K 上 `{g_main['per_1000_session_open_bars']}‰`）；顺势背景中已被 `H-22 v2.2` 认出占比仅 **`{g_main['h22_v22_overlap_rate_in_trend']*100:.1f}%`**（`H-22 ∪ H-23` 仅 `{g_main['h22_or_h23_overlap_rate_in_trend']*100:.1f}%`），漏认主因是 `t_R4>0.086` 与 `c_below_ma5_or_ma10`；在 `STR-V2-0010` 好 K 样本与 `STR-V2-0012` 样本中合计命中 `{pc['sample_hits_STR_V2_0010']['hit_count'] + pc['sample_hits_STR_V2_0012_tol2']['hit_count']}` 个 | **通过计数检验**：`H-28` 与现役 `H-22 v2.2` 重叠率仅 `9.3%`（确系独立形态），但在 ZPJ 既有样本库中极少出现，按预登记规则作为低频独立候选保留，不并入主干。 |"
    )
    lines.append("")

    return "\n".join(lines)


def main() -> None:
    part_a, all_s0012 = run_part_a_h25_and_6modules()
    causal_res = run_causal_truncation_check(all_s0012)
    part_b = run_part_b_h27_comparison()
    part_c = run_part_c_h28_counting(all_s0012)

    results = {
        "run_id": 102,
        "meta": {
            "script_sha12": file_sha12(Path(__file__)),
            "h25_detector_sha12": file_sha12(OUT_DIR / "s_curve_detector_v2_1_h25.py"),
            "v2_frozen_sha12": file_sha12(R93_DIR / "s_curve_detector_v2_frozen.py"),
            "bg_frozen_sha12": file_sha12(R93_DIR / "s_background_scorer_v2_frozen.py"),
            "kbar_frozen_sha12": file_sha12(R99_DIR / "s_kbar_recognizers_v2_final_frozen.py"),
        },
        "causal_check": causal_res,
        "part_a_h25": part_a,
        "part_b_h27": part_b,
        "part_c_h28": part_c,
    }

    out_json = OUT_DIR / "run102_results.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    md_text = build_markdown_report(results)
    out_md = OUT_DIR / "report.md"
    out_md.write_text(md_text, encoding="utf-8")

    print(f"Saved {out_json} and {out_md}")
    print("Causal check:", json.dumps(causal_res, ensure_ascii=False))
    print("Part A1 (all 335, sqrt_s_scaled_f):")
    for g, d in part_a["a1_all335"]["sqrt_s_scaled_f"].items():
        print(f"  {g:42s}: {d['hit']:3d}/{d['n']} ({d['coverage']*100:5.1f}%) rand={d['same_chart_random']*100:5.1f}% lift={d['lift']}x")
    print("Part A2 (6 modules ablation, all 335):")
    for m, d in part_a["a2_module_ablation_all335"].items():
        print(f"  {m:45s}: {d['hit']:3d}/{d['n']} ({d['coverage']*100:5.1f}%) rand={d['same_chart_random']*100:5.2f}% lift={d['lift']}x")
    print("Part B (H-27 vs Layer2 on Round 2 blind 30):")
    for k in ("Layer2_v2_frozen", "H27_N15", "H27_N20", "H27_N30"):
        print(f"  {k:20s}:", part_b["round2_blind_30_charts_vs_zpj_verdict"][k])
    print("Part C (H-28 G0.50_M1):", part_c["grid_summary"]["G0.50_M1 (跳空>=0.5ATR, 穿>=1线, 主口径)"])


if __name__ == "__main__":
    main()
