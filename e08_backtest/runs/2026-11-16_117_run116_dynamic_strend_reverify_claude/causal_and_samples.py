#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 117 (Claude) — causality truncation test + 12-sample recognition under scan_pair_dual_tier.
Read-only use of Run 116 functions.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import numpy as np

OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(OUT))
import reverify_run116 as rv  # noqa: E402
from reverify_run116 import (  # noqa: E402
    H25_FIVE_PAIRS, ROOT, check_m6_multi_entry_k, check_m6_single_entry_k, compute_h25_cluster_stop,
    kbar_frozen, prepare_chart_arrays, r115, r116, select_shallowest_uncrossed_fires,
)
import run116_dynamic_strend_explore as r116_p1  # noqa: E402
import frozen_datasets  # noqa: E402


def build_from_bars(bars, first):
    ch = prepare_chart_arrays(bars)
    kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    er15 = r116.compute_er15(ch["c"])
    return ch, kser, er15


def scans_masks(ch, er15, side, first):
    sd = {p: r116.scan_pair_dual_tier(ch, p[0], p[1], side, er15, min_j=first) for p in H25_FIVE_PAIRS}
    m = {k: select_shallowest_uncrossed_fires({p: {**sd[p], "fire": sd[p]["fire_" + k]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS)
         for k in ("strong", "shallow", "light")}
    return sd, m


def m6f(kser, idx, side):
    if idx < 35:
        return False
    return bool(check_m6_single_entry_k(kser, idx, side)["passed"]) or bool(check_m6_multi_entry_k(kser, idx, side, box_len=4)["passed"])


def truncation_test():
    cost_table = r115.load_cost_table()
    series = [("CZCE.SH", "30m"), ("DCE.p", "5m"), ("SHFE.rb", "15m"), ("CZCE.SA", "1d"), ("DCE.i", "60m"), ("SHFE.ni", "3m")]
    series = [(r, t) for r, t in series if r in cost_table]
    rng = np.random.default_rng(117)
    res = dict(scan_points=0, scan_diff=0, m6_points=0, m6_diff=0, exit_checks=0, exit_diff=0, details=[])
    for root, tf in series:
        d = rv.load_tf(root, tf, cost_table[root])
        if d is None:
            continue
        bars, first, n = d["bars_cut"], d["first"], d["n"]
        ch, kser = d["ch"], d["kser"]
        for side in (1, -1):
            sd_full, m_full = scans_masks(ch, d["er15"], side, first)
            cuts = sorted(rng.choice(np.arange(first + 60, n - 1), size=min(12, max(1, n - first - 61)), replace=False))
            for T in cuts:
                T = int(T)
                ch_t, kser_t, er_t = build_from_bars(bars[: T + 1], first)
                sd_t, m_t = scans_masks(ch_t, er_t, side, first)
                lo = max(first, T - 80)
                for p in H25_FIVE_PAIRS:
                    for key in ("fire_strong", "fire_shallow", "fire_light", "pk_idx", "tr_idx"):
                        a, b = sd_full[p][key][lo: T + 1], sd_t[p][key][lo: T + 1]
                        res["scan_points"] += len(a)
                        nd = int(np.sum(a != b))
                        res["scan_diff"] += nd
                        if nd:
                            res["details"].append(f"scan {root} {tf} side={side} T={T} pair={p} {key} diff={nd}")
                for k in m_full:
                    nd = int(np.sum(m_full[k][lo: T + 1] != m_t[k][lo: T + 1]))
                    res["scan_points"] += T + 1 - lo
                    res["scan_diff"] += nd
                    if nd:
                        res["details"].append(f"mask {root} {tf} side={side} T={T} {k} diff={nd}")
                for idx in (T, T - 1, T - 2):
                    res["m6_points"] += 1
                    if m6f(kser, idx, side) != m6f(kser_t, idx, side):
                        res["m6_diff"] += 1
                        res["details"].append(f"m6 {root} {tf} side={side} idx={idx} T={T}")
            # exits: take up to 25 strong/light fire bars on full series
            fires = [j for j in range(first, n - 3) if m_full["strong"][j] or m_full["light"][j]]
            if len(fires) > 25:
                fires = list(rng.choice(fires, 25, replace=False))
            for j in fires:
                j = int(j)
                fp = next(p for p in H25_FIVE_PAIRS if sd_full[p]["fire_strong"][j] or sd_full[p]["fire_light"][j])
                atr_j = float(ch["atr_eff"][j])
                st = compute_h25_cluster_stop(ch, fp[0], fp[1], side, max(0, int(sd_full[fp]["pk_idx"][j])), j)
                sl = float(st["sl_box_price"])
                risk = max(abs(float(ch["c"][j]) - sl), 0.5 * atr_j)
                full = r116.simulate_adaptive_exits(ch, kser, {}, j, n - 1, side, fp[0], fp[1], sl, risk, cost_table[root], True, d["is_small"])
                for x in rv.EXITS:
                    e = int(full[x]["exit_idx"])
                    if e >= n - 1:
                        continue
                    ch_t, kser_t, _ = build_from_bars(bars[: e + 1], first)
                    tr = r116.simulate_adaptive_exits(ch_t, kser_t, {}, j, e, side, fp[0], fp[1], sl, risk, cost_table[root], True, d["is_small"])
                    res["exit_checks"] += 1
                    if int(tr[x]["exit_idx"]) != e or abs(tr[x]["net_2t_r"] - full[x]["net_2t_r"]) > 1e-9 or tr[x]["exit_reason"] != full[x]["exit_reason"]:
                        res["exit_diff"] += 1
                        res["details"].append(f"exit {root} {tf} side={side} j={j} {x} full=({e},{full[x]['exit_reason']}) trunc=({tr[x]['exit_idx']},{tr[x]['exit_reason']})")
        print(f"trunc {root} {tf} done: {res['scan_diff']}/{res['scan_points']} scan, {res['m6_diff']}/{res['m6_points']} m6, {res['exit_diff']}/{res['exit_checks']} exit", flush=True)
    res["details"] = res["details"][:60]
    return res


def gate_s2_e4(var, j, side, ch, m, sd, kser):
    atr_j = max(float(ch["atr_eff"][j]), 1e-9)
    rng_atr = float(ch["h"][j] - ch["l"][j]) / atr_j
    d10 = abs(float(ch["c"][j] - ch["ma"][10][j])) / atr_j
    body = side * float(ch["c"][j] - ch["o"][j]) / atr_j
    ncm = m6f(kser, j, side) and rng_atr <= 2.0 and d10 <= 1.6
    if not (m["strong"][j] or m["shallow"][j] or (var == "E4" and m["light"][j])):
        return None
    if not (body >= 0.20 or ncm):
        return None
    if m["strong"][j]:
        return next(p for p in H25_FIVE_PAIRS if sd[p]["fire_strong"][j]), (2.0 if ncm else 1.0), "strong"
    if m["shallow"][j]:
        return (next(p for p in H25_FIVE_PAIRS if sd[p]["fire_shallow"][j]), 1.0, "shallow") if ncm else None
    m20, m35 = float(ch["ma"][20][j]), float(ch["ma"][35][j])
    if ncm and np.isfinite(m20) and np.isfinite(m35) and side * (m20 - m35) > 0:
        return next(p for p in H25_FIVE_PAIRS if sd[p]["fire_light"][j]), 1.0, "light"
    return None


def samples_check():
    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    cost_table = r115.load_cost_table()
    rows = []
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
        ser = r115.r87.build_series(bars, rv.ALL_MAS)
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
        tick = cost_table.get(root, {"tick": 1.0})["tick"]
        is_small = tf in r116.SMALL_TFS
        sd, m = scans_masks(ch, er15, side, min_j)
        # also the raw (pre-mask) dual-tier fires in window, for diagnosis
        raw_any = {k: [int(j - j_mjt) for j in order if any(sd[p]["fire_" + k][j] for p in H25_FIVE_PAIRS)] for k in ("strong", "shallow", "light")}
        # best g_pk seen in window per pair for diagnosis
        out = dict(sample=f"STR-V2-0012/{sid}", root=root, tf=tf, side=side, window=[lo - j_mjt, hi - j_mjt], raw_fires=raw_any)
        for var in ("S2", "E4"):
            hit = None
            for j in order:
                g = gate_s2_e4(var, j, side, ch, m, sd, kser)
                if g is None:
                    continue
                fp, w, tier = g
                atr_j = max(float(ch["atr_eff"][j]), 1e-9)
                st = compute_h25_cluster_stop(ch, fp[0], fp[1], side, max(0, int(sd[fp]["pk_idx"][j])) if sd[fp]["pk_idx"][j] >= 0 else max(0, j - 5), j)
                dist = max(abs(float(ch["c"][j]) - float(st["sl_box_price"])), tick)
                if dist > 2.8 * atr_j:
                    cd = max(abs(float(ch["c"][j]) - float(st["sl_cluster_price"])), tick)
                    if cd > 2.8 * atr_j:
                        continue
                    dist = cd
                if is_small and dist / tick < 12.0:
                    continue
                hit = dict(offset=int(j - j_mjt), pair=f"{fp[0]}/{fp[1]}", w=w, tier=tier, stop_atr=round(dist / atr_j, 2))
                break
            out[var] = hit
        # Part-1 detector reproduction (what Run 116 Part 3 counted): any pair fire_e2_all/fire_shallow in window
        sdp1 = {p: r116_p1.scan_pair_dynamic_swing(ch, p[0], p[1], side, er15, min_j=min_j) for p in H25_FIVE_PAIRS}
        out["part1_any_fire_offsets"] = [int(j - j_mjt) for j in order if any(sdp1[p]["fire_e2_all"][j] or sdp1[p]["fire_shallow"][j] for p in H25_FIVE_PAIRS)]
        rows.append(out)
        print(out, flush=True)
    return rows


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "all"
    result = {}
    if which in ("all", "samples"):
        result["samples"] = samples_check()
    if which in ("all", "trunc"):
        result["truncation"] = truncation_test()
    (OUT / f"results_causal_samples_{which}.json").write_text(json.dumps(result, indent=1, ensure_ascii=False, default=str), encoding="utf-8")
