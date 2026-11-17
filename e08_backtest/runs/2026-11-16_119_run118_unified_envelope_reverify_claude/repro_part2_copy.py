#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 118 Part 2 — Step-by-Step Re-Slotted Ablation of the 11-Sample Envelope Rules (R1 -> R2 -> R3 -> R4 -> R5)
Across All 15 Symbols × 11 Non-Overlapping Timeframes (Val_Look_Count = 0).

Follows AGENTS.md Rule #4:
  - Changes ONE variable per layer (`L0_Base_U2 -> L1_Plus_R1 -> L2_Plus_R2 -> L3_Plus_R3 -> L4_Plus_R4 -> L5_Plus_R5`)
  - Re-cuts the K=1 non-overlapping slot independently for each layer
  - Evaluates fixed exits (`DX_PureNoClock_XCH3` and `X0_Clock48_XCH3`)
  - Reports unweighted `1x` (`u`) primary metrics + `1x/2x` weighted increment (`w - u`)
  - Reports BOTH:
      1. `RS_base`: Same-denominator paired random in the standard trend pool (`MA10 > MA20 & v20 > 0`)
      2. `RS_env`: Same-denominator paired random in the exact same strong-fan environment (`next_gap >= 0.75 & v_next_3 >= 0.08 & vs_j >= 0.055`)
  - Splits results into `All15`, `Explore_3` (`SH/P/SA`), `HeldOut_12`, and `PureUnseen_9` (the 9 symbols not loaded in scratch check).
"""
from __future__ import annotations

import datetime as dt
import json
import math
import re
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research").resolve()
OUT = Path(__file__).resolve().parent
R116 = ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(R116))
sys.path.insert(0, str(OUT))

import frozen_datasets  # noqa: E402
import run116_adaptive_dualtrack_fast as r116  # noqa: E402
import run115_d61_backtest_engine_v2 as r115  # noqa: E402
import run116_dynamic_strend_explore as r116_p1  # noqa: E402
import run118_unified_same_denom as r118  # noqa: E402
import s_kbar_recognizers_v2_final_frozen as kbar_frozen  # noqa: E402
from s_curve_detector_v2_1_h25 import (  # noqa: E402
    H25_FIVE_PAIRS,
    NEXT_SLOW_MA,
    compute_h25_cluster_stop,
    prepare_chart_arrays,
    select_shallowest_uncrossed_fires,
)

ALL_TFS = r118.ALL_TFS
EXPLORE_3 = {"CZCE.SH", "DCE.p", "CZCE.SA"}
SCRATCH_6 = {"CZCE.SH", "DCE.p", "CZCE.SA", "CFFEX.IM", "INE.sc", "GFEX.lc"}

LAYERS = (
    "L0_Base_U2",
    "L1_Plus_R1_M6OrBulge10",
    "L2_Plus_R2_CloseAboveFastMA",
    "L3_Plus_R3_NextSlowFan",
    "L4_Plus_R4_SlowMAAdvancing",
    "L5_Plus_R5_RetraceLe76",
)
EXITS_EVAL = (
    "DX_PureNoClock_XCH3",
    "X0_Clock48_XCH3",
)
K_RAND = 12


def check_r1_to_r5_at_bar(
    ch: Dict[str, Any],
    scans: Dict[Tuple[int, int], Dict[str, np.ndarray]],
    fp: Tuple[int, int],
    side: int,
    j: int,
    m6_now: bool,
) -> Dict[str, bool]:
    """
    Compute the 5 strictly causal (`<= j`) envelope conditions derived from the 11 positive samples:
      - `R1`: `g_pk >= 1.00` OR `m6_now` (Good K is required when Stage-1 bulge < 1.00; optional weight when >= 1.00)
      - `R2`: `side * (C[j] - MA_f[j]) > 0` (Close reclaims carrier fast MA)
      - `R3`: `next_gap >= 0.75 ATR` and `v_next_3 >= 0.08 ATR/bar` (Next slower MA fan support)
      - `R4`: `vs_pk >= 0.125 ATR/bar` and `vs_j >= 0.055 ATR/bar` (Carrier slow MA advancing at peak & entry)
      - `R5`: `price_retrace_ratio <= 0.76` (Pullback retraces <= 76% of Stage-1 price wave)
    """
    f_p, s_p = fp
    c, h, l = ch["c"], ch["h"], ch["l"]
    atr_j = max(float(ch["atr_eff"][j]), 1e-9)
    mf, ms = ch["ma"][f_p], ch["ma"][s_p]
    next_p = NEXT_SLOW_MA.get(s_p, 60)
    m_next = ch["ma"].get(next_p, ch["ma"][60])

    st_i = int(scans[fp]["tc_idx"][j])
    pk_i = int(scans[fp]["pk_idx"][j])
    g_norm = scans[fp]["r"]
    g_pk = float(g_norm[pk_i]) if pk_i >= 0 else 0.0

    r1_ok = bool(g_pk >= 1.00 or m6_now)
    r2_ok = bool(side * (float(c[j]) - float(mf[j])) > 0.0)

    next_gap = side * float(ms[j] - m_next[j]) / atr_j if np.isfinite(m_next[j]) else 0.0
    v_next_3 = (
        side * float(m_next[j] - m_next[max(0, j - 3)]) / (3.0 * atr_j)
        if (j >= 3 and np.isfinite(m_next[max(0, j - 3)]))
        else 0.0
    )
    r3_ok = bool(next_gap >= 0.75 and v_next_3 >= 0.08)

    vs_pk = (
        side * float(ms[pk_i] - ms[max(0, pk_i - 3)]) / (3.0 * atr_j)
        if (pk_i >= 3 and np.isfinite(ms[pk_i]) and np.isfinite(ms[max(0, pk_i - 3)]))
        else 0.0
    )
    vs_j = (
        side * float(ms[j] - ms[max(0, j - 3)]) / (3.0 * atr_j)
        if (j >= 3 and np.isfinite(ms[j]) and np.isfinite(ms[max(0, j - 3)]))
        else 0.0
    )
    r4_ok = bool(vs_pk >= 0.125 and vs_j >= 0.055)

    if side == 1:
        p_st = float(np.min(l[max(0, st_i - 2) : st_i + 2]))
        p_pk = float(np.max(h[max(0, pk_i - 1) : min(len(h), pk_i + 2)]))
        p_tr = float(np.min(l[pk_i : j + 1]))
        retrace = (p_pk - p_tr) / max(p_pk - p_st, 1e-9)
    else:
        p_st = float(np.max(h[max(0, st_i - 2) : st_i + 2]))
        p_pk = float(np.min(l[max(0, pk_i - 1) : min(len(l), pk_i + 2)]))
        p_tr = float(np.max(h[pk_i : j + 1]))
        retrace = (p_tr - p_pk) / max(p_st - p_pk, 1e-9)
    r5_ok = bool(retrace <= 0.76)

    return {
        "R1": r1_ok,
        "R2": r2_ok,
        "R3": r3_ok,
        "R4": r4_ok,
        "R5": r5_ok,
    }


def gate_layer(
    layer: str,
    j: int,
    side: int,
    ch: Dict[str, Any],
    scans: Dict[Tuple[int, int], Dict[str, np.ndarray]],
    masks: Dict[str, np.ndarray],
    m6_now: bool,
    tick: float,
) -> Optional[Tuple[Tuple[int, int], float, float, float]]:
    base_g = r118.gate_unified("U2_AllSwing_S1", j, side, ch, scans, masks, m6_now, tick)
    if base_g is None:
        return None
    if layer == "L0_Base_U2":
        return base_g

    fp, w, sl_box, risk = base_g
    flags = check_r1_to_r5_at_bar(ch, scans, fp, side, j, m6_now)

    if not flags["R1"]:
        return None
    if layer == "L1_Plus_R1_M6OrBulge10":
        return fp, w, sl_box, risk

    if not flags["R2"]:
        return None
    if layer == "L2_Plus_R2_CloseAboveFastMA":
        return fp, w, sl_box, risk

    if not flags["R3"]:
        return None
    if layer == "L3_Plus_R3_NextSlowFan":
        return fp, w, sl_box, risk

    if not flags["R4"]:
        return None
    if layer == "L4_Plus_R4_SlowMAAdvancing":
        return fp, w, sl_box, risk

    if not flags["R5"]:
        return None
    return fp, w, sl_box, risk


def verify_12_samples_layers(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    hits_by_layer: Dict[str, List[str]] = {ly: [] for ly in LAYERS}

    for sid in r116.SAMPLE_12_IDS:
        d = json.loads((base / f"{sid}.json").read_text())
        cid = d.get("contract_id", "")
        s_clean = cid.split(":")[-1].split("@")[-1]
        ex, sym_part = s_clean.split(".")
        root = f"{ex}.{re.match(r'^[A-Za-z]+', sym_part).group(0)}"
        tf = d.get("timeframe", "")
        ds = frozen_datasets.read_dataset_file(ROOT, ROOT / d["snapshot_path"], ROOT / "strategy-research-v2")
        raw = [b for b in ds["bars"] if b.get("is_complete", True)]
        pad_n = 30 if len(raw) < 90 else 0
        bars = [
            dict(
                time=int(raw[0]["time"]) - (pad_n - k) * 86400,
                open=float(raw[0]["open"]),
                high=float(raw[0]["high"]),
                low=float(raw[0]["low"]),
                close=float(raw[0]["close"]),
                gap_before=False,
                source_time=f"PAD_{k}",
            )
            for k in range(pad_n)
        ] + [
            dict(
                time=int(b["time"]),
                open=float(b["open"]),
                high=float(b["high"]),
                low=float(b["low"]),
                close=float(b["close"]),
                gap_before=bool(b.get("gap_before", False)),
                source_time="",
            )
            for b in raw
        ]
        segs = d.get("ma_segments") or []
        w0 = min(s["start_time"] for s in segs)
        pje = [s.get("pre_judgment_end_time") for s in segs if s.get("pre_judgment_end_time")]
        mjt = d.get("main_judgment_time") or (max(pje) if pje else None)
        pb_ends = [s["end_time"] for s in segs if s.get("semantic_role") == "pullback_end_evidence"]
        tc_segs = [s for s in segs if s.get("semantic_role") == "trend_context"]
        seg0 = tc_segs[0] if tc_segs else segs[0]
        pts0 = seg0.get("research_points") or seg0.get("display_points")
        side = 1 if pts0[-1]["value"] > pts0[0]["value"] else -1

        ser = r115.r87.build_series(bars, r118.ALL_MAS)
        ch = prepare_chart_arrays(bars)
        for pm in (3, 60):
            if pm not in ch["ma"]:
                ch["ma"][pm] = np.array([x if x is not None else np.nan for x in ser["prep"]["M"][pm]], dtype=float)
        kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        er15 = r116.compute_er15(ch["c"])
        times = [b["time"] for b in bars]
        t2j = {int(t): i for i, t in enumerate(times)}
        j_w0 = next((i for i, t in enumerate(times) if t >= w0), pad_n)
        j_mjt = t2j.get(int(mjt)) if mjt else (t2j.get(int(min(pb_ends))) if pb_ends else j_w0)
        min_j = max(38, j_w0 - 5)
        lo = max(38, (j_mjt - 1) if mjt else (j_mjt - 5))
        hi = min(len(bars) - 2, (j_mjt + 3) if mjt else (j_mjt + 2))
        order = sorted(range(lo, hi + 1), key=lambda x: (0 if x >= j_mjt else 1, abs(x - j_mjt)))

        cost_info = cost_table.get(root, {"tick": 1.0})
        scans, masks = r118.build_unified_masks(ch, er15, side, min_j)

        for ly in LAYERS:
            for j in order:
                m6_now = r118.check_m6_d62(kser, j, side)
                g = gate_layer(ly, j, side, ch, scans, masks, m6_now, cost_info["tick"])
                if g is not None:
                    hits_by_layer[ly].append(f"STR-V2-0012/{sid}")
                    break

    return {ly: {"count": len(v), "samples": v} for ly, v in hits_by_layer.items()}


def worker_symbol_part2(root: str) -> Tuple[str, List[Dict[str, Any]]]:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    cost = cost_table[root]
    tick = cost["tick"]
    rng = np.random.default_rng(20261119 + sum(ord(ch_) * (i + 1) for i, ch_ in enumerate(root)))
    out_trades: List[Dict[str, Any]] = []

    for tf in ALL_TFS:
        d = r118.load_tf(root, tf, cost)
        if d is None:
            continue
        ch, kser, er15, n, first, is_small = d["ch"], d["kser"], d["er15"], d["n"], d["first"], d["is_small"]
        times_c = d["times_c"]
        dk_lazy: Dict[Tuple[int, int], bool] = {}
        m6_cache: Dict[Tuple[int, int], bool] = {}

        def get_m6(idx_v: int, side_v: int) -> bool:
            key = (side_v, idx_v)
            if key not in m6_cache:
                m6_cache[key] = r118.check_m6_d62(kser, idx_v, side_v)
            return m6_cache[key]

        atr = ch["atr_eff"]
        sp_label = "SmallTF_3m_15m" if is_small else "Design_30m_4d"

        for side in (1, -1):
            mf10, ms20, m35 = ch["ma"][10], ch["ma"][20], ch["ma"][35]
            full_pool = [
                j
                for j in range(max(45, first), n - 5)
                if np.isfinite(mf10[j])
                and np.isfinite(ms20[j])
                and np.isfinite(ms20[j - 1])
                and side * (mf10[j] - ms20[j]) > 0
                and side * (ms20[j] - ms20[j - 1]) > 0
            ]
            # Also build strong-fan environment pool (where MA20 > MA35 by >= 0.75 ATR and v35 >= 0.08 & v20 >= 0.055)
            env_pool = [
                j
                for j in full_pool
                if j >= 3
                and np.isfinite(m35[j])
                and np.isfinite(m35[j - 3])
                and np.isfinite(atr[j])
                and atr[j] > 0
                and (side * float(ms20[j] - m35[j]) / float(atr[j]) >= 0.75)
                and (side * float(m35[j] - m35[j - 3]) / (3.0 * float(atr[j])) >= 0.08)
                and (side * float(ms20[j] - ms20[j - 3]) / (3.0 * float(atr[j])) >= 0.055)
            ]
            if not env_pool:
                env_pool = full_pool

            def draw_from_pool(pool_list: List[int], stop_atr: float, risk_atr: float, pair: Tuple[int, int]) -> Optional[Dict[str, float]]:
                if not pool_list:
                    return None
                for _ in range(25):
                    rj = int(pool_list[int(rng.integers(0, len(pool_list)))])
                    a = float(atr[rj]) if np.isfinite(atr[rj]) and atr[rj] > 0 else None
                    if a is None:
                        continue
                    sd = max(stop_atr * a, tick)
                    if is_small and sd / tick < 12.0:
                        continue
                    rk = max(risk_atr * a, sd)
                    sim = r118.simulate_exits_v118(
                        ch, kser, dk_lazy, rj, n - 1, side, pair[0], pair[1], float(ch["c"][rj]) - side * sd, rk, cost
                    )
                    return {x: float(sim[x]["net_2t_r"]) for x in EXITS_EVAL}
                return None

            scans, masks = r118.build_unified_masks(ch, er15, side, max(38, first))
            sim_cache: Dict[Tuple[int, Tuple[int, int], float, float], Dict[str, Any]] = {}

            for ly in LAYERS:
                active = {x: -1 for x in EXITS_EVAL}
                for j in range(max(45, first), n - 2):
                    if all(j <= active[x] for x in EXITS_EVAL):
                        continue
                    m6_now = get_m6(j, side)
                    g = gate_layer(ly, j, side, ch, scans, masks, m6_now, tick)
                    if g is None:
                        continue
                    fp, w, sl_box, risk = g
                    atr_j = max(float(atr[j]), 1e-9)
                    stop_dist = max(abs(float(ch["c"][j]) - sl_box), tick)
                    if is_small and stop_dist / tick < 12.0:
                        continue

                    ckey = (j, fp, round(sl_box, 4), round(risk, 4))
                    if ckey not in sim_cache:
                        ex = r118.simulate_exits_v118(ch, kser, dk_lazy, j, n - 1, side, fp[0], fp[1], sl_box, risk, cost)
                        opp = r118.simulate_exits_v118(
                            ch, kser, dk_lazy, j, n - 1, -side, fp[0], fp[1], float(ch["c"][j]) + side * stop_dist, risk, cost
                        )
                        rs_base_draws = []
                        rs_env_draws = []
                        stop_atr_v = stop_dist / atr_j
                        risk_atr_v = risk / atr_j
                        for _ in range(K_RAND):
                            db = draw_from_pool(full_pool, stop_atr_v, risk_atr_v, fp)
                            if db is not None:
                                rs_base_draws.append(db)
                            de = draw_from_pool(env_pool, stop_atr_v, risk_atr_v, fp)
                            if de is not None:
                                rs_env_draws.append(de)
                        sim_cache[ckey] = {
                            "ex": ex,
                            "opp2": {x: float(opp[x]["net_2t_r"]) for x in EXITS_EVAL},
                            "all_r2": {x: float(ex[x]["net_2t_r"]) for x in EXITS_EVAL},
                            "all_r1": {x: float(ex[x]["net_1t_r"]) for x in EXITS_EVAL},
                            "stop_atr": stop_atr_v,
                            "rs_base": rs_base_draws,
                            "rs_env": rs_env_draws,
                        }
                    rec = sim_cache[ckey]

                    for x in EXITS_EVAL:
                        if j <= active[x]:
                            continue
                        active[x] = int(rec["ex"][x]["exit_idx"])
                        out_trades.append({
                            "layer": ly,
                            "exit": x,
                            "split": sp_label,
                            "root": root,
                            "tf": tf,
                            "side": side,
                            "j": int(j),
                            "t": int(times_c[j]),
                            "pair": f"{fp[0]}/{fp[1]}",
                            "w": float(w),
                            "r1": float(rec["all_r1"][x]),
                            "r2": float(rec["all_r2"][x]),
                            "opp2": float(rec["opp2"][x]),
                            "stop_atr": float(rec["stop_atr"]),
                            "rs_base": [float(d_rs[x]) for d_rs in rec["rs_base"]],
                            "rs_env": [float(d_rs[x]) for d_rs in rec["rs_env"]],
                        })

    print(f"[{root:10s}] Part 2 done in {time.time() - t0:.1f}s | rows={len(out_trades)}", flush=True)
    return root, out_trades


def compute_layer_stats(tr: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not tr:
        return {"n": 0}
    r1 = np.array([t["r1"] for t in tr], float)
    r2 = np.array([t["r2"] for t in tr], float)
    w = np.array([t["w"] for t in tr], float)
    wn = w / w.mean()
    rw2 = r2 * wn
    keys = [r118.week_key(t) for t in tr]

    dlt_w = (wn - 1.0) * r2
    se_w = r118.cluster_se(dlt_w, keys)
    z_w = round(float(dlt_w.mean() / se_w), 2) if se_w and se_w > 0 else 0.0

    k1 = max(1, int(round(0.01 * len(r2))))
    r2_trim = r2[np.argsort(r2)[:-k1]] if len(r2) > k1 else r2

    rs_b = np.array([np.mean(t["rs_base"]) if t["rs_base"] else np.nan for t in tr], float)
    ok_b = np.isfinite(rs_b)
    d_b_u = r2[ok_b] - rs_b[ok_b]
    keys_b = [k for k, o in zip(keys, ok_b) if o]
    se_b_u = r118.cluster_se(d_b_u, keys_b) if ok_b.sum() > 3 else float("nan")

    rs_e = np.array([np.mean(t["rs_env"]) if t["rs_env"] else np.nan for t in tr], float)
    ok_e = np.isfinite(rs_e)
    d_e_u = r2[ok_e] - rs_e[ok_e]
    keys_e = [k for k, o in zip(keys, ok_e) if o]
    se_e_u = r118.cluster_se(d_e_u, keys_e) if ok_e.sum() > 3 else float("nan")

    return {
        "n": len(tr),
        "wr_u": round(float(np.mean(r2 > 0)), 4),
        "mean_1t_u": round(float(r1.mean()), 4),
        "mean_2t_u": round(float(r2.mean()), 4),
        "sum_2t_u": round(float(r2.sum()), 1),
        "trim1_2t_u": round(float(r2_trim.mean()), 4),
        "mean_2t_w": round(float(rw2.mean()), 4),
        "weight_inc": round(float(dlt_w.mean()), 4),
        "weight_inc_z": z_w,
        "RS_base_mean": round(float(np.nanmean(rs_b)), 4) if ok_b.any() else 0.0,
        "z_RS_base_u": round(float(d_b_u.mean() / se_b_u), 2) if se_b_u and se_b_u > 0 else 0.0,
        "RS_env_mean": round(float(np.nanmean(rs_e)), 4) if ok_e.any() else 0.0,
        "z_RS_env_u": round(float(d_e_u.mean() / se_e_u), 2) if se_e_u and se_e_u > 0 else 0.0,
        "opp_2t_u": round(float(np.mean([t["opp2"] for t in tr])), 4),
    }


def main() -> None:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    all_symbols = tuple(sorted(cost_table.keys()))

    sample_check = verify_12_samples_layers(cost_table)
    print("=== 12 Positive Samples Recognition Across R1..R5 Layers ===")
    for ly, sc in sample_check.items():
        print(f"  {ly:28s}: {sc['count']:2d}/12 -> {sc['samples']}")
    assert sample_check["L4_Plus_R4_SlowMAAdvancing"]["count"] == 11, "L4 must preserve all 11/12 positive samples!"

    with Pool(8) as pool:
        res_workers = pool.map(worker_symbol_part2, all_symbols)

    all_trades: List[Dict[str, Any]] = []
    for _, tr_s in res_workers:
        all_trades.extend(tr_s)

    idx_map: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    for t in all_trades:
        idx_map[(t["layer"], t["exit"], t["split"])].append(t)

    rows_out: List[Dict[str, Any]] = []
    by_tf_out: Dict[str, Any] = {}

    print("\n=========================================================================================================================")
    print("=== RUN 118 PART 2: RE-SLOTTED R1..R5 ABLATION ACROSS ALL 15 SYMBOLS (1x Unweighted + RS_base + RS_env) ===")
    print("=========================================================================================================================")
    for sp in ("Design_30m_4d", "SmallTF_3m_15m"):
        tfs_group = ("30m", "60m", "120m", "240m", "1d", "2d", "4d") if sp == "Design_30m_4d" else ("3m", "5m", "10m", "15m")
        for x in EXITS_EVAL:
            for ly in LAYERS:
                tr_all = idx_map[(ly, x, sp)]
                if not tr_all:
                    continue
                st_all = compute_layer_stats(tr_all)
                st_held12 = compute_layer_stats([t for t in tr_all if t["root"] not in EXPLORE_3])
                st_unseen9 = compute_layer_stats([t for t in tr_all if t["root"] not in SCRATCH_6])

                tf_d = {}
                for tf_k in tfs_group:
                    sub_tf = [t for t in tr_all if t["tf"] == tf_k]
                    tf_d[tf_k] = compute_layer_stats(sub_tf) if sub_tf else {"n": 0, "mean_2t_u": 0.0, "RS_base_mean": 0.0, "z_RS_base_u": 0.0}
                by_tf_out[f"{sp}|{ly}|{x}"] = tf_d

                row = {
                    "split": sp,
                    "exit": x,
                    "layer": ly,
                    "samples_hit": sample_check[ly]["count"],
                    "All15": st_all,
                    "Held12": st_held12,
                    "PureUnseen9": st_unseen9,
                }
                rows_out.append(row)
                print(
                    f"{sp:14s} | {x:20s} | {ly:28s} ({sample_check[ly]['count']:2d}/12) | n={st_all['n']:5d} | wr={st_all['wr_u']*100:4.1f}% | "
                    f"2t_u={st_all['mean_2t_u']:+.4f}R ({st_all['sum_2t_u']:+6.1f}R, trim1={st_all['trim1_2t_u']:+.4f}R) | "
                    f"RS_b={st_all['RS_base_mean']:+.4f}R (z_b={st_all['z_RS_base_u']:+5.2f}) | RS_e={st_all['RS_env_mean']:+.4f}R (z_e={st_all['z_RS_env_u']:+5.2f}) | "
                    f"Held12={st_held12['mean_2t_u']:+.4f}R (z_b={st_held12['z_RS_base_u']:+5.2f}) | "
                    f"Unseen9={st_unseen9['mean_2t_u']:+.4f}R (z_b={st_unseen9['z_RS_base_u']:+5.2f})"
                )

    elapsed = round(time.time() - t0, 2)
    out_p = OUT / "results_run118_part2_r1_r5.json"
    out_p.write_text(
        json.dumps(
            {
                "elapsed_sec": elapsed,
                "val_look_count": 0,
                "sample_12_layers": sample_check,
                "rows": rows_out,
                "by_tf": by_tf_out,
            },
            indent=2,
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    print(f"=== Saved {out_p.name} in {elapsed}s ===")


if __name__ == "__main__":
    main()
