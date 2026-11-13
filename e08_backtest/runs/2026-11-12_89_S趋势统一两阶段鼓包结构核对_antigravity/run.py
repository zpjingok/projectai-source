#!/usr/bin/env python3
"""
Run 89: S-trend 统一两阶段鼓包结构核对（Δg > 0 -> Δg < 0, v_s > 0, g > 0）
依据：本文件夹 plan.md（跑前写定）。
只读导入 Run 87（sha256[:12] = c1a9ef2dd6ce）与 Run 76 单图三档齿轮扫描器。
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np

sys.dont_write_bytecode = True
RUN_DIR = Path(__file__).resolve().parent
ROOT = RUN_DIR.parents[2]

R87_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-12_87_S趋势第一阶段拉开几何_antigravity" / "run.py"
R87_SHA12 = "c1a9ef2dd6ce"
assert hashlib.sha256(R87_PATH.read_bytes()).hexdigest()[:12] == R87_SHA12, "Run 87 run.py changed"
spec87 = importlib.util.spec_from_file_location("r87", R87_PATH)
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)
core = r87.core

R76_PATH = ROOT / "e08_backtest" / "runs" / "2026-11-11_76_H17整段均线轨迹相似度识别与后续走势检验_antigravity" / "run.py"
spec76 = importlib.util.spec_from_file_location("r76", R76_PATH)
r76 = importlib.util.module_from_spec(spec76)
spec76.loader.exec_module(r76)

RNG_SEED = 20261112 + 89
B = 1000
RAND_CAP_PER_COMBO = 1500
GEAR_CAP_PER_SERIES = 3000

STAGE_KEYS = [
    "L1_open_vs_pos",
    "L2_close_dg_neg",
    "L2_decel_only",
    "L2_turn_back",
    "L3_bulge_kept",
    "L4_vs_all_pos",
    "L4_vs_mean_pos",
    "L4_vs_accel",
    "L5_reaccel_or_m3",
    "L5_decel_only",
    "L5_turn_back",
]


def eval_unified_two_stage(pv: Any, J: int) -> dict[str, Any] | None:
    """在 (pv, J) 上逐层评估统一两阶段鼓包结构 L0(Base_Cross) ~ L5。"""
    s = pv.s
    cr = pv.crosses()
    cr = cr[(cr < J) & (cr >= J - r87.LOOKBACK_MULT * s)]
    if len(cr) == 0:
        return None
    tc = int(cr[-1])
    if pv.contig[J] != pv.contig[tc] + (J - tc):
        return None
    g_seg = pv.g[tc: J + 1]
    vf_seg = pv.vf[tc: J + 1]
    vs_seg = pv.vs[tc: J + 1]
    if np.isnan(g_seg).any() or np.isnan(vf_seg).any() or np.isnan(vs_seg).any():
        return None
    at = float(pv.A[J]) if (np.isfinite(pv.A[J]) and pv.A[J] > 0) else float("nan")
    if not math.isfinite(at):
        return None

    rel_peak = int(np.argmax(g_seg))
    t_peak = tc + rel_peak
    g_tc = float(pv.g[tc])
    g_peak = float(pv.g[t_peak])
    g_J = float(pv.g[J])

    # L1: 阶段一张口 (g_peak > g_tc > 0) 且峰值处慢线顺势 vs(t_peak) > 0
    l1 = bool((t_peak > tc) and (g_peak > g_tc > 0.0) and (pv.vs[t_peak] > 0.0))

    # L2: 阶段二存在收口 (t_peak < J 且 g_J < g_peak，即 (t_peak, J] 内 Δg = vf - vs 有负值)
    if l1 and t_peak < J and g_J < g_peak:
        vf_pb = pv.vf[t_peak + 1: J + 1]
        vs_pb = pv.vs[t_peak + 1: J + 1]
        dg_pb = vf_pb - vs_pb
        min_vf_pb = float(np.min(vf_pb))
        min_dg_pb = float(np.min(dg_pb))
        l2 = bool(min_dg_pb < 0.0)
        l2_decel = bool(l2 and (min_vf_pb > 0.0))
        l2_turn = bool(l2 and (min_vf_pb <= 0.0))
    else:
        min_vf_pb = float("nan")
        l2 = l2_decel = l2_turn = False

    # L3: (t_peak, J] 全程 g > 0（鼓包未吃光）
    if l2:
        g_pb = pv.g[t_peak + 1: J + 1]
        l3 = bool(np.all(g_pb > 0.0))
    else:
        l3 = False

    # L4: 收口期慢线持续顺势 vs > 0
    if l3:
        vs_pb = pv.vs[t_peak + 1: J + 1]
        l4_all = bool(np.all(vs_pb > 0.0))
        l4_mean = bool(float(np.mean(vs_pb)) > 0.0)
        l4_accel = bool(l4_all and (float(pv.vs[J]) >= float(pv.vs[t_peak])))
    else:
        l4_all = l4_mean = l4_accel = False

    # L5: J 处快线较收口谷值回升 或 MA3 顺势
    m3 = pv.ser["M"].get(3)
    m3_up = False
    if m3 is not None and J >= 1 and np.isfinite(m3[J]) and np.isfinite(m3[J - 1]):
        m3_up = bool(pv.side * (m3[J] - m3[J - 1]) > 0.0)
    vf_reaccel = bool(math.isfinite(min_vf_pb) and float(pv.vf[J]) > min_vf_pb)
    l5 = bool(l4_all and (vf_reaccel or m3_up))

    return {
        "tc": tc,
        "t_peak": t_peak,
        "J": J,
        "open_bars": int(t_peak - tc + 1),
        "close_bars": int(J - t_peak),
        "g_peak_atr": float(g_peak / at),
        "g_J_atr": float(g_J / at),
        "keep_ratio": float(g_J / g_peak) if g_peak > 0 else float("nan"),
        "L1_open_vs_pos": float(l1),
        "L2_close_dg_neg": float(l2),
        "L2_decel_only": float(l2_decel),
        "L2_turn_back": float(l2_turn),
        "L3_bulge_kept": float(l3),
        "L4_vs_all_pos": float(l4_all),
        "L4_vs_mean_pos": float(l4_mean),
        "L4_vs_accel": float(l4_accel),
        "L5_reaccel_or_m3": float(l5),
        "L5_decel_only": float(l5 and l2_decel),
        "L5_turn_back": float(l5 and l2_turn),
    }


def cluster_boot_diff(
    val_a: np.ndarray, cl_a: np.ndarray, w_a: np.ndarray,
    val_b: np.ndarray, cl_b: np.ndarray, w_b: np.ndarray,
    rng: np.random.Generator, B_iter: int = B,
) -> dict[str, Any]:
    ma = float(np.sum(val_a * w_a) / np.sum(w_a)) if len(val_a) and np.sum(w_a) > 0 else float("nan")
    mb = float(np.sum(val_b * w_b) / np.sum(w_b)) if len(val_b) and np.sum(w_b) > 0 else float("nan")
    diff0 = ma - mb
    Ka = int(cl_a.max()) + 1 if len(cl_a) else 0
    Kb = int(cl_b.max()) + 1 if len(cl_b) else 0
    if Ka < 2 or Kb < 2:
        return {"mean_a": r87.r4(ma), "mean_b": r87.r4(mb), "diff": r87.r4(diff0), "z": None}
    # 聚合到簇以加速 bootstrap
    num_a = np.bincount(cl_a, weights=val_a * w_a, minlength=Ka)
    den_a = np.bincount(cl_a, weights=w_a, minlength=Ka)
    num_b = np.bincount(cl_b, weights=val_b * w_b, minlength=Kb)
    den_b = np.bincount(cl_b, weights=w_b, minlength=Kb)
    ia = rng.integers(0, Ka, size=(B_iter, Ka))
    ib = rng.integers(0, Kb, size=(B_iter, Kb))
    ba = num_a[ia].sum(axis=1) / np.maximum(den_a[ia].sum(axis=1), 1e-12)
    bb = num_b[ib].sum(axis=1) / np.maximum(den_b[ib].sum(axis=1), 1e-12)
    bd = ba - bb
    sd = float(np.std(bd, ddof=1))
    return {
        "mean_a": r87.r4(ma),
        "mean_b": r87.r4(mb),
        "diff": r87.r4(diff0),
        "z": r87.r4(diff0 / sd) if sd > 0 else None,
        "ci95": [r87.r4(np.percentile(bd, 2.5)), r87.r4(np.percentile(bd, 97.5))],
    }


def summarize_group(rows: list[dict[str, Any]], w_key: str | None = None) -> dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0}
    w = np.ones(n, dtype=float) if w_key is None else np.asarray([float(r[w_key]) for r in rows], dtype=float)
    wsum = float(w.sum())
    out: dict[str, Any] = {"n": n}
    for k in STAGE_KEYS:
        vals = np.asarray([float(r[k]) for r in rows], dtype=float)
        out[k] = r87.r4(float(np.sum(vals * w) / wsum))
        if w_key is None:
            out[f"n_{k}"] = int(np.sum(vals > 0.5))
    # 在满足 L4_vs_all_pos 的子集内部看 decel_only / turn_back / vs_accel 占比
    m_l4 = np.asarray([r["L4_vs_all_pos"] > 0.5 for r in rows], dtype=bool)
    if np.any(m_l4):
        wl4 = w[m_l4]
        wl4_sum = float(wl4.sum())
        for subk in ("L2_decel_only", "L2_turn_back", "L4_vs_accel"):
            sv = np.asarray([float(r[subk]) for r in rows], dtype=float)[m_l4]
            out[f"within_L4_{subk}"] = r87.r4(float(np.sum(sv * wl4) / wl4_sum))
        out["n_L4"] = int(m_l4.sum())
    else:
        out["n_L4"] = 0
    return out


def main() -> None:
    t0 = time.time()
    cfg_sha = hashlib.sha256(r87.LIVE_CONFIG_PATH.read_bytes()).hexdigest()[:12]
    assert cfg_sha == "a3fb45951b97", f"live_monitor/config.json changed: {cfg_sha}"
    rng = np.random.default_rng(RNG_SEED)

    # 1. 读取 STR-V2-0012 正例
    pos_raw = []
    for fp in sorted(r87.SAMPLES_0012_DIR.glob("S-*.json")):
        d = json.loads(fp.read_text(encoding="utf-8"))
        if d.get("deleted") or d.get("main_judgment_time") is None or d.get("direction") not in ("long", "short"):
            continue
        segs = d.get("ma_segments") or []
        fp_ = [int(x["period"]) for x in segs if x.get("semantic_role") == "pullback_end_evidence"]
        sp_ = [int(x["period"]) for x in segs if x.get("semantic_role") == "trend_context"]
        if not fp_ or not sp_ or min(sp_) <= max(fp_):
            continue
        sid = f"STR-V2-0012/{d['id']}"
        pos_raw.append({
            "sample_id": sid, "cid": d["contract_id"], "tf_raw": d["timeframe"],
            "tf": r87.native_tf(d["timeframe"]), "side": 1 if d["direction"] == "long" else -1,
            "jt": int(d["main_judgment_time"]), "f": max(fp_), "s": min(sp_),
            "event": (d.get("research_meta") or {}).get("event_id") or sid,
            "root": r87.normalize_symbol_root(d["contract_id"]),
        })

    periods_by_ser: dict[tuple[str, str], set[int]] = defaultdict(lambda: {3, 5, 10, 20, 35, 60, 120, 168, 300})
    for p in pos_raw:
        periods_by_ser[(p["cid"], p["tf"])].update({p["f"], p["s"]})

    excl_weeks: dict[str, set[str]] = defaultdict(set)
    for p in pos_raw:
        excl_weeks[p["root"]].update(r87.adjacent_weeks(p["jt"]))

    pos_drawn: list[dict[str, Any]] = []
    pos_any_gear_pair: list[dict[str, Any]] = []
    pos_skip = Counter()

    for p in pos_raw:
        ser = r87.load_series(p["cid"], p["tf"], periods_by_ser[(p["cid"], p["tf"])])
        if ser is None:
            pos_skip["series_missing"] += 1
            continue
        J = r87.find_bar(ser, p["jt"], exact=(p["tf_raw"] == p["tf"]))
        if J is None:
            pos_skip["judgment_bar_missing"] += 1
            continue
        pv = r87.PairView(ser, p["f"], p["s"], p["side"])
        ev = eval_unified_two_stage(pv, J)
        if ev is None:
            pos_skip["no_cross_in_3s_or_gap"] += 1
        else:
            pos_drawn.append({**p, **ev, "combo": (p["cid"], p["tf"], p["f"], p["s"], p["side"])})

        # 口径 B：在所画对 + (5,10),(10,20),(20,35) 中取達到最高层级的线对
        cand_pairs = list(dict.fromkeys([(p["f"], p["s"]), (5, 10), (10, 20), (20, 35)]))
        best_ev = None
        best_score = -1
        for (cf, cs) in cand_pairs:
            cpv = r87.PairView(ser, cf, cs, p["side"])
            cev = eval_unified_two_stage(cpv, J)
            if cev is None:
                continue
            sc = (int(cev["L1_open_vs_pos"]) + int(cev["L2_close_dg_neg"])
                  + int(cev["L3_bulge_kept"]) + int(cev["L4_vs_all_pos"]) + int(cev["L5_reaccel_or_m3"]))
            if sc > best_score:
                best_score = sc
                best_ev = {**cev, "best_pair": f"{cf}/{cs}"}
        if best_ev is not None:
            pos_any_gear_pair.append({**p, **best_ev})

    print(f"[Pos] drawn={len(pos_drawn)} any_pair={len(pos_any_gear_pair)} skip={dict(pos_skip)} t={time.time()-t0:.1f}s", flush=True)

    # 2. 单图三档齿轮信号（SC_G123）在全部正例序列上的扫描与两阶段核对
    gear_rows: list[dict[str, Any]] = []
    gear_skip = Counter()
    unique_series = sorted({(p["cid"], p["tf"]) for p in pos_drawn})
    for (cid, tf) in unique_series:
        ser = r87.load_series(cid, tf, periods_by_ser[(cid, tf)])
        if ser is None:
            continue
        prep = ser["prep"]
        r76.core.ensure_long_mas(prep, (120, 168, 300))
        root = r87.normalize_symbol_root(cid)
        tick_sz = float(core.get_symbol_tick(root) or 1.0)
        bars = prep["_bars"]
        sigs = r76.scan_gear_signals_on_series(prep, bars, tick_size=tick_sz)
        # 剔除正例同品种前后各一周
        kept_sigs = [s for s in sigs if r87.iso_week(int(ser["times"][s["idx"]])) not in excl_weeks[root]]
        if len(kept_sigs) > GEAR_CAP_PER_SERIES:
            hseed = int(hashlib.sha256(f"{cid}_{tf}".encode()).hexdigest()[:8], 16)
            sub = np.random.default_rng(RNG_SEED + hseed).choice(len(kept_sigs), GEAR_CAP_PER_SERIES, replace=False)
            kept_sigs = [kept_sigs[i] for i in sorted(sub)]
        pv_map = {}
        for s in kept_sigs:
            g = int(s["gear"])
            f, sl = (5, 10) if g == 1 else ((10, 20) if g == 2 else (20, 35))
            side = int(s["side"])
            if (f, sl, side) not in pv_map:
                pv_map[(f, sl, side)] = r87.PairView(ser, f, sl, side)
            ev = eval_unified_two_stage(pv_map[(f, sl, side)], int(s["idx"]))
            if ev is None:
                gear_skip["no_cross_in_3s_or_gap"] += 1
                continue
            ts = int(ser["times"][s["idx"]])
            gear_rows.append({
                "cid": cid, "tf": tf, "gear": g, "branch": s.get("branch", ""),
                "f": f, "s": sl, "side": side,
                "cluster": f"{root}__{r87.iso_week(ts)}",
                **ev,
            })

    print(f"[Gear] rows={len(gear_rows)} skip={dict(gear_skip)} t={time.time()-t0:.1f}s", flush=True)

    # 3. 同序列顺势随机 K 对照（Rand_g_gt0，在满足 Base_Cross 且 g_J > 0 的 K 线上抽样，按正例组合加权）
    npc = Counter(p["combo"] for p in pos_drawn)
    rand_rows: list[dict[str, Any]] = []
    for combo in sorted(npc, key=str):
        cid, tf, f, s, side = combo
        ser = r87.load_series(cid, tf, {3, f, s})
        if ser is None:
            continue
        pv = r87.PairView(ser, f, s, side)
        root = r87.normalize_symbol_root(cid)
        cr = pv.crosses()
        if len(cr) == 0:
            continue
        # 收集每个交叉 tc 后 (tc, min(next_cross, tc+3s)] 内 g > 0 的全部点
        cand_J: list[int] = []
        n_bars = ser["n"]
        for idx_c, tc in enumerate(cr):
            tc_i = int(tc)
            if r87.iso_week(int(ser["times"][tc_i])) in excl_weeks[root]:
                continue
            hi = min(n_bars - 1, tc_i + r87.LOOKBACK_MULT * s)
            if idx_c + 1 < len(cr):
                hi = min(hi, int(cr[idx_c + 1]) - 1)
            for k in range(tc_i + 1, hi + 1):
                if np.isfinite(pv.g[k]) and pv.g[k] > 0:
                    cand_J.append(k)
        if not cand_J:
            continue
        if len(cand_J) > RAND_CAP_PER_COMBO:
            hseed = int(hashlib.sha256(repr(combo).encode()).hexdigest()[:8], 16)
            sub = np.random.default_rng(RNG_SEED + 17 + hseed).choice(len(cand_J), RAND_CAP_PER_COMBO, replace=False)
            cand_J = [cand_J[i] for i in sorted(sub)]
        c_rows = []
        for J in cand_J:
            ev = eval_unified_two_stage(pv, J)
            if ev is None:
                continue
            ts = int(ser["times"][J])
            c_rows.append({"combo": combo, "tf": tf, "cluster": f"{root}__{r87.iso_week(ts)}", **ev})
        if not c_rows:
            continue
        w = npc[combo] / len(c_rows)
        for rw in c_rows:
            rw["w"] = w
        rand_rows.extend(c_rows)

    print(f"[Rand] rows={len(rand_rows)} t={time.time()-t0:.1f}s", flush=True)

    # 4. 汇总与假设检验
    sum_pos_drawn = summarize_group(pos_drawn)
    sum_pos_any = summarize_group(pos_any_gear_pair)
    sum_gear = summarize_group(gear_rows)
    sum_rand = summarize_group(rand_rows, w_key="w")

    # 聚类索引
    pev = sorted({p["event"] for p in pos_drawn})
    pev_map = {e: i for i, e in enumerate(pev)}
    cl_pos = np.asarray([pev_map[p["event"]] for p in pos_drawn], dtype=int)
    w_pos = np.ones(len(pos_drawn), dtype=float)

    gcl = sorted({r["cluster"] for r in gear_rows})
    gcl_map = {c: i for i, c in enumerate(gcl)}
    cl_gear = np.asarray([gcl_map[r["cluster"]] for r in gear_rows], dtype=int)
    w_gear = np.ones(len(gear_rows), dtype=float)

    rcl = sorted({r["cluster"] for r in rand_rows})
    rcl_map = {c: i for i, c in enumerate(rcl)}
    cl_rand = np.asarray([rcl_map[r["cluster"]] for r in rand_rows], dtype=int)
    w_rand = np.asarray([float(r["w"]) for r in rand_rows], dtype=float)

    # 对比 1: 正例 vs 顺势随机 K（逐层差值与簇自助 z）
    pos_vs_rand = {}
    for k in STAGE_KEYS:
        va = np.asarray([float(p[k]) for p in pos_drawn], dtype=float)
        vb = np.asarray([float(r[k]) for r in rand_rows], dtype=float)
        pos_vs_rand[k] = cluster_boot_diff(va, cl_pos, w_pos, vb, cl_rand, w_rand, rng)

    # 对比 2: 正例 vs 单图三档齿轮（在 L4 内部比较 L4_vs_accel、L2_decel_only、keep_ratio、g_peak_atr）
    pos_l4 = [p for p in pos_drawn if p["L4_vs_all_pos"] > 0.5]
    gear_l4 = [r for r in gear_rows if r["L4_vs_all_pos"] > 0.5]
    pev_l4 = sorted({p["event"] for p in pos_l4})
    cl_pos_l4 = np.asarray([pev_l4.index(p["event"]) for p in pos_l4], dtype=int)
    gcl_l4 = sorted({r["cluster"] for r in gear_l4})
    gcl_l4_map = {c: i for i, c in enumerate(gcl_l4)}
    cl_gear_l4 = np.asarray([gcl_l4_map[r["cluster"]] for r in gear_l4], dtype=int)

    within_l4_pos_vs_gear = {}
    for k in ("L4_vs_accel", "L2_decel_only", "keep_ratio", "g_peak_atr"):
        va = np.asarray([float(p[k]) for p in pos_l4], dtype=float)
        vb = np.asarray([float(r[k]) for r in gear_l4], dtype=float)
        within_l4_pos_vs_gear[k] = cluster_boot_diff(
            va, cl_pos_l4, np.ones(len(pos_l4)), vb, cl_gear_l4, np.ones(len(gear_l4)), rng
        )

    # 按周期分层（正例 vs 齿轮 vs 随机 K 的 L2, L2_decel_only, L4_vs_all_pos）
    tfs = sorted({p["tf"] for p in pos_drawn}, key=lambda x: r87.TF_SECONDS.get(x, 10**9))
    by_tf = []
    for tf in tfs:
        sub_p = [p for p in pos_drawn if p["tf"] == tf]
        sub_g = [r for r in gear_rows if r["tf"] == tf]
        sub_r = [r for r in rand_rows if r["tf"] == tf]
        sp = summarize_group(sub_p)
        sg = summarize_group(sub_g)
        sr = summarize_group(sub_r, w_key="w")
        by_tf.append({
            "tf": tf,
            "n_pos": len(sub_p),
            "n_gear": len(sub_g),
            "n_rand": len(sub_r),
            "pos_L2": sp.get("L2_close_dg_neg"),
            "pos_decel": sp.get("L2_decel_only"),
            "pos_turn": sp.get("L2_turn_back"),
            "pos_L4": sp.get("L4_vs_all_pos"),
            "gear_L2": sg.get("L2_close_dg_neg"),
            "gear_decel": sg.get("L2_decel_only"),
            "gear_L4": sg.get("L4_vs_all_pos"),
            "rand_L4": sr.get("L4_vs_all_pos"),
        })

    # 按齿轮档位与分支看齿轮内部的两阶段结构
    by_gear_branch = []
    for br in sorted({r["branch"] for r in gear_rows}):
        sub = [r for r in gear_rows if r["branch"] == br]
        sg = summarize_group(sub)
        by_gear_branch.append({
            "branch": br,
            "n": len(sub),
            "L1": sg.get("L1_open_vs_pos"),
            "L2": sg.get("L2_close_dg_neg"),
            "L2_decel_only": sg.get("L2_decel_only"),
            "L2_turn_back": sg.get("L2_turn_back"),
            "L3": sg.get("L3_bulge_kept"),
            "L4": sg.get("L4_vs_all_pos"),
            "L5": sg.get("L5_reaccel_or_m3"),
        })

    # 预测判定
    p1_l2 = sum_pos_drawn["L2_close_dg_neg"]
    p1_decel = sum_pos_drawn["L2_decel_only"]
    v_p1 = "pass" if (p1_l2 >= 0.80 and p1_decel >= 0.10) else ("fail" if (p1_l2 < 0.75 or p1_decel < 0.05) else "middle")

    p2_z = pos_vs_rand["L4_vs_all_pos"]["z"]
    v_p2 = "pass" if (p2_z is not None and p2_z >= 2.0) else "fail"

    p3_l4 = sum_gear["L4_vs_all_pos"]
    p3_decel = sum_gear["L2_decel_only"]
    v_p3 = "pass" if (p3_l4 >= 0.60 and p3_decel >= 0.15) else ("fail" if (p3_l4 < 0.40 or p3_decel < 0.05) else "middle")

    p4_z = within_l4_pos_vs_gear["L4_vs_accel"]["z"]
    v_p4 = "pass" if (p4_z is not None and p4_z >= 2.0) else "fail"

    verdicts = {"P1": v_p1, "P2": v_p2, "P3": v_p3, "P4": v_p4}

    res = {
        "run": "Run 89",
        "title": "S趋势统一两阶段鼓包结构核对（Δg>0→Δg<0且vs>0）",
        "manifest": core.build_core_manifest(data_cutoff=r87.DATA_CUTOFF),
        "config": {
            "data_cutoff": r87.DATA_CUTOFF, "run87_sha12": R87_SHA12,
            "rng_seed": RNG_SEED, "bootstrap_B": B,
            "rand_cap_per_combo": RAND_CAP_PER_COMBO, "gear_cap_per_series": GEAR_CAP_PER_SERIES,
            "consts": [0, 1, 2, 3, 4, 5, 10, 15, 20, 35, 40, 60, 75, 80, 85, 87, 88, 89, 95,
                       0.05, 0.10, 0.15, 0.40, 0.60, 0.75, 0.80, 2.0],
        },
        "counts": {
            "n_pos_raw": len(pos_raw), "n_pos_drawn_base_cross": len(pos_drawn),
            "n_pos_any_pair": len(pos_any_gear_pair), "pos_skip": dict(pos_skip),
            "n_gear_base_cross": len(gear_rows), "gear_skip": dict(gear_skip),
            "n_rand_base_cross": len(rand_rows),
        },
        "summary": {
            "pos_drawn": sum_pos_drawn,
            "pos_any_pair": sum_pos_any,
            "gear_SC_G123": sum_gear,
            "rand_g_gt0": sum_rand,
        },
        "pos_vs_rand": pos_vs_rand,
        "within_L4_pos_vs_gear": within_l4_pos_vs_gear,
        "by_tf": by_tf,
        "by_gear_branch": by_gear_branch,
        "verdicts": verdicts,
        "elapsed_sec": r87.r4(time.time() - t0),
    }

    md = build_report(res)
    ok, missing = core.verify_report_numbers_in_json(
        re.sub(r"STR-V2-\d{4}", " ", md), json.loads(json.dumps(res, default=str))
    )
    res["report_number_check"] = {"ok": bool(ok), "n_missing": len(missing), "missing_head": missing[:30]}
    (RUN_DIR / "results.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(md, encoding="utf-8")
    print(f"report numbers verified: {ok}; missing={missing[:20]}; done in {time.time()-t0:.1f}s")


def build_report(R: dict[str, Any]) -> str:
    L: list[str] = []
    a = L.append
    f4 = lambda x: "—" if x is None else f"{x:.4f}"  # noqa: E731
    fz = lambda x: "—" if x is None else f"{x:+.4f}"  # noqa: E731
    cn = {"pass": "过关", "fail": "未过", "middle": "中间"}

    S = R["summary"]
    sp, sa, sg, sr = S["pos_drawn"], S["pos_any_pair"], S["gear_SC_G123"], S["rand_g_gt0"]
    V = R["verdicts"]
    C = R["counts"]

    a("# Run 89 · S趋势统一两阶段鼓包结构核对（Δg > 0 → Δg < 0 且 v_s > 0）")
    a("")
    a(f"> 数据截点 `{R['config']['data_cutoff']}`；天勤原生切法；只读沿用 Run 87（`{R['config']['run87_sha12']}`）与 Run 76 单图三档齿轮扫描器。不产生交易。报告数字全部由 `results.json` 生成并校验。未经第二人复验。")
    a("")
    a("## 结论")
    a("")
    a(f"- **P1（统一收口 L2 召回与只减缓占比）：{cn[V['P1']]}**。在有同向交叉的 `{C['n_pos_drawn_base_cross']}` 个 `STR-V2-0012` 正例（所画线对）上，满足阶段一张口 `L1` 的占 `{f4(sp['L1_open_vs_pos'])}`（`{sp['n_L1_open_vs_pos']}` 个），满足统一收口 `L2`（$v_f < v_s$）的占 `{f4(sp['L2_close_dg_neg'])}`（`{sp['n_L2_close_dg_neg']}` 个）：其中**只减缓不回头 `L2_decel_only`（$0 < v_f < v_s$）占 `{f4(sp['L2_decel_only'])}`（`{sp['n_L2_decel_only']}` 个）**，快线回头 `L2_turn_back`（$v_f \\le 0$，旧定义）占 `{f4(sp['L2_turn_back'])}`（`{sp['n_L2_turn_back']}` 个）。若允许在三档线对中任一满足（口径 B，`{C['n_pos_any_pair']}` 个），`L2` 召回升至 `{f4(sa['L2_close_dg_neg'])}`，`L4` 升至 `{f4(sa['L4_vs_all_pos'])}`。")
    p2 = R["pos_vs_rand"]["L4_vs_all_pos"]
    a(f"- **P2（完整两阶段结构 L4 区分正例与顺势随机 K）：{cn[V['P2']]}**。正例满足 `L4`（张口 + 收口未反穿 + 收口期慢线每根 $v_s > 0$）占 `{f4(p2['mean_a'])}`，同序列顺势随机 K 占 `{f4(p2['mean_b'])}`，差值 `{fz(p2['diff'])}`（簇自助 z `{fz(p2['z'])}`）。")
    a(f"- **P3（单图三档齿轮天然内含两阶段鼓包结构）：{cn[V['P3']]}**。全历史 `{C['n_gear_base_cross']}` 个齿轮信号（`Base_Cross` 内）满足 `L2` 占 `{f4(sg['L2_close_dg_neg'])}`（其中**只减缓 `L2_decel_only` 占 `{f4(sg['L2_decel_only'])}`、`{sg['n_L2_decel_only']}` 笔**，回头 `L2_turn_back` 占 `{f4(sg['L2_turn_back'])}`、`{sg['n_L2_turn_back']}` 笔），满足完整 `L4` 占 `{f4(sg['L4_vs_all_pos'])}`（`{sg['n_L4_vs_all_pos']}` 笔），满足 `L5` 占 `{f4(sg['L5_reaccel_or_m3'])}`。")
    p4 = R["within_L4_pos_vs_gear"]["L4_vs_accel"]
    a(f"- **P4（L4 内部收口期慢线加速 $v_s(J) \\ge v_s(t_{{\\text{{peak}}}})$ 区分正例与齿轮）：{cn[V['P4']]}**。正例 `L4` 子集（`{sp['n_L4']}` 个）慢线加速占比 `{f4(p4['mean_a'])}`，齿轮 `L4` 子集（`{sg['n_L4']}` 笔）占比 `{f4(p4['mean_b'])}`，差值 `{fz(p4['diff'])}`（z `{fz(p4['z'])}`）。")
    a("")
    a("## 一、 四组样本逐层通过率对比（Base_Cross 内）")
    a("")
    a("| 层级 | 含义 | 正例（所画线对） | 正例（多档任一） | 单图三档齿轮 `SC_G123` | 顺势随机 K `Rand_g_gt0` | 正例(所画) − 随机 K (z) |")
    a("| :--- | :--- | :---: | :---: | :---: | :---: | :---: |")
    labels = {
        "L1_open_vs_pos": "L1 阶段一张口且峰值处 v_s>0",
        "L2_close_dg_neg": "L2 阶段二收口 Δg<0 (v_f<v_s)",
        "L2_decel_only": "├─ L2a 只减缓不回头 (0<v_f<v_s)",
        "L2_turn_back": "└─ L2b 快线回头 (v_f≤0，旧定义)",
        "L3_bulge_kept": "L3 阶段二鼓包未吃光 (全程 g>0)",
        "L4_vs_all_pos": "L4 收口期慢线每根 v_s>0",
        "L4_vs_mean_pos": "L4_mean 收口期慢线均值 v_s>0",
        "L4_vs_accel": "L4_accel 收口期慢线加速 v_s(J)≥v_s(peak)",
        "L5_reaccel_or_m3": "L5 判断点快线回升或 MA3 顺势",
        "L5_decel_only": "├─ L5a 完整结构·只减缓型",
        "L5_turn_back": "└─ L5b 完整结构·快线回头型",
    }
    for k in STAGE_KEYS:
        d = R["pos_vs_rand"][k]
        a(f"| `{k}` | {labels[k]} | {f4(sp[k])} ({sp[f'n_{k}']}/{sp['n']}) | {f4(sa[k])} ({sa[f'n_{k}']}/{sa['n']}) | {f4(sg[k])} ({sg[f'n_{k}']}/{sg['n']}) | {f4(sr[k])} | {fz(d['diff'])} ({fz(d['z'])}) |")
    a("")
    a("## 二、 在满足完整两阶段结构 `L4` 的子集内部：正例 vs 齿轮信号")
    a("")
    a(f"正例满足 `L4` 共 `{sp['n_L4']}` 个，齿轮满足 `L4` 共 `{sg['n_L4']}` 笔：")
    a("")
    a("| 指标 | 正例 L4 子集均值 | 齿轮 L4 子集均值 | 差值 | 簇自助 z | 95% 区间 |")
    a("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for k, nm in [("L4_vs_accel", "收口期慢线加速 v_s(J)≥v_s(peak)"),
                  ("L2_decel_only", "只减缓不回头占比 (0<v_f<v_s)"),
                  ("keep_ratio", "判断点间距留存率 g_J / g_peak"),
                  ("g_peak_atr", "阶段一峰值间距 g_peak / ATR")]:
        d = R["within_L4_pos_vs_gear"][k]
        a(f"| `{k}` ({nm}) | {f4(d['mean_a'])} | {f4(d['mean_b'])} | {fz(d['diff'])} | {fz(d['z'])} | {f4(d['ci95'][0])}~{f4(d['ci95'][1])} |")
    a("")
    a("## 三、 单图三档齿轮各分支的两阶段结构占比")
    a("")
    a("| 齿轮分支 | 信号数 | L1 张口 | L2 收口 | L2a 只减缓 | L2b 回头 | L3 未穿 | L4 慢线>0 | L5 完整 |")
    a("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in R["by_gear_branch"]:
        a(f"| `{r['branch']}` | {r['n']} | {f4(r['L1'])} | {f4(r['L2'])} | {f4(r['L2_decel_only'])} | {f4(r['L2_turn_back'])} | {f4(r['L3'])} | {f4(r['L4'])} | {f4(r['L5'])} |")
    a("")
    a("## 四、 按周期分层（正例 vs 齿轮 vs 随机 K）")
    a("")
    a("| 周期 | n正例 | n齿轮 | n随机 | 正例 L2 | 正例只减缓 | 正例回头 | 正例 L4 | 齿轮 L2 | 齿轮只减缓 | 齿轮 L4 | 随机 L4 |")
    a("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for r in R["by_tf"]:
        a(f"| {r['tf']} | {r['n_pos']} | {r['n_gear']} | {r['n_rand']} | {f4(r['pos_L2'])} | {f4(r['pos_decel'])} | {f4(r['pos_turn'])} | {f4(r['pos_L4'])} | {f4(r['gear_L2'])} | {f4(r['gear_decel'])} | {f4(r['gear_L4'])} | {f4(r['rand_L4'])} |")
    a("")
    a("## 五、 局限")
    a("")
    a("- 本轮只核对几何结构占比（A 关），未做进出场净 R 模拟。若把 `L4` 或 `L2_decel_only` 用于过滤齿轮信号，必须进入 B 关报按周期、同环境随机入场、同点反手和扣 1~2 tick 的结果。")
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    main()
