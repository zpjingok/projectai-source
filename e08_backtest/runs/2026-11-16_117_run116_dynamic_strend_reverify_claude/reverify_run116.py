#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 117 (Claude) — independent re-verification of antigravity Run 116.
Read-only: imports Run 116 / 115 / 102 / 99 / 93 functions, never writes outside this folder.
Val_Pre2025 stays locked: for 30m~4d only bars with close time >= 2025-01-01 may be entry bars
(same rule as Run 116 Part 4); small TFs use all history (same as Run 115/116).

Stage A (workers, one per symbol): build candidate entries for variants
    E0 (H25 base), S0 (Step0 = j/j-1 M6), S1 (Step1 = M6 now only), S2 (Step2 = E3b_Step2), E4 (E4_Step2)
  simulate X0 / DynTrend / Pulse on each candidate (Run 116 simulate_adaptive_exits),
  attach random draws:
    RO  = Run 116 style: 50-point strided pool, 1.0 ATR stop, pair (10,20)
    RS  = same-denominator: full gated pool, stop = same ATR multiple as the trade, risk floor same,
          same carrier pair, same small-TF >=12 tick rule.
Stage B: slot (non-overlap) filtering per variant x exit exactly as Run 116 Part 4, then statistics.
"""
from __future__ import annotations

import json
import math
import pickle
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research").resolve()
R116 = ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(R116))

import run116_adaptive_dualtrack_fast as r116  # noqa: E402  (also inserts R93/R99/R102/R115 paths)
import run115_d61_backtest_engine_v2 as r115  # noqa: E402
import s_kbar_recognizers_v2_final_frozen as kbar_frozen  # noqa: E402
from s_background_scorer_v2_frozen import BG_MAS  # noqa: E402
from s_curve_detector_v2_1_h25 import (  # noqa: E402
    H25_FIVE_PAIRS,
    compute_h25_cluster_stop,
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)
from s_m6_goodk_v22_no_step5_6 import check_m6_multi_entry_k, check_m6_single_entry_k  # noqa: E402

ALL_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d")
EXPLORE_3 = {"CZCE.SH", "DCE.p", "CZCE.SA"}
VARIANTS = ("E0", "S0", "S1", "S2", "E4")
EXITS = ("X0_Clock48_XCH3", "DX_DynTrend_NoClock", "DX_Track1_PulsePocket")
K_RAND = 12
ALL_MAS = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}


def load_tf(root, tf, cost_info):
    cid = f"tianqin:KQ.i@{root}"
    ser = r115.r87.load_series(cid, tf, ALL_MAS)
    if ser is None:
        return None
    bars_raw = ser["prep"]["_bars"]
    close_off = r116.TF_CLOSE_OFFSET[tf]
    bars_cut = [b for b, t in zip(bars_raw, ser["times"]) if (int(t) + close_off) <= r116.CUTOFF_TS]
    if len(bars_cut) < 80:
        return None
    ser_cut = r115.r87.build_series(bars_cut, ALL_MAS)
    n = ser_cut["n"]
    times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)
    is_small = tf in r116.SMALL_TFS
    if is_small:
        first = 45
    else:
        idx = np.where(times_c >= r116.SPLIT_2025_TS)[0]
        if len(idx) == 0:
            return None
        first = int(idx[0])
    ch = prepare_chart_arrays(bars_cut)
    for pm in (3, 60):
        if pm not in ch["ma"]:
            ch["ma"][pm] = np.array([x if x is not None else np.nan for x in ser_cut["prep"]["M"][pm]], dtype=float)
    kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    er15 = r116.compute_er15(ch["c"])
    return dict(ch=ch, kser=kser, er15=er15, n=n, first=first, is_small=is_small, times_c=times_c,
                bars_cut=bars_cut, cost=cost_info)


def gate(variant, j, side, ch, masks, scans_e0, scans_dt, m6):
    """Return (fired_pair, weight, scan_ref) or None — replicates Run 116 Part 3/4 logic."""
    atr_j = max(float(ch["atr_eff"][j]), 1e-9)
    rng_atr = float(ch["h"][j] - ch["l"][j]) / atr_j
    d10 = abs(float(ch["c"][j] - ch["ma"][10][j])) / atr_j
    body = side * float(ch["c"][j] - ch["o"][j]) / atr_j
    ms, msh, ml, me0 = masks["strong"][j], masks["shallow"][j], masks["light"][j], masks["e0"][j]
    first_fire = lambda key: next(p for p in H25_FIVE_PAIRS if scans_dt[p][key][j])  # noqa: E731
    if variant == "E0":
        if not me0:
            return None
        return next(p for p in H25_FIVE_PAIRS if scans_e0[p]["fire"][j]), 1.0, "e0"
    if variant in ("S0", "S1", "S2"):
        if not (ms or msh):
            return None
        has = (m6(j) or m6(j - 1)) if variant == "S0" else m6(j)
        ncm = has and rng_atr <= 2.0 and d10 <= 1.6
        if variant == "S2" and not (body >= 0.20 or ncm):
            return None
        if ms:
            return first_fire("fire_strong"), (2.0 if ncm else 1.0), "dt"
        if not ncm:
            return None
        return first_fire("fire_shallow"), 1.0, "dt"
    if variant == "E4":
        if not (ms or msh or ml):
            return None
        ncm = m6(j) and rng_atr <= 2.0 and d10 <= 1.6
        if not (body >= 0.20 or ncm):
            return None
        if ms:
            return first_fire("fire_strong"), (2.0 if ncm else 1.0), "dt"
        if msh:
            if not ncm:
                return None
            return first_fire("fire_shallow"), 1.0, "dt"
        m20, m35 = float(ch["ma"][20][j]), float(ch["ma"][35][j])
        outer = np.isfinite(m20) and np.isfinite(m35) and side * (m20 - m35) > 0
        if not (ncm and outer):
            return None
        return first_fire("fire_light"), 1.0, "dt"
    raise ValueError(variant)


def r2_of(sim):
    return {x: float(sim[x]["net_2t_r"]) for x in EXITS}


def worker(root):
    t0 = time.time()
    cost_table = r115.load_cost_table()
    cost = cost_table[root]
    tick = cost["tick"]
    rng = np.random.default_rng(20261117 + sum(ord(ch_) * (i + 1) for i, ch_ in enumerate(root)))
    out_trades = []
    meta = {}
    for tf in ALL_TFS:
        d = load_tf(root, tf, cost)
        if d is None:
            continue
        ch, kser, er15, n, first, is_small = d["ch"], d["kser"], d["er15"], d["n"], d["first"], d["is_small"]
        dk_lazy = {}
        m6c = {}

        def m6(idx, side_v):
            if idx < 35:
                return False
            k = (side_v, idx)
            if k not in m6c:
                m6c[k] = bool(check_m6_single_entry_k(kser, idx, side_v)["passed"]) or bool(
                    check_m6_multi_entry_k(kser, idx, side_v, box_len=4)["passed"])
            return m6c[k]

        atr = ch["atr_eff"]
        for side in (1, -1):
            # pools
            mf10, ms20 = ch["ma"][10], ch["ma"][20]
            full_pool = [j for j in range(max(45, first), n - 5)
                         if np.isfinite(mf10[j]) and np.isfinite(ms20[j]) and np.isfinite(ms20[j - 1])
                         and side * (mf10[j] - ms20[j]) > 0 and side * (ms20[j] - ms20[j - 1]) > 0]
            ro_pool = list(full_pool)
            if len(ro_pool) > 50:
                stride = max(1, len(ro_pool) // 50)
                ro_pool = ro_pool[::stride][:50]
            meta[(tf, side)] = dict(full_pool=len(full_pool), ro_pool=len(ro_pool))

            ro_cache = {}

            def rand_ro(rj):
                if rj not in ro_cache:
                    a = float(atr[rj]) if np.isfinite(atr[rj]) and atr[rj] > 0 else 1.0
                    sim = r116.simulate_adaptive_exits(ch, kser, dk_lazy, rj, n - 1, side, 10, 20,
                                                       float(ch["c"][rj]) - side * a, a, cost, True, is_small)
                    ro_cache[rj] = r2_of(sim)
                return ro_cache[rj]

            def rand_rs(stop_atr, risk_atr, pair):
                for _ in range(30):
                    rj = int(full_pool[int(rng.integers(0, len(full_pool)))])
                    a = float(atr[rj]) if np.isfinite(atr[rj]) and atr[rj] > 0 else None
                    if a is None:
                        continue
                    sd = max(stop_atr * a, tick)
                    if is_small and sd / tick < 12.0:
                        continue
                    rk = max(risk_atr * a, sd)
                    sim = r116.simulate_adaptive_exits(ch, kser, dk_lazy, rj, n - 1, side, pair[0], pair[1],
                                                       float(ch["c"][rj]) - side * sd, rk, cost, True, is_small)
                    return r2_of(sim)
                return None

            scans_e0 = {p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f") for p in H25_FIVE_PAIRS}
            scans_dt = {p: r116.scan_pair_dual_tier(ch, p[0], p[1], side, er15, min_j=first) for p in H25_FIVE_PAIRS}
            masks = {
                "e0": select_shallowest_uncrossed_fires(scans_e0, H25_FIVE_PAIRS),
                "strong": select_shallowest_uncrossed_fires({p: {**scans_dt[p], "fire": scans_dt[p]["fire_strong"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS),
                "shallow": select_shallowest_uncrossed_fires({p: {**scans_dt[p], "fire": scans_dt[p]["fire_shallow"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS),
                "light": select_shallowest_uncrossed_fires({p: {**scans_dt[p], "fire": scans_dt[p]["fire_light"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS),
            }
            sim_cache = {}
            m6s = lambda idx: m6(idx, side)  # noqa: E731
            for var in VARIANTS:
                active = {x: -1 for x in EXITS}
                for j in range(max(45, first), n - 2):
                    if all(j <= active[x] for x in EXITS):
                        continue
                    g = gate(var, j, side, ch, masks, scans_e0, scans_dt, m6s)
                    if g is None:
                        continue
                    fp, w, sref = g
                    scan_ref = scans_e0 if sref == "e0" else scans_dt
                    atr_j = max(float(atr[j]), 1e-9)
                    pk_i = int(scan_ref[fp]["pk_idx"][j])
                    st = compute_h25_cluster_stop(ch, fp[0], fp[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                    sl_box = float(st["sl_box_price"])
                    sd = max(abs(float(ch["c"][j]) - sl_box), tick)
                    if var != "E0" and sd > 2.8 * atr_j:
                        cd = max(abs(float(ch["c"][j]) - float(st["sl_cluster_price"])), tick)
                        if cd <= 2.8 * atr_j:
                            sd = cd
                            sl_box = float(ch["c"][j]) - side * sd
                        else:
                            continue
                    if is_small and sd / tick < 12.0:
                        continue
                    risk = max(sd, 0.5 * atr_j)
                    key = (j, fp, round(sl_box, 4), round(risk, 4))
                    if key not in sim_cache:
                        ex = r116.simulate_adaptive_exits(ch, kser, dk_lazy, j, n - 1, side, fp[0], fp[1], sl_box, risk, cost, True, is_small)
                        opp = r116.simulate_adaptive_exits(ch, kser, dk_lazy, j, n - 1, -side, fp[0], fp[1],
                                                           float(ch["c"][j]) + side * sd, risk, cost, True, is_small)
                        rec = dict(ex={x: {k: ex[x][k] for k in ("exit_idx", "net_1t_r", "net_2t_r", "gross_r", "exit_reason", "mfe_r", "bars_held")} for x in EXITS},
                                   opp=r2_of(opp), stop_atr=sd / atr_j, risk_atr=risk / atr_j,
                                   tgt_r=min(1.8 * risk, 2.0 * atr_j) / risk)
                        rec["ro"], rec["rs"] = [], []
                        sim_cache[key] = rec
                    rec = sim_cache[key]
                    # random draws are attached lazily for every non-E0 variant (cache is shared with E0)
                    if var != "E0" and not rec["ro"] and full_pool:
                        for _ in range(K_RAND):
                            rec["ro"].append(rand_ro(int(ro_pool[int(rng.integers(0, len(ro_pool)))])))
                            v = rand_rs(rec["stop_atr"], rec["risk_atr"], fp)
                            if v is not None:
                                rec["rs"].append(v)
                    for x in EXITS:
                        if j <= active[x]:
                            continue
                        active[x] = int(rec["ex"][x]["exit_idx"])
                        out_trades.append(dict(
                            var=var, exit=x, root=root, tf=tf, side=side, j=int(j), t=int(d["times_c"][j]),
                            split=("Small" if is_small else "Design"), pair=f"{fp[0]}/{fp[1]}", w=w,
                            stop_atr=rec["stop_atr"], risk_atr=rec["risk_atr"], tgt_r=rec["tgt_r"],
                            r2=float(rec["ex"][x]["net_2t_r"]), r1=float(rec["ex"][x]["net_1t_r"]),
                            reason=rec["ex"][x]["exit_reason"], bars=int(rec["ex"][x]["bars_held"]),
                            all_r2={xx: float(rec["ex"][xx]["net_2t_r"]) for xx in EXITS},
                            opp2=rec["opp"][x],
                            ro=[r[x] for r in rec["ro"]], rs=[r[x] for r in rec["rs"]],
                            rs_all=[[r[xx] for xx in EXITS] for r in rec["rs"]],
                        ))
    print(f"[{root}] done {time.time() - t0:.1f}s trades={len(out_trades)}", flush=True)
    return root, out_trades, {f"{k[0]}|{k[1]}": v for k, v in meta.items()}


def main():
    t0 = time.time()
    roots = sorted(r115.load_cost_table().keys())
    with Pool(7) as pool:
        res = pool.map(worker, roots)
    trades = [t for _, tl, _ in res for t in tl]
    meta = {r: m for r, _, m in res}
    with open(OUT / "trades_run117.pkl", "wb") as f:
        pickle.dump(dict(trades=trades, meta=meta, roots=roots), f)
    print(f"saved {len(trades)} trade rows in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
