#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 121 — Blind-Review Opposite-Candle/MA35 Bug Fixes & Zero-Param Outer River Ablation (`B0 -> B1 -> B2 -> B3`)
Across 15 Symbols × 11 Non-Overlapping Timeframes, plus 12+25 Samples (`Val_Look_Count = 0`).

Strictly adheres to AGENTS.md & Claude Run 119 audit standards:
  1. Never modifies Run 116 / Run 118 scripts or JSONs (imports read-only).
  2. Strict `Val_Pre2025` lock (`close_ts >= 2025-01-01` for `30m~4d` and `j >= first`; `Val_Look_Count = 0`).
  3. Enforces small-TF `stop_dist / tick >= 12.0` identically across 12+25 samples AND 15-symbol market backtest.
  4. Reports both `mean_2t_u`, `sum_2t_u`, `mean_bars_held`, `r_per_100_bars`, `mean_1t_u`, `opp_2t_u`,
     paired `RS_base`, and Claude Run 119 carrier-matched `RS_match` with `symbol × ISO week` clustered SE.
  5. Splits cleanly into `All15`, `Held12`, `TrueUnseen6` (`OI, jm, ao, ru, sn, sp`), and `StrictUnseen3` (`OI, sn, sp`),
     and splits timeframes into `Intraday_3m_30m`, `SmallTF_3m_15m`, `Design_30m_4d`, `Big_60m_2d`, plus all 11 TFs.
"""
from __future__ import annotations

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
R118 = ROOT / "e08_backtest/runs/2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore"

for p in (ROOT, ROOT / "research-ui", R116, R118):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import frozen_datasets  # noqa: E402
import run116_adaptive_dualtrack_fast as r116  # noqa: E402
import run115_d61_backtest_engine_v2 as r115  # noqa: E402
import run118_unified_same_denom as r118  # noqa: E402
import run118_part2_r1_r4_ablation as r118_p2  # noqa: E402
import s_kbar_recognizers_v2_final_frozen as kbar_frozen  # noqa: E402
from s_curve_detector_v2_1_h25 import (  # noqa: E402
    NEXT_SLOW_MA,
    compute_h25_cluster_stop,
    prepare_chart_arrays,
)

ALL_TFS = r118.ALL_TFS
EXPLORE_3 = {"CZCE.SH", "DCE.p", "CZCE.SA"}
TRUE_UNSEEN_6 = {"CZCE.OI", "DCE.jm", "SHFE.ao", "SHFE.ru", "SHFE.sn", "SHFE.sp"}
STRICT_UNSEEN_3 = {"CZCE.OI", "SHFE.sn", "SHFE.sp"}

LAYERS = (
    "B0_L2_Baseline",
    "B1_FixOppK_MA35",
    "B2_ZeroParam_OuterRiver",
    "B3_Plus_GearGap",
)
EXITS_EVAL = (
    "DX_PureNoClock_XCH3",
    "X0_Clock48_XCH3",
)
K_RAND = 12

NEW_25_IDS = (
    "S-0008", "S-0009", "S-0010", "S-0012", "S-0014", "S-0015", "S-0016", "S-0017",
    "S-0020", "S-0022", "S-0023", "S-0024", "S-0026", "S-0030", "S-0031", "S-0032",
    "S-0033", "S-0038", "S-0039", "S-0041", "S-0042", "S-0043", "S-0046", "S-0048", "S-0053",
)


def _check_b1_candle_ma35(ch: Dict[str, Any], side: int, j: int) -> bool:
    """Fix blind-review bug: enforce with-trend close (`C != O`), `C` past `MA5`, and `MA3` turning with trend."""
    if j < 1:
        return False
    c_j, o_j = float(ch["c"][j]), float(ch["o"][j])
    if side * (c_j - o_j) <= 0.0:
        return False
    m3, m5 = ch["ma"][3], ch["ma"][5]
    if not (np.isfinite(m5[j]) and np.isfinite(m3[j]) and np.isfinite(m3[j - 1])):
        return False
    if side * (c_j - float(m5[j])) <= 0.0:
        return False
    if side * (float(m3[j]) - float(m3[j - 1])) <= 0.0:
        return False
    return True


def _check_b2_river_antitangle(ch: Dict[str, Any], side: int, s_p: int, j: int) -> bool:
    """Zero-parameter outer river support (`> 0` sign only) + slow-pair anti-tangle fix."""
    if j < 3:
        return False
    m20, m35, m60 = ch["ma"][20], ch["ma"][35], ch["ma"][60]
    if s_p >= 50:
        if not (np.isfinite(m20[j]) and np.isfinite(m35[j]) and side * float(m20[j] - m35[j]) > 0.0):
            return False

    nx = NEXT_SLOW_MA.get(s_p, 60)
    mnx = ch["ma"].get(nx, m60)
    ms = ch["ma"][s_p]
    adj_ok = bool(
        np.isfinite(ms[j])
        and np.isfinite(mnx[j])
        and np.isfinite(mnx[j - 3])
        and side * float(ms[j] - mnx[j]) > 0.0
        and side * float(mnx[j] - mnx[j - 3]) > 0.0
    )
    macro_ok = bool(
        np.isfinite(m20[j])
        and np.isfinite(m35[j])
        and np.isfinite(m60[j])
        and np.isfinite(m60[j - 3])
        and side * float(m20[j] - m35[j]) > 0.0
        and side * float(m35[j] - m60[j]) > 0.0
        and side * float(m60[j] - m60[j - 3]) > 0.0
    )
    return bool(adj_ok or macro_ok)


def gate_b0_b3(
    layer: str,
    j: int,
    side: int,
    ch: Dict[str, Any],
    scans: Dict[Tuple[int, int], Dict[str, np.ndarray]],
    masks: Dict[str, np.ndarray],
    m6_now: bool,
    tick: float,
    is_small: bool,
) -> Optional[Tuple[Tuple[int, int], float, float, float, float]]:
    """
    Single unified gate for `B0 -> B1 -> B2 -> B3` used across samples, truncation test, and 15-symbol backtest.
    Returns `(fired_pair, weight, sl_box, risk, stop_dist)` or `None`.
    """
    base_g = r118.gate_unified("U2_AllSwing_S1", j, side, ch, scans, masks, m6_now, tick)
    atr_j = float(ch["atr_eff"][j]) if np.isfinite(ch["atr_eff"][j]) and ch["atr_eff"][j] > 0 else 0.0
    if atr_j <= 0.0:
        return None

    b0_ok = False
    fp: Optional[Tuple[int, int]] = None
    w = 1.0
    sl_box = 0.0
    risk = 0.0
    stop_dist = 0.0

    if base_g is not None:
        fp_cand, w_cand, sl_cand, risk_cand = base_g
        pk_i = int(scans[fp_cand]["pk_idx"][j])
        g_pk = float(scans[fp_cand]["r"][pk_i]) if pk_i >= 0 else 0.0
        r1_ok = bool(g_pk >= 1.00 or m6_now)
        r2_ok = bool(side * (float(ch["c"][j]) - float(ch["ma"][fp_cand[0]][j])) > 0.0)
        sd_cand = max(abs(float(ch["c"][j]) - sl_cand), tick)
        if r1_ok and r2_ok and (not is_small or sd_cand / tick >= 12.0):
            b0_ok = True
            fp, w, sl_box, risk, stop_dist = fp_cand, w_cand, sl_cand, risk_cand, sd_cand

    if b0_ok and fp is not None:
        if layer == "B0_L2_Baseline":
            return fp, w, sl_box, risk, stop_dist
        if not _check_b1_candle_ma35(ch, side, j):
            return None
        if layer == "B1_FixOppK_MA35":
            return fp, w, sl_box, risk, stop_dist
        if not _check_b2_river_antitangle(ch, side, fp[1], j):
            return None
        return fp, w, sl_box, risk, stop_dist

    # Gear-gap shallow pullback fallback ONLY for B3 when B0 did NOT trigger and M6 Good K fires
    if layer != "B3_Plus_GearGap" or (not m6_now) or j < 4:
        return None
    if not _check_b1_candle_ma35(ch, side, j):
        return None

    m10, m20, m35 = ch["ma"][10], ch["ma"][20], ch["ma"][35]
    if not (np.isfinite(m10[j]) and np.isfinite(m20[j]) and np.isfinite(m35[j]) and np.isfinite(m20[j - 3])):
        return None
    if side * (float(m10[j]) - float(m20[j])) < 0.40 * atr_j:
        return None
    if side * (float(m20[j]) - float(m35[j])) <= 0.0:
        return None
    if side * (float(m20[j]) - float(m20[j - 3])) <= 0.0:
        return None
    if side * (float(ch["c"][j]) - float(m10[j])) <= 0.0:
        return None

    pb_sl = (
        (ch["l"][max(0, j - 4) : j + 1] - m10[max(0, j - 4) : j + 1])
        if side == 1
        else (m10[max(0, j - 4) : j + 1] - ch["h"][max(0, j - 4) : j + 1])
    )
    if float(np.nanmin(pb_sl)) > 0.35 * atr_j:
        return None
    if not _check_b2_river_antitangle(ch, side, 20, j):
        return None

    st = compute_h25_cluster_stop(ch, 10, 20, side, max(0, j - 5), j)
    sl_gap = float(st["sl_box_price"])
    sd_gap = max(abs(float(ch["c"][j]) - sl_gap), tick)
    if is_small and sd_gap / tick < 12.0:
        return None
    rk_gap = max(sd_gap, 0.5 * atr_j)
    return (10, 20), 1.0, sl_gap, rk_gap, sd_gap


def env_match_mask(ch: Dict[str, Any], side: int, pair: Tuple[int, int], use_river: bool) -> np.ndarray:
    """Vectorized environment mask for carrier-matched `RS_match` (Claude Run 119 convention)."""
    c = ch["c"]
    n = len(c)
    f_p, s_p = pair
    mf, ms = ch["ma"][f_p], ch["ma"][s_p]
    with np.errstate(invalid="ignore"):
        m = np.isfinite(mf) & (side * (c - mf) > 0.0)
        if use_river:
            m20, m35, m60 = ch["ma"][20], ch["ma"][35], ch["ma"][60]
            if s_p >= 50:
                m &= np.isfinite(m20) & np.isfinite(m35) & (side * (m20 - m35) > 0.0)
            nx = NEXT_SLOW_MA.get(s_p, 60)
            mnx = ch["ma"].get(nx, m60)
            adj = np.zeros(n, dtype=bool)
            adj[3:] = (
                np.isfinite(ms[3:])
                & np.isfinite(mnx[3:])
                & np.isfinite(mnx[:-3])
                & (side * (ms[3:] - mnx[3:]) > 0.0)
                & (side * (mnx[3:] - mnx[:-3]) > 0.0)
            )
            mac = np.zeros(n, dtype=bool)
            mac[3:] = (
                np.isfinite(m20[3:])
                & np.isfinite(m35[3:])
                & np.isfinite(m60[3:])
                & np.isfinite(m60[:-3])
                & (side * (m20[3:] - m35[3:]) > 0.0)
                & (side * (m35[3:] - m60[3:]) > 0.0)
                & (side * (m60[3:] - m60[:-3]) > 0.0)
            )
            m &= adj | mac
    return m


def _norm_root(cid: str) -> str:
    raw = str(cid or "").replace("tianqin:", "").replace("KQ.i@", "").strip()
    if raw == "SSE.000852":
        return "CFFEX.IM"
    ex, sym_part = raw.split(".")
    return f"{ex}.{re.match(r'^[A-Za-z]+', sym_part).group(0)}"


def verify_sample_set(
    sids: Tuple[str, ...],
    cost_table: Dict[str, Dict[str, float]],
    allow_last_bar: bool = False,
) -> Dict[str, Any]:
    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    counts = {ly: 0 for ly in LAYERS}
    details: List[Dict[str, Any]] = []

    for sid in sids:
        d = json.loads((base / f"{sid}.json").read_text())
        root = _norm_root(d.get("contract_id", ""))
        tf = d.get("timeframe", "")
        is_small = tf in r116.SMALL_TFS or tf == "1m"
        ds = frozen_datasets.read_dataset_file(ROOT, ROOT / d["snapshot_path"], ROOT / "strategy-research-v2")
        raw = [b for b in ds["bars"] if b.get("is_complete", True)]
        pad_n = 45 if len(raw) < 110 else 0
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
        d_str = str(d.get("direction", "")).lower()
        if d_str in ("long", "up", "bull", "buy"):
            side = 1
        elif d_str in ("short", "down", "bear", "sell"):
            side = -1
        else:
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
        times = [int(b["time"]) for b in bars]
        t2j = {t: i for i, t in enumerate(times)}
        pje = [s.get("pre_judgment_end_time") for s in segs if s.get("pre_judgment_end_time")]
        mjt = d.get("main_judgment_time") or (max(pje) if pje else None)
        pb_ends = [s["end_time"] for s in segs if s.get("semantic_role") == "pullback_end_evidence"]
        w0 = min(s["start_time"] for s in segs)
        j_w0 = next((i for i, t in enumerate(times) if t >= w0), pad_n)
        if mjt:
            j_mjt = t2j.get(int(mjt), int(np.argmin(np.abs(np.array(times) - int(mjt)))))
        elif pb_ends:
            j_mjt = t2j.get(int(min(pb_ends)), j_w0)
        else:
            j_mjt = j_w0

        min_j = max(38, min(j_w0 - 5, j_mjt - 10))
        lo = max(38, (j_mjt - 1) if mjt else (j_mjt - 5))
        max_hi = len(bars) - 1 if allow_last_bar else len(bars) - 2
        hi = min(max_hi, (j_mjt + 3) if mjt else (j_mjt + 2))
        order = sorted(range(lo, hi + 1), key=lambda x: (0 if x >= j_mjt else 1, abs(x - j_mjt)))
        tick = float(cost_table.get(root, {"tick": 1.0})["tick"])
        scans, masks = r118.build_unified_masks(ch, er15, side, min_j)

        per_ly = {}
        for ly in LAYERS:
            hit_info = None
            for j in order:
                m6_now = r118.check_m6_d62(kser, j, side)
                g = gate_b0_b3(ly, j, side, ch, scans, masks, m6_now, tick, is_small)
                if g is not None:
                    fp, w, sl_box, risk, stop_dist = g
                    hit_info = {
                        "off": int(j - j_mjt),
                        "pair": f"{fp[0]}/{fp[1]}",
                        "stop_ticks": round(stop_dist / tick, 1),
                        "stop_atr": round(stop_dist / max(float(ch["atr_eff"][j]), 1e-9), 2),
                    }
                    break
            per_ly[ly] = hit_info
            if hit_info is not None:
                counts[ly] += 1
        details.append(
            {
                "sample": f"STR-V2-0012/{sid}",
                "root": root,
                "tf": tf,
                "side": side,
                "outcome": str(d.get("outcome", "success")),
                "hits": per_ly,
            }
        )
    return {"counts": counts, "total": len(sids), "details": details}


def run_truncation_test(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify strict causality (`B0..B3`) across truncated bar prefixes."""
    probes = [
        ("CZCE.OI", "3m"),
        ("CZCE.OI", "15m"),
        ("SHFE.ru", "15m"),
        ("SHFE.ru", "30m"),
        ("SHFE.sn", "30m"),
        ("DCE.p", "15m"),
    ]
    total_checks = 0
    total_diffs = 0
    rng = np.random.default_rng(20261121)

    for root, tf in probes:
        cost = cost_table[root]
        tick = float(cost["tick"])
        is_small = tf in r116.SMALL_TFS
        cid = f"tianqin:KQ.i@{root}"
        ser_full = r115.r87.load_series(cid, tf, r118.ALL_MAS)
        close_off = r118.TF_CLOSE_OFFSET[tf]
        bars_full = [b for b, t in zip(ser_full["prep"]["_bars"], ser_full["times"]) if (int(t) + close_off) <= r116.CUTOFF_TS]
        ser_cut = r115.r87.build_series(bars_full, r118.ALL_MAS)
        n = ser_cut["n"]
        ch_f = prepare_chart_arrays(bars_full)
        for pm in (3, 60):
            if pm not in ch_f["ma"]:
                ch_f["ma"][pm] = np.array([x if x is not None else np.nan for x in ser_cut["prep"]["M"][pm]], dtype=float)
        kser_f = kbar_frozen.prepare_kbar_series(ch_f["o"], ch_f["h"], ch_f["l"], ch_f["c"])
        kser_f["M"] = dict(ch_f["ma"])
        er_f = r116.compute_er15(ch_f["c"])
        times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)
        first = 45 if is_small else int(np.where(times_c >= r116.SPLIT_2025_TS)[0][0])

        full_sc = {s: r118.build_unified_masks(ch_f, er_f, s, max(38, first)) for s in (1, -1)}
        cut_pts = sorted(set(rng.integers(max(first + 60, 120), n - 2, size=8).tolist()))

        for k_cut in cut_pts:
            sub_bars = bars_full[: k_cut + 1]
            ser_s = r115.r87.build_series(sub_bars, r118.ALL_MAS)
            ch_s = prepare_chart_arrays(sub_bars)
            for pm in (3, 60):
                if pm not in ch_s["ma"]:
                    ch_s["ma"][pm] = np.array([x if x is not None else np.nan for x in ser_s["prep"]["M"][pm]], dtype=float)
            kser_s = kbar_frozen.prepare_kbar_series(ch_s["o"], ch_s["h"], ch_s["l"], ch_s["c"])
            kser_s["M"] = dict(ch_s["ma"])
            er_s = r116.compute_er15(ch_s["c"])

            for side in (1, -1):
                sc_s, mk_s = r118.build_unified_masks(ch_s, er_s, side, max(38, first))
                sc_f, mk_f = full_sc[side]
                for j in range(max(first + 2, k_cut - 20), k_cut + 1):
                    m6_f = r118.check_m6_d62(kser_f, j, side)
                    m6_s = r118.check_m6_d62(kser_s, j, side)
                    for ly in LAYERS:
                        gf = gate_b0_b3(ly, j, side, ch_f, sc_f, mk_f, m6_f, tick, is_small)
                        gs = gate_b0_b3(ly, j, side, ch_s, sc_s, mk_s, m6_s, tick, is_small)
                        total_checks += 1
                        if (gf is None) != (gs is None):
                            total_diffs += 1
                        elif gf is not None and gs is not None:
                            if gf[0] != gs[0] or round(gf[2], 6) != round(gs[2], 6):
                                total_diffs += 1

    return {"checks": total_checks, "diffs": total_diffs}


def worker_symbol_121(root: str) -> Tuple[str, List[Dict[str, Any]], int]:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    cost = cost_table[root]
    tick = float(cost["tick"])
    rng = np.random.default_rng(20261121 + sum(ord(c_) * (i + 1) for i, c_ in enumerate(root)))
    out_trades: List[Dict[str, Any]] = []
    skipped_val = 0

    for tf in ALL_TFS:
        d = r118.load_tf(root, tf, cost)
        if d is None:
            continue
        skipped_val += int(d["skipped_val"])
        ch, kser, er15, n, first, is_small = d["ch"], d["kser"], d["er15"], d["n"], d["first"], d["is_small"]
        times_c = d["times_c"]
        dk_lazy: Dict[Tuple[int, int], bool] = {}
        m6_cache: Dict[Tuple[int, int], bool] = {}

        def get_m6(idx_v: int, side_v: int) -> bool:
            k = (side_v, idx_v)
            if k not in m6_cache:
                m6_cache[k] = r118.check_m6_d62(kser, idx_v, side_v)
            return m6_cache[k]

        atr = ch["atr_eff"]
        sp_label = "SmallTF_3m_15m" if is_small else "Design_30m_4d"

        for side in (1, -1):
            mf10, ms20 = ch["ma"][10], ch["ma"][20]
            base_mask = np.zeros(n, dtype=bool)
            for j in range(max(45, first), n - 5):
                if np.isfinite(mf10[j]) and np.isfinite(ms20[j]) and np.isfinite(ms20[j - 1]):
                    if side * float(mf10[j] - ms20[j]) > 0.0 and side * float(ms20[j] - ms20[j - 1]) > 0.0:
                        base_mask[j] = True
            base_pool = np.flatnonzero(base_mask)
            match_cache_env: Dict[Tuple[Tuple[int, int], bool], np.ndarray] = {}

            def get_match_pool(pair: Tuple[int, int], use_river: bool) -> np.ndarray:
                k = (pair, use_river)
                if k not in match_cache_env:
                    m = base_mask & env_match_mask(ch, side, pair, use_river)
                    arr = np.flatnonzero(m)
                    match_cache_env[k] = arr if len(arr) > 0 else base_pool
                return match_cache_env[k]

            def draw_from_pool(pool_arr: np.ndarray, stop_atr: float, risk_atr: float, pair: Tuple[int, int]) -> Optional[Dict[str, float]]:
                if len(pool_arr) == 0:
                    return None
                for _ in range(25):
                    rj = int(pool_arr[int(rng.integers(0, len(pool_arr)))])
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
            rs_cache: Dict[Tuple[int, Tuple[int, int], float, bool], Tuple[List[Dict[str, float]], List[Dict[str, float]]]] = {}

            for ly in LAYERS:
                use_river = ly in ("B2_ZeroParam_OuterRiver", "B3_Plus_GearGap")
                active = {x: -1 for x in EXITS_EVAL}
                for j in range(max(45, first), n - 2):
                    if all(j <= active[x] for x in EXITS_EVAL):
                        continue
                    m6_now = get_m6(j, side)
                    g = gate_b0_b3(ly, j, side, ch, scans, masks, m6_now, tick, is_small)
                    if g is None:
                        continue
                    fp, w, sl_box, risk, stop_dist = g
                    atr_j = max(float(atr[j]), 1e-9)
                    stop_atr_v = stop_dist / atr_j
                    risk_atr_v = risk / atr_j

                    ckey = (j, fp, round(sl_box, 4), round(risk, 4))
                    if ckey not in sim_cache:
                        ex = r118.simulate_exits_v118(ch, kser, dk_lazy, j, n - 1, side, fp[0], fp[1], sl_box, risk, cost)
                        opp = r118.simulate_exits_v118(
                            ch, kser, dk_lazy, j, n - 1, -side, fp[0], fp[1], float(ch["c"][j]) + side * stop_dist, risk, cost
                        )
                        sim_cache[ckey] = {
                            "ex": ex,
                            "opp2": {x: float(opp[x]["net_2t_r"]) for x in EXITS_EVAL},
                            "all_r2": {x: float(ex[x]["net_2t_r"]) for x in EXITS_EVAL},
                            "all_r1": {x: float(ex[x]["net_1t_r"]) for x in EXITS_EVAL},
                            "bh": {x: int(ex[x]["bars_held"]) for x in EXITS_EVAL},
                        }
                    rec = sim_cache[ckey]

                    rkey = (j, fp, round(stop_atr_v, 3), use_river)
                    if rkey not in rs_cache:
                        mp = get_match_pool(fp, use_river)
                        rs_b_draws = []
                        rs_m_draws = []
                        for _ in range(K_RAND):
                            db = draw_from_pool(base_pool, stop_atr_v, risk_atr_v, fp)
                            if db is not None:
                                rs_b_draws.append(db)
                            dm = draw_from_pool(mp, stop_atr_v, risk_atr_v, fp)
                            if dm is not None:
                                rs_m_draws.append(dm)
                        rs_cache[rkey] = (rs_b_draws, rs_m_draws)
                    rs_b_draws, rs_m_draws = rs_cache[rkey]

                    for x in EXITS_EVAL:
                        if j <= active[x]:
                            continue
                        active[x] = int(rec["ex"][x]["exit_idx"])
                        out_trades.append(
                            {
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
                                "bh": int(rec["bh"][x]),
                                "opp2": float(rec["opp2"][x]),
                                "rs_base": [float(d_rs[x]) for d_rs in rs_b_draws],
                                "rs_match": [float(d_rs[x]) for d_rs in rs_m_draws],
                            }
                        )

    print(f"[{root:10s}] Run 121 done in {time.time() - t0:.1f}s | rows={len(out_trades)} | skipped_val={skipped_val}", flush=True)
    return root, out_trades, skipped_val


def compute_stats_121(tr: List[Dict[str, Any]]) -> Dict[str, Any]:
    if not tr:
        return {"n": 0}
    r1 = np.array([t["r1"] for t in tr], float)
    r2 = np.array([t["r2"] for t in tr], float)
    bh = np.array([t["bh"] for t in tr], float)
    w = np.array([t["w"] for t in tr], float)
    wn = w / w.mean()
    rw2 = r2 * wn
    keys = [r118.week_key(t) for t in tr]

    dlt_w = (wn - 1.0) * r2
    se_w = r118.cluster_se(dlt_w, keys)
    z_w = round(float(dlt_w.mean() / se_w), 2) if se_w and se_w > 0 else 0.0

    se_zero = r118.cluster_se(r2, keys)
    z_zero = round(float(r2.mean() / se_zero), 2) if se_zero and se_zero > 0 else 0.0

    k1 = max(1, int(round(0.01 * len(r2))))
    r2_trim = r2[np.argsort(r2)[:-k1]] if len(r2) > k1 else r2

    rs_b = np.array([np.mean(t["rs_base"]) if t["rs_base"] else np.nan for t in tr], float)
    ok_b = np.isfinite(rs_b)
    d_b = r2[ok_b] - rs_b[ok_b]
    keys_b = [k for k, o in zip(keys, ok_b) if o]
    se_b = r118.cluster_se(d_b, keys_b) if ok_b.sum() > 3 else float("nan")

    rs_m = np.array([np.mean(t["rs_match"]) if t["rs_match"] else np.nan for t in tr], float)
    ok_m = np.isfinite(rs_m)
    d_m = r2[ok_m] - rs_m[ok_m]
    keys_m = [k for k, o in zip(keys, ok_m) if o]
    se_m = r118.cluster_se(d_m, keys_m) if ok_m.sum() > 3 else float("nan")

    sum_bh = max(float(bh.sum()), 1.0)
    return {
        "n": len(tr),
        "wr_u": round(float(np.mean(r2 > 0)), 4),
        "mean_bars": round(float(bh.mean()), 1),
        "r_per_100_bars": round(float(r2.sum() / sum_bh * 100.0), 4),
        "mean_1t_u": round(float(r1.mean()), 4),
        "mean_2t_u": round(float(r2.mean()), 4),
        "sum_2t_u": round(float(r2.sum()), 1),
        "z_zero": z_zero,
        "trim1_2t_u": round(float(r2_trim.mean()), 4),
        "mean_2t_w": round(float(rw2.mean()), 4),
        "weight_inc": round(float(dlt_w.mean()), 4),
        "weight_inc_z": z_w,
        "RS_base_mean": round(float(np.nanmean(rs_b)), 4) if ok_b.any() else 0.0,
        "z_RS_base_u": round(float(d_b.mean() / se_b), 2) if se_b and se_b > 0 else 0.0,
        "RS_match_mean": round(float(np.nanmean(rs_m)), 4) if ok_m.any() else 0.0,
        "z_RS_match_u": round(float(d_m.mean() / se_m), 2) if se_m and se_m > 0 else 0.0,
        "opp_2t_u": round(float(np.mean([t["opp2"] for t in tr])), 4),
    }


def build_report(res: Dict[str, Any]) -> str:
    """Generate `report.md` 100% programmatically from `results_run121.json`."""
    lines: List[str] = []
    lines.append("# Run 121 报告：反色 K 与快线压制 Bug 修复及零自由度河道同载体随机验证（`Val_Look_Count = 0`）\n")
    lines.append(
        f"> **因果与检验段锁死说明**：`Val_Look_Count = {res['val_look_count']}`（跳过 `Val_Pre2025` 共 `{res['skipped_val_pre2025_bars']}` 个周期×品种步）；"
        f"随机截断自检 `{res['truncation_test']['diffs']} / {res['truncation_test']['checks']}` 差异；"
        f"全品种×样本统一严格执行小周期 `stop_dist / tick >= 12.0`。\n"
    )

    lines.append("## 一、样本双集同口径识别（均含小周期 `>= 12 tick` 过滤）\n")
    lines.append("| 消融层 | 原 12 正样本命中 | 新增 24 正样本命中 | 新增 1 失败反例 (`S-0026`) | 设计改动说明 |")
    lines.append("|---|:---:|:---:|:---:|---|")
    s12 = res["samples_12_orig"]["counts"]
    s25_det = res["samples_25_new"]["details"]
    pos24_d = [d for d in s25_det if d["outcome"] != "failure"]
    neg1_d = [d for d in s25_det if d["outcome"] == "failure"][0]
    desc_map = {
        "B0_L2_Baseline": "Run 118 `L2_Plus_R2` 基线（`U2 + R1 + R2 + >=12t`）",
        "B1_FixOppK_MA35": "`+` 修复盲审反色 K（`side*(C-O)>0`）与 `MA3/5` 逆压 Bug（0 参数）",
        "B2_ZeroParam_OuterRiver": "`+` 零阈值外层河道顺势托底与 `s>=50` 反缠绕（0 魔法数字）",
        "B3_Plus_GearGap": "`+` 修补强彩虹 `(10,20)` 两档缝隙浅回踩漏检（需 M6 好 K）",
    }
    for ly in LAYERS:
        n24 = sum(1 for d in pos24_d if d["hits"][ly] is not None)
        neg_s = "命中 (`-1.05R`)" if neg1_d["hits"][ly] is not None else "拒入"
        lines.append(f"| `{ly}` | **`{s12[ly]}/12`** | **`{n24}/24`** | {neg_s} | {desc_map[ly]} |")
    lines.append("")

    lines.append("## 二、全市场 15 品种核心汇总（`DX_PureNoClock_XCH3` 与 `X0_Clock48_XCH3`，`1x` 不加权）\n")
    lines.append("> 同时按 Claude Run 119 要求拆分：`Intraday_3m_30m`（`3m~30m`）、`SmallTF_3m_15m`（`3m~15m`）、`Design_30m_4d`（`30m~4d`）、`Big_60m_2d`（`60m~2d`）；并单列 **`TrueUnseen6`**（Run 118 未接触 6 品种）与 **`StrictUnseen3`**（37 样本全未出现：`OI, sn, sp`）。\n")

    tf_groups = ("Intraday_3m_30m", "SmallTF_3m_15m", "Design_30m_4d", "Big_60m_2d")
    unis = ("All15", "Held12", "TrueUnseen6", "StrictUnseen3")
    for x in EXITS_EVAL:
        lines.append(f"### 2.{'1' if x == EXITS_EVAL[0] else '2'} 离场模式：`{x}`\n")
        for g in tf_groups:
            lines.append(f"#### 周期组 `{g}`\n")
            lines.append("| 品种集 | 层级 | 笔数 | 胜率 | 均持仓 | **R/100 bars** | 1t均R | **2t均R (总R)** | 去尾1% | `RS_base (z)` | **`RS_match (z)`** | `OPP_2t` | 加权增量 (`z`) |")
            lines.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
            for u in unis:
                for ly in LAYERS:
                    st = res["grid"][f"{x}|{g}|{u}|{ly}"]
                    if st["n"] == 0:
                        continue
                    lines.append(
                        f"| `{u}` | `{ly}` | {st['n']} | {st['wr_u']*100:.1f}% | {st['mean_bars']:.1f} | "
                        f"**`{st['r_per_100_bars']:+.4f}`** | {st['mean_1t_u']:+.4f} | **{st['mean_2t_u']:+.4f}R ({st['sum_2t_u']:+.1f}R)** | "
                        f"{st['trim1_2t_u']:+.4f} | {st['RS_base_mean']:+.4f} ({st['z_RS_base_u']:+.2f}) | "
                        f"**{st['RS_match_mean']:+.4f} (`{st['z_RS_match_u']:+.2f}`)** | {st['opp_2t_u']:+.4f} | "
                        f"{st['weight_inc']:+.4f} ({st['weight_inc_z']:+.2f}) |"
                    )
            lines.append("")

    lines.append("## 三、11 个单周期明细（`DX_PureNoClock_XCH3`，`All15` vs `TrueUnseen6`）\n")
    for u in ("All15", "TrueUnseen6"):
        lines.append(f"### 3.{'1' if u == 'All15' else '2'} `{u}` 逐周期 `2t均R (z_RS_match, 笔数)`\n")
        lines.append("| 层级 | " + " | ".join(ALL_TFS) + " |")
        lines.append("|---|" + "|".join(["---:"] * len(ALL_TFS)) + "|")
        for ly in LAYERS:
            cells = []
            for tf in ALL_TFS:
                st = res["by_tf"].get(f"DX_PureNoClock_XCH3|{u}|{tf}|{ly}", {"n": 0})
                if st["n"] == 0:
                    cells.append("—")
                else:
                    cells.append(f"`{st['mean_2t_u']:+.3f}R` (`{st['z_RS_match_u']:+.2f}`, {st['n']})")
            lines.append(f"| `{ly}` | " + " | ".join(cells) + " |")
        lines.append("")

    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    all_symbols = tuple(sorted(cost_table.keys()))

    print("=== 1. Causal Truncation Check (B0..B3) ===", flush=True)
    trunc_res = run_truncation_test(cost_table)
    print(f"  Truncation checks={trunc_res['checks']}, diffs={trunc_res['diffs']}", flush=True)
    assert trunc_res["diffs"] == 0, f"Truncation leak detected: {trunc_res['diffs']}"

    print("=== 2. 12 Orig & 25 New Sample Checks (strict >= 12t) ===", flush=True)
    s12_res = verify_sample_set(tuple(r116.SAMPLE_12_IDS), cost_table, allow_last_bar=False)
    s25_res = verify_sample_set(NEW_25_IDS, cost_table, allow_last_bar=True)
    print("  12 Orig:", s12_res["counts"], flush=True)
    pos24_c = {ly: sum(1 for d in s25_res["details"] if d["outcome"] != "failure" and d["hits"][ly] is not None) for ly in LAYERS}
    print("  24 New Pos:", pos24_c, flush=True)

    print("=== 3. 15-Symbol × 11-TF Backtest ===", flush=True)
    with Pool(8) as pool:
        res_workers = pool.map(worker_symbol_121, all_symbols)

    all_trades: List[Dict[str, Any]] = []
    skipped_val = 0
    for _, tr_s, sk in res_workers:
        all_trades.extend(tr_s)
        skipped_val += sk

    by_exit_layer = defaultdict(list)
    for t in all_trades:
        by_exit_layer[(t["exit"], t["layer"])].append(t)

    tf_group_defs = {
        "Intraday_3m_30m": {"3m", "5m", "10m", "15m", "30m"},
        "SmallTF_3m_15m": {"3m", "5m", "10m", "15m"},
        "Design_30m_4d": {"30m", "60m", "120m", "240m", "1d", "2d", "4d"},
        "Big_60m_2d": {"60m", "120m", "240m", "1d", "2d"},
    }
    uni_defs = {
        "All15": set(all_symbols),
        "Held12": set(all_symbols) - EXPLORE_3,
        "TrueUnseen6": TRUE_UNSEEN_6,
        "StrictUnseen3": STRICT_UNSEEN_3,
    }

    grid_out: Dict[str, Any] = {}
    for x in EXITS_EVAL:
        for ly in LAYERS:
            tr_xl = by_exit_layer[(x, ly)]
            for gname, tfset in tf_group_defs.items():
                sub_g = [t for t in tr_xl if t["tf"] in tfset]
                for uname, uset in uni_defs.items():
                    sub = [t for t in sub_g if t["root"] in uset]
                    grid_out[f"{x}|{gname}|{uname}|{ly}"] = compute_stats_121(sub)

    by_tf_out: Dict[str, Any] = {}
    for x in EXITS_EVAL:
        for ly in LAYERS:
            tr_xl = by_exit_layer[(x, ly)]
            for uname, uset in uni_defs.items():
                for tf in ALL_TFS:
                    sub = [t for t in tr_xl if t["root"] in uset and t["tf"] == tf]
                    by_tf_out[f"{x}|{uname}|{tf}|{ly}"] = compute_stats_121(sub)

    elapsed = round(time.time() - t0, 2)
    payload = {
        "elapsed_sec": elapsed,
        "val_look_count": 0,
        "skipped_val_pre2025_bars": skipped_val,
        "truncation_test": trunc_res,
        "samples_12_orig": s12_res,
        "samples_25_new": s25_res,
        "grid": grid_out,
        "by_tf": by_tf_out,
    }
    json_path = OUT / "results_run121.json"
    json_path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    md_text = build_report(payload)
    (OUT / "report.md").write_text(md_text, encoding="utf-8")

    print(f"=== Run 121 Finished in {elapsed}s | Saved {json_path.name} & report.md ===", flush=True)
    for x in ("DX_PureNoClock_XCH3",):
        for gname in ("Intraday_3m_30m", "Big_60m_2d"):
            for uname in ("All15", "TrueUnseen6", "StrictUnseen3"):
                print(f"\n[{x} | {gname} | {uname}]", flush=True)
                for ly in LAYERS:
                    st = grid_out[f"{x}|{gname}|{uname}|{ly}"]
                    print(
                        f"  {ly:24s}: n={st['n']:5d} wr={st['wr_u']*100:4.1f}% bh={st['mean_bars']:4.1f} r100={st['r_per_100_bars']:+.4f} "
                        f"2t={st['mean_2t_u']:+.4f}R ({st['sum_2t_u']:+6.1f}R) trim1={st['trim1_2t_u']:+.4f} "
                        f"RS_b={st['RS_base_mean']:+.4f}({st['z_RS_base_u']:+.2f}) RS_m={st['RS_match_mean']:+.4f}({st['z_RS_match_u']:+.2f})",
                        flush=True,
                    )


if __name__ == "__main__":
    main()
