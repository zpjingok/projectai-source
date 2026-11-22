#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 167 (explore · exit · strictly D-59 / D-73 Stage-1 zero-P&L geometric recognition):
  - Quantifies ZPJ's 12 STR-V2-0013 Turtle-Soup / K>3 exit samples
    (S-0551, S-0561, S-0563, S-0564, S-0565, S-0567, S-0572, S-0579, S-0580,
     S-0595, S-0617, S-0618) into a causal geometric exit operator:
      TS_MA5_Exhaust (M1):
        Stage 1 (W1): Continuous surge >= 2.8 ATR + extreme MA3/5/10 slopes & MA5-20 fan
        Stage 2 (PB): Substantial pullback >= 1.15 ATR (25%~65% of W1) piercing MA3/MA5
        Stage 3 (W2): Second push >= 1.0 ATR back to W1 extreme [-0.50, +1.10] ATR,
                      with SMA5 window-exit stall (rv5 <= 0.78) & MA5-10 fan contraction
        Stage 4 (Trigger): Rejection wick/reversal (T1_Reject) or flat MA5 stall (T2_MA5Flat)
  - Compares 3 formulations (M1_TS_MA5_Exhaust, M2_MA3_5_10_AreaCurv, M3_PPO_3_10_3_Div)
    plus traditional MACD(12,26,9) DIF divergence baseline.
  - Scans STR-V2-0013 full library (94 active samples) and Design_2025_2026
    (15 symbols x 9 native TFs, zero P&L).
  - Exports 24 spoiler-free cards (4 anchors + 20 blind cards) to research_queues/
    and verifies 24/24 rendering via ModelReview.research_queue_card.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import random
import statistics
import subprocess
import sys
import time
import warnings
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parents[2]
RESEARCH_UI_DIR = PROJECT_ROOT / "research-ui"
LIVE_MONITOR_DIR = PROJECT_ROOT / "live_monitor"
STRAT_V2_ROOT = PROJECT_ROOT / "strategy-research-v2"
MR_DIR = STRAT_V2_ROOT / "MR-模型复盘"
QUEUES_DIR = MR_DIR / "research_queues"

for _p in (PROJECT_ROOT, RESEARCH_UI_DIR, LIVE_MONITOR_DIR, MR_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import data_adapter  # noqa: E402
import model_review as mr  # noqa: E402
import sample_intake as si  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from e08_backtest import core_v1 as core  # noqa: E402
from live_monitor.incubator.runner import _strict_close_ts  # noqa: E402

TZ_SH = dt.timezone(dt.timedelta(hours=8))
DATA_CUTOFF = "2026-11-20T02:00:00+08:00"
CUTOFF_TS = int(core.epoch_shanghai_wall_clock(DATA_CUTOFF))
DESIGN_START = "2025-01-01T00:00:00+08:00"
DESIGN_START_TS = int(core.epoch_shanghai_wall_clock(DESIGN_START))

TFS: Tuple[str, ...] = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d")
UNIVERSE_15: Tuple[str, ...] = tuple(f"KQ.i@{code}" for code, _, _ in core.UNIVERSE_INSTRUMENTS)
ROOT_TO_NAME: Dict[str, str] = {code: name for code, name, _ in core.UNIVERSE_INSTRUMENTS}

QUEUE_ID = "run167_ts_ma5_exhaust_exit_r1"
QUEUE_TITLE = "Run167 极致斜率深回调二次冲顶MA5失速离场第1轮看图"
QUEUE_PATH = QUEUES_DIR / f"{QUEUE_ID}.json"

TARGET_12_IDS: Tuple[str, ...] = (
    "STR-V2-0013/S-0551",
    "STR-V2-0013/S-0561",
    "STR-V2-0013/S-0563",
    "STR-V2-0013/S-0564",
    "STR-V2-0013/S-0565",
    "STR-V2-0013/S-0567",
    "STR-V2-0013/S-0572",
    "STR-V2-0013/S-0579",
    "STR-V2-0013/S-0580",
    "STR-V2-0013/S-0595",
    "STR-V2-0013/S-0617",
    "STR-V2-0013/S-0618",
)


# =====================================================================
# Pure Causal Primitives (Exact Mirror Symmetry via p0 Shift & Sliding View)
# =====================================================================
def compute_sma(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal Simple Moving Average without cumsum cancellation."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        out[p - 1 :] = sliding_window_view(arr.astype(np.float64), p).mean(axis=1)
    return out


def compute_atr14(h: np.ndarray, l: np.ndarray, c: np.ndarray) -> np.ndarray:
    """Strictly causal ATR(14) = SMA(TR, 14), matching core_v1 & dynamic_blocks."""
    n = len(c)
    tr = np.zeros(n, dtype=np.float64)
    if n == 0:
        return tr
    tr[0] = float(h[0] - l[0])
    if n > 1:
        pc = c[:-1]
        tr[1:] = np.maximum(h[1:] - l[1:], np.maximum(np.abs(h[1:] - pc), np.abs(l[1:] - pc)))
    return compute_sma(tr, 14)


def compute_ema(arr: np.ndarray, p: int) -> np.ndarray:
    """Strictly causal EMA used ONLY for traditional MACD(12,26,9) contrast."""
    n = len(arr)
    out = np.empty(n, dtype=np.float64)
    if n == 0:
        return out
    alpha = 2.0 / float(p + 1)
    out[0] = float(arr[0])
    for i in range(1, n):
        out[i] = alpha * float(arr[i]) + (1.0 - alpha) * out[i - 1]
    return out


def precompute_exit_pack(
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    include_macd: bool = True,
) -> Dict[str, Any]:
    """Precompute shifted-origin SMA(3,5,10,20,60,120) and ATR(14) arrays."""
    p0 = float(c[0]) if len(c) > 0 else 0.0
    h0, l0, c0 = h - p0, l - p0, c - p0
    pack: Dict[str, Any] = {
        "p0": p0,
        "sma": {p: compute_sma(c0, p) for p in (3, 5, 10, 20, 60, 120)},
        "atr": compute_atr14(h0, l0, c0),
    }
    if include_macd:
        dif = compute_ema(c0, 12) - compute_ema(c0, 26)
        dea = compute_ema(dif, 9)
        pack["dif"] = dif
        pack["hist"] = 2.0 * (dif - dea)
    return pack


def scan_ts_ma5_exhaust(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    side: int,
    variant: str = "M1",
    min_j: int = 0,
    pack: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Causal exit scanner for:
      - 'M1'       : TS_MA5_Exhaust (4-stage extreme-slope surge -> deep PB -> W2 stall -> trigger)
      - 'M2'       : MA3_5_10_AreaCurv (MA3-MA5 positive area decay + MA10 curvature)
      - 'M3'       : PPO_3_10_3_Div ((MA3-MA10)/ATR divergence near 10-bar extreme)
      - 'MACD_DIV' : Traditional MACD(12,26,9) DIF divergence near 10-bar extreme
    """
    n = len(c)
    if n < 35:
        return []

    p0 = float(c[0])
    o0, h0, l0, c0 = o - p0, h - p0, l - p0, c - p0
    if pack is None:
        pack = precompute_exit_pack(h, l, c, include_macd=(variant == "MACD_DIV"))
    else:
        assert pack["p0"] == p0, f"Causal p0 origin mismatch: {pack['p0']} vs {p0}"

    atr = pack["atr"]
    m3 = pack["sma"][3]
    m5 = pack["sma"][5]
    m10 = pack["sma"][10]
    m20 = pack["sma"][20]

    s = float(side)
    P_ext = h0 if side == 1 else -l0
    P_opp = l0 if side == 1 else -h0
    P_c = s * c0
    P_o = s * o0
    M3 = s * m3
    M5 = s * m5
    M10 = s * m10
    M20 = s * m20

    v3 = np.diff(M3, prepend=np.nan) / atr
    v5 = np.diff(M5, prepend=np.nan) / atr
    v10 = np.diff(M10, prepend=np.nan) / atr
    sp5_10 = (M5 - M10) / atr
    sp5_20 = (M5 - M20) / atr

    start_j = max(30, int(min_j))
    out: List[Dict[str, Any]] = []

    if variant == "M1":
        for j in range(start_j, n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(M20[j]) and np.isfinite(v10[j]) and float(M10[j]) > float(M20[j])):
                continue

            best_match: Optional[Dict[str, Any]] = None
            for t1 in range(j - 9, j - 1):
                w1_lo = max(20, t1 - 8)
                w1_hi = t1 + 1
                if w1_lo > w1_hi:
                    continue
                if not np.isfinite(v10[w1_lo]) or not np.isfinite(sp5_20[w1_lo]):
                    continue

                pk_v3_w1 = float(np.nanmax(v3[w1_lo : w1_hi + 1]))
                pk_v5_w1 = float(np.nanmax(v5[w1_lo : w1_hi + 1]))
                pk_v10_w1 = float(np.nanmax(v10[w1_lo : w1_hi + 1]))
                pk_sp5_20 = float(np.nanmax(sp5_20[w1_lo:j]))
                pk_sp5_10 = float(np.nanmax(sp5_10[w1_lo : t1 + 3]))

                w1_s_lo = max(14, t1 - 10)
                w1_start = w1_s_lo + int(np.argmin(P_opp[w1_s_lo : t1 + 1]))
                w1_amp = float(P_ext[t1] - P_opp[w1_start])
                w1_amp_atr = w1_amp / aj

                # Stage 1: Continuous surge + extreme MA slopes
                if not (
                    w1_amp_atr >= 2.8
                    and pk_v3_w1 >= 0.60
                    and pk_v5_w1 >= 0.45
                    and pk_v10_w1 >= 0.33
                    and pk_sp5_20 >= 1.85
                ):
                    continue
                if P_ext[t1] < float(np.max(P_ext[max(14, t1 - 3) : t1 + 1])):
                    continue

                # Stage 2: Substantial pullback piercing fast MA
                for t_pb in range(t1 + 1, j):
                    pb_amp_ext = float(P_ext[t1] - P_opp[t_pb]) / aj
                    pb_amp_c = float(P_ext[t1] - P_c[t_pb]) / aj
                    pb_ratio = float(P_ext[t1] - P_opp[t_pb]) / max(w1_amp, 1e-12)
                    if not (pb_amp_ext >= 1.15 and pb_amp_c >= 1.0 and 0.25 <= pb_ratio <= 0.65):
                        continue

                    c_behind_ma5 = float(M5[t_pb] - P_c[t_pb]) / aj
                    opp_body = float(P_o[t_pb] - P_c[t_pb]) / aj
                    if not (c_behind_ma5 >= -0.05 or (opp_body >= 1.0 and float(M3[t_pb] - P_c[t_pb]) / aj >= -0.35)):
                        continue

                    # Stage 3: Wave 2 re-push to W1 extreme + MA5 stall + fan contraction
                    t2_lo = max(t_pb + 1, j - 2)
                    t2 = t2_lo + int(np.argmax(P_ext[t2_lo : j + 1]))
                    w2_push_atr = float(P_ext[t2] - P_c[t_pb]) / aj
                    if w2_push_atr < 1.0:
                        continue

                    dp_ext_atr = float(P_ext[t2] - P_ext[t1]) / aj
                    if not (-0.50 <= dp_ext_atr <= 1.10):
                        continue

                    v5_w2 = float(np.max(v5[t2_lo : j + 1]))
                    rv5 = v5_w2 / max(pk_v5_w1, 1e-12)
                    if not (rv5 <= 0.78 and float(sp5_10[j]) < pk_sp5_10 and float(M10[j]) > float(M20[j])):
                        continue

                    # Stage 4: Rejection or MA5 flat stall at decision bar j
                    rej_atr = float(P_ext[t2] - P_c[j]) / aj
                    rng_j = max(float(h0[j] - l0[j]), 1e-12)
                    c_pos_j = float(c0[j] - l0[j]) / rng_j if side == 1 else float(h0[j] - c0[j]) / rng_j

                    trig1 = rej_atr >= 0.40 and c_pos_j <= 0.55
                    trig2 = (
                        rv5 <= 0.20
                        and float(sp5_10[j]) <= 0.20
                        and dp_ext_atr <= 0.05
                        and float(P_c[j] - P_c[j - 1]) / aj > 0.0
                    )
                    if not (trig1 or trig2):
                        continue

                    ext_price_w2 = float((h[t2] if side == 1 else l[t2]))
                    best_match = {
                        "j": int(j),
                        "side": int(side),
                        "t1": int(t1),
                        "t_pb": int(t_pb),
                        "t2": int(t2),
                        "t1_rel": int(t1 - j),
                        "tpb_rel": int(t_pb - j),
                        "t2_rel": int(t2 - j),
                        "w1_amp_atr": round(w1_amp_atr, 2),
                        "pb_amp_atr": round(pb_amp_ext, 2),
                        "pb_ratio": round(pb_ratio, 2),
                        "w2_push_atr": round(w2_push_atr, 2),
                        "dp_ext_atr": round(dp_ext_atr, 2),
                        "pk_v3_w1": round(pk_v3_w1, 2),
                        "pk_v5_w1": round(pk_v5_w1, 2),
                        "pk_v10_w1": round(pk_v10_w1, 2),
                        "v5_w2": round(v5_w2, 2),
                        "rv5": round(rv5, 2),
                        "sp5_10_j": round(float(sp5_10[j]), 2),
                        "rej_atr": round(rej_atr, 2),
                        "c_pos_j": round(c_pos_j, 2),
                        "trig": "T1_Reject" if trig1 else "T2_MA5Flat",
                        "ext_price_w2": ext_price_w2,
                        "atr_ticks": round(aj / tick, 2),
                    }
                    break
                if best_match is not None:
                    break
            if best_match is not None:
                out.append(best_match)
        return out

    if variant == "M2":
        g35 = (M3 - M5) / atr
        for j in range(start_j, n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(v10[j - 2]) and np.isfinite(g35[j - 10])):
                continue
            area_w1 = float(np.sum(np.maximum(0.0, g35[j - 10 : j - 2])))
            area_w2 = float(np.sum(np.maximum(0.0, g35[j - 2 : j + 1])))
            kappa10 = float(v10[j] - v10[j - 2])
            near_ext = float(np.max(P_ext[j - 2 : j + 1])) >= float(np.max(P_ext[j - 10 : j - 2])) - 0.5 * aj
            if area_w1 >= 1.5 and area_w2 < 0.4 * area_w1 and kappa10 < 0.05 and near_ext and M10[j] > M20[j]:
                out.append({"j": int(j), "side": int(side), "atr_ticks": round(aj / tick, 2)})
        return out

    if variant == "M3":
        i310 = (M3 - M10) / atr
        g35 = (M3 - M5) / atr
        for j in range(start_j, n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(i310[j - 10]) and np.isfinite(M20[j])):
                continue
            near_ext = float(np.max(P_ext[j - 1 : j + 1])) >= float(np.max(P_ext[j - 10 : j - 1])) - 0.5 * aj
            pk_i310 = float(np.max(i310[j - 10 : j - 2]))
            rej_or_shrink = (float(g35[j]) < float(g35[j - 1])) or (float(P_ext[j] - P_c[j]) / aj >= 0.4)
            if near_ext and pk_i310 >= 1.0 and float(i310[j]) < pk_i310 and rej_or_shrink and M10[j] > M20[j]:
                out.append({"j": int(j), "side": int(side), "atr_ticks": round(aj / tick, 2)})
        return out

    if variant == "MACD_DIV":
        DIF = s * pack["dif"]
        for j in range(start_j, n):
            aj = float(atr[j])
            if not (np.isfinite(aj) and aj > 0.0 and np.isfinite(M20[j])):
                continue
            near_ext = float(np.max(P_ext[j - 1 : j + 1])) >= float(np.max(P_ext[j - 10 : j - 1])) - 0.5 * aj
            if near_ext and float(DIF[j]) < float(np.max(DIF[j - 10 : j - 2])) and M10[j] > M20[j]:
                out.append({"j": int(j), "side": int(side), "atr_ticks": round(aj / tick, 2)})
        return out

    raise ValueError(f"Unknown variant: {variant}")


def dedup_events(evs: List[Dict[str, Any]], cooldown: int = 3) -> List[Dict[str, Any]]:
    """Causal event deduplication: keep first trigger per cluster (gap > cooldown bars)."""
    kept: List[Dict[str, Any]] = []
    last_j = -10**9
    for ev in evs:
        j = int(ev["j"])
        if j - last_j > cooldown:
            kept.append(ev)
            last_j = j
    return kept


# =====================================================================
# Shared Helpers
# =====================================================================
def bars_to_arrays(bars: List[Dict[str, Any]]) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    o = np.array([float(b["open"]) for b in bars], dtype=np.float64)
    h = np.array([float(b["high"]) for b in bars], dtype=np.float64)
    l = np.array([float(b["low"]) for b in bars], dtype=np.float64)
    c = np.array([float(b["close"]) for b in bars], dtype=np.float64)
    return o, h, l, c


def load_bars_strict(sym: str, tf: str, cutoff_ts: int = CUTOFF_TS) -> List[Dict[str, Any]]:
    cid = sym if ":" in sym else f"tianqin:{sym}"
    raw_sym = cid.split(":", 1)[1]
    res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
    bars = res.get("bars") or []
    return [b for b in bars if _strict_close_ts(b, tf) <= cutoff_ts]


def load_sample_full_bars(d: Dict[str, Any], path: Path) -> List[Dict[str, Any]]:
    """Load complete bar history for a STR-V2 sample, avoiding 2000-bar truncation."""
    cid = str(d.get("contract_id") or "")
    tf = str(d.get("timeframe") or "")
    et = d.get("exit_time")
    raw_sym = cid.split(":", 1)[1] if ":" in cid else cid
    res = data_adapter.bars(PROJECT_ROOT, raw_sym, tf, limit=200000, contract_id=cid, copy_result=False)
    bars = res.get("bars") or []
    if bars and (et is None or any(int(b["time"]) == int(et) for b in bars)):
        return bars
    return si.load_sample_bars(d, path)


def tick_for_symbol(cost_table: Dict[str, Dict[str, float]], cid: str) -> float:
    root = si.normalize_symbol_root(cid)
    if root in cost_table and "tick" in cost_table[root]:
        return float(cost_table[root]["tick"])
    try:
        return float(core.get_symbol_tick(root))
    except KeyError:
        return 1.0


def fmt_ui_dt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def fmt_bj_dt(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), TZ_SH).strftime("%Y-%m-%d %H:%M")


# =====================================================================
# P0: Causality Truncation, min_j, Price-Mirror Symmetry, 2d Leak & core_v1
# =====================================================================
def run_p0_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    rng = random.Random(2026112167)
    test_syms = ["KQ.i@DCE.p", "KQ.i@CFFEX.IM", "KQ.i@GFEX.lc", "KQ.i@SHFE.ru", "KQ.i@INE.sc"]
    test_tfs = ["5m", "15m", "30m", "120m", "1d", "2d"]

    trunc_diffs = 0
    trunc_signals_checked = 0
    min_j_diffs = 0

    sampled_pairs = rng.sample([(s, tf) for s in test_syms for tf in test_tfs], 10)
    for sym, tf in sampled_pairs:
        bars = load_bars_strict(sym, tf, CUTOFF_TS)
        if len(bars) < 90:
            continue
        o, h, l, c = bars_to_arrays(bars)
        pack = precompute_exit_pack(h, l, c, include_macd=False)
        tick = tick_for_symbol(cost_table, sym)
        for side in (1, -1):
            full_evs = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", 0, pack)
            trunc_signals_checked += len(full_evs)
            cuts = sorted(rng.sample(range(50, len(bars)), min(3, len(bars) - 50)))
            for cut in cuts:
                sub_evs = scan_ts_ma5_exhaust(o[: cut + 1], h[: cut + 1], l[: cut + 1], c[: cut + 1], tick, side, "M1", 0, None)
                if [e["j"] for e in full_evs if e["j"] <= cut] != [e["j"] for e in sub_evs]:
                    trunc_diffs += 1
            if full_evs:
                mid_cut = full_evs[len(full_evs) // 2]["j"]
                mj_evs = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", mid_cut, pack)
                if [e["j"] for e in mj_evs] != [e["j"] for e in full_evs if e["j"] >= mid_cut]:
                    min_j_diffs += 1

    # Exact price-mirror symmetry across all 9 native TFs on KQ.i@DCE.p
    mirror_diffs = 0
    mirror_signals_checked = 0
    for tf in TFS:
        bars = load_bars_strict("KQ.i@DCE.p", tf, CUTOFF_TS)
        o, h, l, c = bars_to_arrays(bars)
        tick = tick_for_symbol(cost_table, "KQ.i@DCE.p")
        k_off = float(np.max(h)) + 20.0 * tick
        om, hm, lm, cm = k_off - o, k_off - l, k_off - h, k_off - c
        for side in (1, -1):
            s_orig = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1")
            s_mirr = scan_ts_ma5_exhaust(om, hm, lm, cm, tick, -side, "M1")
            mirror_signals_checked += len(s_orig)
            if [e["j"] for e in s_orig] != [e["j"] for e in s_mirr]:
                mirror_diffs += 1

    # 2d strict close alignment leak check across all 15 symbols
    leak_2d_cnt = 0
    bars_2d_total = 0
    for sym in UNIVERSE_15:
        bars_2d = load_bars_strict(sym, "2d", CUTOFF_TS)
        bars_2d_total += len(bars_2d)
        for b in bars_2d:
            if int(_strict_close_ts(b, "2d")) > CUTOFF_TS:
                leak_2d_cnt += 1

    t0 = time.time()
    proc = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "e08_backtest/core_v1/tests", "-p", "test_*.py"],
        cwd=str(PROJECT_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    core_ok = proc.returncode == 0
    core_sec = round(time.time() - t0, 2)

    assert trunc_diffs == 0, f"Causal truncation failed: {trunc_diffs}"
    assert min_j_diffs == 0, f"min_j slice failed: {min_j_diffs}"
    assert mirror_diffs == 0, f"Mirror symmetry failed: {mirror_diffs}"
    assert leak_2d_cnt == 0, f"2d cutoff leak failed: {leak_2d_cnt}"
    assert core_ok, f"core_v1 tests failed:\n{proc.stderr}"

    return {
        "truncation_points_tested": 30,
        "truncation_signals_checked": int(trunc_signals_checked),
        "truncation_diffs": int(trunc_diffs),
        "min_j_diffs": int(min_j_diffs),
        "mirror_tfs_tested": len(TFS),
        "mirror_signals_checked": int(mirror_signals_checked),
        "mirror_diffs": int(mirror_diffs),
        "strict_2d_bars_checked": int(bars_2d_total),
        "strict_2d_cutoff_leaks": int(leak_2d_cnt),
        "core_v1_tests_ok": bool(core_ok),
        "core_v1_elapsed_sec": core_sec,
    }


# =====================================================================
# P1: 12 Target Samples Anatomy & Full STR-V2-0013 Library Scan
# =====================================================================
def run_p1_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    target_rows: List[Dict[str, Any]] = []
    counts_j0 = Counter()

    for full_id in TARGET_12_IDS:
        _, _, path = si.resolve_sample_path(full_id)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = load_sample_full_bars(d, path)
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        direction = str(d.get("direction"))
        side = 1 if direction == "long" else -1
        et = int(d["exit_time"])
        times = [int(b["time"]) for b in bars]
        j_idx = times.index(et)
        tick = tick_for_symbol(cost_table, cid)

        o, h, l, c = bars_to_arrays(bars)
        pack = precompute_exit_pack(h, l, c, include_macd=True)

        evs_m1 = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", 0, pack)
        evs_m2 = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M2", 0, pack)
        evs_m3 = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M3", 0, pack)
        evs_macd = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "MACD_DIV", 0, pack)

        hit_m1 = next((e for e in evs_m1 if e["j"] == j_idx), None)
        m1_offs = [e["j"] - j_idx for e in evs_m1 if abs(e["j"] - j_idx) <= 2]
        m2_j0 = any(e["j"] == j_idx for e in evs_m2)
        m3_j0 = any(e["j"] == j_idx for e in evs_m3)
        macd_j0 = any(e["j"] == j_idx for e in evs_macd)

        if hit_m1 is not None:
            counts_j0["M1_TS_MA5_Exhaust"] += 1
        if m2_j0:
            counts_j0["M2_MA3_5_10_AreaCurv"] += 1
        if m3_j0:
            counts_j0["M3_PPO_3_10_3_Div"] += 1
        if macd_j0:
            counts_j0["MACD_12_26_9_Div"] += 1

        # Post-exit 5-bar adverse excursion (rebound against position trend) in ATR14
        aj = float(pack["atr"][j_idx])
        post_hi = min(len(bars), j_idx + 6)
        if post_hi > j_idx + 1:
            if side == 1:
                post_rev_atr = round(float(c[j_idx] - np.min(l[j_idx + 1 : post_hi])) / aj, 2)
            else:
                post_rev_atr = round(float(np.max(h[j_idx + 1 : post_hi]) - c[j_idx]) / aj, 2)
        else:
            post_rev_atr = 0.0

        target_rows.append({
            "sample_id": full_id,
            "contract_id": cid,
            "tf": tf,
            "direction": direction,
            "exit_ts": et,
            "exit_dt_bj": fmt_bj_dt(et),
            "exit_dt_ui": fmt_ui_dt(et),
            "m1_j0": hit_m1 is not None,
            "m1_offsets": m1_offs,
            "m2_j0": m2_j0,
            "m3_j0": m3_j0,
            "macd_dif_div_j0": macd_j0,
            "post_5bar_rev_atr": post_rev_atr,
            "m1_details": hit_m1,
        })

    # Scan full STR-V2-0013 active samples
    samples_dir = sorted(STRAT_V2_ROOT.glob("STR-V2-0013*/系统记录/samples"))[0]
    lib_total = 0
    lib_ts_j0 = 0
    lib_non_ts_total = 0
    lib_non_ts_j0 = 0
    lib_non_ts_pm2 = 0
    lib_non_ts_hits: List[str] = []
    bars_cache: Dict[Tuple[str, str], Tuple[List[Dict[str, Any]], List[int], Tuple[np.ndarray, ...], Dict[str, Any]]] = {}

    for sf in sorted(samples_dir.glob("S-*.json")):
        d = json.loads(sf.read_text(encoding="utf-8"))
        if d.get("deleted") or not d.get("exit_time"):
            continue
        lib_total += 1
        sid_full = f"STR-V2-0013/{d['id']}"
        cid = str(d.get("contract_id"))
        tf = str(d.get("timeframe"))
        direction = str(d.get("direction"))
        side = 1 if direction == "long" else -1
        et = int(d["exit_time"])
        key = (cid, tf)
        if key not in bars_cache:
            b = load_sample_full_bars(d, sf)
            t = [int(x["time"]) for x in b]
            arrs = bars_to_arrays(b)
            pk = precompute_exit_pack(arrs[1], arrs[2], arrs[3], include_macd=False)
            bars_cache[key] = (b, t, arrs, pk)
        b, t, (o, h, l, c), pk = bars_cache[key]
        if et not in t:
            continue
        j_idx = t.index(et)
        tick = tick_for_symbol(cost_table, cid)
        evs = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", max(30, j_idx - 5), pk)
        j0_hit = any(e["j"] == j_idx for e in evs)
        pm2_hit = any(abs(e["j"] - j_idx) <= 2 for e in evs)
        groups = (d.get("research_meta") or {}).get("groups") or []
        if "Turtle-Soup" in groups:
            if j0_hit:
                lib_ts_j0 += 1
        else:
            lib_non_ts_total += 1
            if j0_hit:
                lib_non_ts_j0 += 1
                lib_non_ts_hits.append(sid_full)
            if pm2_hit:
                lib_non_ts_pm2 += 1

    return {
        "target_12_samples": target_rows,
        "counts_j0_out_of_12": {
            "M1_TS_MA5_Exhaust": int(counts_j0["M1_TS_MA5_Exhaust"]),
            "M2_MA3_5_10_AreaCurv": int(counts_j0["M2_MA3_5_10_AreaCurv"]),
            "M3_PPO_3_10_3_Div": int(counts_j0["M3_PPO_3_10_3_Div"]),
            "MACD_12_26_9_Div": int(counts_j0["MACD_12_26_9_Div"]),
        },
        "full_library_0013": {
            "active_samples_total": lib_total,
            "turtle_soup_count": 12,
            "turtle_soup_j0_hits": lib_ts_j0,
            "other_exit_samples_count": lib_non_ts_total,
            "other_exit_j0_hits": lib_non_ts_j0,
            "other_exit_pm2_hits": lib_non_ts_pm2,
            "other_exit_j0_ids": lib_non_ts_hits,
        },
    }


# =====================================================================
# P2: Design_2025_2026 Zero-P&L 15x9 Scan
# =====================================================================
def run_p2_design_scan(cost_table: Dict[str, Dict[str, float]]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    total_bars = 0
    m1_raw_total = 0
    m1_dedup_total = 0
    m2_raw_total = 0
    m3_raw_total = 0
    long_dedup = 0
    short_dedup = 0
    readable_dedup = 0
    trig_cnt = Counter()
    by_tf: Dict[str, Dict[str, Any]] = {}
    by_sym: Dict[str, Dict[str, Any]] = {sym: {"bars": 0, "dedup": 0, "long": 0, "short": 0} for sym in UNIVERSE_15}
    candidate_pool: List[Dict[str, Any]] = []

    for tf in TFS:
        tf_bars = 0
        tf_raw = 0
        tf_dedup = 0
        tf_readable = 0
        tf_long = 0
        tf_short = 0
        for sym in UNIVERSE_15:
            bars = load_bars_strict(sym, tf, CUTOFF_TS)
            if not bars:
                continue
            times = [int(b["time"]) for b in bars]
            d0 = next((i for i, t in enumerate(times) if t >= DESIGN_START_TS), None)
            if d0 is None:
                continue
            nb = len(bars) - d0
            tf_bars += nb
            total_bars += nb
            by_sym[sym]["bars"] += nb

            o, h, l, c = bars_to_arrays(bars)
            pack = precompute_exit_pack(h, l, c, include_macd=False)
            tick = tick_for_symbol(cost_table, sym)
            root = si.normalize_symbol_root(sym)
            cn_name = ROOT_TO_NAME.get(root, root)

            for side in (1, -1):
                evs_m1_all = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M1", d0, pack)
                evs_m2_all = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M2", d0, pack)
                evs_m3_all = scan_ts_ma5_exhaust(o, h, l, c, tick, side, "M3", d0, pack)

                m1_raw_total += len(evs_m1_all)
                tf_raw += len(evs_m1_all)
                m2_raw_total += len(evs_m2_all)
                m3_raw_total += len(evs_m3_all)

                evs_dedup = dedup_events(evs_m1_all, cooldown=3)
                m1_dedup_total += len(evs_dedup)
                tf_dedup += len(evs_dedup)
                by_sym[sym]["dedup"] += len(evs_dedup)

                for e in evs_dedup:
                    j = e["j"]
                    if side == 1:
                        long_dedup += 1
                        tf_long += 1
                        by_sym[sym]["long"] += 1
                    else:
                        short_dedup += 1
                        tf_short += 1
                        by_sym[sym]["short"] += 1
                    trig_cnt[e["trig"]] += 1
                    is_read = e["atr_ticks"] >= 6.0
                    if is_read:
                        readable_dedup += 1
                        tf_readable += 1
                        candidate_pool.append({
                            "symbol": sym,
                            "contract_id": f"tianqin:{sym}",
                            "name": cn_name,
                            "timeframe": tf,
                            "signal_time": int(times[j]),
                            "direction": "long" if side == 1 else "short",
                            "entry_price": float(c[j]),
                            "sl_price": float(e["ext_price_w2"]),
                            "risk_points": max(abs(float(e["ext_price_w2"]) - float(c[j])), tick),
                            "tick_size": float(tick),
                            "metrics": e,
                        })

        by_tf[tf] = {
            "bars": tf_bars,
            "raw_hits": tf_raw,
            "dedup_events": tf_dedup,
            "dedup_per_side_rate_pct": round(100.0 * tf_dedup / max(1, 2 * tf_bars), 4),
            "readable_events": tf_readable,
            "long_events": tf_long,
            "short_events": tf_short,
        }

    p2_res = {
        "total_design_bars": total_bars,
        "m1_raw_hits": m1_raw_total,
        "m1_dedup_events": m1_dedup_total,
        "m1_dedup_per_side_rate_pct": round(100.0 * m1_dedup_total / max(1, 2 * total_bars), 4),
        "m2_raw_hits": m2_raw_total,
        "m2_raw_per_side_rate_pct": round(100.0 * m2_raw_total / max(1, 2 * total_bars), 4),
        "m3_raw_hits": m3_raw_total,
        "m3_raw_per_side_rate_pct": round(100.0 * m3_raw_total / max(1, 2 * total_bars), 4),
        "long_dedup_events": long_dedup,
        "short_dedup_events": short_dedup,
        "readable_dedup_events": readable_dedup,
        "readable_pct": round(100.0 * readable_dedup / max(1, m1_dedup_total), 1),
        "trig_t1_reject_events": int(trig_cnt["T1_Reject"]),
        "trig_t2_ma5flat_events": int(trig_cnt["T2_MA5Flat"]),
        "by_timeframe": by_tf,
        "by_symbol": by_sym,
    }
    return p2_res, candidate_pool


# =====================================================================
# P3: Export 24-Card Spoiler-Free Queue & Verify via ModelReview
# =====================================================================
def _load_prior_queue_events() -> Set[Tuple[str, str, int]]:
    prior: Set[Tuple[str, str, int]] = set()
    for qp in sorted(QUEUES_DIR.glob("run1*.json")):
        if qp.name == QUEUE_PATH.name:
            continue
        qd = json.loads(qp.read_text(encoding="utf-8"))
        for s in qd.get("signals") or []:
            prior.add((str(s.get("symbol") or ""), str(s.get("timeframe") or s.get("micro_tf") or ""), int(s.get("signal_time") or 0)))
    return prior


def _make_exit_card(
    sid: str, sym: str, cid: str, name: str, tf: str, ts: int, direction: str,
    pair_role: str, entry_p: float, sl_p: float, risk_pts: float, tick: float, det: Dict[str, Any]
) -> Dict[str, Any]:
    return {
        "signal_id": sid,
        "symbol": sym,
        "contract_id": cid,
        "name": name,
        "timeframe": tf,
        "micro_tf": tf,
        "macro_tf": tf,
        "signal_time": int(ts),
        "direction": direction,
        "pair_role": pair_role,
        "entry_price": round(float(entry_p), 6),
        "sl_price": round(float(sl_p), 6),
        "risk_points": round(float(risk_pts), 6),
        "tick_size": float(tick),
        "stop_ticks": round(float(risk_pts / max(tick, 1e-12)), 2),
        "highlight_mas": {"micro": [3, 5, 10, 20]},
        "strategy_id": "TS_MA5_Exhaust_Exit",
        "metrics": {
            "strategy_id": "TS_MA5_Exhaust_Exit",
            "t1_rel": det["t1_rel"],
            "tpb_rel": det["tpb_rel"],
            "t2_rel": det["t2_rel"],
            "w1_amp_atr": det["w1_amp_atr"],
            "pb_amp_atr": det["pb_amp_atr"],
            "pb_ratio": det["pb_ratio"],
            "w2_push_atr": det["w2_push_atr"],
            "dp_ext_atr": det["dp_ext_atr"],
            "pk_v5_w1": det["pk_v5_w1"],
            "v5_w2": det["v5_w2"],
            "rv5": det["rv5"],
            "rej_atr": det["rej_atr"],
            "c_pos_j": det["c_pos_j"],
            "trig": det["trig"],
            "atr_ticks": det["atr_ticks"],
        },
    }


def export_round1_queue(
    p1_res: Dict[str, Any], candidate_pool: List[Dict[str, Any]], cost_table: Dict[str, Dict[str, float]]
) -> Dict[str, Any]:
    prior_events = _load_prior_queue_events()
    cards: List[Dict[str, Any]] = []
    seen_keys: Set[Tuple[str, str, int]] = set()

    # 4 Representative Anchors from STR-V2-0013
    anchor_specs = {
        "STR-V2-0013/S-0561": "[锚点·S-0561] 空单离场·原油1d (T2_MA5Flat: W1=5.26A, rv5=0.15)",
        "STR-V2-0013/S-0563": "[锚点·S-0563] 空单离场·橡胶5m (T1_Reject: PB=52%, rej=1.32A)",
        "STR-V2-0013/S-0595": "[锚点·S-0595] 多单离场·碳酸锂2d (T1_Reject: W1=5.23A, rej=1.60A)",
        "STR-V2-0013/S-0618": "[锚点·S-0618] 多单离场·生猪30m (T1_Reject: PB=58%, rej=0.95A)",
    }
    for row in p1_res["target_12_samples"]:
        sid_full = row["sample_id"]
        if sid_full not in anchor_specs:
            continue
        _, _, path = si.resolve_sample_path(sid_full)
        d = json.loads(path.read_text(encoding="utf-8"))
        bars = load_sample_full_bars(d, path)
        cid = row["contract_id"]
        sym = cid.split(":", 1)[1] if ":" in cid else cid
        tf = row["tf"]
        ts = int(row["exit_ts"])
        direction = row["direction"]
        det = row["m1_details"]
        tick = tick_for_symbol(cost_table, cid)
        root = si.normalize_symbol_root(cid)
        name = ROOT_TO_NAME.get(root, root)
        j_idx = [int(b["time"]) for b in bars].index(ts)
        entry_p = float(bars[j_idx]["close"])
        sl_p = float(det["ext_price_w2"])
        risk_pts = max(abs(sl_p - entry_p), tick)
        card_id = f"R167_TSExit_{root.replace('.', '_')}_{tf}_{ts}_{direction}"
        cards.append(
            _make_exit_card(
                card_id, sym, cid, name, tf, ts, direction,
                anchor_specs[sid_full], entry_p, sl_p, risk_pts, tick, det,
            )
        )
        seen_keys.add((sym, tf, ts))

    # 20 Stratified Blind Cards across all 9 TFs (10 long exits + 10 short exits)
    rng = random.Random(2026112167)
    fresh_pool: List[Dict[str, Any]] = []
    for item in candidate_pool:
        sym, tf, ts = item["symbol"], item["timeframe"], int(item["signal_time"])
        if (sym, tf, ts) in prior_events or (sym, tf, ts) in seen_keys:
            continue
        tf_sec = core.TF_SECONDS.get(tf, 3600)
        if any(psym == sym and ptf == tf and abs(pts - ts) <= 3 * tf_sec for psym, ptf, pts in seen_keys):
            continue
        fresh_pool.append(item)

    rng.shuffle(fresh_pool)
    # 9 TFs x 2 + 2 extra (15m, 30m) = 20 blind cards
    tf_plan = list(TFS) * 2 + ["15m", "30m"]
    used_sym_tf: Set[Tuple[str, str]] = set()
    chosen_blind: List[Dict[str, Any]] = []
    for idx, tf in enumerate(tf_plan):
        want_dir = "long" if idx % 2 == 0 else "short"
        cands = [
            x for x in fresh_pool
            if x["timeframe"] == tf
            and (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys
            and (x["symbol"], x["timeframe"]) not in used_sym_tf
        ]
        if not cands:
            cands = [
                x for x in fresh_pool
                if x["timeframe"] == tf
                and (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys
            ]
        cands_dir = [x for x in cands if x["direction"] == want_dir]
        pick = cands_dir[0] if cands_dir else (cands[0] if cands else None)
        if pick is None:
            fallback = [
                x for x in fresh_pool
                if (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys
                and x["direction"] == want_dir
            ] or [x for x in fresh_pool if (x["symbol"], x["timeframe"], int(x["signal_time"])) not in seen_keys]
            pick = fallback[0]
        chosen_blind.append(pick)
        seen_keys.add((pick["symbol"], pick["timeframe"], int(pick["signal_time"])))
        used_sym_tf.add((pick["symbol"], pick["timeframe"]))

    for item in chosen_blind:
        det = item["metrics"]
        sym, tf, ts, direction = item["symbol"], item["timeframe"], int(item["signal_time"]), item["direction"]
        dir_zh = "多单离场" if direction == "long" else "空单离场"
        role = (
            f"TS_MA5_Exhaust·{dir_zh}·{det['trig']}·"
            f"W1={det['w1_amp_atr']}A/PB={det['pb_ratio']*100:.0f}%/rv5={det['rv5']}"
        )
        card_id = f"R167_TSExit_{sym.replace('KQ.i@', '').replace('.', '_')}_{tf}_{ts}_{direction}"
        cards.append(
            _make_exit_card(
                card_id, sym, item["contract_id"], item["name"], tf, ts, direction,
                role, item["entry_price"], item["sl_price"], item["risk_points"], item["tick_size"], det,
            )
        )

    queue_doc = {
        "queue_id": QUEUE_ID,
        "title": QUEUE_TITLE,
        "generated_at": dt.datetime.now(TZ_SH).isoformat(timespec="seconds"),
        "note": "Run 167 TS_MA5_Exhaust Exit Round-1 Queue (4 STR-V2-0013 anchors + 20 Design_2025_2026 stratified blind cards, D-59 positions=[])",
        "signals": cards,
        "positions": [],
    }
    QUEUE_PATH.write_text(json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "workbench_queue_run167_exit_r1.json").write_text(
        json.dumps(queue_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    # Validate 24/24 via ModelReview.research_queue_card
    rev = mr.ModelReview(PROJECT_ROOT, STRAT_V2_ROOT)
    q_list = rev.research_queue_cards(QUEUE_ID)
    assert len(q_list["cards"]) == 24, f"Expected 24 cards, got {len(q_list['cards'])}"
    checked_ok = 0
    r_none_ok = 0
    for c_item in cards:
        cid = c_item["signal_id"]
        res = rev.research_queue_card(QUEUE_ID, cid)
        assert res["event"]["id"] == cid
        if res["model"]["R"] is None:
            r_none_ok += 1
        checked_ok += 1
    assert checked_ok == 24 and r_none_ok == 24

    manifest = [
        {
            "idx": i + 1,
            "type": "锚点" if i < 4 else "盲审",
            "signal_id": c_item["signal_id"],
            "symbol": c_item["symbol"],
            "name": c_item["name"],
            "tf": c_item["timeframe"],
            "direction": c_item["direction"],
            "signal_dt_ui": fmt_ui_dt(int(c_item["signal_time"])),
            "signal_dt_bj": fmt_bj_dt(int(c_item["signal_time"])),
            "pair_role": c_item["pair_role"],
            "trig": c_item["metrics"]["trig"],
            "w1_amp_atr": c_item["metrics"]["w1_amp_atr"],
            "pb_ratio": c_item["metrics"]["pb_ratio"],
            "pb_pct": int(round(c_item["metrics"]["pb_ratio"] * 100)),
            "rv5": c_item["metrics"]["rv5"],
            "rej_atr": c_item["metrics"]["rej_atr"],
        }
        for i, c_item in enumerate(cards)
    ]
    return {
        "queue_id": QUEUE_ID,
        "queue_title": QUEUE_TITLE,
        "queue_path": str(QUEUE_PATH.relative_to(PROJECT_ROOT)),
        "cards_count": len(cards),
        "model_review_ok_count": checked_ok,
        "r_none_count": r_none_ok,
        "manifest": manifest,
    }


def main() -> None:
    t_start = time.time()
    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    deps = ssl._get_frozen_scan_deps()
    cost_table = deps["cost_table"]

    print("[Run 167] Step P0: Causal truncation, min_j, mirror symmetry, 2d leak & core_v1...", flush=True)
    p0_res = run_p0_checks(cost_table)
    print(f"  P0 OK: {p0_res}", flush=True)

    print("[Run 167] Step P1: 12 STR-V2-0013 target samples & 94-sample library scan...", flush=True)
    p1_res = run_p1_samples(cost_table)
    print(f"  P1 12-sample J==0 counts: {p1_res['counts_j0_out_of_12']}", flush=True)
    print(f"  P1 full library: {p1_res['full_library_0013']}", flush=True)

    print("[Run 167] Step P2: Design_2025_2026 zero-P&L 15x9 scan...", flush=True)
    p2_res, cand_pool = run_p2_design_scan(cost_table)
    print(
        f"  P2 Design scan: raw={p2_res['m1_raw_hits']}, dedup={p2_res['m1_dedup_events']} "
        f"({p2_res['m1_dedup_per_side_rate_pct']}%/side)",
        flush=True,
    )

    print("[Run 167] Step P3: Exporting & verifying 24-card Round-1 spoiler-free queue...", flush=True)
    p3_res = export_round1_queue(p1_res, cand_pool, cost_table)
    print(f"  P3 Queue OK: {p3_res['queue_id']} ({p3_res['model_review_ok_count']}/24 OK)", flush=True)

    elapsed = round(time.time() - t_start, 2)
    results = {
        "run_id": 167,
        "run_dir": RUN_DIR.name,
        "script": Path(__file__).name,
        "script_sha12": sha12,
        "generated_at": dt.datetime.now(TZ_SH).isoformat(timespec="seconds"),
        "elapsed_sec": elapsed,
        "data_cutoff": DATA_CUTOFF,
        "design_start": DESIGN_START,
        "val_look_count_increment": 0,
        "mt4_look_count_increment": 0,
        "d59_zero_pnl": True,
        "formula_params": {
            "ma_periods": [3, 5, 10, 20],
            "macd_periods": [12, 26, 9],
            "num_symbols": 15,
            "num_tfs": 9,
            "anchors_count": 4,
            "blind_count": 20,
            "post_rev_bars": 5,
            "atr_period": 14,
            "t1_min_ago": 2,
            "t1_max_ago": 9,
            "w1_min_amp_atr": 2.8,
            "w1_min_pk_v3": 0.60,
            "w1_min_pk_v5": 0.45,
            "w1_min_pk_v10": 0.33,
            "w1_min_pk_sp5_20": 1.85,
            "pb_min_ext_atr": 1.15,
            "pb_min_c_atr": 1.0,
            "pb_ratio_min": 0.25,
            "pb_ratio_max": 0.65,
            "pb_ratio_min_pct": 25,
            "pb_ratio_max_pct": 65,
            "pb_c_behind_ma5_min": -0.05,
            "pb_opp_body_min": 1.0,
            "pb_c_behind_ma3_min": -0.35,
            "w2_min_push_atr": 1.0,
            "w2_dp_ext_min_atr": -0.50,
            "w2_dp_ext_max_atr": 1.10,
            "w2_max_rv5": 0.78,
            "trig1_min_rej_atr": 0.40,
            "trig1_max_c_pos": 0.55,
            "trig2_max_rv5": 0.20,
            "trig2_max_sp5_10": 0.20,
            "trig2_max_dp_ext": 0.05,
            "m2_min_area_w1": 1.5,
            "m2_max_area_ratio": 0.4,
            "m2_max_kappa10": 0.05,
            "m3_min_pk_i310": 1.0,
            "design_dedup_cooldown_bars": 3,
            "readable_min_atr_ticks": 6.0,
            "allowed_rate_min_pct": 0.02,
            "allowed_rate_max_pct": 2.0,
        },
        "p0_checks": p0_res,
        "p1_samples": p1_res,
        "p2_design_scan": p2_res,
        "p3_queue": p3_res,
    }
    (RUN_DIR / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (RUN_DIR / "queue_manifest_r1.json").write_text(json.dumps(p3_res["manifest"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Run 167] Completed in {elapsed}s -> results.json written.", flush=True)


if __name__ == "__main__":
    main()
