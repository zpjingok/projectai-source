#!/usr/bin/env python3
"""
Run 175 (Explore · Strict D-59 Zero-P&L):
  Multi-Scale DuckHead Pure Geometric Recognition (5-10-20 / 10-20-35 / 20-35-60)
  Benchmark of 3 Distinct Mathematical Formulations vs D1_DiffBreathing:
    1. G1_KinematicLife (AST zero-magic floats {0.0, 1.0})
    2. G2_CurvatureContrast (Dual-mode Bent + Arched-Shallow + Midline Role Lock)
    3. G3_PhaseAngle (ATR-normalized phase-space turning angle & curvature contrast ratio)

Outputs:
  - results.json (P0 checks, quantitative anatomy table, head-to-head scoreboard, universe counts, queue summary)
  - strategy-research-v2/MR-模型复盘/research_queues/duckhead_geo_v2_r1.json (30 fresh blind cards, 10 per triad)
"""
from __future__ import annotations

import ast
import datetime as dt
import hashlib
import json
import random
import re
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

ROOT = Path("/Users/zpjing/Downloads/ProjectAI/S_Research")
RUN_DIR = ROOT / "e08_backtest/runs/2026-11-22_175_duckhead_geo_3formulations_ag_explore"
R171_DIR = ROOT / "e08_backtest/runs/2026-11-21_171_ma102035_duckhead_r4_ag_explore"
STRAT_V2_ROOT = ROOT / "strategy-research-v2"
SAMPLES_DIR = STRAT_V2_ROOT / "STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
QUEUES_DIR = STRAT_V2_ROOT / "MR-模型复盘/research_queues"
D1_QUEUE_PATH = QUEUES_DIR / "d1_diff_breathing_r1.json"
D1_JUDG_PATH = QUEUES_DIR / "d1_diff_breathing_r1.judgments.jsonl"

QUEUE_ID = "duckhead_geo_v2_r1"
QUEUE_OUT = QUEUES_DIR / f"{QUEUE_ID}.json"

for _p in (
    ROOT,
    RUN_DIR,
    R171_DIR,
    ROOT / "research-ui",
    ROOT / "live_monitor/incubator/strategies",
    ROOT / "review_pages/scripts",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import _duckhead_core as dhc  # noqa: E402
import make_d1_diff_breathing_r1 as d1_mod  # noqa: E402
import run171_ma102035_duckhead_r4_explore as r171  # noqa: E402
import duckhead_geo_v2 as geo  # noqa: E402

TRIADS: Tuple[Tuple[int, int, int], ...] = ((5, 10, 20), (10, 20, 35), (20, 35, 60))
CUTOFF_TS_171 = int(r171.CUTOFF_TS)
RNG_SEED = 2026112202


def fmt_ts(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.UTC).strftime("%Y-%m-%d %H:%M")


def load_bars_latest(contract_id: str, tf: str) -> List[Dict[str, Any]]:
    raw_sym = contract_id.split(":", 1)[1] if ":" in contract_id else contract_id
    res = data_adapter.bars(ROOT, raw_sym, tf, limit=0, contract_id=contract_id)
    return res["bars"] if isinstance(res, dict) else res


def bars_to_arrays(bars: List[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    t = np.array([int(b["time"]) for b in bars], dtype=np.int64)
    return o, h, l, c, t


def run_p0_checks(series_cache: Dict[Tuple[str, str], Dict[str, Any]]) -> Dict[str, Any]:
    # 1. AST purity check on G1_KinematicLife
    src = (RUN_DIR / "duckhead_geo_v2.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    allowed_g1_floats = {0.0, 1.0}
    forbidden_floats: List[float] = []
    ema_refs = 0
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and re.search(r"(^|_)ema($|_|\d)", node.id.lower()):
            ema_refs += 1
        if isinstance(node, ast.FunctionDef) and node.name == "_eval_g1_kinematic_life":
            for sub in ast.walk(node):
                if isinstance(sub, ast.Constant) and isinstance(sub.value, float):
                    if sub.value not in allowed_g1_floats:
                        forbidden_floats.append(sub.value)
    assert len(forbidden_floats) == 0 and ema_refs == 0, f"AST fail: floats={forbidden_floats}, ema={ema_refs}"

    # 2. Causal truncation: 30 random cut points on KQ.i@DCE.p 60m across 3 formulations x 3 triads
    bars_p60 = load_bars_latest("tianqin:KQ.i@DCE.p", "60m")
    o, h, l, c, _ = bars_to_arrays(bars_p60)
    rng = np.random.default_rng(175)
    cut_pts = sorted(int(x) for x in rng.choice(np.arange(260, len(bars_p60) - 5), size=30, replace=False))
    full_sigs: Dict[Tuple[str, Tuple[int, int, int]], set[Tuple[int, int]]] = {}
    pack_full = geo.prepare_series(o, h, l, c)
    for form in geo.ALL_FORMULATIONS:
        for tri in TRIADS:
            evs = (
                geo.scan_duckhead_geo_v2(o, h, l, c, 1, tri, form, pack=pack_full)
                + geo.scan_duckhead_geo_v2(o, h, l, c, -1, tri, form, pack=pack_full)
            )
            full_sigs[(form, tri)] = {(e["j"], e["side"]) for e in evs}

    trunc_diffs = {f: 0 for f in geo.ALL_FORMULATIONS}
    trunc_checked = 0
    for cp in cut_pts:
        oc, hc, lc, cc = o[:cp], h[:cp], l[:cp], c[:cp]
        pack_c = geo.prepare_series(oc, hc, lc, cc)
        for form in geo.ALL_FORMULATIONS:
            for tri in TRIADS:
                evs_c = (
                    geo.scan_duckhead_geo_v2(oc, hc, lc, cc, 1, tri, form, pack=pack_c)
                    + geo.scan_duckhead_geo_v2(oc, hc, lc, cc, -1, tri, form, pack=pack_c)
                )
                got = {(e["j"], e["side"]) for e in evs_c}
                exp = {x for x in full_sigs[(form, tri)] if x[0] < cp}
                if got != exp:
                    trunc_diffs[form] += 1
                trunc_checked += len(exp)
    assert sum(trunc_diffs.values()) == 0, f"Causal truncation diff: {trunc_diffs}"

    # 3. Exact affine mirror symmetry: M - price on domestic + MT4 across multiple TFs x 3 formulations x 3 triads
    mirror_targets = [
        ("tianqin:KQ.i@DCE.p", "15m"),
        ("tianqin:KQ.i@DCE.p", "60m"),
        ("tianqin:KQ.i@DCE.p", "240m"),
        ("mt4:XAUUSD", "60m"),
        ("mt4:XAUUSD", "240m"),
    ]
    mirror_diffs = {f: 0 for f in geo.ALL_FORMULATIONS}
    mirror_signals_checked = 0
    for sym, tf in mirror_targets:
        bs = load_bars_latest(sym, tf)
        if len(bs) > 1500:
            bs = bs[-1500:]
        bo, bh, bl, bc, _ = bars_to_arrays(bs)
        M_ref = float(np.max(bh) + np.min(bl))
        mo = M_ref - bo
        mh = M_ref - bl
        ml = M_ref - bh
        mc = M_ref - bc
        pack_orig = geo.prepare_series(bo, bh, bl, bc)
        pack_mir = geo.prepare_series(mo, mh, ml, mc)
        for form in geo.ALL_FORMULATIONS:
            for tri in TRIADS:
                for side in (1, -1):
                    e_orig = geo.scan_duckhead_geo_v2(bo, bh, bl, bc, side, tri, form, pack=pack_orig)
                    e_mir = geo.scan_duckhead_geo_v2(mo, mh, ml, mc, -side, tri, form, pack=pack_mir)
                    s_orig = {(x["j"], x["t_pk"]) for x in e_orig}
                    s_mir = {(x["j"], x["t_pk"]) for x in e_mir}
                    if s_orig != s_mir:
                        mirror_diffs[form] += 1
                    mirror_signals_checked += len(s_orig)
    assert sum(mirror_diffs.values()) == 0, f"Mirror symmetry diff: {mirror_diffs}"

    return {
        "g1_ast_purity_ok": True,
        "g1_allowed_floats": sorted(allowed_g1_floats),
        "ema_references_count": ema_refs,
        "truncation_points_tested": len(cut_pts),
        "truncation_signals_checked": trunc_checked,
        "truncation_diffs": trunc_diffs,
        "mirror_series_tested": len(mirror_targets),
        "mirror_signals_checked": mirror_signals_checked,
        "mirror_diffs": mirror_diffs,
    }


def compute_point_anatomy(
    bars: List[Dict[str, Any]],
    side: int,
    triad: Tuple[int, int, int],
    target_idx: int,
    eval_idx: Optional[int] = None,
) -> Dict[str, Any]:
    """Extract pure dynamic geometry metrics around eval_idx (default target_idx)."""
    o, h, l, c, _ = bars_to_arrays(bars)
    pack = geo.prepare_series(o, h, l, c)
    f, m, s = triad
    u = geo.ScaleTriad(*triad).u
    cu, hu, lu = pack["cu"], pack["hu"], pack["lu"]
    atr = pack["atr"]
    F, M, S, U = pack["sma"][f], pack["sma"][m], pack["sma"][s], pack["sma"][u]
    vF = geo.compute_vel_exact(cu, f, side)
    vM = geo.compute_vel_exact(cu, m, side)
    vS = geo.compute_vel_exact(cu, s, side)
    d = float(side)
    g_fm = d * (F - M)
    g_ms = d * (M - S)
    g_uf = d * (U - F)
    dg_fm = vF - vM
    dg_ms = vM - vS
    ext_f = (lu - F) if side == 1 else (F - hu)

    j = int(eval_idx if eval_idx is not None else target_idx)
    aj = float(atr[j]) if np.isfinite(atr[j]) and atr[j] > 0 else 1.0

    # Find wave peak t_pk before j and birth t0
    w_lo = max(m + 2, j - max(20, f + 8))
    t_pk = w_lo + int(np.argmax(g_fm[w_lo:j]))
    t0 = t_pk
    for k in range(t_pk - 1, max(m, t_pk - 50), -1):
        if g_fm[k] <= 0.0:
            t0 = k + 1
            break
    else:
        t0 = max(m, t_pk - 20)
    # Check continuation trough inside [t0..t_pk-1]
    for k in range(t_pk - 1, max(m + 1, t0), -1):
        if dg_fm[k] <= 0.0 and dg_fm[k + 1] > 0.0 and float(np.min(vF[max(t0, k - 3) : k + 1])) <= 0.0:
            t0 = k
            break

    s1_len = max(1, t_pk - t0)
    s2_len = max(1, j - t_pk)
    pk_g = float(g_fm[t_pk])
    pb_slice = slice(t_pk + 1, j + 1)
    pb_in = slice(t_pk + 1, j) if j > t_pk + 1 else pb_slice

    min_g_pb = float(np.min(g_fm[pb_slice]))
    retrace = (pk_g - min_g_pb) / max(pk_g, 1e-12)
    min_vf_pb = float(np.min(vF[pb_in]))
    idx_min_vf = t_pk + 1 + int(np.argmin(vF[pb_in]))
    vf_over_vm_trough = min_vf_pb / max(float(vM[idx_min_vf]), 1e-12)
    min_ext_f = float(np.min(ext_f[pb_slice]))

    raw_nr = 0
    prev_n = False
    for vv in vF[pb_in]:
        cn = bool(vv <= 0.0)
        if cn and not prev_n:
            raw_nr += 1
        prev_n = cn

    vm_s2 = vM[pb_slice]
    min_vm_s2 = float(np.min(vm_s2))
    vm_j_vs_prev = float(vM[j] - vM[j - 1])
    vm_is_s2_min_and_falling = bool(vM[j] <= min_vm_s2 and vM[j] < vM[j - 1])

    wave_m = d * M[t0 : j + 1]
    lw = len(wave_m)
    if lw >= 3:
        kw = np.arange(lw, dtype=np.float64)
        chord = wave_m[0] + (wave_m[-1] - wave_m[0]) * kw / float(lw - 1)
        ch_abv = float(np.max(wave_m - chord)) / aj
        slope, intercept = np.polyfit(kw, wave_m, 1)
        ss_res = float(np.sum((wave_m - (slope * kw + intercept)) ** 2))
        ss_tot = float(np.sum((wave_m - np.mean(wave_m)) ** 2))
        r2_m = 1.0 - ss_res / max(ss_tot, 1e-12)
    else:
        ch_abv = 0.0
        r2_m = 1.0

    g_ms_pk = float(g_ms[t_pk]) / aj if np.isfinite(g_ms[t_pk]) else None
    g_ms_j = float(g_ms[j]) / aj if np.isfinite(g_ms[j]) else None
    min_dg_ms_s2 = float(np.nanmin(dg_ms[t_pk : j + 1])) / aj if np.any(np.isfinite(dg_ms[t_pk : j + 1])) else None
    dg_ms_j = float(dg_ms[j]) / aj if np.isfinite(dg_ms[j]) else None

    vf_wave = vF[t0 : j + 1]
    vm_wave = vM[t0 : j + 1]
    bend_ratio_fm = float(np.max(vf_wave) - np.min(vf_wave)) / max(float(np.max(vm_wave) - np.min(vm_wave)), 1e-12)

    th_f = np.arctan(vf_wave / aj)
    th_m = np.arctan(vm_wave / aj)
    dth_f = float(np.max(th_f[: s1_len + 1]) - np.min(th_f[s1_len:]))
    dth_m = float(np.max(th_m) - np.min(th_m))

    return {
        "s1_len": int(s1_len),
        "s2_len": int(s2_len),
        "pk_g_atr": round(pk_g / aj, 3),
        "retrace": round(retrace, 3),
        "min_vf_pb_atr": round(min_vf_pb / aj, 3),
        "vf_over_vm_trough": round(vf_over_vm_trough, 3),
        "raw_neg_runs": int(raw_nr),
        "min_ext_vs_f_atr": round(min_ext_f / aj, 3),
        "min_vm_s2_atr": round(min_vm_s2 / aj, 3),
        "vm_at_j_atr": round(float(vM[j]) / aj, 3),
        "vm_at_j_vs_prev_atr": round(vm_j_vs_prev / aj, 3),
        "vm_is_s2_min_and_falling": vm_is_s2_min_and_falling,
        "chord_max_above_atr": round(ch_abv, 3),
        "r2_m": round(r2_m, 4),
        "g_ms_at_pk_atr": round(g_ms_pk, 3) if g_ms_pk is not None else None,
        "g_ms_at_j_atr": round(g_ms_j, 3) if g_ms_j is not None else None,
        "min_dg_ms_s2_atr": round(min_dg_ms_s2, 3) if min_dg_ms_s2 is not None else None,
        "dg_ms_at_j_atr": round(dg_ms_j, 3) if dg_ms_j is not None else None,
        "vs_at_j_atr": round(float(vS[j]) / aj, 3) if np.isfinite(vS[j]) else None,
        "bend_ratio_fm": round(bend_ratio_fm, 2),
        "dth_F": round(dth_f, 3),
        "dth_M": round(dth_m, 3),
        "dth_ratio": round(dth_f / max(dth_m, 1e-6), 2),
    }


def eval_window_all_models(
    sub_bars: List[Dict[str, Any]],
    side: int,
    triad: Tuple[int, int, int],
    anchor_sub_idx: int,
    max_tol: int = 6,
) -> Dict[str, Any]:
    o, h, l, c, _ = bars_to_arrays(sub_bars)
    pack_geo = geo.prepare_series(o, h, l, c)
    pack_d1 = d1_mod.compute_series_pack(sub_bars)

    out: Dict[str, Any] = {}
    d1_hits = d1_mod.scan_d1_diff_breathing(sub_bars, side, triad, pack_d1)
    d1_offs = [int(x["decision_idx"]) - anchor_sub_idx for x in d1_hits if abs(int(x["decision_idx"]) - anchor_sub_idx) <= max_tol]
    out["D1_DiffBreathing"] = {
        "offs_w6": d1_offs,
        "hit_j0": 0 in d1_offs,
        "hit_w2": any(abs(x) <= 2 for x in d1_offs),
        "hit_w4": any(abs(x) <= 4 for x in d1_offs),
        "hit_w6": len(d1_offs) > 0,
    }

    for form in geo.ALL_FORMULATIONS:
        evs = geo.scan_duckhead_geo_v2(o, h, l, c, side, triad, form, pack=pack_geo)
        offs = [int(x["j"]) - anchor_sub_idx for x in evs if abs(int(x["j"]) - anchor_sub_idx) <= max_tol]
        modes = [str(x["shape_mode"]) for x in evs if abs(int(x["j"]) - anchor_sub_idx) <= max_tol]
        out[form] = {
            "offs_w6": offs,
            "modes_w6": modes,
            "hit_j0": 0 in offs,
            "hit_w2": any(abs(x) <= 2 for x in offs),
            "hit_w4": any(abs(x) <= 4 for x in offs),
            "hit_w6": len(offs) > 0,
        }
    return out


def main() -> None:
    t0_wall = time.time()
    RUN_DIR.mkdir(parents=True, exist_ok=True)

    series_cache: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

    def get_latest(contract_id: str, tf: str) -> List[Dict[str, Any]]:
        k = (contract_id, tf)
        if k not in series_cache:
            series_cache[k] = load_bars_latest(contract_id, tf)
        return series_cache[k]

    print("[Run 175] Step 1: Running P0 checks (AST, 30-pt truncation, affine mirror)...", flush=True)
    p0 = run_p0_checks(series_cache)
    print(f"[Run 175] P0 PASS: trunc_sigs={p0['truncation_signals_checked']}, mirror_sigs={p0['mirror_signals_checked']}", flush=True)

    # 2. Load 14 positive targets (11 classic segments + 3 new) + S-0655 excluded ref
    target_specs = [
        ("STR-V2-0012/S-0584", "classic", "S-0584", None, (10, 20, 35)),
        ("STR-V2-0012/S-0622", "classic", "S-0622", None, (10, 20, 35)),
        ("STR-V2-0012/S-0628", "classic", "S-0628", None, (10, 20, 35)),
        ("STR-V2-0012/S-0623", "classic", "S-0623", None, (10, 20, 35)),
        ("STR-V2-0012/S-0624", "classic", "S-0624", None, (10, 20, 35)),
        ("STR-V2-0012/S-0476", "classic", "S-0476", None, (10, 20, 35)),
        ("STR-V2-0012/S-0388", "classic", "S-0388", None, (10, 20, 35)),
        ("STR-V2-0012/S-0060", "classic", "S-0060", None, (10, 20, 35)),
        ("STR-V2-0012/S-0393", "classic", "S-0393", None, (10, 20, 35)),
        ("STR-V2-0012/S-0654 (10-22)", "classic", "S-0654", 1792641600, (10, 20, 35)),
        ("STR-V2-0012/S-0654 (11-11 r1)", "classic", "S-0654", 1794398400, (5, 10, 20)),
        ("STR-V2-0012/S-0653", "new_pos", "S-0653", None, (10, 20, 35)),
        ("STR-V2-0012/S-0656", "new_pos", "S-0656", None, (20, 35, 60)),
        ("STR-V2-0012/S-0657", "new_pos", "S-0657", None, (5, 10, 20)),
        ("STR-V2-0012/S-0655 (excl)", "excluded", "S-0655", None, (10, 20, 35)),
    ]

    sample_rows: List[Dict[str, Any]] = []
    for label, grp, sid, mjt_ov, triad in target_specs:
        d = json.loads((SAMPLES_DIR / f"{sid}.json").read_text(encoding="utf-8"))
        cid = str(d.get("contract_id") or d.get("symbol"))
        tf = str(d["timeframe"])
        side = 1 if d.get("direction") == "long" else -1
        mjt = int(mjt_ov or d["main_judgment_time"])
        bars = get_latest(cid, tf)
        times = [int(b["time"]) for b in bars]
        idx = times.index(mjt) if mjt in times else min(range(len(times)), key=lambda i: abs(times[i] - mjt))
        s0 = max(0, idx - 350)
        sub = bars[s0 : min(len(bars), idx + 10)]
        sub_j = idx - s0
        anatomy = compute_point_anatomy(sub, side, triad, sub_j)
        evals = eval_window_all_models(sub, side, triad, sub_j, max_tol=6)
        sample_rows.append({
            "label": label,
            "group": grp,
            "contract_id": cid,
            "tf": tf,
            "direction": "long" if side == 1 else "short",
            "triad": f"{triad[0]}-{triad[1]}-{triad[2]}",
            "anchor_ts": int(times[idx]),
            "anchor_dt": fmt_ts(int(times[idx])),
            "anatomy": anatomy,
            "models": evals,
        })

    # 3. Load 10 judged cards from d1_diff_breathing_r1
    d1_queue = json.loads(D1_QUEUE_PATH.read_text(encoding="utf-8"))
    d1_judg_map: Dict[str, Dict[str, str]] = {}
    for line in D1_JUDG_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row.get("entry_rating"):
            d1_judg_map[row["card_id"]] = {"rating": row["entry_rating"], "note": row.get("note", "")}

    d1_rows: List[Dict[str, Any]] = []
    for sig in d1_queue["signals"]:
        sig_id = sig["signal_id"]
        if sig_id not in d1_judg_map:
            continue
        cid = str(sig.get("contract_id") or sig["symbol"])
        tf = str(sig["timeframe"])
        side = 1 if sig["direction"] == "long" else -1
        triad = tuple(int(x) for x in sig["highlight_mas"]["micro"])
        ts = int(sig["signal_time"])
        bars = get_latest(cid, tf)
        times = [int(b["time"]) for b in bars]
        idx = times.index(ts) if ts in times else min(range(len(times)), key=lambda i: abs(times[i] - ts))
        s0 = max(0, idx - 350)
        sub = bars[s0 : min(len(bars), idx + 6)]
        sub_j = idx - s0
        anatomy = compute_point_anatomy(sub, side, triad, sub_j)
        evals = eval_window_all_models(sub, side, triad, sub_j, max_tol=2)
        d1_rows.append({
            "card_id": sig_id,
            "card_num": sig_id.split("_")[2],
            "rating": d1_judg_map[sig_id]["rating"],
            "note": d1_judg_map[sig_id]["note"],
            "contract_id": cid,
            "tf": tf,
            "direction": sig["direction"],
            "triad": f"{triad[0]}-{triad[1]}-{triad[2]}",
            "signal_ts": ts,
            "signal_dt": fmt_ts(ts),
            "anatomy": anatomy,
            "models": evals,
        })

    # 4. Audit all 72 historical reviewed cards (37 not_good, 33 good, 2 not_sure) with cached strict bars
    print("[Run 175] Step 2: Auditing 72 historical reviewed cards...", flush=True)
    res171 = json.loads((R171_DIR / "results.json").read_text(encoding="utf-8"))
    p1_171 = res171["p1_anatomy_and_recall"]
    strict_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[int]]] = {}
    hist_summary: Dict[str, Dict[str, int]] = {
        m: {"good_j0": 0, "good_w2": 0, "ng_j0": 0, "ng_w2": 0, "ns_j0": 0, "ns_w2": 0}
        for m in ("D1_DiffBreathing", *geo.ALL_FORMULATIONS)
    }
    hist_ng_leaks: Dict[str, List[Dict[str, Any]]] = {m: [] for m in ("D1_DiffBreathing", *geo.ALL_FORMULATIONS)}
    hist_counts = Counter()

    for key in ("r170_round3_20_audit", "r169_round2_20_audit", "r166_round1_20_audit", "r165_blind_audit"):
        rows = p1_171[key]["rows"] if isinstance(p1_171[key], dict) else p1_171[key]
        for row in rows:
            rt = row.get("rating")
            if rt not in ("good", "not_good", "not_sure"):
                continue
            hist_counts[rt] += 1
            sym = row["symbol"].replace("tianqin:", "")
            tf = row["tf"]
            side = 1 if row["direction"] == "long" else -1
            ts = int(re.search(r"_(\d{9,11})_(long|short)$", row["card_id"]).group(1))
            if (sym, tf) not in strict_cache:
                bs = r171.load_bars_strict(sym, tf, CUTOFF_TS_171)
                strict_cache[(sym, tf)] = (bs, [int(b["time"]) for b in bs])
            bs, ts_list = strict_cache[(sym, tf)]
            j_idx = min(range(len(ts_list)), key=lambda i: abs(ts_list[i] - ts))
            s0 = max(0, j_idx - 220)
            sub = bs[s0 : min(len(bs), j_idx + 4)]
            sub_j = j_idx - s0
            ev = eval_window_all_models(sub, side, (10, 20, 35), sub_j, max_tol=2)
            rk = "good" if rt == "good" else ("ng" if rt == "not_good" else "ns")
            for m in ("D1_DiffBreathing", *geo.ALL_FORMULATIONS):
                if ev[m]["hit_j0"]:
                    hist_summary[m][f"{rk}_j0"] += 1
                if ev[m]["hit_w2"]:
                    hist_summary[m][f"{rk}_w2"] += 1
                    if rt == "not_good":
                        hist_ng_leaks[m].append({
                            "card_id": row["card_id"],
                            "offs": ev[m]["offs_w6"],
                            "j0": ev[m]["hit_j0"],
                            "note": row.get("zpj_note", ""),
                        })

    # 5. Full-universe scan across domestic + MT4 (recent 900 bars per series, all 3 triads)
    print("[Run 175] Step 3: Scanning universe (13 instruments x TFs x 3 triads)...", flush=True)
    scan_universe = [
        ("tianqin:KQ.i@SHFE.rb", "螺纹钢", ("15m", "60m", "240m", "1d")),
        ("tianqin:KQ.i@DCE.m", "豆粕", ("15m", "60m", "120m", "1d")),
        ("tianqin:KQ.i@CZCE.TA", "PTA", ("15m", "30m", "120m", "2d")),
        ("tianqin:KQ.i@DCE.p", "棕榈油", ("10m", "30m", "60m", "240m")),
        ("tianqin:KQ.i@CZCE.OI", "菜油", ("15m", "60m", "120m", "1d")),
        ("tianqin:KQ.i@CZCE.SA", "纯碱", ("10m", "30m", "120m", "1d")),
        ("tianqin:KQ.i@CZCE.SH", "烧碱", ("5m", "15m", "60m", "240m")),
        ("tianqin:KQ.i@GFEX.lc", "碳酸锂", ("10m", "30m", "60m", "240m")),
        ("tianqin:KQ.i@CFFEX.IM", "中证1000", ("15m", "60m", "120m", "1d")),
        ("tianqin:KQ.i@SHFE.sn", "沪锡", ("15m", "60m", "240m")),
        ("mt4:XAUUSD", "国际黄金", ("10m", "15m", "60m", "240m")),
        ("mt4:OILUSD", "美原油", ("10m", "15m", "60m", "240m")),
        ("mt4:USDCNH", "离岸人民币", ("10m", "15m", "60m", "240m")),
    ]

    d1_prior_keys = {
        (str(s.get("contract_id") or s["symbol"]), str(s["timeframe"]), int(s["signal_time"]))
        for s in d1_queue["signals"]
    }

    universe_counts: Dict[str, Dict[str, int]] = {
        m: {"5-10-20": 0, "10-20-35": 0, "20-35-60": 0, "total": 0}
        for m in ("D1_DiffBreathing", *geo.ALL_FORMULATIONS)
    }
    winner_pools: Dict[str, Dict[Tuple[int, int, int], List[Dict[str, Any]]]] = {
        form: {t: [] for t in TRIADS} for form in geo.ALL_FORMULATIONS
    }
    scanned_bars_total = 0

    for cid, cname, tfs in scan_universe:
        raw_sym = cid.split(":", 1)[1]
        for tf in tfs:
            bars = get_latest(cid, tf)
            if len(bars) < 120:
                continue
            if len(bars) > 1200:
                bars = bars[-1200:]
            start_cut = max(80, len(bars) - 900)
            scanned_bars_total += len(bars) - start_cut
            o, h, l, c, ts_arr = bars_to_arrays(bars)
            tick = dhc.safe_tick(raw_sym, bars)
            pack_geo = geo.prepare_series(o, h, l, c)
            pack_d1 = d1_mod.compute_series_pack(bars)

            for tri in TRIADS:
                tri_str = f"{tri[0]}-{tri[1]}-{tri[2]}"
                for side in (1, -1):
                    d1_hits = [x for x in d1_mod.scan_d1_diff_breathing(bars, side, tri, pack_d1) if int(x["decision_idx"]) >= start_cut]
                    universe_counts["D1_DiffBreathing"][tri_str] += len(d1_hits)
                    universe_counts["D1_DiffBreathing"]["total"] += len(d1_hits)

                    for form in geo.ALL_FORMULATIONS:
                        hits = geo.scan_duckhead_geo_v2(o, h, l, c, side, tri, form, min_j=start_cut, pack=pack_geo)
                        universe_counts[form][tri_str] += len(hits)
                        universe_counts[form]["total"] += len(hits)
                        for ev in hits:
                            j = int(ev["j"])
                            t_pk = int(ev["t_pk"])
                            sig_ts = int(ts_arr[j])
                            if (cid, tf, sig_ts) in d1_prior_keys:
                                continue
                            sl_eff, risk = dhc.compute_unified_stop(h, l, c, t_pk, j, side, tick)
                            if risk / tick < 8.0:
                                continue
                            winner_pools[form][tri].append({
                                "symbol": raw_sym,
                                "contract_id": cid,
                                "name": cname,
                                "tf": tf,
                                "signal_time": sig_ts,
                                "dt": fmt_ts(sig_ts),
                                "side": side,
                                "direction": "long" if side == 1 else "short",
                                "triad": list(tri),
                                "triad_str": tri_str,
                                "shape_mode": ev["shape_mode"],
                                "s1_len": ev["s1_len"],
                                "s2_len": ev["s2_len"],
                                "pk_g_atr": ev["pk_g_atr"],
                                "tr_g_atr": ev["tr_g_atr"],
                                "g_ms_atr": ev["g_ms_atr"],
                                "entry_price": float(c[j]),
                                "sl_price": float(sl_eff),
                                "risk_points": float(risk),
                                "tick_size": float(tick),
                                "stop_ticks": round(risk / tick, 2),
                            })

    # 6. Build scoreboard & select winning formulation
    scoreboard: Dict[str, Dict[str, Any]] = {}
    for m in ("D1_DiffBreathing", *geo.ALL_FORMULATIONS):
        cl = [r for r in sample_rows if r["group"] == "classic"]
        nw = [r for r in sample_rows if r["group"] == "new_pos"]
        ex = [r for r in sample_rows if r["group"] == "excluded"]
        d1_g = [r for r in d1_rows if r["rating"] == "good"]
        d1_ng = [r for r in d1_rows if r["rating"] == "not_good"]
        scoreboard[m] = {
            "classic_11_j0": sum(1 for r in cl if r["models"][m]["hit_j0"]),
            "classic_11_w2": sum(1 for r in cl if r["models"][m]["hit_w2"]),
            "classic_11_w4": sum(1 for r in cl if r["models"][m]["hit_w4"]),
            "new_pos_3_w4": sum(1 for r in nw if r["models"][m]["hit_w4"]),
            "new_pos_3_w6": sum(1 for r in nw if r["models"][m]["hit_w6"]),
            "total_pos_14_w4": sum(1 for r in (cl + nw) if r["models"][m]["hit_w4"]),
            "total_pos_14_w6": sum(1 for r in (cl + nw) if r["models"][m]["hit_w6"]),
            "d1_good_5_w2": sum(1 for r in d1_g if r["models"][m]["hit_w2"]),
            "d1_not_good_5_w2": sum(1 for r in d1_ng if r["models"][m]["hit_w2"]),
            "s0655_excl_w6": sum(1 for r in ex if r["models"][m]["hit_w6"]),
            "hist_ng_37_j0": hist_summary[m]["ng_j0"],
            "hist_ng_37_w2": hist_summary[m]["ng_w2"],
            "hist_good_j0": hist_summary[m]["good_j0"],
            "hist_good_w2": hist_summary[m]["good_w2"],
            "hist_ns_j0": hist_summary[m]["ns_j0"],
            "universe_counts": universe_counts[m],
        }

    # Winner rule from plan: 0/5 on D1 not_good, <= 3/37 hist_ng_j0, highest classic + new_pos recall
    eligible = [
        f for f in geo.ALL_FORMULATIONS
        if scoreboard[f]["d1_not_good_5_w2"] == 0 and scoreboard[f]["hist_ng_37_j0"] <= 3
    ]
    assert eligible, f"No formulation met eligibility criteria: {scoreboard}"
    winner = max(
        eligible,
        key=lambda f: (
            scoreboard[f]["total_pos_14_w4"],
            scoreboard[f]["d1_good_5_w2"],
            -scoreboard[f]["hist_ng_37_j0"],
            -scoreboard[f]["hist_ng_37_w2"],
        ),
    )
    print(f"[Run 175] Selected Winner: {winner} | Scoreboard={scoreboard[winner]}", flush=True)

    # 7. Export 30 fresh blind cards (10 per triad) for Workbench queue duckhead_geo_v2_r1
    rng_pick = random.Random(RNG_SEED)
    picked_cards: List[Dict[str, Any]] = []
    used_sym_tf: Counter = Counter()
    used_sym: Counter = Counter()
    used_events: set[Tuple[str, str, int]] = set()

    for tri in TRIADS:
        pool = list(winner_pools[winner][tri])
        rng_pick.shuffle(pool)
        # Prefer diverse symbol+tf & both Bent/Shallow modes if available, max 1 per (contract_id, tf) first, then relax
        bent_pool = [x for x in pool if x["shape_mode"] == "Bent"]
        shallow_pool = [x for x in pool if x["shape_mode"] == "Shallow"]
        interleaved: List[Dict[str, Any]] = []
        # Aim up to 3 Shallow + 7 Bent per triad if available, else fill from remaining
        max_sh = min(3, len(shallow_pool))
        interleaved.extend(shallow_pool[:max_sh])
        interleaved.extend(bent_pool)
        interleaved.extend(shallow_pool[max_sh:])

        cnt = 0
        for pass_cap in (1, 2):
            for cand in interleaved:
                if cnt >= 10:
                    break
                ek = (cand["contract_id"], cand["tf"], cand["signal_time"])
                if ek in used_events:
                    continue
                if pass_cap == 1 and (used_sym_tf[(cand["contract_id"], cand["tf"])] >= 1 or used_sym[cand["contract_id"]] >= 3):
                    continue
                if pass_cap == 2 and used_sym_tf[(cand["contract_id"], cand["tf"])] >= 2:
                    continue
                used_events.add(ek)
                used_sym_tf[(cand["contract_id"], cand["tf"])] += 1
                used_sym[cand["contract_id"]] += 1
                picked_cards.append(cand)
                cnt += 1
            if cnt >= 10:
                break

    assert len(picked_cards) == 30, f"Expected 30 cards, got {len(picked_cards)}"
    rng_pick.shuffle(picked_cards)

    signals_json: List[Dict[str, Any]] = []
    for idx, x in enumerate(picked_cards, 1):
        sym_clean = x["symbol"].replace("KQ.i@", "").replace(".", "_")
        sig_id = f"R175_{winner[:2]}_{idx:02d}_{sym_clean}_{x['tf']}_{x['signal_time']}_{x['direction']}"
        mode_cn = "真弯谷" if x["shape_mode"] == "Bent" else "弧形浅弯"
        dir_cn = "多" if x["side"] == 1 else "空"
        strat_lbl = f"🎯 均线组 MA {x['triad_str']} ({mode_cn})"
        signals_json.append({
            "signal_id": sig_id,
            "symbol": x["symbol"],
            "contract_id": x["contract_id"],
            "name": x["name"],
            "timeframe": x["tf"],
            "micro_tf": x["tf"],
            "macro_tf": x["tf"],
            "signal_time": x["signal_time"],
            "direction": x["direction"],
            "pair_role": (
                f"[#{idx:02d} · 🎯 看 MA {x['triad_str']} · {mode_cn}] {x['name']} {x['tf']} {dir_cn} "
                f"(s1={x['s1_len']}K, s2={x['s2_len']}K, 峰{x['pk_g_atr']:.2f}A->谷{x['tr_g_atr']:.2f}A, g_ms={x['g_ms_atr']:+.2f}A)"
            ),
            "entry_price": x["entry_price"],
            "sl_price": x["sl_price"],
            "risk_points": x["risk_points"],
            "tick_size": x["tick_size"],
            "stop_ticks": x["stop_ticks"],
            "highlight_mas": {"micro": x["triad"]},
            "strategy_id": strat_lbl,
            "metrics": {
                "strategy_id": strat_lbl,
                "formulation": winner,
                "triad": x["triad_str"],
                "shape_mode": x["shape_mode"],
                "s1_len": x["s1_len"],
                "s2_len": x["s2_len"],
                "pk_g_atr": x["pk_g_atr"],
                "tr_g_atr": x["tr_g_atr"],
                "g_ms_atr": x["g_ms_atr"],
                "R": None,
            },
            "positions": [],
        })

    queue_doc = {
        "queue_id": QUEUE_ID,
        "title": f"Run175 {winner} 老鸭头三刻度(5-10-20/10-20-35/20-35-60) 第1轮30卡盲审",
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "note": (
            f"Run 175 winner={winner}. 30 fresh blind cards (10 per bucket 5-10-20 / 10-20-35 / 20-35-60), "
            f"0 overlap with d1_diff_breathing_r1, strict D-59 R=None, auto highlight_mas per triad."
        ),
        "signals": signals_json,
    }
    QUEUE_OUT.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 8. Validate all 30 queue cards with ModelReview
    rev = mr.ModelReview(ROOT, STRAT_V2_ROOT)
    listed = rev.research_queue_cards(QUEUE_ID)
    assert len(listed["cards"]) == 30, f"Expected 30 cards, got {len(listed['cards'])}"
    r_none_ok = 0
    for c_item in signals_json:
        res_c = rev.research_queue_card(QUEUE_ID, c_item["signal_id"])
        assert res_c["event"]["id"] == c_item["signal_id"]
        if res_c["model"]["R"] is None:
            r_none_ok += 1
    assert r_none_ok == 30
    print(f"[Run 175] Workbench queue validated: {QUEUE_ID} (30/30 OK, R=None 30/30)", flush=True)

    sha_main = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    sha_det = hashlib.sha256((RUN_DIR / "duckhead_geo_v2.py").read_bytes()).hexdigest()[:12]
    out = {
        "run_id": 175,
        "run_dir": str(RUN_DIR.relative_to(ROOT)),
        "script": Path(__file__).name,
        "script_sha12": sha_main,
        "detector_sha12": sha_det,
        "generated_at": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
        "elapsed_sec": round(time.time() - t0_wall, 2),
        "d59_zero_pnl": True,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "p0_checks": p0,
        "samples_and_targets": sample_rows,
        "d1_judged_cards": d1_rows,
        "historical_72_audit": {
            "counts": dict(hist_counts),
            "summary": hist_summary,
            "ng_leaks": hist_ng_leaks,
        },
        "universe_scan": {
            "scanned_bars_total": scanned_bars_total,
            "counts_by_model": universe_counts,
        },
        "scoreboard": scoreboard,
        "winner_formulation": winner,
        "queue": {
            "queue_id": QUEUE_ID,
            "queue_path": str(QUEUE_OUT.relative_to(ROOT)),
            "cards_count": len(signals_json),
            "triad_breakdown": dict(Counter(s["metrics"]["triad"] for s in signals_json)),
            "mode_breakdown": dict(Counter(s["metrics"]["shape_mode"] for s in signals_json)),
            "r_none_count": r_none_ok,
            "model_review_validated": True,
        },
    }
    (RUN_DIR / "results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Run 175] COMPLETE in {out['elapsed_sec']}s -> results.json saved.", flush=True)


if __name__ == "__main__":
    main()
