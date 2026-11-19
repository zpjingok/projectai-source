#!/usr/bin/env python3
"""
MT4-002: Ex-Post 3-Definition Trend Attribution (Coverage / Capture / Chop Bleed vs Random),
2-Layer Profit Decomposition (BigTrend vs SWave vs Chop), Fixed-Entry Exit-Match Check,
and Multi-TF Equal-Risk Portfolio vs Gated Random.

Strictly implements `knowledge/2026-11-18_mt4_001_review.md` §5~§6:
  - Uses ONLY already-opened H3+C1 (`2023-01-01 ~ 2024-12-31`); H1/H2/C2~C5 remain hardware-locked (0).
  - Reuses MT4-001 exact frozen 15 strategies + 4 X-0 + 20-seed Rand_XCH3 (enforces 0-diff parity).
  - Exports K=1 trade-by-trade records to `trades_all.jsonl.gz` (entry_ts, exit_ts, side, net_2t_r, risk_pts, tags).
  - NO Long/Short split reporting (per ZPJ 18:18 decision).
  - All reports use per-cell Strategy-minus-Random (`Δ vs Rand`) and beat-random cell ratios; NO "N/15 positive".
"""

from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import sys
import time
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

RUN_DIR = Path(__file__).resolve().parent
MT4_RUNS_DIR = RUN_DIR.parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
MT4_001_DIR = MT4_RUNS_DIR / "2026-11-18_MT4-001_single_tf_2023_2024_validation_antigravity"

for p in (PROJECT_ROOT, MT4_001_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import mt4_001_single_tf_2023_2024_validation as m1  # noqa: E402

SYMS_ORDER: Tuple[str, ...] = ("XAUUSD", "OILUSD", "USDCNH")
TFS_ORDER: Tuple[str, ...] = m1.TFS_ORDER
STRAT_ORDER: Tuple[str, ...] = m1.STRAT_ORDER
CTRL_ORDER: Tuple[str, ...] = m1.CTRL_ORDER
ALL_STRATS: Tuple[str, ...] = STRAT_ORDER + CTRL_ORDER

# Primary cross-market retained candidates (H-31 patches no longer carry cross-market claims)
PRIMARY_CANDIDATES: Tuple[str, ...] = ("ZP_SubV_StepBE", "M_Fan_Onset")

# 5 fixed-entry families for Exit-Match Check (`XCH3 [Wait3R]` vs `StepBE` vs `X0`)
EXIT_MATCH_BASES: Tuple[Tuple[str, str], ...] = (
    ("ZP_SubV", "ZP_SubV_StepBE"),
    ("M_Fan_Onset", "M_Fan_Onset"),
    ("U3_Wave", "U3_Wave_Tiered"),
    ("PG_Orig", "PG_Orig_XCH3"),
    ("NR_P1_B3B", "NR_P1_B3B_StepBE"),
)

PORTFOLIOS: Dict[str, Tuple[str, ...]] = {
    "MTF_Full2Y_4TF": ("30m", "60m", "240m", "1d"),
    "MTF_AllNative_6TF": ("5m", "15m", "30m", "60m", "240m", "1d"),
    "MTF_CoreMid_3TF": ("15m", "30m", "60m"),
}

UNIVERSES: Dict[str, Tuple[str, ...]] = {
    "XAU_OIL": ("XAUUSD", "OILUSD"),
    "All3": ("XAUUSD", "OILUSD", "USDCNH"),
    "XAUUSD": ("XAUUSD",),
    "OILUSD": ("OILUSD",),
    "USDCNH": ("USDCNH",),
}

TREND_DEFS: Tuple[str, ...] = ("T1_SwingATR", "T2_EffRatio", "T3_SlowMASlope")
LAYER_DEFS: Tuple[str, ...] = ("L1_BigTrend", "L2_SWave")
ALL_REGIMES: Tuple[str, ...] = TREND_DEFS + LAYER_DEFS
BIG_PUSH_RATIO_THR = 0.25
SEC_PER_WEEK = 7 * 86400
N_WEEKS_2Y = 105


# ---------------------------------------------------------------------
# Ex-Post Trend-Segment Labelers (Strictly Evaluation-Only)
# ---------------------------------------------------------------------

def label_swing_atr(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr: np.ndarray,
    idx0: int,
    k: float = 6.0,
    min_len: int = 8,
    min_pace: float = 0.15,
) -> List[Dict[str, Any]]:
    """Ex-post ATR-scaled ZigZag legs (`move >= k*ATR`, `dur >= min_len`, `move/dur >= min_pace*ATR`)."""
    n = len(c)
    if n - idx0 < min_len + 2:
        return []
    pivots: List[Tuple[int, float, int]] = []
    state = 0
    hi_i, hi_p = idx0, float(h[idx0])
    lo_i, lo_p = idx0, float(l[idx0])
    for i in range(idx0 + 1, n):
        a = float(atr[i]) if (np.isfinite(atr[i]) and atr[i] > 0.0) else 1e-9
        thr = k * a
        hi_v, lo_v = float(h[i]), float(l[i])
        if state == 0:
            if hi_v > hi_p:
                hi_i, hi_p = i, hi_v
            if lo_v < lo_p:
                lo_i, lo_p = i, lo_v
            if hi_p - lo_p >= thr:
                if hi_i > lo_i:
                    pivots.append((lo_i, lo_p, -1))
                    state = 1
                elif lo_i > hi_i:
                    pivots.append((hi_i, hi_p, 1))
                    state = -1
        elif state == 1:
            if hi_v > hi_p:
                hi_i, hi_p = i, hi_v
            elif hi_p - lo_v >= thr:
                pivots.append((hi_i, hi_p, 1))
                lo_i, lo_p = i, lo_v
                state = -1
        else:
            if lo_v < lo_p:
                lo_i, lo_p = i, lo_v
            elif hi_v - lo_p >= thr:
                pivots.append((lo_i, lo_p, -1))
                hi_i, hi_p = i, hi_v
                state = 1
    if state == 1:
        pivots.append((hi_i, hi_p, 1))
    elif state == -1:
        pivots.append((lo_i, lo_p, -1))

    segs: List[Dict[str, Any]] = []
    for (s_i, s_pr, _), (e_i, e_pr, e_ty) in zip(pivots[:-1], pivots[1:]):
        dur = e_i - s_i
        if dur < min_len:
            continue
        side = 1 if e_ty == 1 else -1
        move = abs(e_pr - s_pr)
        atr_med = float(np.nanmedian(atr[s_i : e_i + 1]))
        if np.isfinite(atr_med) and atr_med > 0.0 and move >= k * atr_med and (move / dur) >= min_pace * atr_med:
            segs.append({
                "seg_id": len(segs),
                "start": int(s_i),
                "end": int(e_i),
                "side": int(side),
                "move": float(move),
                "atr_med": float(atr_med),
                "amp_atr": float(move / atr_med),
            })
    return segs


def label_t2_eff_ratio(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    atr: np.ndarray,
    idx0: int,
    n_win: int = 20,
    thr: float = 0.40,
    min_run: int = 5,
) -> List[Dict[str, Any]]:
    """T2: High Efficiency Ratio (`ER_20 >= 0.40` for `>= 5` bars), back-anchored to wave pivots."""
    n = len(c)
    if n - idx0 < n_win + min_run:
        return []
    dc = np.abs(np.diff(c, prepend=c[0]))
    er = np.zeros(n, dtype=np.float64)
    dr = np.zeros(n, dtype=np.int8)
    start_scan = max(idx0, n_win)
    for i in range(start_scan, n):
        denom = float(np.sum(dc[i - n_win + 1 : i + 1]))
        if denom > 1e-12:
            diff = float(c[i] - c[i - n_win])
            er[i] = abs(diff) / denom
            dr[i] = 1 if diff > 0.0 else (-1 if diff < 0.0 else 0)

    raw: List[List[Any]] = []
    i = start_scan
    while i < n:
        if er[i] >= thr and dr[i] != 0:
            d = int(dr[i])
            j = i
            while j + 1 < n and er[j + 1] >= thr and int(dr[j + 1]) == d:
                j += 1
            if j - i + 1 >= min_run:
                w0 = max(idx0, i - n_win)
                if d == 1:
                    si = w0 + int(np.argmin(l[w0 : i + 1]))
                    ei = i + int(np.argmax(h[i : j + 1]))
                else:
                    si = w0 + int(np.argmax(h[w0 : i + 1]))
                    ei = i + int(np.argmin(l[i : j + 1]))
                if ei > si:
                    raw.append([si, ei, d])
            i = j + 1
        else:
            i += 1

    merged: List[List[Any]] = []
    for seg in raw:
        if merged and merged[-1][2] == seg[2] and seg[0] <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], seg[1])
        else:
            merged.append(seg)

    segs: List[Dict[str, Any]] = []
    for si, ei, d in merged:
        move = float(h[ei] - l[si]) if d == 1 else float(h[si] - l[ei])
        span_mv = float(np.max(h[si : ei + 1]) - np.min(l[si : ei + 1]))
        mv = max(move, 0.0) if move > 0 else span_mv
        atr_med = float(np.nanmedian(atr[si : ei + 1]))
        if np.isfinite(atr_med) and atr_med > 0.0 and mv > 0.0:
            segs.append({
                "seg_id": len(segs),
                "start": int(si),
                "end": int(ei),
                "side": int(d),
                "move": float(mv),
                "atr_med": float(atr_med),
                "amp_atr": float(mv / atr_med),
            })
    return segs


def label_t3_slow_ma_slope(
    h: np.ndarray,
    l: np.ndarray,
    ma60: np.ndarray,
    atr: np.ndarray,
    idx0: int,
    min_run: int = 15,
    min_trimmed_len: int = 8,
    min_atr_move: float = 3.0,
) -> List[Dict[str, Any]]:
    """T3: Slow MA60 slope continuously same-sign (`>= 15` bars), trimmed to in-run extreme."""
    n = len(h)
    if n - idx0 < min_run + 2:
        return []
    segs: List[Dict[str, Any]] = []
    i = max(idx0, 61)
    while i < n:
        if np.isfinite(ma60[i]) and np.isfinite(ma60[i - 1]) and ma60[i] != ma60[i - 1]:
            d = 1 if ma60[i] > ma60[i - 1] else -1
            j = i
            while (
                j + 1 < n
                and np.isfinite(ma60[j + 1])
                and ((ma60[j + 1] > ma60[j]) if d == 1 else (ma60[j + 1] < ma60[j]))
            ):
                j += 1
            if j - i + 1 >= min_run:
                if d == 1:
                    ei = i + int(np.argmax(h[i : j + 1]))
                    mv = float(h[ei] - l[i])
                else:
                    ei = i + int(np.argmin(l[i : j + 1]))
                    mv = float(h[i] - l[ei])
                if ei - i >= min_trimmed_len and mv > 0.0:
                    atr_med = float(np.nanmedian(atr[i : ei + 1]))
                    if np.isfinite(atr_med) and atr_med > 0.0 and mv >= min_atr_move * atr_med:
                        segs.append({
                            "seg_id": len(segs),
                            "start": int(i),
                            "end": int(ei),
                            "side": int(d),
                            "move": float(mv),
                            "atr_med": float(atr_med),
                            "amp_atr": float(mv / atr_med),
                        })
            i = j + 1
        else:
            i += 1
    return segs


def check_labelers_mirror_symmetry() -> Dict[str, Any]:
    """Verify exact Long/Short mirror symmetry of all 5 ex-post segment labelers."""
    bars, idx0, _ = m1.load_mt4_bars_locked("XAUUSD", "60m")
    prep = m1.core.prepare_series(bars, include_long_mas=True)
    ch = m1._prepare_ch(bars, prep)
    pivot_p = float(np.mean(ch["c"])) * 2.0 + 1000.0
    inv_bars = [
        {
            **b,
            "open": pivot_p - float(b["open"]),
            "high": pivot_p - float(b["low"]),
            "low": pivot_p - float(b["high"]),
            "close": pivot_p - float(b["close"]),
        }
        for b in bars
    ]
    prep_inv = m1.core.prepare_series(inv_bars, include_long_mas=True)
    ch_inv = m1._prepare_ch(inv_bars, prep_inv)

    fns = {
        "T1_SwingATR": lambda x: label_swing_atr(x["h"], x["l"], x["c"], x["atr_eff"], idx0, k=6.0, min_len=8, min_pace=0.15),
        "T2_EffRatio": lambda x: label_t2_eff_ratio(x["h"], x["l"], x["c"], x["atr_eff"], idx0),
        "T3_SlowMASlope": lambda x: label_t3_slow_ma_slope(x["h"], x["l"], x["ma"][60], x["atr_eff"], idx0),
        "L1_BigTrend": lambda x: label_swing_atr(x["h"], x["l"], x["c"], x["atr_eff"], idx0, k=10.0, min_len=15, min_pace=0.12),
        "L2_SWave": lambda x: label_swing_atr(x["h"], x["l"], x["c"], x["atr_eff"], idx0, k=4.0, min_len=5, min_pace=0.20),
    }
    res: Dict[str, Any] = {}
    for name, fn in fns.items():
        a = [(s["start"], s["end"], s["side"]) for s in fn(ch)]
        b = [(s["start"], s["end"], -s["side"]) for s in fn(ch_inv)]
        if a != b:
            raise AssertionError(f"Labeler {name} failed mirror symmetry!")
        res[name] = {"n_segs": len(a), "mirror_exact": True}
    return res


# ---------------------------------------------------------------------
# Decomposition (3-Block & Nested 2-Layer Attribution)
# ---------------------------------------------------------------------

def build_bar_to_seg_map(n_bars: int, segs: Sequence[Dict[str, Any]]) -> List[Optional[int]]:
    mp: List[Optional[int]] = [None] * n_bars
    for idx_s, sg in enumerate(segs):
        for b in range(sg["start"], min(sg["end"] + 1, n_bars)):
            if mp[b] is None:
                mp[b] = idx_s
    return mp


def decompose_cell_trades(
    trades: Sequence[Dict[str, Any]],
    segs: Sequence[Dict[str, Any]],
    bar_map: Sequence[Optional[int]],
    u_cell: float,
) -> Dict[str, Any]:
    """Single-definition 3-block attribution (Coverage, CondCapture, AllCapture, ChopBleed)."""
    n_segs = len(segs)
    all_cap_den = sum(sg["move"] / max(u_cell, 1e-12) for sg in segs) if n_segs > 0 else 0.0

    cov_first = set()
    cov_any = set()
    seg_risks: Dict[int, List[float]] = defaultdict(list)

    tw_n = 0
    tw_r = 0.0
    out_n = 0
    out_r = 0.0
    cnt_n = 0
    cnt_r = 0.0
    tot_r = 0.0

    for t in trades:
        j = int(t["j"])
        sd = int(t["side"])
        r2t = float(t["net_2t_r"])
        rk = float(t.get("risk_pts") or 1e-9)
        tot_r += r2t
        s_idx = bar_map[j] if 0 <= j < len(bar_map) else None
        if s_idx is None:
            out_n += 1
            out_r += r2t
        else:
            sg = segs[s_idx]
            if sd == sg["side"]:
                tw_n += 1
                tw_r += r2t
                cov_any.add(s_idx)
                mid = sg["start"] + 0.5 * (sg["end"] - sg["start"])
                if j <= mid + 1e-9:
                    cov_first.add(s_idx)
                seg_risks[s_idx].append(rk)
            else:
                cnt_n += 1
                cnt_r += r2t

    if abs((tw_r + out_r + cnt_r) - tot_r) > 1e-6:
        raise AssertionError(f"Conservation failed: {tw_r}+{out_r}+{cnt_r} != {tot_r}")

    cond_cap_den = sum(
        segs[s_idx]["move"] / max(float(np.mean(seg_risks[s_idx])), 1e-12)
        for s_idx in cov_any
    )
    return {
        "n_segs": int(n_segs),
        "n_cov_first": int(len(cov_first)),
        "n_cov_any": int(len(cov_any)),
        "tw_n": int(tw_n),
        "tw_r": float(tw_r),
        "cond_cap_den": float(cond_cap_den),
        "all_cap_den": float(all_cap_den),
        "out_n": int(out_n),
        "out_r": float(out_r),
        "cnt_n": int(cnt_n),
        "cnt_r": float(cnt_r),
        "tot_n": int(len(trades)),
        "tot_r": float(tot_r),
    }


def classify_trade_two_layer(
    t: Dict[str, Any],
    big_segs: Sequence[Dict[str, Any]],
    big_map: Sequence[Optional[int]],
    sw_segs: Sequence[Dict[str, Any]],
    sw_map: Sequence[Optional[int]],
) -> str:
    """
    ZPJ 18:21 Nested 2-Layer Attribution (non-exclusive layers, exact priority):
      1. `BigTrend`: held interval `[j, exit_idx]` overlaps a same-side `L1_BigTrend` leg AND
         realized favorable push `gross_r * risk_pts >= BIG_PUSH_RATIO_THR * move_big`.
      2. `SWave`: otherwise, entry `j` falls inside a same-side `L2_SWave` or `L1_BigTrend` leg.
      3. `Chop`: touches neither (chop bleed / counter-trend).
    """
    j = int(t["j"])
    ex_i = int(t["exit_idx"])
    sd = int(t["side"])
    rk = float(t.get("risk_pts") or 0.0)
    realized_push = float(t["gross_r"]) * rk

    if realized_push > 0.0 and big_segs:
        for sg in big_segs:
            if sg["end"] < j:
                continue
            if sg["start"] > ex_i:
                break
            if sg["side"] == sd:
                ov_s = max(j, sg["start"])
                ov_e = min(ex_i, sg["end"])
                if ov_e > ov_s and realized_push >= BIG_PUSH_RATIO_THR * sg["move"]:
                    return "BigTrend"

    s_sw = sw_map[j] if 0 <= j < len(sw_map) else None
    if s_sw is not None and sw_segs[s_sw]["side"] == sd:
        return "SWave"
    s_bg = big_map[j] if 0 <= j < len(big_map) else None
    if s_bg is not None and big_segs[s_bg]["side"] == sd:
        return "SWave"
    return "Chop"


def decompose_two_layer_trades(
    trades: Sequence[Dict[str, Any]],
    big_segs: Sequence[Dict[str, Any]],
    big_map: Sequence[Optional[int]],
    sw_segs: Sequence[Dict[str, Any]],
    sw_map: Sequence[Optional[int]],
) -> Dict[str, Any]:
    acc = {
        "big_n": 0, "big_r": 0.0, "big_pos_r": 0.0,
        "sw_n": 0, "sw_r": 0.0, "sw_pos_r": 0.0,
        "chop_n": 0, "chop_r": 0.0, "chop_pos_r": 0.0,
        "tot_n": 0, "tot_r": 0.0, "tot_pos_r": 0.0,
    }
    for t in trades:
        lbl = classify_trade_two_layer(t, big_segs, big_map, sw_segs, sw_map)
        r2 = float(t["net_2t_r"])
        pr = r2 if r2 > 0.0 else 0.0
        acc["tot_n"] += 1
        acc["tot_r"] += r2
        acc["tot_pos_r"] += pr
        if lbl == "BigTrend":
            acc["big_n"] += 1
            acc["big_r"] += r2
            acc["big_pos_r"] += pr
        elif lbl == "SWave":
            acc["sw_n"] += 1
            acc["sw_r"] += r2
            acc["sw_pos_r"] += pr
        else:
            acc["chop_n"] += 1
            acc["chop_r"] += r2
            acc["chop_pos_r"] += pr
    if abs((acc["big_r"] + acc["sw_r"] + acc["chop_r"]) - acc["tot_r"]) > 1e-6:
        raise AssertionError("Two-layer conservation failed")
    return acc


def sum_two_layer(parts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    keys = ("big_n", "big_r", "big_pos_r", "sw_n", "sw_r", "sw_pos_r",
            "chop_n", "chop_r", "chop_pos_r", "tot_n", "tot_r", "tot_pos_r")
    acc = {k: 0.0 for k in keys}
    for p in parts:
        for k in keys:
            acc[k] += p[k]
    for k in ("big_n", "sw_n", "chop_n", "tot_n"):
        acc[k] = int(round(acc[k]))
    return acc


def finalize_two_layer(acc: Dict[str, Any]) -> Dict[str, Any]:
    tp = max(acc["tot_pos_r"], 1e-9)
    return {
        "big_n": int(acc["big_n"]),
        "big_r": round(acc["big_r"], 2),
        "big_win_share_pct": round(acc["big_pos_r"] / tp * 100.0, 1) if acc["tot_pos_r"] > 1e-9 else 0.0,
        "sw_n": int(acc["sw_n"]),
        "sw_r": round(acc["sw_r"], 2),
        "sw_win_share_pct": round(acc["sw_pos_r"] / tp * 100.0, 1) if acc["tot_pos_r"] > 1e-9 else 0.0,
        "chop_n": int(acc["chop_n"]),
        "chop_r": round(acc["chop_r"], 2),
        "chop_win_share_pct": round(acc["chop_pos_r"] / tp * 100.0, 1) if acc["tot_pos_r"] > 1e-9 else 0.0,
        "tot_n": int(acc["tot_n"]),
        "tot_r": round(acc["tot_r"], 2),
    }


def median_dict(dicts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not dicts:
        return {}
    out: Dict[str, Any] = {}
    for k in dicts[0].keys():
        vals = [float(d[k]) for d in dicts]
        med = float(np.median(vals))
        if k.endswith("_n") or k in ("n_segs", "n_cov_first", "n_cov_any", "n_trades"):
            out[k] = int(round(med))
        elif k.endswith("_avg_r"):
            out[k] = round(med, 4)
        elif k.endswith("_pct"):
            out[k] = round(med, 1)
        else:
            out[k] = round(med, 2)
    return out


def sum_decomps(parts: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    keys = ("n_segs", "n_cov_first", "n_cov_any", "tw_n", "tw_r", "cond_cap_den", "all_cap_den",
            "out_n", "out_r", "cnt_n", "cnt_r", "tot_n", "tot_r")
    acc = {k: 0.0 for k in keys}
    for p in parts:
        for k in keys:
            acc[k] += p[k]
    for k in ("n_segs", "n_cov_first", "n_cov_any", "tw_n", "out_n", "cnt_n", "tot_n"):
        acc[k] = int(round(acc[k]))
    return acc


def finalize_decomp(agg: Dict[str, Any]) -> Dict[str, Any]:
    n_segs = agg["n_segs"]
    cov_pct = (agg["n_cov_first"] / n_segs * 100.0) if n_segs > 0 else 0.0
    any_cov_pct = (agg["n_cov_any"] / n_segs * 100.0) if n_segs > 0 else 0.0
    cond_cap_pct = (agg["tw_r"] / agg["cond_cap_den"] * 100.0) if agg["cond_cap_den"] > 1e-9 else 0.0
    all_cap_pct = (agg["tw_r"] / agg["all_cap_den"] * 100.0) if agg["all_cap_den"] > 1e-9 else 0.0
    nt_n = agg["out_n"] + agg["cnt_n"]
    nt_r = agg["out_r"] + agg["cnt_r"]
    return {
        "n_segs": int(n_segs),
        "n_cov_first": int(agg["n_cov_first"]),
        "n_cov_any": int(agg["n_cov_any"]),
        "cov_pct": round(cov_pct, 1),
        "any_cov_pct": round(any_cov_pct, 1),
        "cond_cap_pct": round(cond_cap_pct, 1),
        "all_cap_pct": round(all_cap_pct, 1),
        "tw_n": int(agg["tw_n"]),
        "tw_r": round(agg["tw_r"], 2),
        "tw_avg_r": round(agg["tw_r"] / agg["tw_n"], 4) if agg["tw_n"] > 0 else 0.0,
        "out_n": int(agg["out_n"]),
        "out_r": round(agg["out_r"], 2),
        "out_avg_r": round(agg["out_r"] / agg["out_n"], 4) if agg["out_n"] > 0 else 0.0,
        "cnt_n": int(agg["cnt_n"]),
        "cnt_r": round(agg["cnt_r"], 2),
        "nontrend_n": int(nt_n),
        "nontrend_r": round(nt_r, 2),
        "nontrend_avg_r": round(nt_r / nt_n, 4) if nt_n > 0 else 0.0,
        "tot_n": int(agg["tot_n"]),
        "tot_r": round(agg["tot_r"], 2),
        "tot_avg_r": round(agg["tot_r"] / agg["tot_n"], 4) if agg["tot_n"] > 0 else 0.0,
    }


def diagnose_bucket(d_cov: float, d_cond_cap: float, d_bleed: float, d_tot: float) -> str:
    issues = []
    if d_cov < -5.0:
        issues.append("覆盖低(改入场)")
    if d_cov >= -5.0 and d_cond_cap < -3.0:
        issues.append("捕获低(改离场)")
    if d_bleed < -5.0:
        issues.append("失血大(缺环境层)")
    if not issues:
        if d_tot > 0:
            if d_bleed > 5.0 and d_cond_cap > 0:
                return "胜出(捕获+控失血双优)"
            if d_bleed > 5.0:
                return "胜出(主靠控震荡失血)"
            if d_cond_cap > 3.0:
                return "胜出(主靠高趋势捕获)"
            return "略优(综合微增)"
        return "持平/微弱负差"
    return " + ".join(issues)


# ---------------------------------------------------------------------
# Worker: Exact MT4-001 Scan + Rand_StepBE + Fixed-Entry Exit Match + 5 Labelers
# ---------------------------------------------------------------------

def _k1_filter(raw_trades: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sub = sorted(
        [t for t in raw_trades if m1.TS_2023_START <= int(t["entry_open_ts"]) <= m1.TS_2024_END],
        key=lambda t: (
            int(t["entry_close_ts"]),
            -m1.r123.TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
            str(t.get("sym") or ""),
            str(t.get("pair") or ""),
            int(t.get("side") or 0),
        ),
    )
    if not sub:
        return []
    acc, _ = m1.core.filter_risk_budget_portfolio(
        sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none"
    )
    return acc


def worker_cell(args: Tuple[str, str]) -> Dict[str, Any]:
    m1._patch_h25_exact()
    sym, tf = args
    out_m1 = m1.process_sym_tf_worker((sym, tf))

    bars, idx_2023, bar_meta = m1.load_mt4_bars_locked(sym, tf)
    n = len(bars)
    off = m1.r123.TF_CLOSE_OFFSET[tf]
    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = m1.core.prepare_series(bars, include_long_mas=True)
    m1.core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = m1._prepare_ch(bars, prep)
    tick = float(m1.MT4_SPECS[sym]["tick"])
    cost_info = m1.make_mt4_cost_info(sym)

    # 1. Exact K=1 accepted trades for all 19 strategies (zero drift vs MT4-001)
    acc_trades: Dict[str, List[Dict[str, Any]]] = {
        s_key: _k1_filter(out_m1["trades"].get(s_key, []))
        for s_key in ALL_STRATS
    }

    # 2. Fixed-Entry Exit-Match Check (`XCH3 [Wait3R]` vs `StepBE` vs `X0`) on 5 core entry families
    #    Re-simulate each raw entry signal under all 3 exits with K=1 filtering.
    exit_match_trades: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for fam_name, src_key in EXIT_MATCH_BASES:
        raw_src = out_m1["trades"].get(src_key, [])
        for ex_mode in ("XCH3", "StepBE", "X0"):
            re_raw: List[Dict[str, Any]] = []
            for t in raw_src:
                j_e = int(t["j"])
                sd = int(t["side"])
                rk = float(t["risk_pts"])
                ep = float(t["entry_p"])
                sl_p = (ep - rk) if sd == 1 else (ep + rk)
                ex = m1._sim_mt4_exit(ch, prep, bars, j_e, sd, sl_p, rk, cost_info, tc, ex_mode)
                rec = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
                    "pair": str(t["pair"]), "side": sd, "j": j_e,
                    "entry_open_ts": int(t["entry_open_ts"]),
                    "entry_close_ts": int(t["entry_close_ts"]),
                    "tier_weight": 1.0,
                    **ex,
                }
                w = float(t.get("tier_weight", 1.0))
                if w != 1.0:
                    rec = m1._apply_tier_weight_mt4(rec, w)
                re_raw.append(rec)
            exit_match_trades[(fam_name, ex_mode)] = _k1_filter(re_raw)

    # 3. Rebuild rand_pool for u_cell and 20-seed Rand_StepBE
    is_small = tf in m1.SMALL_TFS_SET
    start_65 = max(idx_2023, 65)
    m20_a, m35_a = ch["ma"][20], ch["ma"][35]
    m35_prev = m1.r124._shift(m35_a, 1)
    rand_pool: List[Tuple[int, int, float, float]] = []
    for sd in (1, -1):
        g_pool_mask = (
            np.isfinite(ch["atr_eff"]) & (ch["atr_eff"] > 0.0)
            & np.isfinite(m20_a) & np.isfinite(m35_a) & np.isfinite(m35_prev)
            & ((sd * (m20_a - m35_a)) > 0.0)
            & ((sd * (m35_a - m35_prev)) > 0.0)
            & ((sd * (ch["c"] - ch["o"])) > 0.0)
        )
        for j_r in (int(x) for x in (np.where(g_pool_mask[start_65 : n - 1])[0] + start_65)):
            if m1.r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                continue
            sl_r, rk_r, st_r = m1.r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            if is_small and st_r + 1e-9 < 14.0:
                continue
            rand_pool.append((j_r, sd, sl_r, rk_r))
    rand_pool.sort(key=lambda x: (x[0], x[1]))
    u_cell = float(np.median([x[3] for x in rand_pool])) if rand_pool else float(np.nanmedian(ch["atr_eff"][idx_2023:]))

    sim_cache_be: Dict[Tuple[int, int, float, float], Dict[str, Any]] = {}
    rand_stepbe_seeds: List[List[Dict[str, Any]]] = []
    seed_base = sum(ord(c) for c in f"{sym}_{tf}")
    for s_idx in range(20):
        rng = np.random.default_rng(147000 + seed_base * 100 + s_idx)
        cur_t: List[Dict[str, Any]] = []
        busy_until = -1
        for j_r, sd, sl_r, rk_r in rand_pool:
            if j_r < busy_until:
                continue
            if rng.random() > 0.08:
                continue
            ck = (j_r, sd, round(sl_r, 8), round(rk_r, 8))
            ex = sim_cache_be.get(ck)
            if ex is None:
                ex = m1._sim_mt4_exit(ch, prep, bars, j_r, sd, sl_r, rk_r, cost_info, tc, "StepBE")
                sim_cache_be[ck] = ex
            busy_until = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
            cur_t.append({
                "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf,
                "pair": f"RandBE:{tf}", "side": sd, "j": int(j_r),
                "entry_open_ts": int(bars[j_r]["time"]),
                "entry_close_ts": int(tc[j_r]),
                "tier_weight": 1.0,
                **ex,
            })
        rand_stepbe_seeds.append(cur_t)

    rand_xch3_acc = [_k1_filter(lst) for lst in out_m1["rand_seeds"]]
    rand_be_acc = [_k1_filter(lst) for lst in rand_stepbe_seeds]

    # 4. Ex-post 3 Trend Definitions + 2 Nested Layers
    segs_by_reg: Dict[str, List[Dict[str, Any]]] = {
        "T1_SwingATR": label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=6.0, min_len=8, min_pace=0.15),
        "T2_EffRatio": label_t2_eff_ratio(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023),
        "T3_SlowMASlope": label_t3_slow_ma_slope(ch["h"], ch["l"], ch["ma"][60], ch["atr_eff"], idx_2023),
        "L1_BigTrend": label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=10.0, min_len=15, min_pace=0.12),
        "L2_SWave": label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], idx_2023, k=4.0, min_len=5, min_pace=0.20),
    }
    maps_by_reg = {rg: build_bar_to_seg_map(n, segs_by_reg[rg]) for rg in ALL_REGIMES}

    census: Dict[str, Any] = {}
    for rg in ALL_REGIMES:
        ss = segs_by_reg[rg]
        mk = np.zeros(n, dtype=bool)
        for sg in ss:
            mk[sg["start"] : sg["end"] + 1] = True
        census[rg] = {
            "n_segs": len(ss),
            "bar_cov_pct": round(float(mk[idx_2023:].mean() * 100.0), 1),
            "med_dur": int(round(float(np.median([sg["end"] - sg["start"] for sg in ss])))) if ss else 0,
            "med_amp_atr": round(float(np.median([sg["amp_atr"] for sg in ss])), 1) if ss else 0.0,
        }

    # 5. Decompose every strategy + 20 seeds of both random controls across all 5 regimes
    decomp_strats: Dict[str, Dict[str, Dict[str, Any]]] = {rg: {} for rg in ALL_REGIMES}
    decomp_rx: Dict[str, List[Dict[str, Any]]] = {rg: [] for rg in ALL_REGIMES}
    decomp_rb: Dict[str, List[Dict[str, Any]]] = {rg: [] for rg in ALL_REGIMES}
    for rg in ALL_REGIMES:
        ss = segs_by_reg[rg]
        bm = maps_by_reg[rg]
        for s_key in ALL_STRATS:
            decomp_strats[rg][s_key] = decompose_cell_trades(acc_trades[s_key], ss, bm, u_cell)
        for i in range(20):
            decomp_rx[rg].append(decompose_cell_trades(rand_xch3_acc[i], ss, bm, u_cell))
            decomp_rb[rg].append(decompose_cell_trades(rand_be_acc[i], ss, bm, u_cell))

    # 6. Nested 2-Layer Profit Decomposition (BigTrend vs SWave vs Chop)
    big_s, big_m = segs_by_reg["L1_BigTrend"], maps_by_reg["L1_BigTrend"]
    sw_s, sw_m = segs_by_reg["L2_SWave"], maps_by_reg["L2_SWave"]
    twolayer_strats = {s_key: decompose_two_layer_trades(acc_trades[s_key], big_s, big_m, sw_s, sw_m) for s_key in ALL_STRATS}
    twolayer_rx = [decompose_two_layer_trades(rand_xch3_acc[i], big_s, big_m, sw_s, sw_m) for i in range(20)]
    twolayer_rb = [decompose_two_layer_trades(rand_be_acc[i], big_s, big_m, sw_s, sw_m) for i in range(20)]
    exit_match_2l = {
        f"{fam}|{exm}": decompose_two_layer_trades(exit_match_trades[(fam, exm)], big_s, big_m, sw_s, sw_m)
        for fam, _ in EXIT_MATCH_BASES
        for exm in ("XCH3", "StepBE", "X0")
    }

    # 7. Trade-by-trade export rows (entry_ts, exit_ts, side, net_2t_r, risk_pts, tags)
    def _export_rows(s_name: str, tr_list: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows = []
        for t in tr_list:
            j = int(t["j"])
            sd = int(t["side"])
            row = {
                "strat": s_name, "sym": sym, "tf": tf, "side": sd,
                "j_entry": j, "exit_idx": int(t["exit_idx"]),
                "entry_open_ts": int(t["entry_open_ts"]),
                "entry_close_ts": int(t["entry_close_ts"]),
                "exit_close_ts": int(t["exit_close_ts"]),
                "entry_p": round(float(t["entry_p"]), 6),
                "risk_pts": round(float(t["risk_pts"]), 6),
                "stop_ticks": round(float(t["stop_ticks"]), 2),
                "bars_held": int(t["bars_held"]),
                "exit_reason": str(t["exit_reason"]),
                "mfe_r": round(float(t["mfe_r"]), 4),
                "gross_r": round(float(t["gross_r"]), 4),
                "net_2t_r": round(float(t["net_2t_r"]), 4),
                "net_harsh_r": round(float(t["net_d57_r"]), 4),
                "tier_weight": float(t.get("tier_weight", 1.0)),
                "layer_2l": classify_trade_two_layer(t, big_s, big_m, sw_s, sw_m),
            }
            for td_idx, td in enumerate(TREND_DEFS, 1):
                s_id = maps_by_reg[td][j] if 0 <= j < n else None
                if s_id is None:
                    row[f"t{td_idx}_zone"] = "outside"
                    row[f"t{td_idx}_fh"] = False
                else:
                    sg = segs_by_reg[td][s_id]
                    row[f"t{td_idx}_zone"] = "with" if sd == sg["side"] else "counter"
                    mid = sg["start"] + 0.5 * (sg["end"] - sg["start"])
                    row[f"t{td_idx}_fh"] = bool(sd == sg["side"] and j <= mid + 1e-9)
            rows.append(row)
        return rows

    export_rows: List[Dict[str, Any]] = []
    for s_key in ALL_STRATS:
        export_rows.extend(_export_rows(s_key, acc_trades[s_key]))
    if rand_xch3_acc:
        export_rows.extend(_export_rows("Rand_XCH3_Seed0", rand_xch3_acc[0]))
    if rand_be_acc:
        export_rows.extend(_export_rows("Rand_StepBE_Seed0", rand_be_acc[0]))

    def _mini(tr_list: Sequence[Dict[str, Any]]) -> List[Tuple[int, int, float, float, float]]:
        return [
            (int(t["entry_close_ts"]), int(t["exit_close_ts"]), float(t["gross_r"]), float(t["net_2t_r"]), float(t["net_d57_r"]))
            for t in tr_list
        ]

    return {
        "sym": sym, "tf": tf, "u_cell": u_cell, "census": census,
        "decomp_strats": decomp_strats, "decomp_rx": decomp_rx, "decomp_rb": decomp_rb,
        "twolayer_strats": twolayer_strats, "twolayer_rx": twolayer_rx, "twolayer_rb": twolayer_rb,
        "exit_match_2l": exit_match_2l,
        "mini_strats": {s_key: _mini(acc_trades[s_key]) for s_key in ALL_STRATS},
        "mini_rx": [_mini(lst) for lst in rand_xch3_acc],
        "mini_rb": [_mini(lst) for lst in rand_be_acc],
        "export_rows": export_rows,
    }


# ---------------------------------------------------------------------
# Cell Summary & Multi-TF Equal-Risk Portfolio Evaluation
# ---------------------------------------------------------------------

def eval_cell_basic(mini: Sequence[Tuple[int, int, float, float, float]]) -> Dict[str, Any]:
    n = len(mini)
    if n == 0:
        return {"n": 0, "sum_r": 0.0, "avg_r": 0.0, "pf": 0.0}
    rs = [x[3] for x in mini]
    tot = sum(rs)
    w = sum(v for v in rs if v > 0.0)
    lo = sum(-v for v in rs if v < 0.0)
    pf = (w / lo) if lo > 1e-9 else (99.99 if w > 0 else 0.0)
    return {"n": n, "sum_r": round(tot, 2), "avg_r": round(tot / n, 4), "pf": round(pf, 2)}


def eval_equal_risk_portfolio(
    mini_by_tf: Dict[str, List[Tuple[int, int, float, float, float]]],
    tfs: Sequence[str],
    span_years: float,
) -> Dict[str, Any]:
    w = 1.0 / max(1, len(tfs))
    merged: List[Tuple[int, int, float, float, float]] = []
    for tf in tfs:
        for e_ts, x_ts, gr, n2, nh in mini_by_tf.get(tf, []):
            merged.append((x_ts, e_ts, gr * w, n2 * w, nh * w))
    merged.sort(key=lambda z: (z[0], z[1]))

    n = len(merged)
    weekly = np.zeros(N_WEEKS_2Y, dtype=np.float64)
    if n == 0:
        return {"n_trades": 0, "sum_2t_r": 0.0, "sum_harsh_r": 0.0, "ann_ret_pct": 0.0,
                "max_dd_pct": 0.0, "eq15_ann_pct": 0.0, "pf": 0.0, "weekly": weekly}

    cum = 0.0
    peak = 0.0
    max_dd_r = 0.0
    wins = 0.0
    losses = 0.0
    sum_harsh = 0.0
    for x_ts, _e_ts, _gr, r2, rh in merged:
        cum += r2
        sum_harsh += rh
        if r2 > 0.0:
            wins += r2
        elif r2 < 0.0:
            losses += -r2
        if cum > peak:
            peak = cum
        if peak - cum > max_dd_r:
            max_dd_r = peak - cum
        wk = int((x_ts - m1.TS_2023_START) // SEC_PER_WEEK)
        if 0 <= wk < N_WEEKS_2Y:
            weekly[wk] += r2

    ret_pct = cum * m1.RISK_PCT * 100.0
    dd_pct = max_dd_r * m1.RISK_PCT * 100.0
    ann_pct = ret_pct / max(span_years, 0.05)
    eq15_pct = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
    pf = (wins / losses) if losses > 1e-9 else (99.99 if wins > 0 else 0.0)
    return {
        "n_trades": n,
        "sum_2t_r": round(cum, 2),
        "sum_harsh_r": round(sum_harsh, 2),
        "ann_ret_pct": round(ann_pct, 2),
        "max_dd_pct": round(dd_pct, 2),
        "eq15_ann_pct": round(eq15_pct, 2),
        "pf": round(pf, 2),
        "weekly": weekly,
    }


# ---------------------------------------------------------------------
# Report Renderer (Strictly Strategy-minus-Random, NO Long/Short Split)
# ---------------------------------------------------------------------

def render_report(doc: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# MT4-002 报告：三种事后趋势定义三块归因（覆盖/捕获/失血）、两层盈利分层（大趋势 vs 波段）、离场匹配与多周期等风险组合",
        "",
        f"- **数据范围与硬件锁**：`{m1.LOCK_START_STR} ~ {m1.LOCK_END_STR}`（弹匣 `H3 + C1` · `MT4_H3_C1_Look_Count = 2` · `H1/H2/C2~C5` 硬锁封存 `Look_Count = 0`）",
        f"- **脚本 SHA256**：`{doc['script_sha256']}` ｜ **耗时**：`{doc['elapsed_sec']:.1f}s` ｜ **逐笔文件**：`trades_all.jsonl.gz`（`{doc['export_trade_count']}` 条 K=1 记录，含入/出场时刻、方向、2t 净 R、止损距离与 3 定义+2 分层标签）",
        f"- **一致性与对称自检 (`PASS`)**：与 `MT4-001` 全 19 策略×18 格逐格误差 `max_trade_diff = {doc['parity_check']['max_trade_diff']}` / `max_sum2t_diff = {doc['parity_check']['max_sum2t_diff']:.6f}`；全部 5 套事后标注器镜像对称 `100% EXACT`。",
        "- **执行口径（`2026-11-18_mt4_001_review.md` §5~§6）**：① 全文按格子报 **`策略减随机`（`Δ vs Rand_XCH3`）** 增量与跑赢随机比例，不用“N/15 全正”；② **不做多空拆分**；③ 跨市场主候选为 **`ZP_SubV_StepBE`** 与 **`M_Fan_Onset`**，`H-31` 补丁不再作跨市场主张；④ 不改现役与影子账本。",
        "",
        "## 一、事后趋势段与两层结构覆盖盘点（严格仅作评估，不入信号）",
        "",
        "| 品种 | 周期 | `T1_SwingATR` (`k=6`) | `T2_EffRatio` (`ER≥0.4`) | `T3_SlowMASlope` (`MA60`) | `L1_BigTrend` (`k=10`) | `L2_SWave` (`k=4`) | `u_cell` |",
        "| :--- | :---: | :--- | :--- | :--- | :--- | :--- | ---: |",
    ]
    census = doc["census"]
    ucells = doc["u_cells"]
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            c = census[f"{sym}|{tf}"]
            fmt = lambda r: f"`{c[r]['n_segs']}段 · {c[r]['bar_cov_pct']:.1f}% · {c[r]['med_amp_atr']:.1f}ATR`"
            lines.append(
                f"| `{sym}` | `{tf}` | {fmt('T1_SwingATR')} | {fmt('T2_EffRatio')} | {fmt('T3_SlowMASlope')} | "
                f"{fmt('L1_BigTrend')} | {fmt('L2_SWave')} | `{ucells[f'{sym}|{tf}']:.5g}` |"
            )

    # Section 2: Per-cell Strategy minus Random (`ΔAvgR` & `ΔSumR`) + Beat-Random Ratio
    cs = doc["cell_summary"]
    br = doc["beat_rand_summary"]
    lines.extend([
        "",
        "## 二、按格子汇报：`策略减随机` (`ΔAvgR` / `ΔSumR`) 与跑赢随机比例（笔数 ≥ 20 格，扣 `2t`）",
        "",
        f"- **全局 15 策略 × 有效格子（笔数 ≥ 20）跑赢同格 `Rand_XCH3` 均 R 比例**：**`{br['total_beat_avg']}/{br['total_valid']} ({br['total_beat_avg_pct']:.1f}%)`**；跑赢总 2t R 比例：**`{br['total_beat_sum']}/{br['total_valid']} ({br['total_beat_sum_pct']:.1f}%)`**。",
        "",
        "### 2.1 两大跨市场保留候选（`ZP_SubV_StepBE` & `M_Fan_Onset`）全 18 格 `策略减随机` 明细",
        "",
        "| 策略 | 品种 | 周期 | 笔数 | 策略 `2t R` (`均R`) | `Rand_XCH3` (`均R`) | **`ΔSumR`** | **`ΔAvgR`** | 同离场 `Rand_StepBE ΔSumR` (`ΔAvgR`) |",
        "| :--- | :--- | :---: | ---: | :---: | :---: | ---: | ---: | :---: |",
    ])
    for s_key in PRIMARY_CANDIDATES:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                st = cs[f"{s_key}|{sym}|{tf}"]
                rx = cs[f"Rand_XCH3|{sym}|{tf}"]
                rb = cs[f"Rand_StepBE|{sym}|{tf}"]
                lines.append(
                    f"| `{s_key}` | `{sym}` | `{tf}` | `{st['n']}` | `{st['sum_r']:+.1f}R ({st['avg_r']:+.4f})` | "
                    f"`{rx['sum_r']:+.1f}R ({rx['avg_r']:+.4f})` | **`{st['sum_r']-rx['sum_r']:+.1f}R`** | "
                    f"**`{st['avg_r']-rx['avg_r']:+.4f}`** | `{st['sum_r']-rb['sum_r']:+.1f}R ({st['avg_r']-rb['avg_r']:+.4f})` |"
                )

    lines.extend([
        "",
        "### 2.2 全 15 套策略按格子跑赢随机（`ΔAvgR > 0`）比例总表",
        "",
        "| 策略 | 有效格数 (`n≥20`) | 跑赢 `Rand_XCH3` 均 R 格数 (%) | 跑赢 `Rand_XCH3` 总 R 格数 (%) | 黄金 (`XAUUSD`) 跑赢均 R | 原油 (`OILUSD`) 跑赢均 R | 离岸人民币 (`USDCNH`) 跑赢均 R |",
        "| :--- | ---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for s_key in STRAT_ORDER:
        b = br["by_strat"][s_key]
        lines.append(
            f"| `{s_key}` | `{b['valid']}` | **`{b['beat_avg']}/{b['valid']} ({b['beat_avg_pct']:.1f}%)`** | "
            f"`{b['beat_sum']}/{b['valid']} ({b['beat_sum_pct']:.1f}%)` | `{b['by_sym']['XAUUSD']}` | "
            f"`{b['by_sym']['OILUSD']}` | `{b['by_sym']['USDCNH']}` |"
        )

    # Section 3: 3-Definition Ex-Post Trend Attribution (Coverage / Capture / Chop Bleed)
    decomp = doc["decomp_table"]
    lines.extend([
        "",
        "## 三、三种事后趋势定义的三块归因：覆盖率、捕获率、震荡失血（全部按 `策略 - 随机`）",
        "",
        "> 判读规则（预登记）：`ΔCov < -5%` → **覆盖低(改入场)**；`ΔCov ≥ -5%` 且 `ΔCondCap < -3%` → **捕获低(改离场)**；`ΔBleed < -5R` → **失血大(缺环境层)**；`ΔBleed > 0` 表示比随机**少失血**。",
        "",
    ])
    for scope_lbl, scope_key in (
        ("3.1 `XAUUSD`（黄金）`30m+60m+240m+1d` 汇总三块归因", "XAUUSD|MTF_4TF"),
        ("3.2 `OILUSD`（原油）`30m+60m+240m+1d` 汇总三块归因", "OILUSD|MTF_4TF"),
        ("3.3 `USDCNH`（离岸人民币）`30m+60m+240m+1d` 汇总三块归因", "USDCNH|MTF_4TF"),
        ("3.4 `XAU_OIL`（金+油）`30m+60m+240m+1d` 汇总三块归因", "XAU_OIL|MTF_4TF"),
    ):
        lines.extend([f"### {scope_lbl}", ""])
        for td in TREND_DEFS:
            rx = decomp[f"Rand_XCH3|{scope_key}|{td}"]
            rb = decomp[f"Rand_StepBE|{scope_key}|{td}"]
            lines.extend([
                f"#### 定义 `{td}`（`{rx['n_segs']}` 段 · `Rand_XCH3`: `Cov {rx['cov_pct']:.1f}%`, `CondCap {rx['cond_cap_pct']:.1f}%`, `AllCap {rx['all_cap_pct']:.1f}%`, `TrendR {rx['tw_r']:+.1f}R`, `Bleed {rx['nontrend_r']:+.1f}R [{rx['nontrend_n']}t, 均{rx['nontrend_avg_r']:+.3f}R]`）",
                "",
                "| 策略 | `ΔTotal R` | `Cov% (ΔCov)` | `CondCap% (Δ)` | `AllCap% (Δ)` | `TrendR (Δ)` | `Bleed R (ΔBleed, 笔/均R)` | 三类归因诊断 |",
                "| :--- | ---: | :--- | :--- | :--- | :--- | :--- | :--- |",
            ])
            for s_key in STRAT_ORDER:
                st = decomp[f"{s_key}|{scope_key}|{td}"]
                d_tot = st["tot_r"] - rx["tot_r"]
                d_cov = st["cov_pct"] - rx["cov_pct"]
                d_cc = st["cond_cap_pct"] - rx["cond_cap_pct"]
                d_ac = st["all_cap_pct"] - rx["all_cap_pct"]
                d_tr = st["tw_r"] - rx["tw_r"]
                d_bl = st["nontrend_r"] - rx["nontrend_r"]
                lines.append(
                    f"| `{s_key}` | **`{d_tot:+.1f}R`** | `{st['cov_pct']:.1f}% ({d_cov:+.1f}%)` | "
                    f"`{st['cond_cap_pct']:.1f}% ({d_cc:+.1f}%)` | `{st['all_cap_pct']:.1f}% ({d_ac:+.1f}%)` | "
                    f"`{st['tw_r']:+.1f}R ({d_tr:+.1f}R)` | `{st['nontrend_r']:+.1f}R ({d_bl:+.1f}R, {st['nontrend_n']}t/{st['nontrend_avg_r']:+.3f}R)` | "
                    f"{diagnose_bucket(d_cov, d_cc, d_bl, d_tot)} |"
                )
            lines.append(
                f"| *辅助对照 `Rand_StepBE`* | `{rb['tot_r']-rx['tot_r']:+.1f}R` | `{rb['cov_pct']:.1f}% ({rb['cov_pct']-rx['cov_pct']:+.1f}%)` | "
                f"`{rb['cond_cap_pct']:.1f}% ({rb['cond_cap_pct']-rx['cond_cap_pct']:+.1f}%)` | `{rb['all_cap_pct']:.1f}% ({rb['all_cap_pct']-rx['all_cap_pct']:+.1f}%)` | "
                f"`{rb['tw_r']:+.1f}R ({rb['tw_r']-rx['tw_r']:+.1f}R)` | `{rb['nontrend_r']:+.1f}R ({rb['nontrend_r']-rx['nontrend_r']:+.1f}R, {rb['nontrend_n']}t/{rb['nontrend_avg_r']:+.3f}R)` | 同离场标尺 |"
            )
            lines.append("")

    # 3.5 Per-cell 3-definition consistency for primary candidates on 15m/30m/60m/240m
    lines.extend([
        "### 3.5 跨市场主候选（`ZP_SubV_StepBE` & `M_Fan_Onset`）关键单格三定义一致性（`ΔCov / ΔCondCap / ΔBleed`）",
        "",
        "| 策略 | 品种 | 周期 | `ΔTot R` | `T1_SwingATR` | `T2_EffRatio` | `T3_SlowMASlope` | 一致性判定 |",
        "| :--- | :--- | :---: | ---: | :--- | :--- | :--- | :--- |",
    ])
    for s_key in PRIMARY_CANDIDATES:
        for sym in SYMS_ORDER:
            for tf in ("15m", "30m", "60m", "240m"):
                tri = []
                diags = []
                d_tot0 = 0.0
                for td in TREND_DEFS:
                    st = decomp[f"{s_key}|{sym}|{tf}|{td}"]
                    rx = decomp[f"Rand_XCH3|{sym}|{tf}|{td}"]
                    d_cov = st["cov_pct"] - rx["cov_pct"]
                    d_cc = st["cond_cap_pct"] - rx["cond_cap_pct"]
                    d_bl = st["nontrend_r"] - rx["nontrend_r"]
                    d_tot0 = st["tot_r"] - rx["tot_r"]
                    tri.append(f"`{d_cov:+.1f}% / {d_cc:+.1f}% / {d_bl:+.1f}R`")
                    diags.append(diagnose_bucket(d_cov, d_cc, d_bl, d_tot0))
                cons = f"三定义一致: {diags[0]}" if (diags[0] == diags[1] == diags[2]) else f"分化({diags[0]} | {diags[1]} | {diags[2]})"
                lines.append(f"| `{s_key}` | `{sym}` | `{tf}` | **`{d_tot0:+.1f}R`** | {' | '.join(tri)} | {cons} |")

    # Section 4: Nested 2-Layer Profit Attribution (BigTrend vs SWave vs Chop) + Exit-Match Verification
    tl = doc["twolayer_table"]
    lines.extend([
        "",
        "## 四、两类盈利分层（大趋势 `L1_BigTrend` vs 波段 `L2_SWave` vs 震荡失血 `Chop`）与离场匹配核对",
        "",
        "> 逐笔归因口径：持仓覆盖同向 `L1_BigTrend (k=10)` 且净顺势推进 `>= 25%` 段幅 → 记 **`BigTrend`**；其余入场落在同向 `L2_SWave (k=4)` 或 `L1_BigTrend` 内 → 记 **`SWave`**；两者不沾 → 记 **`Chop`**。各层独立 `Cov%` 与 `CondCap%` 含层内全部顺势亏单（零幸存者偏差）。",
        "",
    ])
    for scope_lbl, scope_key in (
        ("4.1 `XAU_OIL`（金+油）`30m+60m+240m+1d` 两层盈利拆解", "XAU_OIL|MTF_4TF"),
        ("4.2 `XAUUSD`（黄金）`30m+60m+240m+1d` 两层盈利拆解", "XAUUSD|MTF_4TF"),
        ("4.3 `OILUSD`（原油）`30m+60m+240m+1d` 两层盈利拆解", "OILUSD|MTF_4TF"),
    ):
        rx_2l = tl[f"Rand_XCH3|{scope_key}"]
        rx_l1 = decomp[f"Rand_XCH3|{scope_key}|L1_BigTrend"]
        rx_l2 = decomp[f"Rand_XCH3|{scope_key}|L2_SWave"]
        lines.extend([
            f"### {scope_lbl}",
            "",
            f"- 基准 `Rand_XCH3`：`BigTrend {rx_2l['big_r']:+.1f}R (正盈占 {rx_2l['big_win_share_pct']:.1f}%)` | `SWave {rx_2l['sw_r']:+.1f}R (正盈占 {rx_2l['sw_win_share_pct']:.1f}%)` | `Chop {rx_2l['chop_r']:+.1f}R`；独立层 `L1 Cov {rx_l1['cov_pct']:.1f}% / CondCap {rx_l1['cond_cap_pct']:.1f}%` · `L2 Cov {rx_l2['cov_pct']:.1f}% / CondCap {rx_l2['cond_cap_pct']:.1f}%`。",
            "",
            "| 策略 | 正盈利占比 (`Big% / SWave% / Chop%`) | `Big_R (Δ)` | `SWave_R (Δ)` | `Chop_R (Δ)` | `L1大趋势 ΔCov / ΔCondCap` | `L2波段 ΔCov / ΔCondCap` | 主吃哪类钱 |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ])
        for s_key in STRAT_ORDER:
            s2 = tl[f"{s_key}|{scope_key}"]
            sl1 = decomp[f"{s_key}|{scope_key}|L1_BigTrend"]
            sl2 = decomp[f"{s_key}|{scope_key}|L2_SWave"]
            d_bg = s2["big_r"] - rx_2l["big_r"]
            d_sw = s2["sw_r"] - rx_2l["sw_r"]
            d_ch = s2["chop_r"] - rx_2l["chop_r"]
            if s2["big_win_share_pct"] >= 50.0:
                kind = "大趋势主导"
            elif s2["sw_win_share_pct"] >= 50.0:
                kind = "S波段主导"
            else:
                kind = "双层混合"
            lines.append(
                f"| `{s_key}` | `{s2['big_win_share_pct']:.1f}% / {s2['sw_win_share_pct']:.1f}% / {s2['chop_win_share_pct']:.1f}%` | "
                f"`{s2['big_r']:+.1f}R ({d_bg:+.1f})` | `{s2['sw_r']:+.1f}R ({d_sw:+.1f})` | `{s2['chop_r']:+.1f}R ({d_ch:+.1f})` | "
                f"`{sl1['cov_pct']-rx_l1['cov_pct']:+.1f}% / {sl1['cond_cap_pct']-rx_l1['cond_cap_pct']:+.1f}%` | "
                f"`{sl2['cov_pct']-rx_l2['cov_pct']:+.1f}% / {sl2['cond_cap_pct']-rx_l2['cond_cap_pct']:+.1f}%` | {kind} |"
            )
        lines.append("")

    # 4.4 Fixed-Entry Exit-Match Check (`XCH3 [Wait3R]` vs `StepBE` vs `X0`)
    em = doc["exit_match_table"]
    lines.extend([
        "### 4.4 离场匹配单变量核对（固定同一批入场：`XCH3 [Wait3R 宽松吊灯]` vs `StepBE [阶梯保本]` vs `X0 [不保本]`）",
        "",
        "| 标的 / 周期 | 入场骨架 | `XCH3 (Wait3R)` (`Tot / Big / SWave / Chop`) | `StepBE` (`Tot / Big / SWave / Chop`) | `X0` (`Tot / Big / SWave / Chop`) | `StepBE - XCH3` 净差 (Big差 / SWave差) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ])
    for scope_em, tf_em in (("XAU_OIL", "30m"), ("XAU_OIL", "60m"), ("XAU_OIL", "240m"), ("XAUUSD", "30m"), ("XAUUSD", "60m")):
        for fam, _ in EXIT_MATCH_BASES:
            xch = em[f"{fam}|XCH3|{scope_em}|{tf_em}"]
            sbe = em[f"{fam}|StepBE|{scope_em}|{tf_em}"]
            x0 = em[f"{fam}|X0|{scope_em}|{tf_em}"]
            fmt3 = lambda d: f"`{d['tot_r']:+.1f}R ({d['big_r']:+.1f} / {d['sw_r']:+.1f} / {d['chop_r']:+.1f})`"
            dtot = sbe["tot_r"] - xch["tot_r"]
            dbig = sbe["big_r"] - xch["big_r"]
            dsw = sbe["sw_r"] - xch["sw_r"]
            winner = "StepBE胜" if dtot > 1.0 else ("Wait3R胜" if dtot < -1.0 else "打平")
            lines.append(
                f"| `{scope_em} {tf_em}` | `{fam}` | {fmt3(xch)} | {fmt3(sbe)} | {fmt3(x0)} | "
                f"**`{dtot:+.1f}R`** (`Big {dbig:+.1f} / SW {dsw:+.1f}` · {winner}) |"
            )

    # Section 5: Multi-TF Equal-Risk Portfolio vs Gated Random
    pt = doc["portfolio_table"]
    lines.extend([
        "",
        "## 五、多周期等风险组合 vs 同门控随机对照（事先定死组合规则，不事后挑周期）",
        "",
        "> 每个 `(品种, 周期)` 独立 `K=1`，等风险分仓 `1R_slot = 0.5% / N_TFs`（按平仓时间合并净值，全 2 年单利年化）。`BeatRand` = 净 2t R 跑赢 20 个 `Rand_XCH3` 种子的个数；`周配对z` = 104 周策略与随机均值周收益差的配对 `z`。",
        "",
    ])
    for idx_p, (p_name, p_tfs) in enumerate(PORTFOLIOS.items(), 1):
        lines.extend([f"### 5.{idx_p} 组合 `{p_name}`（`{' + '.join(p_tfs)}` 等风险）", ""])
        for scope in ("XAU_OIL", "All3", "XAUUSD", "OILUSD", "USDCNH"):
            rx_p = pt[f"Rand_XCH3|{p_name}|{scope}"]
            rb_p = pt[f"Rand_StepBE|{p_name}|{scope}"]
            lines.extend([
                f"#### 标的：`{scope}`（`Rand_XCH3` 中位：`{rx_p['sum_2t_r']:+.1f}R`, 年化 `{rx_p['ann_ret_pct']:+.1f}%`, `DD {rx_p['max_dd_pct']:.1f}%`, `Eq15 {rx_p['eq15_ann_pct']:+.1f}%`, `PF {rx_p['pf']:.2f}`；`Rand_StepBE` 中位：`{rb_p['sum_2t_r']:+.1f}R`, `PF {rb_p['pf']:.2f}`）",
                "",
                "| 策略 | 笔数 | `2t SumR` | **`ΔSumR (vs Rand)`** | `Harsh R` | `2t 年化` | `DD%` | `Eq15%DD (Δ)` | `PF (Δ)` | `BeatRand` | `周配对 z` |",
                "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | :---: | :---: | ---: |",
            ])
            rows_p = sorted(
                [(pt[f"{s}|{p_name}|{scope}"]["delta_sum_r_xch3"], s, pt[f"{s}|{p_name}|{scope}"]) for s in STRAT_ORDER],
                key=lambda x: x[0], reverse=True,
            )
            for _ds, s_key, sp in rows_p:
                lines.append(
                    f"| `{s_key}` | `{sp['n_trades']}` | `{sp['sum_2t_r']:+.1f}R` | **`{sp['delta_sum_r_xch3']:+.1f}R`** | "
                    f"`{sp['sum_harsh_r']:+.1f}R` | `{sp['ann_ret_pct']:+.1f}%` | `{sp['max_dd_pct']:.1f}%` | "
                    f"`{sp['eq15_ann_pct']:+.1f}% ({sp['delta_eq15_xch3']:+.1f}%)` | `{sp['pf']:.2f} ({sp['delta_pf_xch3']:+.2f})` | "
                    f"`{sp['beat_rand_xch3']}/20` | `{sp['weekly_z_xch3']:+.2f}` |"
                )
            lines.append("")

    return "\n".join(lines) + "\n"


def main() -> None:
    t0 = time.time()
    m1._patch_h25_exact()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    sym_check = check_labelers_mirror_symmetry()
    print(f"[MT4-002] All 5 ex-post labelers mirror symmetry PASS: {json.dumps(sym_check)}")

    tasks = [(sym, tf) for sym in SYMS_ORDER for tf in TFS_ORDER]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(worker_cell, tasks)

    by_cell: Dict[Tuple[str, str], Dict[str, Any]] = {(o["sym"], o["tf"]): o for o in outs}

    # 1. Exact parity check against MT4-001 JSON
    m1_doc = json.loads((MT4_001_DIR / "results_mt4_001.json").read_text(encoding="utf-8"))
    max_t_diff = 0
    max_r_diff = 0.0
    for s_key in ALL_STRATS:
        for tf in TFS_ORDER:
            for sym in SYMS_ORDER:
                o = by_cell[(sym, tf)]
                n_now = len(o["mini_strats"][s_key])
                r_now = sum(x[3] for x in o["mini_strats"][s_key])
                ref = m1_doc["eval_table"][f"{s_key}|{sym}|{tf}"]["Full"]
                n_ref = int(ref.get("n_trades", 0))
                r_ref = float(ref["net2t"]["sum_r"]) if n_ref > 0 else 0.0
                max_t_diff = max(max_t_diff, abs(n_now - n_ref))
                max_r_diff = max(max_r_diff, abs(round(r_now, 2) - r_ref))
    print(f"[MT4-002] MT4-001 Parity Check: max_trade_diff={max_t_diff}, max_sum2t_diff={max_r_diff:.6f}")
    if max_t_diff != 0 or max_r_diff > 0.02:
        raise AssertionError(f"MT4-001 parity failed: trade_diff={max_t_diff}, r_diff={max_r_diff}")

    # 2. Export trade-by-trade JSONL.gz
    gz_path = RUN_DIR / "trades_all.jsonl.gz"
    export_cnt = 0
    with gzip.open(gz_path, "wt", encoding="utf-8") as gz:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                for row in by_cell[(sym, tf)]["export_rows"]:
                    gz.write(json.dumps(row, ensure_ascii=False) + "\n")
                    export_cnt += 1
    print(f"[MT4-002] Exported {export_cnt} K=1 trades -> {gz_path.name}")

    # 3. Per-cell summary & beat-random ratio (no L/S split)
    cell_summary: Dict[str, Any] = {}
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            o = by_cell[(sym, tf)]
            for s_key in ALL_STRATS:
                cell_summary[f"{s_key}|{sym}|{tf}"] = eval_cell_basic(o["mini_strats"][s_key])
            for r_lbl, r_k in (("Rand_XCH3", "mini_rx"), ("Rand_StepBE", "mini_rb")):
                s_ev = [eval_cell_basic(o[r_k][i]) for i in range(20)]
                cell_summary[f"{r_lbl}|{sym}|{tf}"] = {
                    "n": int(round(float(np.median([e["n"] for e in s_ev])))),
                    "sum_r": round(float(np.median([e["sum_r"] for e in s_ev])), 2),
                    "avg_r": round(float(np.median([e["avg_r"] for e in s_ev])), 4),
                    "pf": round(float(np.median([e["pf"] for e in s_ev])), 2),
                }

    tot_valid = 0
    tot_beat_avg = 0
    tot_beat_sum = 0
    by_strat_br: Dict[str, Any] = {}
    for s_key in STRAT_ORDER:
        sv = 0
        sba = 0
        sbs = 0
        sym_str: Dict[str, str] = {}
        for sym in SYMS_ORDER:
            v_sm = 0
            ba_sm = 0
            for tf in TFS_ORDER:
                st = cell_summary[f"{s_key}|{sym}|{tf}"]
                rx = cell_summary[f"Rand_XCH3|{sym}|{tf}"]
                if st["n"] >= 20:
                    sv += 1
                    v_sm += 1
                    tot_valid += 1
                    if st["avg_r"] > rx["avg_r"]:
                        sba += 1
                        ba_sm += 1
                        tot_beat_avg += 1
                    if st["sum_r"] > rx["sum_r"]:
                        sbs += 1
                        tot_beat_sum += 1
            sym_str[sym] = f"{ba_sm}/{v_sm}"
        by_strat_br[s_key] = {
            "valid": sv, "beat_avg": sba, "beat_sum": sbs,
            "beat_avg_pct": round(sba / max(sv, 1) * 100.0, 1),
            "beat_sum_pct": round(sbs / max(sv, 1) * 100.0, 1),
            "by_sym": sym_str,
        }
    beat_rand_summary = {
        "total_valid": tot_valid,
        "total_beat_avg": tot_beat_avg,
        "total_beat_avg_pct": round(tot_beat_avg / max(tot_valid, 1) * 100.0, 1),
        "total_beat_sum": tot_beat_sum,
        "total_beat_sum_pct": round(tot_beat_sum / max(tot_valid, 1) * 100.0, 1),
        "by_strat": by_strat_br,
    }

    # 4. Decomp tables across all 5 regimes (3 trend defs + 2 nested layers)
    decomp_table: Dict[str, Any] = {}
    tfs_4 = PORTFOLIOS["MTF_Full2Y_4TF"]
    for rg in ALL_REGIMES:
        for sym in SYMS_ORDER:
            for tf in TFS_ORDER:
                o = by_cell[(sym, tf)]
                for s_key in ALL_STRATS:
                    decomp_table[f"{s_key}|{sym}|{tf}|{rg}"] = finalize_decomp(o["decomp_strats"][rg][s_key])
                for r_lbl, r_k in (("Rand_XCH3", "decomp_rx"), ("Rand_StepBE", "decomp_rb")):
                    decomp_table[f"{r_lbl}|{sym}|{tf}|{rg}"] = median_dict([finalize_decomp(o[r_k][rg][i]) for i in range(20)])
        for scope, usyms in UNIVERSES.items():
            for s_key in ALL_STRATS:
                parts = [by_cell[(sm, tf)]["decomp_strats"][rg][s_key] for sm in usyms for tf in tfs_4]
                decomp_table[f"{s_key}|{scope}|MTF_4TF|{rg}"] = finalize_decomp(sum_decomps(parts))
            for r_lbl, r_k in (("Rand_XCH3", "decomp_rx"), ("Rand_StepBE", "decomp_rb")):
                s_fin = [finalize_decomp(sum_decomps([by_cell[(sm, tf)][r_k][rg][i] for sm in usyms for tf in tfs_4])) for i in range(20)]
                decomp_table[f"{r_lbl}|{scope}|MTF_4TF|{rg}"] = median_dict(s_fin)

    # 5. Nested 2-Layer Profit Decomposition tables
    twolayer_table: Dict[str, Any] = {}
    for sym in SYMS_ORDER:
        for tf in TFS_ORDER:
            o = by_cell[(sym, tf)]
            for s_key in ALL_STRATS:
                twolayer_table[f"{s_key}|{sym}|{tf}"] = finalize_two_layer(o["twolayer_strats"][s_key])
            for r_lbl, r_k in (("Rand_XCH3", "twolayer_rx"), ("Rand_StepBE", "twolayer_rb")):
                twolayer_table[f"{r_lbl}|{sym}|{tf}"] = median_dict([finalize_two_layer(o[r_k][i]) for i in range(20)])
    for scope, usyms in UNIVERSES.items():
        for s_key in ALL_STRATS:
            twolayer_table[f"{s_key}|{scope}|MTF_4TF"] = finalize_two_layer(
                sum_two_layer([by_cell[(sm, tf)]["twolayer_strats"][s_key] for sm in usyms for tf in tfs_4])
            )
        for r_lbl, r_k in (("Rand_XCH3", "twolayer_rx"), ("Rand_StepBE", "twolayer_rb")):
            twolayer_table[f"{r_lbl}|{scope}|MTF_4TF"] = median_dict([
                finalize_two_layer(sum_two_layer([by_cell[(sm, tf)][r_k][i] for sm in usyms for tf in tfs_4]))
                for i in range(20)
            ])

    # 6. Fixed-Entry Exit-Match Table (`XCH3` vs `StepBE` vs `X0`)
    exit_match_table: Dict[str, Any] = {}
    for fam, _ in EXIT_MATCH_BASES:
        for exm in ("XCH3", "StepBE", "X0"):
            for scope, usyms in UNIVERSES.items():
                for tf in TFS_ORDER:
                    parts = [by_cell[(sm, tf)]["exit_match_2l"][f"{fam}|{exm}"] for sm in usyms]
                    exit_match_table[f"{fam}|{exm}|{scope}|{tf}"] = finalize_two_layer(sum_two_layer(parts))
                parts_4 = [by_cell[(sm, tf)]["exit_match_2l"][f"{fam}|{exm}"] for sm in usyms for tf in tfs_4]
                exit_match_table[f"{fam}|{exm}|{scope}|MTF_4TF"] = finalize_two_layer(sum_two_layer(parts_4))

    # 7. Multi-TF Equal-Risk Portfolio Table vs Gated Random
    portfolio_table: Dict[str, Any] = {}
    span_2y = float(m1.TS_2024_END - m1.TS_2023_START) / (365.25 * 86400.0)
    for p_name, p_tfs in PORTFOLIOS.items():
        for scope, usyms in UNIVERSES.items():
            rand_evals: Dict[str, List[Dict[str, Any]]] = {}
            for r_lbl, r_field in (("Rand_XCH3", "mini_rx"), ("Rand_StepBE", "mini_rb")):
                ev_list = []
                for seed_i in range(20):
                    m_by_tf = {tf: [x for sm in usyms for x in by_cell[(sm, tf)][r_field][seed_i]] for tf in p_tfs}
                    ev_list.append(eval_equal_risk_portfolio(m_by_tf, p_tfs, span_2y))
                rand_evals[r_lbl] = ev_list
                portfolio_table[f"{r_lbl}|{p_name}|{scope}"] = {
                    "n_trades": int(round(float(np.median([e["n_trades"] for e in ev_list])))),
                    "sum_2t_r": round(float(np.median([e["sum_2t_r"] for e in ev_list])), 2),
                    "sum_harsh_r": round(float(np.median([e["sum_harsh_r"] for e in ev_list])), 2),
                    "ann_ret_pct": round(float(np.median([e["ann_ret_pct"] for e in ev_list])), 2),
                    "max_dd_pct": round(float(np.median([e["max_dd_pct"] for e in ev_list])), 2),
                    "eq15_ann_pct": round(float(np.median([e["eq15_ann_pct"] for e in ev_list])), 2),
                    "pf": round(float(np.median([e["pf"] for e in ev_list])), 2),
                }
            rx_list = rand_evals["Rand_XCH3"]
            rx_med = portfolio_table[f"Rand_XCH3|{p_name}|{scope}"]
            rx_wk_mean = np.mean(np.stack([e["weekly"] for e in rx_list], axis=0), axis=0)
            rb_list = rand_evals["Rand_StepBE"]
            rb_med = portfolio_table[f"Rand_StepBE|{p_name}|{scope}"]
            for s_key in ALL_STRATS:
                m_by_tf = {tf: [x for sm in usyms for x in by_cell[(sm, tf)]["mini_strats"][s_key]] for tf in p_tfs}
                ev = eval_equal_risk_portfolio(m_by_tf, p_tfs, span_2y)
                diff_wk = ev["weekly"] - rx_wk_mean
                sd_wk = float(np.std(diff_wk, ddof=1))
                wk_z = float(np.mean(diff_wk) / (sd_wk / math.sqrt(len(diff_wk)))) if sd_wk > 1e-9 else 0.0
                portfolio_table[f"{s_key}|{p_name}|{scope}"] = {
                    "n_trades": ev["n_trades"],
                    "sum_2t_r": ev["sum_2t_r"],
                    "sum_harsh_r": ev["sum_harsh_r"],
                    "ann_ret_pct": ev["ann_ret_pct"],
                    "max_dd_pct": ev["max_dd_pct"],
                    "eq15_ann_pct": ev["eq15_ann_pct"],
                    "pf": ev["pf"],
                    "delta_sum_r_xch3": round(ev["sum_2t_r"] - rx_med["sum_2t_r"], 2),
                    "delta_eq15_xch3": round(ev["eq15_ann_pct"] - rx_med["eq15_ann_pct"], 2),
                    "delta_pf_xch3": round(ev["pf"] - rx_med["pf"], 2),
                    "beat_rand_xch3": int(sum(1 for e in rx_list if ev["sum_2t_r"] > e["sum_2t_r"])),
                    "weekly_z_xch3": round(wk_z, 2),
                    "delta_sum_r_stepbe": round(ev["sum_2t_r"] - rb_med["sum_2t_r"], 2),
                    "beat_rand_stepbe": int(sum(1 for e in rb_list if ev["sum_2t_r"] > e["sum_2t_r"])),
                }

    elapsed = round(time.time() - t0, 1)
    out_doc = {
        "run": "MT4-002",
        "lock_start": m1.LOCK_START_STR,
        "lock_end": m1.LOCK_END_STR,
        "vaults_opened": ["H3", "C1"],
        "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "mt4_h3_c1_look_count": 2,
        "mt4_locked_look_count": 0,
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "export_trade_count": export_cnt,
        "parity_check": {"max_trade_diff": max_t_diff, "max_sum2t_diff": round(max_r_diff, 6), "passed": True},
        "labeler_symmetry_check": sym_check,
        "census": {f"{sym}|{tf}": by_cell[(sym, tf)]["census"] for sym in SYMS_ORDER for tf in TFS_ORDER},
        "u_cells": {f"{sym}|{tf}": round(by_cell[(sym, tf)]["u_cell"], 6) for sym in SYMS_ORDER for tf in TFS_ORDER},
        "cell_summary": cell_summary,
        "beat_rand_summary": beat_rand_summary,
        "decomp_table": decomp_table,
        "twolayer_table": twolayer_table,
        "exit_match_table": exit_match_table,
        "portfolio_table": portfolio_table,
    }
    (RUN_DIR / "results_mt4_002.json").write_text(json.dumps(out_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(render_report(out_doc), encoding="utf-8")
    print(f"[MT4-002] Completed in {elapsed}s -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
