#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 119 (Claude) — independent re-verification of antigravity Run 118 Part 1 & Part 2.
Read-only: imports the ORIGINAL Run 118 modules from the Run 118 folder; writes only into this folder.
Val_Pre2025 stays locked (same load_tf / first-index rule as Run 118).

modes:
  samples : 12-sample check on the unified pipeline, with and without the small-TF >=12 tick rule that the backtest applies
  trunc   : truncation test of gate_unified (U1/U2/U3) and gate_layer (L0..L5) + R1..R5 flags
  market  : re-run Run 118 Part 2 worker (identical trades & RS_base/RS_env), then add
            RS_match (same carrier pair; pool = trend pool ∩ the layer's *environment* conditions R2/R3/vs_j),
            and re-simulate L0 X0-slot entries for holding time / end-of-data reliance of PureNoClock.
"""
from __future__ import annotations

import json
import pickle
import re
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research").resolve()
R118 = ROOT / "e08_backtest/runs/2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore"
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(R118))
import run118_part2_r1_r4_ablation as p2  # noqa: E402
r118 = p2.r118
assert Path(r118.__file__).resolve().parent == R118 and Path(p2.__file__).resolve().parent == R118
import frozen_datasets  # noqa: E402

H25 = p2.H25_FIVE_PAIRS
NEXT = p2.NEXT_SLOW_MA
LAYERS = p2.LAYERS
EXITS = p2.EXITS_EVAL
K_RAND = 12
SAMPLE_SYMS = {"CZCE.SH", "SHFE.br", "DCE.p", "SHFE.ni", "CZCE.SA", "INE.sc", "CFFEX.IM", "GFEX.lc", "DCE.lh"}


# ----------------------------------------------------------------------------- samples
def load_sample(sid, cost_table):
    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    d = json.loads((base / f"{sid}.json").read_text())
    cid = d.get("contract_id", "")
    s_clean = cid.split(":")[-1].split("@")[-1]
    ex, sym_part = s_clean.split(".")
    root = f"{ex}.{re.match(r'^[A-Za-z]+', sym_part).group(0)}"
    tf = d.get("timeframe", "")
    ds = frozen_datasets.read_dataset_file(ROOT, ROOT / d["snapshot_path"], ROOT / "strategy-research-v2")
    raw = [b for b in ds["bars"] if b.get("is_complete", True)]
    pad_n = 30 if len(raw) < 90 else 0
    bars = [dict(time=int(raw[0]["time"]) - (pad_n - k) * 86400, open=float(raw[0]["open"]), high=float(raw[0]["high"]),
                 low=float(raw[0]["low"]), close=float(raw[0]["close"]), gap_before=False, source_time=f"PAD_{k}") for k in range(pad_n)]
    bars += [dict(time=int(b["time"]), open=float(b["open"]), high=float(b["high"]), low=float(b["low"]), close=float(b["close"]),
                  gap_before=bool(b.get("gap_before", False)), source_time="") for b in raw]
    segs = d.get("ma_segments") or []
    w0 = min(s["start_time"] for s in segs)
    pje = [s.get("pre_judgment_end_time") for s in segs if s.get("pre_judgment_end_time")]
    mjt = d.get("main_judgment_time") or (max(pje) if pje else None)
    pb_ends = [s["end_time"] for s in segs if s.get("semantic_role") == "pullback_end_evidence"]
    tc_segs = [s for s in segs if s.get("semantic_role") == "trend_context"]
    seg0 = tc_segs[0] if tc_segs else segs[0]
    pts0 = seg0.get("research_points") or seg0.get("display_points")
    side = 1 if pts0[-1]["value"] > pts0[0]["value"] else -1
    ser = r118.r115.r87.build_series(bars, r118.ALL_MAS)
    ch = r118.prepare_chart_arrays(bars)
    for pm in (3, 60):
        if pm not in ch["ma"]:
            ch["ma"][pm] = np.array([x if x is not None else np.nan for x in ser["prep"]["M"][pm]], dtype=float)
    kser = r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    er15 = r118.r116.compute_er15(ch["c"])
    times = [b["time"] for b in bars]
    t2j = {int(t): i for i, t in enumerate(times)}
    j_w0 = next((i for i, t in enumerate(times) if t >= w0), pad_n)
    j_mjt = t2j.get(int(mjt)) if mjt else (t2j.get(int(min(pb_ends))) if pb_ends else j_w0)
    min_j = max(38, j_w0 - 5)
    lo = max(38, (j_mjt - 1) if mjt else (j_mjt - 5))
    hi = min(len(bars) - 2, (j_mjt + 3) if mjt else (j_mjt + 2))
    order = sorted(range(lo, hi + 1), key=lambda x: (0 if x >= j_mjt else 1, abs(x - j_mjt)))
    cost = cost_table.get(root, {"tick": 1.0, "pure_1t_price": 1.0, "pure_2t_price": 2.0})
    return dict(sid=sid, root=root, tf=tf, side=side, ch=ch, kser=kser, er15=er15, min_j=min_j, order=order, j_mjt=j_mjt, cost=cost)


def samples_mode():
    cost_table = r118.r115.load_cost_table()
    out = []
    gates = [("U1_Balanced_S1", "u"), ("U2_AllSwing_S1", "u"), ("U3_TightStop_PulseTrack", "u")] + [(ly, "l") for ly in LAYERS]
    for sid in r118.r116.SAMPLE_12_IDS:
        s = load_sample(sid, cost_table)
        ch, side, tick = s["ch"], s["side"], s["cost"]["tick"]
        is_small = s["tf"] in r118.r116.SMALL_TFS
        scans, masks = r118.build_unified_masks(ch, s["er15"], side, s["min_j"])
        rec = dict(sample=f"STR-V2-0012/{sid}", root=s["root"], tf=s["tf"], is_small=is_small)
        for gname, kind in gates:
            hit_raw, hit_tick = None, None
            for j in s["order"]:
                m6 = r118.check_m6_d62(s["kser"], j, side)
                g = r118.gate_unified(gname, j, side, ch, scans, masks, m6, tick) if kind == "u" else p2.gate_layer(gname, j, side, ch, scans, masks, m6, tick)
                if g is None:
                    continue
                fp, w, sl, risk = g
                sd = max(abs(float(ch["c"][j]) - sl), tick)
                info = dict(off=int(j - s["j_mjt"]), pair=f"{fp[0]}/{fp[1]}", stop_ticks=round(sd / tick, 1), stop_atr=round(sd / float(ch["atr_eff"][j]), 2))
                if hit_raw is None:
                    hit_raw = info
                if not (is_small and sd / tick < 12.0):
                    hit_tick = info
                    break
            rec[gname] = dict(raw=hit_raw, with_12tick=hit_tick)
        out.append(rec)
        print(rec["sample"], rec["tf"], {g: (rec[g]["raw"] is not None, rec[g]["with_12tick"] is not None) for g, _ in gates}, flush=True)
    summ = {g: dict(raw=sum(1 for r in out if r[g]["raw"]), with_12tick=sum(1 for r in out if r[g]["with_12tick"])) for g, _ in gates}
    return dict(summary=summ, rows=out)


# ----------------------------------------------------------------------------- truncation
def trunc_mode():
    cost_table = r118.r115.load_cost_table()
    series = [("CZCE.SH", "5m"), ("DCE.p", "30m"), ("CZCE.SA", "240m"), ("SHFE.sn", "15m"), ("GFEX.lc", "1d"), ("DCE.jm", "3m")]
    rng = np.random.default_rng(119)
    res = dict(points=0, diffs=0, flag_points=0, flag_diffs=0, details=[])
    for root, tf in series:
        cost = cost_table[root]
        d = r118.load_tf(root, tf, cost)
        if d is None:
            continue
        ser = r118.r115.r87.load_series(f"tianqin:KQ.i@{root}", tf, r118.ALL_MAS)
        close_off = r118.TF_CLOSE_OFFSET[tf]
        bars = [b for b, t in zip(ser["prep"]["_bars"], ser["times"]) if (int(t) + close_off) <= r118.r116.CUTOFF_TS]
        ch, kser, er15, n, first = d["ch"], d["kser"], d["er15"], d["n"], d["first"]
        for side in (1, -1):
            scans, masks = r118.build_unified_masks(ch, er15, side, max(38, first))
            cuts = sorted(int(x) for x in rng.choice(np.arange(first + 80, n - 1), size=10, replace=False))
            for T in cuts:
                bt = bars[: T + 1]
                ch_t = r118.prepare_chart_arrays(bt)
                kser_t = r118.kbar_frozen.prepare_kbar_series(ch_t["o"], ch_t["h"], ch_t["l"], ch_t["c"])
                kser_t["M"] = dict(ch_t["ma"])
                er_t = r118.r116.compute_er15(ch_t["c"])
                scans_t, masks_t = r118.build_unified_masks(ch_t, er_t, side, max(38, first))
                for j in range(max(first, T - 40), T + 1):
                    m6a, m6b = r118.check_m6_d62(kser, j, side), r118.check_m6_d62(kser_t, j, side)
                    for gname in ("U1_Balanced_S1", "U2_AllSwing_S1", "U3_TightStop_PulseTrack") + LAYERS:
                        if gname.startswith("U"):
                            a = r118.gate_unified(gname, j, side, ch, scans, masks, m6a, cost["tick"])
                            b = r118.gate_unified(gname, j, side, ch_t, scans_t, masks_t, m6b, cost["tick"])
                        else:
                            a = p2.gate_layer(gname, j, side, ch, scans, masks, m6a, cost["tick"])
                            b = p2.gate_layer(gname, j, side, ch_t, scans_t, masks_t, m6b, cost["tick"])
                        res["points"] += 1
                        same = (a is None and b is None) or (a is not None and b is not None and a[0] == b[0] and a[1] == b[1] and abs(a[2] - b[2]) < 1e-9 and abs(a[3] - b[3]) < 1e-9)
                        if not same:
                            res["diffs"] += 1
                            res["details"].append(f"{root} {tf} side={side} T={T} j={j} {gname} full={a} trunc={b}")
                    for p in H25:
                        if scans[p]["pk_idx"][j] >= 0:
                            fa = p2.check_r1_to_r5_at_bar(ch, scans, p, side, j, m6a)
                            fb = p2.check_r1_to_r5_at_bar(ch_t, scans_t, p, side, j, m6b) if scans_t[p]["pk_idx"][j] >= 0 else None
                            res["flag_points"] += 1
                            if fa != fb:
                                res["flag_diffs"] += 1
                                res["details"].append(f"flags {root} {tf} side={side} T={T} j={j} {p} {fa} {fb}")
        print(f"trunc {root} {tf}: gate {res['diffs']}/{res['points']}  flags {res['flag_diffs']}/{res['flag_points']}", flush=True)
    res["details"] = res["details"][:50]
    return res


# ----------------------------------------------------------------------------- market
def env_arrays(ch, side, pair):
    f_p, s_p = pair
    atr = np.maximum(ch["atr_eff"], 1e-9)
    c, mf, ms = ch["c"], ch["ma"][f_p], ch["ma"][s_p]
    m_next = ch["ma"].get(NEXT.get(s_p, 60), ch["ma"][60])
    n = len(c)
    r2 = side * (c - mf) > 0
    gap = side * (ms - m_next) / atr
    vn = np.full(n, np.nan)
    vn[3:] = side * (m_next[3:] - m_next[:-3]) / (3 * atr[3:])
    vsj = np.full(n, np.nan)
    vsj[3:] = side * (ms[3:] - ms[:-3]) / (3 * atr[3:])
    with np.errstate(invalid="ignore"):
        r3 = np.nan_to_num(gap) >= 0.75
        r3 &= np.nan_to_num(vn) >= 0.08
        r4j = np.nan_to_num(vsj) >= 0.055
    return r2, r3, r4j


LEVEL_OF = {"L0_Base_U2": 0, "L1_Plus_R1_M6OrBulge10": 0, "L2_Plus_R2_CloseAboveFastMA": 1,
            "L3_Plus_R3_NextSlowFan": 2, "L4_Plus_R4_SlowMAAdvancing": 3, "L5_Plus_R5_RetraceLe76": 3}


def market_worker(root):
    t0 = time.time()
    _, trades = p2.worker_symbol_part2(root)  # identical to Run 118 (same seeds)
    cost_table = r118.r115.load_cost_table()
    cost = cost_table[root]
    tick = cost["tick"]
    rng = np.random.default_rng(20261119 + 7 * sum(ord(c_) * (i + 1) for i, c_ in enumerate(root)))
    by = defaultdict(list)
    for t in trades:
        by[(t["tf"], t["side"])].append(t)
    hold = []
    for tf in r118.ALL_TFS:
        if not any(k[0] == tf for k in by):
            continue
        d = r118.load_tf(root, tf, cost)
        ch, kser, n, first, is_small = d["ch"], d["kser"], d["n"], d["first"], d["is_small"]
        atr = ch["atr_eff"]
        dk = {}
        for side in (1, -1):
            tl = by.get((tf, side), [])
            if not tl:
                continue
            mf10, ms20 = ch["ma"][10], ch["ma"][20]
            full = np.zeros(n, bool)
            for j in range(max(45, first), n - 5):
                if np.isfinite(mf10[j]) and np.isfinite(ms20[j]) and np.isfinite(ms20[j - 1]) and side * (mf10[j] - ms20[j]) > 0 and side * (ms20[j] - ms20[j - 1]) > 0:
                    full[j] = True
            envc = {}
            cache = {}
            for t in tl:
                lv = LEVEL_OF[t["layer"]]
                pair = tuple(int(x) for x in t["pair"].split("/"))
                if lv == 0:
                    t["rs_match"] = t["rs_base"]
                    continue
                if pair not in envc:
                    envc[pair] = env_arrays(ch, side, pair)
                r2, r3, r4j = envc[pair]
                key = (lv, t["j"], pair)
                if key not in cache:
                    m = full.copy()
                    m &= r2
                    if lv >= 2:
                        m &= r3
                    if lv >= 3:
                        m &= r4j
                    pool = np.flatnonzero(m)
                    draws = []
                    if len(pool):
                        stop_atr = t["stop_atr"]
                        risk_atr = max(stop_atr, 0.5)
                        for _ in range(K_RAND):
                            for _try in range(25):
                                rj = int(pool[int(rng.integers(0, len(pool)))])
                                a = float(atr[rj])
                                if not (np.isfinite(a) and a > 0):
                                    continue
                                sd = max(stop_atr * a, tick)
                                if is_small and sd / tick < 12.0:
                                    continue
                                rk = max(risk_atr * a, sd)
                                sim = r118.simulate_exits_v118(ch, kser, dk, rj, n - 1, side, pair[0], pair[1], float(ch["c"][rj]) - side * sd, rk, cost)
                                draws.append({x: float(sim[x]["net_2t_r"]) for x in EXITS})
                                break
                    cache[key] = (draws, int(len(pool)))
                draws, psz = cache[key]
                t["rs_match"] = [dr[t["exit"]] for dr in draws]
                t["match_pool"] = psz
            # holding-time check on L0 (=U2) X0-slot entries: X0 vs PureNoClock on the same entry
            for t in tl:
                if t["layer"] != "L0_Base_U2" or t["exit"] != "X0_Clock48_XCH3":
                    continue
                j = t["j"]
                pair = tuple(int(x) for x in t["pair"].split("/"))
                a = max(float(atr[j]), 1e-9)
                sd = t["stop_atr"] * a
                sim = r118.simulate_exits_v118(ch, kser, dk, j, n - 1, side, pair[0], pair[1], float(ch["c"][j]) - side * sd, max(sd, 0.5 * a), cost)
                hold.append(dict(root=root, tf=tf, split=t["split"], side=side, j=j, t=t["t"],
                                 x0_r2=sim["X0_Clock48_XCH3"]["net_2t_r"], nc_r2=sim["DX_PureNoClock_XCH3"]["net_2t_r"],
                                 x0_bars=sim["X0_Clock48_XCH3"]["bars_held"], nc_bars=sim["DX_PureNoClock_XCH3"]["bars_held"],
                                 x0_reason=sim["X0_Clock48_XCH3"]["exit_reason"], nc_reason=sim["DX_PureNoClock_XCH3"]["exit_reason"],
                                 check_r2=abs(sim["X0_Clock48_XCH3"]["net_2t_r"] - t["r2"]) < 1e-6))
    print(f"[{root}] {time.time() - t0:.1f}s rows={len(trades)} hold={len(hold)}", flush=True)
    return root, trades, hold


def market_mode():
    roots = sorted(r118.r115.load_cost_table().keys())
    with Pool(7) as pool:
        res = pool.map(market_worker, roots)
    trades = [t for _, tl, _ in res for t in tl]
    hold = [h for _, _, hl in res for h in hl]
    with open(OUT / "trades_run119.pkl", "wb") as f:
        pickle.dump(dict(trades=trades, hold=hold, roots=roots), f)
    print("saved", len(trades), len(hold))


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "market":
        market_mode()
    else:
        r = samples_mode() if mode == "samples" else trunc_mode()
        (OUT / f"results_run119_{mode}.json").write_text(json.dumps(r, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
