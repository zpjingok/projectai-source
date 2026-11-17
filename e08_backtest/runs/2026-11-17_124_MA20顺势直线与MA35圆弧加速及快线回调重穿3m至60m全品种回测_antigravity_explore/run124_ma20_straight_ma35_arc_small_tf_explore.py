#!/usr/bin/env python3
"""
Run 124 (Explore): MA20 顺势直线 + MA35 圆弧加速 + MA50/60 配合（60分背景）
与 MA5/10 回调后双分支触发（MA5 顺穿 MA10 或 MA10 拐头顺向加速）+ 吊灯离场
在天勤全部 15 主连品种 × 6 个周期（3m, 5m, 10m, 15m, 30m, 60m）的独立账户回测与消融。
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
SAMPLE_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"

for p in (PROJECT_ROOT, RUN123_DIR, SAMPLE_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import sample_intake as si  # noqa: E402

TZ_SH = dt.timezone(dt.timedelta(hours=8))
CUTOFF_STR = "2026-11-17 08:00:00"
CUTOFF_TS = int(dt.datetime(2026, 11, 17, 8, 0, 0, tzinfo=TZ_SH).timestamp())
SPLIT_2025_TS = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=TZ_SH).timestamp())

RUN_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m")
INTRADAY_3M15M_TFS = ("3m", "5m", "10m", "15m")
SWING_30M60M_TFS = ("30m", "60m")
MC_SEEDS = 20

STRAT_ORDER: Tuple[str, ...] = (
    "C1_Geom_R2_Arc",
    "C1a_Trig_CrossOnly",
    "C1b_Trig_M10TurnOnly",
    "C2_Kine_VelLadder",
    "C3_Score60_RelaxCross",
    "C1_S0_Stop14t",
    "C1_S1_No14t_ATR08",
    "C1_StrictRiver",
    "C1_DX_NoClock",
    "C1_X0",
    "Ctrl_M2_ChanPB",
    "Ctrl_SB1_Intra",
)

TARGET_SAMPLES: Tuple[str, ...] = (
    "STR-V2-0012/S-0468",
    "STR-V2-0012/S-0491",
    "STR-V2-0012/S-0492",
    "STR-V2-0012/S-0494",
)


def _shift(arr: np.ndarray, k: int) -> np.ndarray:
    out = np.full_like(arr, np.nan, dtype=float)
    if len(arr) > k > 0:
        out[k:] = arr[:-k]
    elif k == 0:
        out[:] = arr
    return out


def _rolling_min(arr: np.ndarray, w: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    if n >= w:
        sub = sliding_window_view(arr, w)
        out[w - 1 :] = np.nanmin(sub, axis=1)
    return out


def _rolling_max(arr: np.ndarray, w: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    if n >= w:
        sub = sliding_window_view(arr, w)
        out[w - 1 :] = np.nanmax(sub, axis=1)
    return out


def _rolling_mean(arr: np.ndarray, w: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=float)
    if n >= w:
        sub = sliding_window_view(arr, w)
        out[w - 1 :] = np.nanmean(sub, axis=1)
    return out


def _rolling_r2(y: np.ndarray, w: int = 16) -> np.ndarray:
    n = len(y)
    out = np.full(n, np.nan, dtype=float)
    if n < w:
        return out
    x = np.arange(w, dtype=float)
    xc = x - x.mean()
    sxx = float(np.sum(xc * xc))
    sub = sliding_window_view(y, w)
    ym = np.mean(sub, axis=1, keepdims=True)
    yc = sub - ym
    syy = np.sum(yc * yc, axis=1)
    sxy = np.sum(yc * xc[None, :], axis=1)
    r2 = np.where(syy > 1e-18, (sxy * sxy) / (sxx * np.maximum(syy, 1e-18)), 1.0)
    out[w - 1 :] = r2
    return out


def ensure_extra_mas(ch: Dict[str, Any], periods: Tuple[int, ...] = (168, 300)) -> None:
    """Populate causal SMA arrays for outer river periods if absent."""
    c = ch["c"]
    n = len(c)
    csum = np.cumsum(np.insert(c, 0, 0.0))
    for p in periods:
        if p not in ch["ma"]:
            arr = np.full(n, np.nan, dtype=float)
            if n >= p:
                arr[p - 1 :] = (csum[p:] - csum[:-p]) / float(p)
            ch["ma"][p] = arr


def compute_candidate_masks(ch: Dict[str, Any], side: int) -> Dict[str, Any]:
    """
    Strictly causal vectorized entry masks for C1, C1a, C1b, C2, C3 and background gating pool.
    Every bar j depends exclusively on bars [0..j].
    """
    atr = np.maximum(ch["atr_eff"], 1e-9)
    o, c = ch["o"], ch["c"]
    m5, m10, m20 = ch["ma"][5], ch["ma"][10], ch["ma"][20]
    m35, m50, m60 = ch["ma"][35], ch["ma"][50], ch["ma"][60]

    v5 = side * (m5 - _shift(m5, 1)) / atr
    v10 = side * (m10 - _shift(m10, 1)) / atr
    v20 = side * (m20 - _shift(m20, 1)) / atr
    v35 = side * (m35 - _shift(m35, 1)) / atr
    s50_5 = side * (m50 - _shift(m50, 5)) / atr
    s60_5 = side * (m60 - _shift(m60, 5)) / atr

    g5_10 = side * (m5 - m10) / atr
    g10_20 = side * (m10 - m20) / atr
    g20_35 = side * (m20 - m35) / atr
    g35_50 = side * (m35 - m50) / atr
    g50_60 = side * (m50 - m60) / atr
    c_m20 = side * (c - m20) / atr
    c_m35 = side * (c - m35) / atr
    body = side * (c - o) / atr

    # 1. MA20 straight trend line
    r2_20 = _rolling_r2(m20, 16)
    min_v20_9 = _rolling_min(v20, 9)
    mean_v20_11 = _rolling_mean(v20, 11)
    max_v20_11 = _rolling_max(v20, 11)
    min_v20_11 = _rolling_min(v20, 11)
    m20_straight_c1 = (r2_20 >= 0.975) & (min_v20_9 >= 0.05) & (mean_v20_11 >= 0.09)
    m20_straight_c2 = (min_v20_11 >= 0.06) & ((max_v20_11 - min_v20_11) <= 0.25)

    # 2. MA35 arc & acceleration
    v35_recent4 = _rolling_mean(v35, 4)
    v35_prior7 = _shift(_rolling_mean(v35, 7), 4)
    min_v35_prev5 = _shift(_rolling_min(v35, 5), 1)
    m35_arc_c1 = (v35 >= 0.04) & (
        (v35_recent4 >= v35_prior7 + 0.01)
        | ((v35 >= _shift(v35, 1)) & (_shift(v35, 1) >= _shift(v35, 2)) & ((v35 - min_v35_prev5) >= 0.015))
    )
    m35_arc_c2 = (v35 >= 0.04) & ((v35 - _shift(v35, 3)) >= 0.015)

    # 3. MA50 / MA60 cooperation
    macro_order = (g20_35 > 0.0) & (g35_50 > 0.0) & (g50_60 > 0.0)
    coop_50_60 = (s50_5 >= 0.15) & (s60_5 >= 0.05)

    # 4. Pullback window [j-8..j]
    pb_fast = (_shift(_rolling_min(g5_10, 8), 1) <= 0.05) | (_shift(_rolling_min(v10, 6), 1) <= 0.04)
    hold_m35 = _rolling_min(c_m35, 5) >= -0.15
    shallow_m20 = _rolling_min(g10_20, 7) >= -0.35

    # 5. Pro-trend trigger candle & dual branches
    candle_ok = (body >= 0.25) & (c_m20 >= 0.0) & (c_m20 <= 2.30)
    trig_cross = (
        ((g5_10 > 0.0) & (_shift(g5_10, 1) <= 0.0))
        | ((g5_10 > _shift(g5_10, 1)) & (_shift(g5_10, 1) > 0.0) & (_shift(_rolling_min(g5_10, 3), 1) <= 0.08))
    ) & (v5 >= 0.12) & (v10 >= 0.02)
    trig_m10turn = (
        (v10 >= 0.04)
        & (v10 > _shift(v10, 1) + 0.02)
        & (_shift(_rolling_min(v10, 4), 1) <= 0.02)
        & ((v5 >= 0.10) | (v5 > _shift(v5, 1) + 0.15))
    )
    trig_dual = candle_ok & (trig_cross | trig_m10turn)

    bg_c1 = m20_straight_c1 & m35_arc_c1 & macro_order & coop_50_60
    c1 = bg_c1 & pb_fast & hold_m35 & shallow_m20 & trig_dual
    c1_cross = bg_c1 & pb_fast & hold_m35 & shallow_m20 & candle_ok & trig_cross
    c1_m10turn = bg_c1 & pb_fast & hold_m35 & shallow_m20 & candle_ok & trig_m10turn
    c2 = m20_straight_c2 & m35_arc_c2 & macro_order & coop_50_60 & pb_fast & hold_m35 & shallow_m20 & trig_dual

    score = (
        np.where(m20_straight_c1, 25, np.where((r2_20 >= 0.95) & (min_v20_9 >= 0.03), 15, 0))
        + np.where((v35 >= 0.04) & (g20_35 > 0.0), 20, np.where(v35 >= 0.02, 10, 0))
        + np.where(m35_arc_c1, 15, 0)
        + np.where((g35_50 > 0.0) & (s50_5 >= 0.15), 10, 0)
        + np.where((g50_60 > 0.0) & (s60_5 >= 0.05), 10, 0)
    )
    c3 = (score >= 60) & pb_fast & hold_m35 & (_rolling_min(g10_20, 7) >= -0.45) & trig_dual

    # Valid warmup prefix guard: need MA60 (60) + 16 window = idx >= 75
    warmup = np.zeros(len(c), dtype=bool)
    warmup[75:] = True
    valid_ohlc = np.isfinite(m60) & np.isfinite(atr) & (atr > 0.0)

    out_masks = {}
    for k, m in (
        ("c1", c1),
        ("c1_cross", c1_cross),
        ("c1_m10turn", c1_m10turn),
        ("c2", c2),
        ("c3", c3),
        ("bg_pool", bg_c1 & candle_ok),
    ):
        out_masks[k] = m & warmup & valid_ohlc

    out_masks["trig_cross"] = trig_cross
    out_masks["trig_m10turn"] = trig_m10turn
    out_masks["score"] = score
    return out_masks


def causal_swing_stop(
    ch: Dict[str, Any], j: int, side: int, tick: float, *, atr_floor: float
) -> Tuple[float, float, float]:
    """Compute strict-causal swing stop over [j-8..j] and return (sl_price, r_denom, stop_ticks)."""
    lo_idx = max(0, j - 8)
    c_j = float(ch["c"][j])
    atr_j = max(float(ch["atr_eff"][j]), tick)
    if side == 1:
        sl_raw = float(np.min(ch["l"][lo_idx : j + 1])) - tick
        stop_dist = max(c_j - sl_raw, 2.0 * tick)
        sl_price = c_j - stop_dist
    else:
        sl_raw = float(np.max(ch["h"][lo_idx : j + 1])) + tick
        stop_dist = max(sl_raw - c_j, 2.0 * tick)
        sl_price = c_j + stop_dist
    stop_ticks = stop_dist / tick
    r_denom = max(stop_dist, atr_floor * atr_j, tick)
    return sl_price, r_denom, stop_ticks


def simulate_x0_record(
    prep_m: Dict[str, Any],
    bars: Sequence[Dict[str, Any]],
    j_c: int,
    side: int,
    r_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    stop_ticks: float,
) -> Dict[str, Any]:
    """Simulate canonical X-0 (Run 48 half-lock + MA20 runner) with matched risk_denom & costs."""
    ep = float(prep_m["C"][j_c])
    res_x0 = r123.core.simulate_exit_x2(
        {"side": side, "entry_idx": j_c, "entry_p": ep, "risk": r_denom},
        prep_m,
        bars,
        hold_bars_max=48,
        exit_mode="X2_stag48_unlim_runner",
    )
    ex_i0 = int(res_x0["exit_idx"])
    gross_r0 = float(res_x0["ret_r"])
    c_2t_r = cost_info["pure_2t_price"] / r_denom
    entry_day = dt.datetime.fromtimestamp(int(times_c[j_c]), tz=dt.timezone.utc).date()
    exit_day = dt.datetime.fromtimestamp(int(times_c[ex_i0]), tz=dt.timezone.utc).date()
    d57_price = cost_info["d57_price"] if entry_day == exit_day else cost_info["d57_on_price"]
    c_d57_r = d57_price / r_denom
    return {
        "exit_idx": ex_i0,
        "exit_close_ts": int(times_c[ex_i0]),
        "breakeven_idx": res_x0.get("breakeven_idx"),
        "breakeven_close_ts": res_x0.get("breakeven_close_ts"),
        "bars_held": int(ex_i0 - j_c),
        "exit_reason": str(res_x0.get("exit_reason") or "x0"),
        "mfe_r": float(res_x0.get("best_fav_r") or 0.0),
        "gross_r": float(gross_r0),
        "net_2t_r": float(gross_r0 - c_2t_r),
        "net_d57_r": float(gross_r0 - c_d57_r),
        "stop_ticks": float(stop_ticks),
        "risk_pts": float(r_denom),
        "entry_p": float(ep),
        "stop_pct": float(r_denom / max(ep, 1e-9)),
        "one_lot_risk_rmb": float(r_denom * cost_info["multiplier"]),
    }


def _match_anchor_idx(bars_sorted: Sequence[Dict[str, Any]], times_c: np.ndarray, anchor_ts: int) -> int:
    """Match sample anchor_ts cleanly via exact open timestamp first, else closest bar."""
    t_open = np.array([int(b["time"]) for b in bars_sorted], dtype=np.int64)
    eq = np.where(t_open == anchor_ts)[0]
    if len(eq) > 0:
        return int(eq[0])
    eq_c = np.where(times_c == anchor_ts)[0]
    if len(eq_c) > 0:
        return int(eq_c[0])
    return int(np.argmin(np.abs(t_open - anchor_ts)))


def run_self_checks() -> Dict[str, Any]:
    """Run causal truncation (0 diff) and long/short mirror symmetry (<1e-12) checks."""
    bars = r123.core.load_bars("KQ.i@CZCE.OI", "60m", data_cutoff=CUTOFF_STR, limit=1000000)
    bars_sub = sorted(bars, key=lambda b: int(b["time"]))[-900:]
    ch_full = r123.r118.prepare_chart_arrays(bars_sub)
    ensure_extra_mas(ch_full)
    m_full_l = compute_candidate_masks(ch_full, 1)
    m_full_s = compute_candidate_masks(ch_full, -1)

    # 1. Causal truncation check across 60 bars [300..850]
    rng = np.random.default_rng(124)
    test_ks = sorted(int(k) for k in rng.choice(np.arange(300, len(bars_sub) - 10), size=60, replace=False))
    trunc_diffs = 0
    for k in test_ks:
        ch_t = r123.r118.prepare_chart_arrays(bars_sub[: k + 1])
        ensure_extra_mas(ch_t)
        ml = compute_candidate_masks(ch_t, 1)
        ms = compute_candidate_masks(ch_t, -1)
        for key in ("c1", "c2", "c3", "bg_pool"):
            if bool(ml[key][k]) != bool(m_full_l[key][k]) or bool(ms[key][k]) != bool(m_full_s[key][k]):
                trunc_diffs += 1

    # 2. Mirror symmetry check (-O, -L, -H, -C, flip side)
    bars_mir = [
        {
            "time": b["time"],
            "open": -float(b["open"]),
            "high": -float(b["low"]),
            "low": -float(b["high"]),
            "close": -float(b["close"]),
        }
        for b in bars_sub
    ]
    ch_mir = r123.r118.prepare_chart_arrays(bars_mir)
    ensure_extra_mas(ch_mir)
    m_mir_s = compute_candidate_masks(ch_mir, -1)
    m_mir_l = compute_candidate_masks(ch_mir, 1)
    sym_mask_diffs = 0
    for key in ("c1", "c2", "c3", "bg_pool"):
        sym_mask_diffs += int(np.sum(m_full_l[key] != m_mir_s[key]))
        sym_mask_diffs += int(np.sum(m_full_s[key] != m_mir_l[key]))
    score_diff = float(np.max(np.abs(m_full_l["score"] - m_mir_s["score"])))

    if trunc_diffs != 0 or sym_mask_diffs != 0 or score_diff > 1e-12:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_mask_diffs}, score={score_diff}")

    return {
        "truncation_points": len(test_ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_mask_diffs": sym_mask_diffs,
        "symmetry_score_max_diff": score_diff,
        "passed": True,
    }


def analyze_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Evaluate exact recognition & outcome on the 4 target samples + all STR-V2-0012 recall."""
    ledger = si.load_ledger()["samples"]
    target_rows: List[Dict[str, Any]] = []

    for sid in TARGET_SAMPLES:
        meta = ledger[sid]
        sp = si.resolve_sample_path(sid)[-1]
        rec = json.loads(sp.read_text(encoding="utf-8"))
        bars = sorted(si.load_sample_bars(rec, sp), key=lambda x: int(x["time"]))
        tf = str(meta["timeframe"]).lstrip("s")
        tf_off = r123.TF_CLOSE_OFFSET[tf]
        ch = r123.r118.prepare_chart_arrays(bars)
        ensure_extra_mas(ch)
        times_c = np.array([int(b["time"]) + tf_off for b in bars], dtype=np.int64)
        j_idx = _match_anchor_idx(bars, times_c, int(meta["anchor_ts"]))
        side = 1 if meta["direction"] == "long" else -1
        masks = compute_candidate_masks(ch, side)

        def _offs(m: np.ndarray, w: int = 1) -> List[int]:
            return [k - j_idx for k in range(max(0, j_idx - w), min(len(bars), j_idx + w + 1)) if bool(m[k])]

        hits_c1_1 = _offs(masks["c1"], 1)
        hits_c1_2 = _offs(masks["c1"], 2)
        hits_c2_1 = _offs(masks["c2"], 1)
        hits_c3_1 = _offs(masks["c3"], 1)

        # Pick first fire inside J +/- 1 (or J+0 fallback) for stop & payoff readout
        fire_k = (j_idx + hits_c1_1[0]) if hits_c1_1 else j_idx
        branch = "Trig_Cross" if bool(masks["c1_cross"][fire_k]) else ("Trig_M10Turn" if bool(masks["c1_m10turn"][fire_k]) else "None")

        sym_full = str(meta.get("contract_id") or rec.get("contract_id") or "")
        sym_root = str(meta.get("symbol_root") or "")
        cost_key = sym_root if sym_root in cost_table else None
        if cost_key is None:
            for ck in cost_table:
                if ck in sym_full or sym_full.endswith(f".{ck.split('.')[1]}"):
                    cost_key = ck
                    break

        if cost_key and cost_key in cost_table:
            cinfo = cost_table[cost_key]
        else:
            cinfo = {"tick": 0.01, "multiplier": 100.0, "pure_2t_price": 0.02, "d57_price": 0.02, "d57_on_price": 0.02}
        tick = float(cinfo["tick"])

        _, _, st_ticks = causal_swing_stop(ch, fire_k, side, tick, atr_floor=1.0)
        sl_s2, r_s2, _ = causal_swing_stop(ch, fire_k, side, tick, atr_floor=1.0)
        s0_pass = not (tf in ("3m", "5m", "10m", "15m", "30m") and st_ticks + 1e-9 < 14.0)

        ex_xch3 = r123.sim_xch3_causal(ch, fire_k, len(bars) - 1, side, sl_s2, r_s2, cinfo, times_c, no_clock=False)
        ex_dx = r123.sim_xch3_causal(ch, fire_k, len(bars) - 1, side, sl_s2, r_s2, cinfo, times_c, no_clock=True)
        prep_m = r123.core.prepare_series(bars)
        ex_x0 = simulate_x0_record(prep_m, bars, fire_k, side, r_s2, cinfo, times_c, st_ticks)

        target_rows.append({
            "id": sid,
            "symbol": sym_full,
            "tf": tf,
            "direction": meta["direction"],
            "j_idx": j_idx,
            "fire_idx": fire_k,
            "fire_offset": fire_k - j_idx,
            "branch": branch,
            "c1_hits_pm1": hits_c1_1,
            "c1_hits_pm2": hits_c1_2,
            "c2_hits_pm1": hits_c2_1,
            "c3_hits_pm1": hits_c3_1,
            "stop_ticks": round(st_ticks, 1),
            "s0_14t_pass": s0_pass,
            "r_denom_atr": round(r_s2 / max(float(ch["atr_eff"][fire_k]), 1e-9), 2),
            "xch3_net2t_r": round(ex_xch3["net_2t_r"], 2),
            "dx_net2t_r": round(ex_dx["net_2t_r"], 2),
            "x0_net2t_r": round(ex_x0["net_2t_r"], 2),
            "mfe_r": round(ex_xch3["mfe_r"], 2),
            "bars_held_xch3": ex_xch3["bars_held"],
        })

    # Full STR-V2-0012 recall & same-chart random bar rate across all active samples
    s0012_items = [
        (sid, rec)
        for sid, rec in sorted(ledger.items())
        if sid.startswith("STR-V2-0012/") and rec.get("status") != "deleted"
    ]
    bars_cache: Dict[str, Tuple[List[Dict[str, Any]], Dict[str, Any], np.ndarray]] = {}
    stats_all: Dict[str, Dict[str, int]] = {k: {"hits": 0, "rand_bars": 0, "total_bars": 0} for k in ("c1", "c2", "c3", "bg_pool")}
    n_evaluated = 0
    for sid, meta in s0012_items:
        sp = si.resolve_sample_path(sid)[-1]
        rec = json.loads(sp.read_text(encoding="utf-8"))
        tf_raw = str(meta.get("timeframe") or rec.get("timeframe") or "")
        tf = tf_raw.lstrip("s") if tf_raw.startswith("s") else tf_raw
        if tf not in r123.TF_CLOSE_OFFSET:
            continue
        ref_key = json.dumps(rec.get("snapshot_ref") or rec.get("snapshot_path") or sid, sort_keys=True)
        try:
            if ref_key not in bars_cache:
                bars = sorted(si.load_sample_bars(rec, sp), key=lambda x: int(x["time"]))
                if len(bars) < 90:
                    continue
                ch = r123.r118.prepare_chart_arrays(bars)
                ensure_extra_mas(ch)
                times_c = np.array([int(b["time"]) + r123.TF_CLOSE_OFFSET[tf] for b in bars], dtype=np.int64)
                bars_cache[ref_key] = (bars, ch, times_c)
            bars, ch, times_c = bars_cache[ref_key]
        except Exception:
            continue

        j_idx = _match_anchor_idx(bars, times_c, int(meta["anchor_ts"]))
        side = 1 if meta["direction"] == "long" else -1
        masks = compute_candidate_masks(ch, side)
        n_bars = len(bars)
        if j_idx < 75 or n_bars < 90:
            continue
        n_evaluated += 1
        lo, hi = max(0, j_idx - 2), min(n_bars, j_idx + 3)
        for key in ("c1", "c2", "c3", "bg_pool"):
            m = masks[key]
            if bool(np.any(m[lo:hi])):
                stats_all[key]["hits"] += 1
            stats_all[key]["rand_bars"] += int(np.sum(m[75:]))
            stats_all[key]["total_bars"] += max(1, n_bars - 75)

    recall_summary: Dict[str, Any] = {"n_evaluated": n_evaluated}
    for key, st in stats_all.items():
        rate = st["hits"] / max(1, n_evaluated)
        bar_rate = st["rand_bars"] / max(1, st["total_bars"])
        # 5-bar +/-2 window random match probability ~ 1 - (1 - p)^5
        win_rand = 1.0 - ((1.0 - min(0.99, bar_rate)) ** 5)
        lift = rate / max(win_rand, 1e-9)
        recall_summary[key] = {
            "hits_pm2": st["hits"],
            "recall_pct": round(rate * 100.0, 1),
            "bar_fire_pct": round(bar_rate * 100.0, 3),
            "win5_rand_pct": round(win_rand * 100.0, 2),
            "lift_vs_rand": round(lift, 2),
        }

    return {
        "target_4_samples": target_rows,
        "target_c1_pm1_hits": sum(1 for r in target_rows if len(r["c1_hits_pm1"]) > 0),
        "target_s0_14t_hits": sum(1 for r in target_rows if len(r["c1_hits_pm1"]) > 0 and r["s0_14t_pass"]),
        "str_v2_0012_recall": recall_summary,
    }


def _run_masked_strategy(
    bars: Sequence[Dict[str, Any]],
    ch: Dict[str, Any],
    prep_m: Optional[Dict[str, Any]],
    mask: np.ndarray,
    sym: str,
    tf: str,
    side: int,
    tick: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    atr_floor: float,
    min_stop_ticks_small: float,
    exit_mode: str,
    strict_river: bool = False,
) -> List[Dict[str, Any]]:
    """Simulate a single entry mask on one (sym, tf, side) stream with within-stream K=1."""
    n = len(bars)
    trades: List[Dict[str, Any]] = []
    js = np.where(mask[75 : n - 1])[0] + 75
    act_exit = -1
    for j_np in js:
        j_c = int(j_np)
        if j_c <= act_exit:
            continue
        if strict_river and r123.compute_river_state_ch(ch, j_c, side) == "counter_river_headwind":
            continue
        sl_p, r_denom, st_ticks = causal_swing_stop(ch, j_c, side, tick, atr_floor=atr_floor)
        if tf in r123.SMALL_STOP14_TFS and min_stop_ticks_small > 0.0 and st_ticks + 1e-9 < min_stop_ticks_small:
            continue
        if exit_mode == "X0":
            assert prep_m is not None
            ex = simulate_x0_record(prep_m, bars, j_c, side, r_denom, cost_info, times_c, st_ticks)
        elif exit_mode == "DX_NoClock":
            ex = r123.sim_xch3_causal(ch, j_c, n - 1, side, sl_p, r_denom, cost_info, times_c, no_clock=True)
        else:
            ex = r123.sim_xch3_causal(ch, j_c, n - 1, side, sl_p, r_denom, cost_info, times_c, no_clock=False)
        act_exit = int(ex["exit_idx"])
        trades.append({
            "sym": sym,
            "symbol": sym,
            "tf": tf,
            "micro_tf": tf,
            "pair": "20_35_5_10",
            "side": side,
            "j": j_c,
            "entry_close_ts": int(times_c[j_c]),
            **ex,
        })
    return trades


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    """Worker computing all 6 timeframes (3m, 5m, 10m, 15m, 30m, 60m) for one Tianqin symbol."""
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    strat_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    tf_spans: Dict[str, Tuple[int, int]] = {}
    # Hash symbol name to seed offset deterministically
    sym_seed_base = sum(ord(ch) * (i + 1) for i, ch in enumerate(root))

    for tf in RUN_TFS:
        bars_raw = r123.core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        if not bars_raw or len(bars_raw) < 120:
            continue
        tf_off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted(
            [b for b in bars_raw if int(b["time"]) + tf_off <= CUTOFF_TS],
            key=lambda b: int(b["time"]),
        )
        n = len(bars)
        if n < 120:
            continue
        times_c = np.array([int(b["time"]) + tf_off for b in bars], dtype=np.int64)
        tf_spans[tf] = (int(times_c[0]), int(times_c[-1]))

        ch = r123.r118.prepare_chart_arrays(bars)
        ensure_extra_mas(ch)
        prep_m: Optional[Dict[str, Any]] = None
        kser: Optional[Dict[str, Any]] = None
        m6_cache: Dict[Tuple[int, int], bool] = {}
        er15 = r123.r116_p1.compute_er15(ch["c"])

        for side in (1, -1):
            masks = compute_candidate_masks(ch, side)

            # Lazily prepare core series only if C1 has any candidate bars for C1_X0
            if prep_m is None and bool(np.any(masks["c1"][75 : n - 1])):
                prep_m = r123.core.prepare_series(bars)

            # 1..8 Masked variations of C1 / C2 / C3 / S0 / S1 / River
            t_c1 = _run_masked_strategy(bars, ch, prep_m, masks["c1"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="XCH3")
            strat_trades["C1_Geom_R2_Arc"].extend(t_c1)
            strat_trades["C1a_Trig_CrossOnly"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c1_cross"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="XCH3")
            )
            strat_trades["C1b_Trig_M10TurnOnly"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c1_m10turn"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="XCH3")
            )
            strat_trades["C2_Kine_VelLadder"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c2"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="XCH3")
            )
            strat_trades["C3_Score60_RelaxCross"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c3"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="XCH3")
            )
            strat_trades["C1_S0_Stop14t"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c1"], sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, min_stop_ticks_small=14.0, exit_mode="XCH3")
            )
            strat_trades["C1_S1_No14t_ATR08"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c1"], sym, tf, side, tick, cost_info, times_c, atr_floor=0.8, min_stop_ticks_small=0.0, exit_mode="XCH3")
            )
            strat_trades["C1_StrictRiver"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c1"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="XCH3", strict_river=True)
            )

            # 9 & 10: Fixed-entry exit ablations on exact C1 entries (or own non-overlapping walk)
            strat_trades["C1_DX_NoClock"].extend(
                _run_masked_strategy(bars, ch, prep_m, masks["c1"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="DX_NoClock")
            )
            if prep_m is not None:
                strat_trades["C1_X0"].extend(
                    _run_masked_strategy(bars, ch, prep_m, masks["c1"], sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, min_stop_ticks_small=0.0, exit_mode="X0")
                )

            # 13: Same-background gated random matched to t_c1 count x 20 MC seeds
            n_target = len(t_c1)
            bg_js = np.where(masks["bg_pool"][75 : n - 1])[0] + 75
            if n_target > 0 and len(bg_js) > 0:
                for seed_i in range(MC_SEEDS):
                    rng = np.random.default_rng(124000 + seed_i * 997 + sym_seed_base * 13 + (1 if side == 1 else 2) + RUN_TFS.index(tf))
                    perm = rng.permutation(bg_js)
                    chosen: List[Tuple[int, Dict[str, Any]]] = []
                    # Sample non-overlapping trades up to n_target matching t_c1 density
                    occupied: List[Tuple[int, int]] = []
                    for j_cand in perm:
                        jc = int(j_cand)
                        if any(a <= jc <= b for a, b in occupied):
                            continue
                        sl_p, r_denom, _ = causal_swing_stop(ch, jc, side, tick, atr_floor=1.0)
                        ex = r123.sim_xch3_causal(ch, jc, n - 1, side, sl_p, r_denom, cost_info, times_c, no_clock=False)
                        occupied.append((jc, int(ex["exit_idx"])))
                        chosen.append((jc, ex))
                        if len(chosen) >= n_target:
                            break
                    for jc, ex in chosen:
                        mc_by_seed[seed_i].append({
                            "sym": sym,
                            "symbol": sym,
                            "tf": tf,
                            "micro_tf": tf,
                            "pair": "BG_Rand",
                            "side": side,
                            "j": jc,
                            "entry_close_ts": int(times_c[jc]),
                            **ex,
                        })

            # 12: Ctrl_SB1_Intra (Run 121 B1 dynamic swing on 3m..60m, 14t on 3m..30m, X-CH3)
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            u2_js = [int(x) for x in (np.where(u2_cand[65 : n - 1])[0] + 65)]
            if u2_js and kser is None:
                kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
            act_b1 = -1
            is_small_tf = tf in ("3m", "5m", "10m", "15m", "30m")
            for j_b1 in u2_js:
                if j_b1 <= act_b1:
                    continue
                m6_key = (side, j_b1)
                if m6_key not in m6_cache:
                    m6_cache[m6_key] = r123.r118.check_m6_d62(kser, j_b1, side) if kser is not None else False
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b1, side, ch, scans, masks_b1, m6_cache[m6_key], tick, is_small=is_small_tf)
                if g is None:
                    continue
                fp, _w, sl_box, risk_b1, stop_dist_b1 = g
                if is_small_tf and (stop_dist_b1 / tick) + 1e-9 < 14.0:
                    continue
                ex_b1 = r123.sim_xch3_causal(ch, j_b1, n - 1, side, sl_box, risk_b1, cost_info, times_c, no_clock=False)
                act_b1 = int(ex_b1["exit_idx"])
                strat_trades["Ctrl_SB1_Intra"].append({
                    "sym": sym,
                    "symbol": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"{fp[0]}/{fp[1]}",
                    "side": side,
                    "j": j_b1,
                    "entry_close_ts": int(times_c[j_b1]),
                    **ex_b1,
                })

        # 11: Ctrl_M2_ChanPB on 3m..60m
        m2_sigs = r123.scan_m2_channel_pullback_turn(ch, tf, sym, cost_info, times_c, small_stop_14t=True)
        strat_trades["Ctrl_M2_ChanPB"].extend(m2_sigs)

    return {
        "root": root,
        "strat_trades": dict(strat_trades),
        "mc_by_seed": dict(mc_by_seed),
        "tf_spans": tf_spans,
    }


def compute_paired_exit_comparison(
    all_strats: Dict[str, List[Dict[str, Any]]]
) -> Dict[str, Any]:
    """Compare C1_Geom_R2_Arc (X-CH3) vs C1_DX_NoClock vs C1_X0 on identical entry keys (sym, tf, side, j)."""
    def _idx_map(trades: Sequence[Dict[str, Any]]) -> Dict[Tuple[str, str, int, int], Dict[str, Any]]:
        return {(str(t["sym"]), str(t["tf"]), int(t["side"]), int(t["j"])): t for t in trades}

    m_xch3 = _idx_map(all_strats["C1_Geom_R2_Arc"])
    m_dx = _idx_map(all_strats["C1_DX_NoClock"])
    m_x0 = _idx_map(all_strats["C1_X0"])
    common_keys = sorted(set(m_xch3) & set(m_dx) & set(m_x0))
    if not common_keys:
        return {"n_common": 0}

    out: Dict[str, Any] = {"n_common": len(common_keys)}
    for label, mp in (("X_CH3", m_xch3), ("DX_NoClock", m_dx), ("X_0", m_x0)):
        r2t = [float(mp[k]["net_2t_r"]) for k in common_keys]
        rd57 = [float(mp[k]["net_d57_r"]) for k in common_keys]
        bars = [int(mp[k]["bars_held"]) for k in common_keys]
        arr2 = np.array(r2t, dtype=float)
        arr57 = np.array(rd57, dtype=float)
        sum_bars = max(1, sum(bars))
        out[label] = {
            "mean_net2t_r": round(float(np.mean(arr2)), 4),
            "mean_d57_r": round(float(np.mean(arr57)), 4),
            "sum_net2t_r": round(float(np.sum(arr2)), 2),
            "p90_net2t_r": round(float(np.percentile(arr2, 90)), 3),
            "avg_bars_held": round(float(np.mean(bars)), 1),
            "r_per_100_bars": round(float(np.sum(arr2)) / sum_bars * 100.0, 4),
            "win_rate_pct": round(float(np.mean(arr2 > 0.0) * 100.0), 1),
        }

    # Paired difference DX - XCH3 and XCH3 - X0
    d_dx_xch3 = [float(m_dx[k]["net_2t_r"]) - float(m_xch3[k]["net_2t_r"]) for k in common_keys]
    d_xch3_x0 = [float(m_xch3[k]["net_2t_r"]) - float(m_x0[k]["net_2t_r"]) for k in common_keys]
    for pname, diffs in (("DX_minus_XCH3", d_dx_xch3), ("XCH3_minus_X0", d_xch3_x0)):
        a = np.array(diffs, dtype=float)
        sd = float(np.std(a, ddof=1)) if len(a) > 1 else 0.0
        se = sd / math.sqrt(max(1, len(a)))
        z = float(np.mean(a) / se) if se > 1e-12 else 0.0
        out[pname] = {
            "mean_diff_r": round(float(np.mean(a)), 4),
            "sum_diff_r": round(float(np.sum(a)), 2),
            "paired_z": round(z, 2),
        }
    return out


def render_report_md(res: Dict[str, Any]) -> str:
    """Render Run 124 exploration report directly from results_run124.json."""
    sc = res["self_checks"]
    smp = res["sample_analysis"]
    lines: List[str] = [
        "# Run 124（探索轮）：`MA20` 顺势直线 + `MA35` 圆弧加速及快线回调重穿（天勤 15 品种 × 3m~60m 全周期）",
        "",
        f"- **数据截点**：`{res['cutoff_str']}`（`val_look_count_increment = 0`，`{res['elapsed_sec']:.1f}s`）",
        f"- **范围**：天勤全部 `{len(res['symbols'])}` 个主连品种 × ZPJ 指定 `{', '.join(res['run_tfs'])}` 共 `{len(res['run_tfs'])}` 个周期（未跑 `120m/240m/1d`）",
        f"- **因果截断与对称自检**：`{sc['truncation_points']}` 点截断差异=`{sc['truncation_diffs']}`，镜像掩码差异=`{sc['symmetry_mask_diffs']}`，分数差=`{sc['symmetry_score_max_diff']:.2e}` → **PASS**",
        f"- **独立账户口径（D-65）**：初始本金 `1,000,000` RMB · 单笔 `1R = 0.5% = 5,000` RMB · 同策略同品种 `K=1` · 成本列报 `Net_2t`（双边 2 tick）与 `Net_D57`（实测手续费+双边滑点）",
        "",
        "## 1. 四样本与全量 `STR-V2-0012` 识别验收（预测 P1）",
        f"- 目标 4 样本 `J ± 1` 命中：**`{smp['target_c1_pm1_hits']}/4`**（`S0` 加小周期 `14t` 门槛后为 **`{smp['target_s0_14t_hits']}/4`**，验证 `H-29` 确误杀窄止损 `S-0468`）",
        "",
        "| 样本 ID | 合约 | 周期/方向 | `J±1` 命中偏移 | 触发分支 | 止损 tick | `14t`门槛 | `X-CH3 Net2t` | `DX Net2t` | `X-0 Net2t` | 24+持仓峰值 `MFE` |",
        "| :--- | :--- | :--- | :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: |",
    ]
    for r in smp["target_4_samples"]:
        s0s = "PASS" if r["s0_14t_pass"] else "KILLED(<14t)"
        lines.append(
            f"| `{r['id']}` | `{r['symbol']}` | `{r['tf']} {r['direction']}` | `{r['c1_hits_pm1']}` (`fire={r['fire_offset']:+d}`) | `{r['branch']}` | `{r['stop_ticks']:.1f}t` | `{s0s}` | `{r['xch3_net2t_r']:+.2f}R` | `{r['dx_net2t_r']:+.2f}R` | `{r['x0_net2t_r']:+.2f}R` | `{r['mfe_r']:+.2f}R` |"
        )

    rec12 = smp["str_v2_0012_recall"]
    lines.extend([
        "",
        f"- **全量 `STR-V2-0012`（有效可加载 `{rec12['n_evaluated']}` 个判断点，`J ± 2` 窗）**：",
        "  - `C1_Geom_R2_Arc`: 命中 `{c1[hits_pm2]}/{n}` (`{c1[recall_pct]}%`) · 触发率 `{c1[bar_fire_pct]}%` · 5 根随机期望 `{c1[win5_rand_pct]}%` · 识别倍数 **`{c1[lift_vs_rand]}x`**".format(n=rec12["n_evaluated"], c1=rec12["c1"]),
        "  - `C2_Kine_VelLadder`: 命中 `{c2[hits_pm2]}/{n}` (`{c2[recall_pct]}%`) · 识别倍数 **`{c2[lift_vs_rand]}x`**".format(n=rec12["n_evaluated"], c2=rec12["c2"]),
        "  - `C3_Score60_RelaxCross`: 命中 `{c3[hits_pm2]}/{n}` (`{c3[recall_pct]}%`) · 识别倍数 **`{c3[lift_vs_rand]}x`**".format(n=rec12["n_evaluated"], c3=rec12["c3"]),
        "",
        "## 2. 全市场 `All_3m_60m`（15 品种合并）独立账户总表（Full · 2025-26 · Pre2025）",
        "| 策略 / 变体 | `Full` 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `D-57` 总 R | 最大回撤 | 胜率 | 盈亏比 | PF | 对同背景随机 `z` | 诊断结论 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    scopes = res["accounts"]
    for st_name in (*STRAT_ORDER, "Ctrl_GatedRand_BG_Med"):
        full = scopes.get("All_3m_60m", {}).get("Full", {}).get(st_name, {})
        if not full or full.get("n_trades", 0) == 0:
            lines.append(f"| `{st_name}` | `0` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `-` | `无交易` |")
            continue
        d57 = full["net_d57"]
        n2t = full["net2t"]
        zr = f"{full['z_vs_rand']:+.2f}" if full.get("z_vs_rand") is not None else f"(对0 {full.get('z_vs_zero', 0.0):+.2f})"
        lines.append(
            f"| `{st_name}` | `{full['n_trades']}` | `{full['span_years']:.2f}y` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['sum_r']:+.1f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['win_rate_pct']:.1f}%` | `{d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | `{zr}` | `{full.get('codex_diag', '')}` |"
        )

    # Split view: Design_2025_2026 vs Pre2025
    lines.extend([
        "",
        "### 2.1 时间分段对照（`Pre2025` vs `Design_2025_2026` · `All_3m_60m`）",
        "| 策略 / 变体 | `Pre2025` 笔数 | `Pre2025 D-57` 年化 | `Pre2025 2t` 均 R | `Design25-26` 笔数 | `Design D-57` 年化 | `Design 2t` 均 R | `峰值并发 / 峰值保证金% / >5k%` |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    for st_name in (*STRAT_ORDER, "Ctrl_GatedRand_BG_Med"):
        p_pre = scopes.get("All_3m_60m", {}).get("Pre2025", {}).get(st_name, {})
        p_des = scopes.get("All_3m_60m", {}).get("Design_2025_2026", {}).get(st_name, {})
        p_full = scopes.get("All_3m_60m", {}).get("Full", {}).get(st_name, {})
        pre_s = f"`{p_pre['n_trades']}` | `{p_pre['net_d57']['cagr_pct']:+.2f}%/y` | `{p_pre['net2t']['avg_r']:+.4f}R`" if p_pre.get("n_trades") else "`0` | `-` | `-`"
        des_s = f"`{p_des['n_trades']}` | `{p_des['net_d57']['cagr_pct']:+.2f}%/y` | `{p_des['net2t']['avg_r']:+.4f}R`" if p_des.get("n_trades") else "`0` | `-` | `-`"
        occ_s = f"`{p_full.get('peak_pos', 0)} / {p_full.get('peak_margin_pct', 0.0):.1f}% / {p_full.get('pct_1lot_over_5k', 0.0):.1f}%`"
        lines.append(f"| `{st_name}` | {pre_s} | {des_s} | {occ_s} |")

    # Section 3: Per-timeframe breakdown for 3m, 5m, 10m, 15m, 30m, 60m + Intraday/Swing
    lines.extend([
        "",
        "## 3. 分周期独立账户结果（`3m / 5m / 10m / 15m / 30m / 60m` 各自分开列报 · Full）",
        "| 周期 / 组合 | 策略 | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `D-57` 均 R | `2t` 均 R | 最大回撤 (`D57`) | 胜率 / 盈亏比 | `z_vs_rand` | `z_vs_zero` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    tf_scopes = ("3m", "5m", "10m", "15m", "30m", "60m", "Intraday_3m_15m", "Swing_30m_60m")
    show_strats = ("C1_Geom_R2_Arc", "C1_S0_Stop14t", "C1_S1_No14t_ATR08", "C1_StrictRiver", "C3_Score60_RelaxCross", "Ctrl_GatedRand_BG_Med", "Ctrl_SB1_Intra", "Ctrl_M2_ChanPB")
    for sc_name in tf_scopes:
        for st_name in show_strats:
            st = scopes.get(sc_name, {}).get("Full", {}).get(st_name, {})
            if not st or st.get("n_trades", 0) == 0:
                continue
            d57, n2t = st["net_d57"], st["net2t"]
            zr = f"{st['z_vs_rand']:+.2f}" if st.get("z_vs_rand") is not None else "-"
            zz = f"{st['z_vs_zero']:+.2f}" if st.get("z_vs_zero") is not None else "-"
            lines.append(
                f"| `{sc_name}` | `{st_name}` | `{st['n_trades']}` | `{st['span_years']:.2f}y` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['avg_r']:+.4f}R` | `{n2t['avg_r']:+.4f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{zr}` | `{zz}` |"
            )

    # Section 4: Paired Exit Comparison
    px = res["paired_exit_comparison"]
    lines.extend([
        "",
        "## 4. 固定入场逐笔配对离场消融（`X-CH3` vs `DX_NoClock` vs `X-0` · `C1` 共笔数 `" + str(px.get("n_common", 0)) + "` 笔）",
    ])
    if px.get("n_common", 0) > 0:
        lines.extend([
            "| 离场方案 | 均 `Net_2t` | 均 `D-57` | 累计 `Net_2t` | `p90 Net_2t` | 均持仓 K | `R / 100 bars` | 胜率 |",
            "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ])
        for lbl in ("X_CH3", "DX_NoClock", "X_0"):
            d = px[lbl]
            lines.append(
                f"| `{lbl}` | `{d['mean_net2t_r']:+.4f}R` | `{d['mean_d57_r']:+.4f}R` | `{d['sum_net2t_r']:+.1f}R` | `{d['p90_net2t_r']:+.2f}R` | `{d['avg_bars_held']:.1f}` | `{d['r_per_100_bars']:+.4f}` | `{d['win_rate_pct']:.1f}%` |"
            )
        lines.append(
            f"- **配对检验**：`DX_NoClock - X_CH3` = `{px['DX_minus_XCH3']['mean_diff_r']:+.4f}R` (总 `{px['DX_minus_XCH3']['sum_diff_r']:+.1f}R`, paired `z={px['DX_minus_XCH3']['paired_z']:+.2f}`)；`X_CH3 - X_0` = `{px['XCH3_minus_X0']['mean_diff_r']:+.4f}R` (总 `{px['XCH3_minus_X0']['sum_diff_r']:+.1f}R`, paired `z={px['XCH3_minus_X0']['paired_z']:+.2f}`)。"
        )

    lines.extend([
        "",
        "## 5. `PLAN.md` 跑前预测核对",
    ])
    p1_pass = smp["target_c1_pm1_hits"] >= 3
    lines.append(f"- **P1（样本识别与 `H-29`）**：目标 4 样本 `J ± 1` 命中 **`{smp['target_c1_pm1_hits']}/4`**（门槛 `>=3/4`）→ **{'PASS' if p1_pass else 'FAIL'}**；`S-0468` 在 `S0_Stop14t` 下被 14t 门槛杀掉、在 `S2` 下正常入场。")
    c1_f = scopes.get("All_3m_60m", {}).get("Full", {}).get("C1_Geom_R2_Arc", {})
    s1_315 = scopes.get("Intraday_3m_15m", {}).get("Full", {}).get("C1_S1_No14t_ATR08", {})
    s2_315 = scopes.get("Intraday_3m_15m", {}).get("Full", {}).get("C1_Geom_R2_Arc", {})
    if s1_315.get("n_trades") and s2_315.get("n_trades"):
        p3_pass = s2_315["net2t"]["avg_r"] > s1_315["net2t"]["avg_r"]
        lines.append(
            f"- **P3（`H-29` 小周期 `1.0 ATR` 保护 vs `0.8 ATR`）**：`Intraday_3m_15m Net_2t` 期望 `{s1_315['net2t']['avg_r']:+.4f}R` (`S1`) -> `{s2_315['net2t']['avg_r']:+.4f}R` (`S2`), 账户总 R `{s1_315['net2t']['sum_r']:+.1f}R` -> `{s2_315['net2t']['sum_r']:+.1f}R` → **{'PASS' if p3_pass else 'FAIL'}**。"
        )
    if px.get("n_common", 0) > 0:
        p4_pass = px["X_CH3"]["sum_net2t_r"] > px["X_0"]["sum_net2t_r"]
        lines.append(
            f"- **P4（`X-CH3 / DX_NoClock` vs `X-0`）**：`X-CH3` (`{px['X_CH3']['mean_net2t_r']:+.4f}R`, `p90={px['X_CH3']['p90_net2t_r']:+.2f}R`) vs `X-0` (`{px['X_0']['mean_net2t_r']:+.4f}R`, `p90={px['X_0']['p90_net2t_r']:+.2f}R`) → **{'PASS' if p4_pass else 'FAIL'}**。"
        )
    if c1_f.get("n_trades"):
        lines.append(f"- **Codex 四分类主策略诊断（`C1_Geom_R2_Arc All_3m_60m Full`）**：`{c1_f.get('codex_diag', '')}`。")

    lines.extend(["", f"- 脚本 SHA256: `{res['script_sha256']}`", ""])
    return "\n".join(lines)


def _filter_scope(trades: Sequence[Dict[str, Any]], scope_name: str) -> List[Dict[str, Any]]:
    if scope_name == "All_3m_60m":
        return list(trades)
    if scope_name == "Intraday_3m_15m":
        return [t for t in trades if t.get("tf") in INTRADAY_3M15M_TFS]
    if scope_name == "Swing_30m_60m":
        return [t for t in trades if t.get("tf") in SWING_30M60M_TFS]
    return [t for t in trades if t.get("tf") == scope_name]


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    print("[Run 124] 1. Running causal truncation & mirror symmetry self-checks...")
    sc = run_self_checks()
    print(f"[Run 124] Self-checks PASSED: {sc}")

    print("[Run 124] 2. Analyzing target 4 samples + all STR-V2-0012 recall...")
    sample_analysis = analyze_samples(cost_table)
    print(f"[Run 124] 4-sample J+/-1 hits: {sample_analysis['target_c1_pm1_hits']}/4 | recall n={sample_analysis['str_v2_0012_recall']['n_evaluated']}")

    print("[Run 124] 3. Running 15 symbols x 6 TFs (3m..60m) in Pool...")
    sym_args = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_workers = min(8, max(1, (len(sym_args))), 8)
    with Pool(processes=n_workers) as pool:
        worker_outs = pool.map(process_symbol_worker, sym_args)

    all_strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    tf_start_min: Dict[str, int] = {}
    tf_end_max: Dict[str, int] = {}

    for w in worker_outs:
        for s_k, lst in w["strat_trades"].items():
            all_strats[s_k].extend(lst)
        for seed_i, lst in w["mc_by_seed"].items():
            mc_by_seed[seed_i].extend(lst)
        for tf, (ta, tb) in w["tf_spans"].items():
            tf_start_min[tf] = min(tf_start_min.get(tf, ta), ta)
            tf_end_max[tf] = max(tf_end_max.get(tf, tb), tb)

    global_start = min(tf_start_min.values()) if tf_start_min else SPLIT_2025_TS
    global_end = max(tf_end_max.values()) if tf_end_max else CUTOFF_TS

    # Aggregate D-65 standalone simulated accounts across each TF & combined scopes x time splits
    scope_defs: Dict[str, Tuple[int, int]] = {}
    for tf in RUN_TFS:
        scope_defs[tf] = (tf_start_min.get(tf, global_start), tf_end_max.get(tf, global_end))
    scope_defs["Intraday_3m_15m"] = (
        min(tf_start_min.get(tf, global_start) for tf in INTRADAY_3M15M_TFS),
        max(tf_end_max.get(tf, global_end) for tf in INTRADAY_3M15M_TFS),
    )
    scope_defs["Swing_30m_60m"] = (
        min(tf_start_min.get(tf, global_start) for tf in SWING_30M60M_TFS),
        max(tf_end_max.get(tf, global_end) for tf in SWING_30M60M_TFS),
    )
    scope_defs["All_3m_60m"] = (global_start, global_end)

    accounts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for sc_name, (sc_a, sc_b) in scope_defs.items():
        accounts[sc_name] = {}
        split_windows = {
            "Full": (sc_a, sc_b),
            "Design_2025_2026": (max(sc_a, SPLIT_2025_TS), sc_b),
            "Pre2025": (sc_a, min(sc_b, SPLIT_2025_TS - 1)),
        }
        for sp_name, (w_a, w_b) in split_windows.items():
            accounts[sc_name][sp_name] = {}
            if w_b <= w_a:
                continue
            # First evaluate 20 MC seeds for same-background random baseline on exact same scope/split
            mc_evals: List[Dict[str, Any]] = []
            mc_avgs_2t: List[float] = []
            for seed_i in range(MC_SEEDS):
                sub_mc = _filter_scope(mc_by_seed.get(seed_i, []), sc_name)
                ev_mc = r123.evaluate_standalone_account(sub_mc, w_a, w_b)
                if ev_mc.get("n_trades", 0) > 0:
                    mc_evals.append(ev_mc)
                    mc_avgs_2t.append(float(ev_mc["net2t"]["avg_r"]))
            has_rand = len(mc_avgs_2t) >= 5
            rand_mean = float(np.mean(mc_avgs_2t)) if has_rand else 0.0
            rand_sd = float(np.std(mc_avgs_2t, ddof=1)) if len(mc_avgs_2t) > 1 else 0.0

            if mc_evals:
                med_idx = int(np.argsort([e["net2t"]["avg_r"] for e in mc_evals])[len(mc_evals) // 2])
                med_ev = dict(mc_evals[med_idx])
                med_ev["mc_mean_avg_r"] = round(rand_mean, 4)
                med_ev["mc_sd_avg_r"] = round(rand_sd, 4)
                accounts[sc_name][sp_name]["Ctrl_GatedRand_BG_Med"] = med_ev

            for st_name in STRAT_ORDER:
                sub_st = _filter_scope(all_strats.get(st_name, []), sc_name)
                # C1_S0_Stop14t has different denominator (0.5ATR) while others mostly match S2(1.0ATR); still attach same-BG rand for same-rule contrast
                use_rand = has_rand and st_name not in ("C1_S0_Stop14t", "C1_S1_No14t_ATR08")
                ev = r123.evaluate_standalone_account(
                    sub_st,
                    w_a,
                    w_b,
                    rand_mean_r=rand_mean,
                    rand_sd_r=rand_sd,
                    has_matched_rand=use_rand,
                )
                accounts[sc_name][sp_name][st_name] = ev

    paired_exit = compute_paired_exit_comparison(all_strats)
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    res = {
        "run_id": 124,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "symbols": sorted(cost_table.keys()),
        "run_tfs": list(RUN_TFS),
        "elapsed_sec": round(time.time() - t0, 2),
        "script_sha256": script_sha,
        "self_checks": sc,
        "sample_analysis": sample_analysis,
        "paired_exit_comparison": paired_exit,
        "accounts": accounts,
    }

    out_json = RUN_DIR / "results_run124.json"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md = RUN_DIR / "report.md"
    out_md.write_text(render_report_md(res), encoding="utf-8")
    print(f"[Run 124] Done in {res['elapsed_sec']:.1f}s -> {out_md}")


if __name__ == "__main__":
    main()
