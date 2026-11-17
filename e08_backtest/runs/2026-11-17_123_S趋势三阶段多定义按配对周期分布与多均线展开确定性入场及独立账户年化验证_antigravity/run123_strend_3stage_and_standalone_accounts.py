#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 123:
  Part 1: Multi-Definition S-Trend 3-Stage Empirical Study across MA5/10, MA10/20, MA20/35, MA35/50,
          MA35/60 (+ MA50/60) & across timeframes (`5m..1d`) + ZPJ STR-V2-0012 ground-truth samples.
          Includes:
            - 3 Stage definitions (`Def_A_ZeroCross`, `Def_B_PinchValley`, `Def_C_ImpulseDecomp`)
            - Explicit separation of ex-post descriptive boundaries vs bar-J causal quantities
            - New-price impulse vs old-price window-drop arithmetic decomposition
            - P25 / Median (P50) / P75 / P15~P85 distributions by MA Pair & by Timeframe
            - Stage 3 (`J+1..J+10`) Continuation vs Chop vs Failure comparison + early exit diagnostics
  Part 2: Convert `Gated_Random_XCH3_Baseline` into causal deterministic strategies
          (`M1_FanExpand_Onset`, `M2_ChannelPullback_Turn`) and evaluate ALL standalone strategies
          (`M1`, `M2`, `E2_2L3L`, `E2_All`, `E1`, `E1_120m`, `E5b`, `Run121_B1`, `Run48`, `P-G120`, `P-G10m`)
          under the frozen D-65 Standalone Simulated Account Spec (1,000,000 RMB, 1R=0.5%=5,000 RMB,
          K=1 per symbol within strategy, Net_2t & Net_D57, true calendar annualized %, max DD %,
          15%-DD equalized %, win rate, payoff ratio, margin occupancy %, 1-lot over-risk check,
          z vs Gated Random, and Codex 4-way diagnostic tag).
"""
from __future__ import annotations

import bisect
import datetime as dt
import glob
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
R87_DIR = ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity"
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
R102_DIR = ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"
R115_DIR = ROOT / "e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity"
R116_DIR = ROOT / "e08_backtest/runs/2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"
R118_DIR = ROOT / "e08_backtest/runs/2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore"
R121_DIR = ROOT / "e08_backtest/runs/2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore"

for p in (ROOT, ROOT / "live_monitor", ROOT / "research-ui", R87_DIR, R93_DIR, R99_DIR, R102_DIR, R115_DIR, R116_DIR, R118_DIR, R121_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import run115_d61_backtest_engine_v2 as r115  # noqa: E402
import run116_dynamic_strend_explore as r116_p1  # noqa: E402
import run118_unified_same_denom as r118  # noqa: E402
import run121_bugfix_zeroparam_ablation as r121  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
from s_background_scorer_v2_frozen import BG_MAS, score_s_background  # noqa: E402
from s_curve_detector_v2_frozen import check_s_trend_signal, score_s_trend_signal  # noqa: E402
from s_curve_detector_v2_1_h25 import (  # noqa: E402
    FIXED3_PAIRS,
    H25_FIVE_PAIRS,
    compute_h25_cluster_stop,
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)
from s_fan_relay_v2_frozen import evaluate_fan_relay  # noqa: E402
from s_m6_goodk_v22_no_step5_6 import check_m6_multi_entry_k, check_m6_single_entry_k, kbar_frozen  # noqa: E402

# Pinned Data Cutoff (2026-11-17 08:00 Beijing wall-clock)
CUTOFF_TS = int(dt.datetime(2026, 11, 17, 8, 0, 0, tzinfo=dt.timezone.utc).timestamp())
SPLIT_2025_TS = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
COMMON_2023_TS = int(dt.datetime(2023, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
SPLIT_2021_TS = int(dt.datetime(2021, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())

# Frozen D-65 Simulated Account Constants
INIT_EQUITY_RMB = 1_000_000.0
RISK_PCT_PER_TRADE = 0.005  # 0.5% = 5,000 RMB per 1R
ONE_R_RMB = INIT_EQUITY_RMB * RISK_PCT_PER_TRADE
MARGIN_RATE = 0.12

NATIVE_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
PART1_TFS = ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
PART2_D61_TFS = ("30m", "60m", "120m", "240m", "1d")
SMALL_STOP14_TFS = {"3m", "5m", "10m", "15m", "30m"}

TF_CLOSE_OFFSET = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400, "2d": 172800, "4d": 345600,
}

PAIRS_3STAGE: Tuple[Tuple[int, int], ...] = (
    (5, 10),
    (10, 20),
    (20, 35),
    (35, 50),
    (35, 60),
    (50, 60),
)

ALL_MAS = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120, 168, 300}
SAMPLES_0012_DIR = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"


def load_full_cost_table() -> Dict[str, Dict[str, float]]:
    p = ROOT / "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    out: Dict[str, Dict[str, float]] = {}
    for row in raw:
        code = str(row["code"])
        tick = float(row["tick"])
        mult = float(row["multiplier"])
        fee_t = float(row["fee_intraday_ticks"])
        fee_on_t = float(row.get("fee_overnight_ticks", fee_t))
        # D-57 conservative: intraday fee * 1.03 + 1.0 tick slippage
        d57_ticks = fee_t * 1.03 + 1.0
        # Calendar-aware D-57: intraday vs overnight fee * 1.03 + 1.0 tick slippage
        d57_on_ticks = fee_on_t * 1.03 + 1.0
        out[code] = {
            "tick": tick,
            "multiplier": mult,
            "fee_intraday_ticks": fee_t,
            "fee_overnight_ticks": fee_on_t,
            "d57_ticks": d57_ticks,
            "d57_price": d57_ticks * tick,
            "d57_on_ticks": d57_on_ticks,
            "d57_on_price": d57_on_ticks * tick,
            "pure_1t_price": 1.0 * tick,
            "pure_2t_price": 2.0 * tick,
        }
    return out


def compute_river_state_ch(ch: Dict[str, Any], idx: int, side: int) -> str:
    """Strict causal MA120/168/300 river state matching shadow_strategy_ledger & core_v1."""
    if idx < 40:
        return "inside_river_tangle"
    atr = float(ch["atr_eff"][idx]) if np.isfinite(ch["atr_eff"][idx]) and ch["atr_eff"][idx] > 0 else 0.0
    if atr <= 0:
        return "inside_river_tangle"
    m20, m35 = ch["ma"][20][idx], ch["ma"][35][idx]
    m120, m168, m300 = ch["ma"][120][idx], ch["ma"][168][idx], ch["ma"][300][idx]
    if not all(np.isfinite(x) for x in (m20, m35, m120, m168, m300)):
        return "inside_river_tangle"
    m120_3 = ch["ma"][120][idx - 3]
    s120 = side * (float(m120) - float(m120_3)) / atr if (idx >= 3 and np.isfinite(m120_3)) else 0.0
    pro_order = (m120 > m168 > m300) if side > 0 else (m120 < m168 < m300)
    con_order = (m120 < m168 < m300) if side > 0 else (m120 > m168 > m300)
    above_river = (m20 > m120 and m35 > m168) if side > 0 else (m20 < m120 and m35 < m168)
    below_river = (m20 < m120 or m35 < m168) if side > 0 else (m20 > m120 or m35 > m168)
    if pro_order and above_river and s120 >= -0.02:
        return "all_aligned_with_river"
    if con_order and below_river and s120 <= 0.02:
        return "counter_river_headwind"
    return "inside_river_tangle"


def sim_xch3_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    no_clock: bool = False,
) -> Dict[str, Any]:
    """Simulate strict causal X-CH3 (or DX_PureNoClock_XCH3 when no_clock=True)."""
    o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    entry_p = float(c_a[j_entry])
    atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else 1.0
    r_denom = max(float(risk_denom), float(cost_info["tick"]))
    sl_p = float(sl_price)
    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
        at_cur = float(at_a[cur_i]) if np.isfinite(at_a[cur_i]) and at_a[cur_i] > 0 else atr_j
        if (side == 1 and om <= sl_p) or (side == -1 and om >= sl_p):
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if (side == 1 and lm <= sl_p) or (side == -1 and hm >= sl_p):
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break
        fav = (hm - entry_p) if side == 1 else (entry_p - lm)
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i
        bars_held = cur_i - j_entry
        if (not no_clock) and best_fav < 2.0 * r_denom and bars_held >= 48:
            reason = "stagnant_no2r_48"
            break
        if best_fav >= 3.0 * r_denom:
            best_p = (entry_p + best_fav) if side == 1 else (entry_p - best_fav)
            cand_sl = (best_p - 3.0 * at_cur) if side == 1 else (best_p + 3.0 * at_cur)
            new_sl = max(sl_p, cand_sl) if side == 1 else min(sl_p, cand_sl)
            if new_sl != sl_p:
                if be_i is None and ((side == 1 and new_sl >= entry_p) or (side == -1 and new_sl <= entry_p)):
                    be_i = cur_i
                sl_p = new_sl

    gross_pts = side * (final_p - entry_p)
    gross_r = gross_pts / r_denom
    c_2t_r = cost_info["pure_2t_price"] / r_denom
    entry_day = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    exit_day = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    d57_price = cost_info["d57_price"] if entry_day == exit_day else cost_info["d57_on_price"]
    c_d57_r = d57_price / r_denom
    stop_ticks = abs(entry_p - sl_price) / float(cost_info["tick"])
    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "stop_ticks": float(stop_ticks),
        "risk_pts": float(r_denom),
        "entry_p": float(entry_p),
        "stop_pct": float(r_denom / max(entry_p, 1e-9)),
        "one_lot_risk_rmb": float(r_denom * cost_info["multiplier"]),
    }


def quant_summary(vals: Sequence[float]) -> Dict[str, Any]:
    if not vals:
        return {"n": 0, "p15": None, "p25": None, "p50": None, "p75": None, "p85": None, "mean": None}
    arr = np.asarray(vals, dtype=float)
    arr = arr[np.isfinite(arr)]
    if len(arr) == 0:
        return {"n": 0, "p15": None, "p25": None, "p50": None, "p75": None, "p85": None, "mean": None}
    q15, q25, q50, q75, q85 = np.percentile(arr, [15, 25, 50, 75, 85])
    return {
        "n": int(len(arr)),
        "p15": round(float(q15), 3),
        "p25": round(float(q25), 3),
        "p50": round(float(q50), 3),
        "p75": round(float(q75), 3),
        "p85": round(float(q85), 3),
        "mean": round(float(np.mean(arr)), 3),
    }


# =====================================================================
# PART 1A: ZPJ STR-V2-0012 Sample 3-Stage Multi-Definition Analyzer
# =====================================================================
def compute_3stage_metrics_at_bar(
    ch: Dict[str, Any],
    kser: Optional[Dict[str, Any]],
    m6_any: Optional[np.ndarray],
    j: int,
    f: int,
    s: int,
    side: int,
) -> Optional[Dict[str, Any]]:
    """Compute Def_A (ZeroCross), Def_B (PinchValley), Def_C (ImpulseDecomp) + J-point causal indicators."""
    n = len(ch["c"])
    if j < max(s + 10, 40) or j >= n:
        return None
    atr = ch["atr_eff"]
    at_j = float(atr[j])
    if not np.isfinite(at_j) or at_j <= 0:
        return None

    mf, ms = ch["ma"][f], ch["ma"][s]
    m3, m5 = ch["ma"][3], ch["ma"][5]
    c, h, l = ch["c"], ch["h"], ch["l"]

    if not (np.isfinite(mf[j]) and np.isfinite(ms[j])):
        return None
    g_series = side * (mf[: j + 1] - ms[: j + 1])
    g_j = float(g_series[j]) / at_j

    # Def A: ZeroCross lookback up to max(60, 5*s)
    lb_a = max(60, 5 * s)
    t_zero = -1
    for k in range(j - 1, max(0, j - lb_a) - 1, -1):
        if not np.isfinite(g_series[k]) or g_series[k] <= 0.0:
            t_zero = k + 1
            break
    has_defA = (t_zero >= 0) and (t_zero < j) and (g_j > 0.0)

    def_a_open, def_a_close, def_a_ratio = None, None, None
    pk_a = -1
    g_pk_a = None
    if has_defA:
        sub_a = g_series[t_zero : j + 1] / np.maximum(atr[t_zero : j + 1], 1e-9)
        if np.any(np.isfinite(sub_a)):
            rel_pk = int(np.nanargmax(sub_a))
            pk_a = t_zero + rel_pk
            g_pk_a = float(sub_a[rel_pk])
            if pk_a < j:
                def_a_open = int(pk_a - t_zero + 1)
                def_a_close = int(j - pk_a)
                def_a_ratio = round(float(def_a_close) / max(1.0, float(def_a_open)), 3)

    # Def B: PinchValley (supports uncrossed cruising S-waves inside an ongoing trend, scoped to CURRENT wave!)
    # Search back m_max = max(14, int(0.85*f)) bars AFTER any deeper prior wave trough/zero-cross to find pk_b,
    # then look back w_max = max(45, int(3.0*f)) before pk_b to locate its Stage 1 start (zero-cross or pinch valley).
    m_max_b = max(14, int(round(0.85 * f)))
    w_max_b = max(45, int(round(3.0 * f)))
    lb_b = m_max_b + w_max_b
    lo_b = max(s + 2, j - lb_b)
    g_norm_seg = g_series[lo_b : j + 1] / np.maximum(atr[lo_b : j + 1], 1e-9)
    def_b_open, def_b_close, def_b_ratio = None, None, None
    pk_b = -1
    t_val = -1
    g_pk_b = None
    g_val_b = None
    if g_j > 0.0 and len(g_norm_seg) >= 6 and np.all(np.isfinite(g_norm_seg)):
        # Constrain current wave peak to recent [max(lo_b, j - m_max_b) .. j - 1] (and after last <=0 cross if any)
        pk_win_start_abs = max(lo_b + 1, j - m_max_b)
        if has_defA and t_zero > pk_win_start_abs:
            pk_win_start_abs = min(j - 1, t_zero + 1)
        pk_win_start_rel = pk_win_start_abs - lo_b
        sub_pk_cand = g_norm_seg[pk_win_start_rel:-1]
        if len(sub_pk_cand) >= 1:
            pk_rel = pk_win_start_rel + int(np.argmax(sub_pk_cand))
            pk_b = lo_b + pk_rel
            g_pk_b = float(g_norm_seg[pk_rel])
            if pk_rel >= 1 and g_pk_b > max(float(g_norm_seg[-1]), 0.30):
                # Most recent valley (<=0 cross or local trough <= 0.60 * g_pk_b) before pk_b within w_max_b
                min_k_rel = max(0, pk_rel - w_max_b)
                t_val_rel = min_k_rel
                for k_rel in range(pk_rel - 1, min_k_rel - 1, -1):
                    if g_norm_seg[k_rel] <= 0.0:
                        t_val_rel = k_rel + 1
                        break
                    if (
                        min_k_rel < k_rel < pk_rel
                        and g_norm_seg[k_rel] <= g_norm_seg[k_rel - 1]
                        and g_norm_seg[k_rel] <= g_norm_seg[k_rel + 1]
                        and g_norm_seg[k_rel] <= 0.60 * g_pk_b
                    ):
                        t_val_rel = k_rel
                        break
                t_val = lo_b + t_val_rel
                g_val_b = float(g_norm_seg[t_val_rel])
                if pk_b > t_val and pk_b < j:
                    def_b_open = int(pk_b - t_val + 1)
                    def_b_close = int(j - pk_b)
                    def_b_ratio = round(float(def_b_close) / max(1.0, float(def_b_open)), 3)

    # Def C: Price/MA slope impulse run & arithmetic decomposition dMA_f = (C_j - C_{j-f})/f
    imp_new = side * (float(c[j]) - float(c[j - 1])) / (float(f) * at_j)
    imp_drop = side * (float(c[j - 1]) - float(c[j - f])) / (float(f) * at_j) if j >= f else 0.0
    vf_j = side * (float(mf[j]) - float(mf[j - 1])) / at_j
    vf_prev = side * (float(mf[j - 1]) - float(mf[j - 2])) / at_j
    vs_lag = max(1, f // 3)
    vs_j = side * (float(ms[j]) - float(ms[j - vs_lag])) / (float(vs_lag) * at_j)
    pure_window_drop = bool((vf_j > 0.0) and (imp_new <= 0.0))

    # Active boundary reference (Def_B if available else Def_A)
    ref_t0 = t_val if t_val >= 0 else (t_zero if t_zero >= 0 else max(0, j - 2 * f))
    ref_t0 = max(0, min(ref_t0, j - 1))
    ref_pk = pk_b if (ref_t0 < pk_b < j) else (pk_a if (ref_t0 < pk_a < j) else max(ref_t0, j - 1))
    ref_pk = max(ref_t0, min(ref_pk, j))
    g_pk_use = g_pk_b if g_pk_b is not None else (g_pk_a if g_pk_a is not None else max(g_j, 0.01))
    g_ret_ratio = g_j / max(float(g_pk_use), 1e-6)

    # Price pullback depth from Stage 1/2 peak to pullback trough up to J
    if side == 1:
        p_ext = float(np.max(h[ref_t0 : j + 1]))
        p_pb_min = float(np.min(l[ref_pk : j + 1]))
        pb_depth_atr = (p_ext - p_pb_min) / at_j
        pb_close_atr = (p_ext - float(c[j])) / at_j
    else:
        p_ext = float(np.min(l[ref_t0 : j + 1]))
        p_pb_max = float(np.max(h[ref_pk : j + 1]))
        pb_depth_atr = (p_pb_max - p_ext) / at_j
        pb_close_atr = (float(c[j]) - p_ext) / at_j

    dg_j = (g_series[j] - g_series[j - 1]) / at_j if np.isfinite(g_series[j - 1]) else 0.0
    m3_turn = bool(np.isfinite(m3[j]) and np.isfinite(m3[j - 1]) and (side * (m3[j] - m3[j - 1]) > 0.0))
    m5_turn = bool(np.isfinite(m5[j]) and np.isfinite(m5[j - 1]) and (side * (m5[j] - m5[j - 1]) > 0.0))
    c_above_mf = bool(side * (float(c[j]) - float(mf[j])) > 0.0)
    c_above_ms = bool(side * (float(c[j]) - float(ms[j])) > 0.0)
    c_dir = bool(side * (float(c[j]) - float(ch["o"][j])) > 0.0)
    has_m6 = bool(m6_any[j]) if m6_any is not None else False

    # Def C Stage 1 length: consecutive bars ending near ref_pk with vf > 0 (or price making trend progress)
    def_c_open = 0
    for k in range(ref_pk, max(1, ref_pk - lb_b), -1):
        if np.isfinite(mf[k]) and np.isfinite(mf[k - 1]) and side * (float(mf[k]) - float(mf[k - 1])) > 0.0:
            def_c_open += 1
        else:
            break
    def_c_close = int(j - ref_pk) if ref_pk < j else 0

    return {
        "has_defA": has_defA,
        "has_defB": def_b_open is not None,
        "def_a_open": def_a_open,
        "def_a_close": def_a_close,
        "def_a_ratio": def_a_ratio,
        "def_b_open": def_b_open,
        "def_b_close": def_b_close,
        "def_b_ratio": def_b_ratio,
        "def_c_open": def_c_open if def_c_open > 0 else None,
        "def_c_close": def_c_close if def_c_open > 0 else None,
        "g_pk_atr": round(float(g_pk_use), 3),
        "g_j_atr": round(float(g_j), 3),
        "g_ret_ratio": round(float(g_ret_ratio), 3),
        "pb_depth_atr": round(float(pb_depth_atr), 3),
        "pb_close_atr": round(float(pb_close_atr), 3),
        "vs_j_atr": round(float(vs_j), 4),
        "vf_j_atr": round(float(vf_j), 4),
        "dg_j_atr": round(float(dg_j), 4),
        "imp_new": round(float(imp_new), 4),
        "imp_drop": round(float(imp_drop), 4),
        "pure_window_drop": pure_window_drop,
        "dg_pos": bool(dg_j > 0.0),
        "vf_pos": bool(vf_j > 0.0),
        "m3_turn": m3_turn,
        "m5_turn": m5_turn,
        "c_above_mf": c_above_mf,
        "c_above_ms": c_above_ms,
        "c_dir": c_dir,
        "has_m6": has_m6,
    }


def analyze_zpj_0012_samples_3stage() -> Dict[str, Any]:
    """Read-only measurement of all active STR-V2-0012 human samples across the 3 definitions."""
    import data_adapter
    files = sorted(SAMPLES_0012_DIR.glob("S-*.json"))
    pair_rows: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    total_active = 0
    loaded_with_ds = 0
    ds_cache: Dict[str, Any] = {}

    for fp in files:
        doc = json.loads(fp.read_text(encoding="utf-8"))
        if doc.get("deleted"):
            continue
        total_active += 1
        sid = str(doc.get("id", fp.stem))
        side = 1 if doc.get("direction") == "long" else (-1 if doc.get("direction") == "short" else 0)
        jt = doc.get("main_judgment_time")
        if side == 0 or not jt:
            continue

        # Load dataset snapshot or curated bars via data_adapter / source_paths
        ds_id = str(doc.get("dataset_id") or "")
        ds_path = SAMPLES_0012_DIR.parent / "datasets" / f"{ds_id}.json" if ds_id else None
        bars = None
        if ds_path and ds_path.is_file():
            if ds_id not in ds_cache:
                ds_cache[ds_id] = json.loads(ds_path.read_text(encoding="utf-8")).get("bars", [])
            bars = ds_cache[ds_id]
        else:
            cid = str(doc.get("contract_id") or "")
            tf = str(doc.get("timeframe") or "")
            sym = cid.replace("tianqin:", "").replace("mt4:", "")
            if sym and tf:
                k = f"{cid}_{tf}"
                if k not in ds_cache:
                    b_loaded = core.load_bars(sym, tf)
                    if not b_loaded:
                        try:
                            b_loaded = data_adapter.bars(ROOT, sym, tf, limit=50000, contract_id=cid, copy_result=False).get("bars", [])
                        except Exception:
                            b_loaded = []
                    if not b_loaded and doc.get("source_paths"):
                        sp0 = Path(str(doc["source_paths"][0]))
                        if sp0.is_file():
                            try:
                                b_loaded = data_adapter._read_file(sp0)
                            except Exception:
                                b_loaded = []
                    ds_cache[k] = b_loaded
                bars = ds_cache[k]
        if not bars or len(bars) < 65:
            continue

        j_idx = next((i for i, b in enumerate(bars) if int(b["time"]) == int(jt)), -1)
        if j_idx < 40:
            continue
        loaded_with_ds += 1

        ch = prepare_chart_arrays(bars[: min(len(bars), j_idx + 15)])
        drawn_mas = set()
        for seg in (doc.get("ma_segments") or []):
            if isinstance(seg, dict) and seg.get("period"):
                drawn_mas.add(int(seg["period"]))
        for p in (doc.get("focus_ma_periods") or []):
            drawn_mas.add(int(p))

        # Determine which carrier pair(s) from PAIRS_3STAGE match drawn lines (or best shallowest g>0 pair)
        matched_pairs = [p for p in PAIRS_3STAGE if p[0] in drawn_mas and p[1] in drawn_mas]
        if not matched_pairs:
            # Fallback: pick drawn slow MA matching pair or shallowest g>0 pair at j_idx
            for p in PAIRS_3STAGE:
                if p[1] in drawn_mas or p[0] in drawn_mas:
                    matched_pairs.append(p)
                    break
        if not matched_pairs:
            for p in PAIRS_3STAGE:
                if j_idx >= p[1] + 5 and np.isfinite(ch["ma"][p[0]][j_idx]) and np.isfinite(ch["ma"][p[1]][j_idx]):
                    if side * (ch["ma"][p[0]][j_idx] - ch["ma"][p[1]][j_idx]) > 0:
                        matched_pairs.append(p)
                        break

        for p in matched_pairs:
            res = compute_3stage_metrics_at_bar(ch, None, None, j_idx, p[0], p[1], side)
            if res is not None:
                res["sample_id"] = f"STR-V2-0012/{sid}"
                res["tf"] = str(doc.get("timeframe") or "")
                pair_rows[f"{p[0]}/{p[1]}"].append(res)

    summary_by_pair: Dict[str, Any] = {}
    for p_str in [f"{f}/{s}" for f, s in PAIRS_3STAGE]:
        rows = pair_rows.get(p_str, [])
        n_r = len(rows)
        summary_by_pair[p_str] = {
            "n_samples": n_r,
            "defA_recall": round(sum(1 for r in rows if r["has_defA"] and r["def_a_open"] is not None) / max(1, n_r), 3),
            "defB_recall": round(sum(1 for r in rows if r["has_defB"] and r["def_b_open"] is not None) / max(1, n_r), 3),
            "defA_open": quant_summary([r["def_a_open"] for r in rows if r["def_a_open"] is not None]),
            "defA_close": quant_summary([r["def_a_close"] for r in rows if r["def_a_close"] is not None]),
            "defA_ratio": quant_summary([r["def_a_ratio"] for r in rows if r["def_a_ratio"] is not None]),
            "defB_open": quant_summary([r["def_b_open"] for r in rows if r["def_b_open"] is not None]),
            "defB_close": quant_summary([r["def_b_close"] for r in rows if r["def_b_close"] is not None]),
            "defB_ratio": quant_summary([r["def_b_ratio"] for r in rows if r["def_b_ratio"] is not None]),
            "defC_open": quant_summary([r["def_c_open"] for r in rows if r["def_c_open"] is not None]),
            "g_pk_atr": quant_summary([r["g_pk_atr"] for r in rows]),
            "g_ret_ratio": quant_summary([r["g_ret_ratio"] for r in rows]),
            "pb_depth_atr": quant_summary([r["pb_depth_atr"] for r in rows]),
            "pct_pure_window_drop": round(sum(1 for r in rows if r["pure_window_drop"]) / max(1, n_r), 3),
            "pct_m3_turn": round(sum(1 for r in rows if r["m3_turn"]) / max(1, n_r), 3),
            "pct_c_dir": round(sum(1 for r in rows if r["c_dir"]) / max(1, n_r), 3),
        }

    return {
        "total_active_0012": total_active,
        "loaded_with_dataset": loaded_with_ds,
        "by_pair": summary_by_pair,
    }


# =====================================================================
# PART 2: Deterministic Multi-MA Entry Scanners & Strategy Wrappers
# =====================================================================
def scan_m1_fan_expand_onset(
    ch: Dict[str, Any],
    tf: str,
    sym: str,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    small_stop_14t: bool = True,
) -> List[Dict[str, Any]]:
    """
    Deterministic live realization #1 of the Multi-MA Drift Field (`Gated_Random` carrier):
      `M1_FanExpand_Onset` (多均线扇形展开首根顺势 K).
    Strictly uses completed bar <= j (zero lookahead):
      - All 4 fan MAs ordered (`MA5 > MA10 > MA20 > MA35` for long, mirror short);
      - Slopes advancing (`MA10, MA20, MA35` over 3/3/5 bars > 0 in `side` direction);
      - Fan widening right now (`dg(10,20) > 0` and `dg(20,35) > 0`), transitioning into this
        state (`j-1` did NOT already satisfy both full fan order & dual widening);
      - Not counter-river headwind (`MA120/168/300`);
      - With-trend close candle (`side*(C-O) > 0`, `side*(C-MA5) > 0`, `0 < side*(C-MA20)/ATR <= 2.20`);
      - Cooldown 6 bars per `(sym, tf, side)`, small-TF stop >= 14 tick.
    """
    n = len(ch["c"])
    c, o, h, l, atr = ch["c"], ch["o"], ch["h"], ch["l"], ch["atr_eff"]
    m5, m10, m20, m35 = ch["ma"][5], ch["ma"][10], ch["ma"][20], ch["ma"][35]
    tick = float(cost_info["tick"])
    is_small = tf in SMALL_STOP14_TFS
    out: List[Dict[str, Any]] = []

    for side in (1, -1):
        last_j = -999
        prev_cond_ok = False
        for j in range(65, n - 1):
            if not (np.isfinite(atr[j]) and atr[j] > 0):
                prev_cond_ok = False
                continue
            vals = (m5[j], m10[j], m20[j], m35[j], m10[j - 3], m20[j - 3], m35[j - 5], m10[j - 1], m20[j - 1], m35[j - 1])
            if not all(np.isfinite(v) for v in vals):
                prev_cond_ok = False
                continue
            order_ok = (m5[j] > m10[j] > m20[j] > m35[j]) if side == 1 else (m5[j] < m10[j] < m20[j] < m35[j])
            slp_ok = (
                side * (m10[j] - m10[j - 3]) > 0.0
                and side * (m20[j] - m20[j - 3]) > 0.0
                and side * (m35[j] - m35[j - 5]) > 0.0
            )
            dg10_20 = side * ((m10[j] - m20[j]) - (m10[j - 1] - m20[j - 1]))
            dg20_35 = side * ((m20[j] - m35[j]) - (m20[j - 1] - m35[j - 1]))
            exp_ok = bool(order_ok and slp_ok and dg10_20 > 0.0 and dg20_35 > 0.0)
            is_onset = exp_ok and (not prev_cond_ok)
            prev_cond_ok = exp_ok
            if not is_onset or (j - last_j < 6):
                continue

            at_j = float(atr[j])
            cm, om = float(c[j]), float(o[j])
            if side * (cm - om) <= 0.0 or side * (cm - float(m5[j])) <= 0.0:
                continue
            dist20 = side * (cm - float(m20[j])) / at_j
            if not (0.0 < dist20 <= 2.20):
                continue
            if compute_river_state_ch(ch, j, side) == "counter_river_headwind":
                continue

            if side == 1:
                sl_p = min(float(l[j]), float(l[j - 1]), float(m10[j])) - tick
                stop_dist = max(cm - sl_p, tick)
            else:
                sl_p = max(float(h[j]), float(h[j - 1]), float(m10[j])) + tick
                stop_dist = max(sl_p - cm, tick)

            if small_stop_14t and is_small and (stop_dist / tick) + 1e-9 < 14.0:
                continue

            risk = max(stop_dist, 0.5 * at_j)
            last_j = j
            ex = sim_xch3_causal(ch, j, n - 1, side, sl_p, risk, cost_info, times_c, no_clock=False)
            out.append({
                "sym": sym,
                "symbol": sym,
                "tf": tf,
                "micro_tf": tf,
                "pair": f"M1_Fan:{tf}",
                "side": side,
                "j": int(j),
                "entry_close_ts": int(times_c[j]),
                **ex,
            })
    return out


def scan_m2_channel_pullback_turn(
    ch: Dict[str, Any],
    tf: str,
    sym: str,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    small_stop_14t: bool = True,
) -> List[Dict[str, Any]]:
    """
    Deterministic live realization #2 of the Multi-MA Drift Field:
      `M2_ChannelPullback_Turn` (多均线轨道回踩拐头首根顺势 K).
    """
    n = len(ch["c"])
    c, o, h, l, atr = ch["c"], ch["o"], ch["h"], ch["l"], ch["atr_eff"]
    m3, m5, m10, m20, m35, m60 = ch["ma"][3], ch["ma"][5], ch["ma"][10], ch["ma"][20], ch["ma"][35], ch["ma"][60]
    tick = float(cost_info["tick"])
    is_small = tf in SMALL_STOP14_TFS
    out: List[Dict[str, Any]] = []

    g20_35 = m20 - m35
    cross20_35 = np.zeros(n, dtype=int)
    for k in range(1, n):
        if np.isfinite(g20_35[k]) and np.isfinite(g20_35[k - 1]):
            if g20_35[k] * g20_35[k - 1] <= 0 and (abs(g20_35[k]) > 1e-9 or abs(g20_35[k - 1]) > 1e-9):
                cross20_35[k] = 1
    cross_pref = np.cumsum(cross20_35)

    for side in (1, -1):
        last_j = -999
        for j in range(65, n - 1):
            if j - last_j < 6:
                continue
            if not (np.isfinite(atr[j]) and atr[j] > 0):
                continue
            at_j = float(atr[j])
            vals = (m3[j], m3[j - 1], m5[j], m10[j], m20[j], m35[j], m35[j - 5], m60[j], m60[j - 5])
            if not all(np.isfinite(v) for v in vals):
                continue

            # Trend channel background
            bg_ord = (m20[j] > m35[j] > m60[j]) if side == 1 else (m20[j] < m35[j] < m60[j])
            slp35 = side * (float(m35[j]) - float(m35[j - 5])) / at_j
            slp60 = side * (float(m60[j]) - float(m60[j - 5])) / at_j
            if not (bg_ord and slp35 >= 0.08 and slp60 >= -0.03):
                continue
            if (cross_pref[j] - cross_pref[max(0, j - 15)]) > 1:
                continue
            if compute_river_state_ch(ch, j, side) == "counter_river_headwind":
                continue

            # Pullback touch within [j-4..j] without closing beyond MA35
            touched = False
            held_35 = True
            for k in range(j - 4, j + 1):
                ext_k = float(l[k]) if side == 1 else float(h[k])
                if side * (ext_k - float(m10[k])) <= 0.15 * at_j:
                    touched = True
                if side * (float(c[k]) - float(m35[k])) < -0.10 * at_j:
                    held_35 = False
                    break
            if not (touched and held_35):
                continue

            # Causal MA3 turn + with-trend candle
            if side * (float(m3[j]) - float(m3[j - 1])) <= 0.0:
                continue
            cm, om = float(c[j]), float(o[j])
            if side * (cm - om) <= 0.0 or side * (cm - float(m5[j])) <= 0.0:
                continue
            dist20 = side * (cm - float(m20[j])) / at_j
            if not (0.0 <= dist20 <= 2.00):
                continue

            if side == 1:
                sl_p = float(np.min(l[j - 2 : j + 1])) - tick
                stop_dist = max(cm - sl_p, tick)
            else:
                sl_p = float(np.max(h[j - 2 : j + 1])) + tick
                stop_dist = max(sl_p - cm, tick)

            if small_stop_14t and is_small and (stop_dist / tick) + 1e-9 < 14.0:
                continue

            risk = max(stop_dist, 0.5 * at_j)
            last_j = j
            ex = sim_xch3_causal(ch, j, n - 1, side, sl_p, risk, cost_info, times_c, no_clock=False)
            out.append({
                "sym": sym,
                "symbol": sym,
                "tf": tf,
                "micro_tf": tf,
                "pair": f"M2_Chan:{tf}",
                "side": side,
                "j": int(j),
                "entry_close_ts": int(times_c[j]),
                **ex,
            })
    return out


# =====================================================================
# Per-Symbol Worker (Part 1B Market 3-Stage + Part 2 Strategy Collection)
# =====================================================================
def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    sec = core.get_symbol_sector(sym)
    name = core.NAME_MAP.get(sym, root)

    # Load all native TFs cleanly cut at CUTOFF_TS
    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_times_c: Dict[str, np.ndarray] = {}

    for tf in NATIVE_TFS:
        raw = core.load_bars(sym, tf)
        off = TF_CLOSE_OFFSET[tf]
        bars = [b for b in raw if int(b["time"]) + off <= CUTOFF_TS]
        if len(bars) < 80:
            continue
        tf_bars[tf] = bars
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        tf_prep[tf] = prep
        ch = prepare_chart_arrays(bars)
        # Attach MA120/168/300 from prep into ch["ma"] cleanly
        for p_l in (120, 168, 300):
            arr = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
            ch["ma"][p_l] = arr
        tf_ch[tf] = ch
        tf_times_c[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)

    part1_records: List[Dict[str, Any]] = []
    # Strategy trade lists keyed by strategy name
    strat_cands: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    # Gated random pools for 30m~1d matched random
    gated_random_slots: Dict[Tuple[str, int, str, str], List[int]] = defaultdict(list)
    tf_spans: Dict[str, Tuple[int, int]] = {}

    # 1. Process single-TF studies & strategies
    for tf, bars in tf_bars.items():
        ch = tf_ch[tf]
        prep = tf_prep[tf]
        times_c = tf_times_c[tf]
        n = len(bars)
        tf_spans[tf] = (int(times_c[min(65, n - 1)]), int(times_c[-1]))

        kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        m6_memo: Dict[Tuple[int, int], bool] = {}

        def get_m6(side_v: int, j_idx: int) -> bool:
            if j_idx < 35 or j_idx >= n:
                return False
            key = (side_v, int(j_idx))
            val = m6_memo.get(key)
            if val is None:
                s_ok = bool(check_m6_single_entry_k(kser, j_idx, side_v, return_features_on_fail=False)["passed"])
                val = s_ok or bool(check_m6_multi_entry_k(kser, j_idx, side_v, box_len=4, return_features_on_fail=False)["passed"])
                m6_memo[key] = val
            return val

        # ---- PART 1B: 3-Stage study across all 6 pairs on PART1_TFS ----
        if tf in PART1_TFS:
            o_a, h_a, l_a, c_a, atr_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
            m3_a, m5_a = ch["ma"][3], ch["ma"][5]
            j_min_p1 = max(125, 20)
            for (f_p, s_p) in PAIRS_3STAGE:
                mf_a, ms_a = ch["ma"][f_p], ch["ma"][s_p]
                thr_pk = 0.65 * math.sqrt(float(s_p) / 10.0)
                vs_lag = max(1, f_p // 3)
                j_lo = max(125, s_p + 20)
                if j_lo >= n - 38:
                    continue
                for side in (1, -1):
                    g_norm_all = (side * (mf_a - ms_a)) / np.maximum(atr_a, 1e-9)
                    ms_shift = np.roll(ms_a, vs_lag)
                    vs_pos_all = (side * (ms_a - ms_shift)) > 0.0
                    dg_pos_all = (g_norm_all - np.roll(g_norm_all, 1)) > 0.0
                    m3_shift = np.roll(m3_a, 1)
                    m3_turn_all = ((side * (m3_a - m3_shift)) > 0.0) & ((side * (c_a - o_a)) > 0.0)
                    cand_mask = np.isfinite(atr_a) & (atr_a > 0.0) & (g_norm_all >= 0.02) & vs_pos_all & (dg_pos_all | m3_turn_all)
                    cand_js = [int(x) for x in np.where(cand_mask[j_lo : n - 38])[0] + j_lo]
                    last_p1_j = -999
                    for j in cand_js:
                        if j - last_p1_j < max(s_p, 10):
                            continue
                        at_j = float(atr_a[j])
                        g_j = float(g_norm_all[j])
                        lb_chk = max(35, int(round(2.5 * s_p)))
                        lo_c = max(0, j - lb_chk)
                        g_seg = g_norm_all[lo_c:j]
                        if len(g_seg) < 3 or not np.any(np.isfinite(g_seg)):
                            continue
                        pk_v = float(np.nanmax(g_seg))
                        if pk_v < thr_pk or g_j > 0.85 * pk_v:
                            continue

                        st_res = compute_3stage_metrics_at_bar(ch, kser, None, j, f_p, s_p, side)
                        if st_res is None:
                            continue
                        last_p1_j = j

                        # Ex-post Stage 3 outcome over [j+1 .. j+36] using neutral 1.5*ATR risk stop vs +2.0R target
                        ep = float(c_a[j])
                        r_atr = 1.5 * at_j
                        sl_3 = ep - side * r_atr
                        tp_3 = ep + side * 2.0 * r_atr
                        outcome = "Chop"
                        bars_to_reexpand = None
                        all_above_ms_5 = True
                        cnt_above_mf_5 = 0
                        m3_above_m5_j2_5 = True
                        first_cross_ms_bar = None
                        for t in range(1, 37):
                            idx_t = j + t
                            om, hm, lm, cm = float(o_a[idx_t]), float(h_a[idx_t]), float(l_a[idx_t]), float(c_a[idx_t])
                            if t <= 5:
                                if side * (cm - float(ms_a[idx_t])) < 0.0:
                                    all_above_ms_5 = False
                                    if first_cross_ms_bar is None:
                                        first_cross_ms_bar = t
                                if side * (cm - float(mf_a[idx_t])) > 0.0:
                                    cnt_above_mf_5 += 1
                                if t >= 2 and np.isfinite(m3_a[idx_t]) and np.isfinite(m5_a[idx_t]):
                                    if side * (m3_a[idx_t] - m5_a[idx_t]) <= 0.0:
                                        m3_above_m5_j2_5 = False
                                if bars_to_reexpand is None and np.isfinite(mf_a[idx_t]) and np.isfinite(ms_a[idx_t]):
                                    g_t = side * (mf_a[idx_t] - ms_a[idx_t])
                                    g_tm1 = side * (mf_a[idx_t - 1] - ms_a[idx_t - 1])
                                    if g_t > g_tm1:
                                        bars_to_reexpand = t
                            if outcome == "Chop":
                                if (side == 1 and lm <= sl_3) or (side == -1 and hm >= sl_3):
                                    outcome = "Fail"
                                elif (side == 1 and hm >= tp_3) or (side == -1 and lm <= tp_3):
                                    outcome = "Cont"

                        dc_j3 = side * (float(c_a[j + 3]) - ep) / at_j
                        dc_j5 = side * (float(c_a[j + 5]) - ep) / at_j

                        # Compare holding XCH3 vs early abort if J+5 fails to detach (dc_j5 <= 0.10 & not dg_reexpand)
                        sim_hold = sim_xch3_causal(ch, j, n - 1, side, ep - side * max(r_atr, tick), r_atr, cost_info, times_c, no_clock=False)
                        stall_j5 = (dc_j5 <= 0.10) and (bars_to_reexpand is None) and (not all_above_ms_5 or cnt_above_mf_5 < 3)
                        if stall_j5 and sim_hold["exit_idx"] > j + 5:
                            abort_r = (side * (float(c_a[j + 5]) - ep) - cost_info["pure_2t_price"]) / r_atr
                        else:
                            abort_r = sim_hold["net_2t_r"]

                        part1_records.append({
                            "tf": tf,
                            "pair": f"{f_p}/{s_p}",
                            "outcome": outcome,
                            "def_a_open": st_res["def_a_open"],
                            "def_a_close": st_res["def_a_close"],
                            "def_a_ratio": st_res["def_a_ratio"],
                            "def_b_open": st_res["def_b_open"],
                            "def_b_close": st_res["def_b_close"],
                            "def_b_ratio": st_res["def_b_ratio"],
                            "def_c_open": st_res["def_c_open"],
                            "g_pk_atr": st_res["g_pk_atr"],
                            "g_ret_ratio": st_res["g_ret_ratio"],
                            "pb_depth_atr": st_res["pb_depth_atr"],
                            "pure_window_drop": st_res["pure_window_drop"],
                            "imp_new_pos": bool(st_res["imp_new"] > 0),
                            "bars_to_reexpand": bars_to_reexpand,
                            "all_above_ms_5": all_above_ms_5,
                            "cnt_above_mf_5": cnt_above_mf_5,
                            "m3_above_m5_j2_5": m3_above_m5_j2_5,
                            "dc_j3": dc_j3,
                            "dc_j5": dc_j5,
                            "hold_net2t_r": sim_hold["net_2t_r"],
                            "abort_j5_net2t_r": float(abort_r),
                        })

        # ---- PART 2: M1_FanExpand_Onset & M2_ChannelPullback_Turn ----
        if tf in ("10m", "15m", "30m", "60m", "120m", "240m", "1d"):
            m1_sigs = scan_m1_fan_expand_onset(ch, tf, sym, cost_info, times_c, small_stop_14t=True)
            m2_sigs = scan_m2_channel_pullback_turn(ch, tf, sym, cost_info, times_c, small_stop_14t=True)
            strat_cands["M1_FanExpand_10m1d"].extend(m1_sigs)
            if tf in PART2_D61_TFS:
                strat_cands["M1_FanExpand_30m1d"].extend(m1_sigs)
                strat_cands["M2_ChanPB_30m1d"].extend(m2_sigs)
            if tf == "120m":
                strat_cands["M1_FanExpand_120m"].extend(m1_sigs)
            if tf == "10m":
                strat_cands["M1_FanExpand_10m"].extend(m1_sigs)
            if tf in ("10m", "15m", "30m"):
                strat_cands["M2_ChanPB_10m30m"].extend(m2_sigs)

        # ---- PART 2: P-G120 & P-G10m (exact shadow_strategy_ledger scan) ----
        if tf in ("120m", "10m"):
            sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, name, sec, tick, min_sig_idx=65)
            for sg in sg_sigs:
                if sg.get("river_state") == "counter_river_headwind":
                    continue
                j_e = int(sg["entry_idx"])
                if j_e >= n - 1:
                    continue
                if tf == "10m" and (float(sg["risk"]) / tick + 1e-9 < 14.0):
                    continue
                ex = sim_xch3_causal(ch, j_e, n - 1, int(sg["side"]), float(sg["sl_p"]), float(sg["risk"]), cost_info, times_c, no_clock=False)
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Single:{tf}", "side": int(sg["side"]), "j": j_e, "entry_close_ts": int(times_c[j_e]), **ex}
                strat_cands["Shadow_PG120_XCH3" if tf == "120m" else "Shadow_PG10m_XCH3"].append(rec)

        # ---- PART 2: D-61 S-Trend Strategies (30m~1d) matching Run 115 / Run 122 ----
        if tf in PART2_D61_TFS:
            ser_cut = r115.r87.build_series(bars, ALL_MAS)
            for side in (1, -1):
                scans_5p = {p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f") for p in H25_FIVE_PAIRS}
                e5a_mask = select_shallowest_uncrossed_fires(scans_5p, H25_FIVE_PAIRS)

                # Gated pool (MA20>35 & MA35 moving & same-color bar) for matched random baseline
                m20, m35 = ch["ma"][20], ch["ma"][35]
                g20_pos = (
                    np.isfinite(m20) & np.isfinite(m35) & np.isfinite(np.roll(m35, 1))
                    & ((side * (m20 - m35)) > 0.0) & ((side * (m35 - np.roll(m35, 1))) > 0.0)
                    & ((side * (ch["c"] - ch["o"])) > 0.0)
                )
                gated_random_slots[(tf, side, "20/35", "all")].extend(
                    int(x) for x in (np.where(g20_pos[65 : n - 1])[0] + 65)
                )

                # E5b_H25_WithM6 (lazy M6 check ONLY on e5a_mask bars!)
                act_exit = -1
                e5a_js = [int(x) for x in (np.where(e5a_mask[65 : n - 1])[0] + 65)]
                for j_c in e5a_js:
                    if j_c <= act_exit or not (get_m6(side, j_c) or get_m6(side, j_c - 1)):
                        continue
                    fp = next((p for p in H25_FIVE_PAIRS if scans_5p[p]["fire"][j_c]), H25_FIVE_PAIRS[0])
                    pk_i = int(scans_5p[fp]["pk_idx"][j_c])
                    st = compute_h25_cluster_stop(ch, fp[0], fp[1], side, pk_i if pk_i >= 0 else max(0, j_c - 5), j_c)
                    sl_p = float(st["sl_box_price"])
                    atr_j = max(float(ch["atr_eff"][j_c]), 1e-9)
                    risk = max(abs(float(ch["c"][j_c]) - sl_p), 0.5 * atr_j, tick)
                    ex = sim_xch3_causal(ch, j_c, n - 1, side, sl_p, risk, cost_info, times_c, no_clock=False)
                    act_exit = ex["exit_idx"]
                    strat_cands["S_E5b_H25_M6_30m1d"].append({
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{fp[0]}/{fp[1]}",
                        "side": side, "j": int(j_c), "entry_close_ts": int(times_c[j_c]), **ex,
                    })

                # E1_SoftScore & E2_V2_Main (30m~1d) on FIXED3_PAIRS (exact D-61 Run 115 definitions)
                pvs = {p: r115.r87.PairView(ser_cut, p[0], p[1], side) for p in FIXED3_PAIRS}
                scans_f3 = {p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="fixed") for p in FIXED3_PAIRS}
                any_pos_g = np.zeros(n, dtype=bool)
                for fp in FIXED3_PAIRS:
                    any_pos_g |= (pvs[fp].g > 0.0)
                pos_g_js = [int(x) for x in (np.where(any_pos_g[65 : n - 1])[0] + 65)]
                e1_list: List[Tuple[int, Tuple[int, int], int, int, int]] = []
                e2_list: List[Tuple[int, Tuple[int, int], int, int, int]] = []
                for j_c in pos_g_js:
                    for fp in FIXED3_PAIRS:
                        pv = pvs[fp]
                        if float(pv.g[j_c]) <= 0.0:
                            continue
                        ev_int, _ = check_s_trend_signal(ser_cut, pv, j_c, fp[0], fp[1], side, mode="either", ruler="intrinsic")
                        if ev_int is not None:
                            e2_list.append((j_c, fp, int(ev_int["tc"]), int(ev_int["t_peak"]), int(ev_int["t_trough"])))
                            break
                    for fp in FIXED3_PAIRS:
                        pv = pvs[fp]
                        if float(pv.g[j_c]) <= 0.0 or float(pv.vs[j_c]) <= 0.0:
                            continue
                        sc_res, _ = score_s_trend_signal(ser_cut, pv, j_c, fp[0], fp[1], side)
                        if sc_res is not None and sc_res["morph_score"] >= 0.55 and sc_res["entry_score"] >= 0.50:
                            sc_f3 = scans_f3[fp]
                            tc_s1 = int(sc_f3["tc_idx"][j_c]) if int(sc_f3["tc_idx"][j_c]) >= 0 else max(0, j_c - 12)
                            pk_s1 = int(sc_f3["pk_idx"][j_c]) if int(sc_f3["pk_idx"][j_c]) > tc_s1 else max(tc_s1 + 1, j_c - 5)
                            tr_s1 = int(sc_f3["tr_idx"][j_c]) if int(sc_f3["tr_idx"][j_c]) >= pk_s1 else j_c
                            e1_list.append((j_c, fp, tc_s1, pk_s1, tr_s1))
                            break

                for v_tag, c_lst in (("S_E1", e1_list), ("S_E2", e2_list)):
                    act_ex = -1
                    for (j_c, fp, tc_i, pk_i, tr_i) in c_lst:
                        if j_c <= act_ex:
                            continue
                        st = compute_h25_cluster_stop(ch, fp[0], fp[1], side, pk_i, j_c)
                        sl_p = float(st["sl_box_price"])
                        atr_j = max(float(ch["atr_eff"][j_c]), 1e-9)
                        risk = max(abs(float(ch["c"][j_c]) - sl_p), 0.5 * atr_j, tick)
                        ex = sim_xch3_causal(ch, j_c, n - 1, side, sl_p, risk, cost_info, times_c, no_clock=False)
                        act_ex = ex["exit_idx"]
                        rec_base = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{fp[0]}/{fp[1]}", "side": side, "j": int(j_c), "entry_close_ts": int(times_c[j_c]), **ex}
                        if v_tag == "S_E1":
                            strat_cands["S_E1_SoftScore_30m1d"].append(rec_base)
                            if tf == "120m":
                                strat_cands["S_E1_Single120m"].append(rec_base)
                        else:
                            bg_r = score_s_background(ser_cut, j_c, fp[0], fp[1], side, tc_i, pk_i, tr_i, atr_arr=pvs[fp].A)
                            rel_r = evaluate_fan_relay(ser_cut, j_c, fp[0], fp[1], side, tc=tc_i, t_peak=pk_i, bg_info=bg_r, atr_arr=pvs[fp].A, post_horizon=16)
                            strat_cands["S_E2_All_30m1d"].append(rec_base)
                            if int(bg_r.get("layers", 1)) >= 2 and not bool(rel_r.get("tail_warning")):
                                strat_cands["S_E2_2L3L_30m1d"].append(rec_base)

        # ---- PART 2: Run 121 B1 Intraday (`3m~30m`, stop>=14t, both XCH3 & DX_PureNoClock) ----
        if tf in ("3m", "5m", "10m", "15m", "30m"):
            er15 = r116_p1.compute_er15(ch["c"])
            for side in (1, -1):
                scans, masks = r118.build_unified_masks(ch, er15, side, min_j=38)
                u2_cand_mask = masks["e2_all"] | masks["shallow"]
                u2_js = [int(x) for x in (np.where(u2_cand_mask[65 : n - 1])[0] + 65)]
                act_ex_dx = -1
                act_ex_x0 = -1
                for j_c in u2_js:
                    g = r121.gate_b0_b3("B1_FixOppK_MA35", j_c, side, ch, scans, masks, get_m6(side, j_c), tick, is_small=True)
                    if g is None:
                        continue
                    fp, _w, sl_box, risk, stop_dist = g
                    if (stop_dist / tick) + 1e-9 < 14.0:
                        continue
                    if j_c > act_ex_dx:
                        ex_dx = sim_xch3_causal(ch, j_c, n - 1, side, sl_box, risk, cost_info, times_c, no_clock=True)
                        act_ex_dx = ex_dx["exit_idx"]
                        rec_dx = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{fp[0]}/{fp[1]}", "side": side, "j": int(j_c), "entry_close_ts": int(times_c[j_c]), **ex_dx}
                        strat_cands["S_Run121_B1_3m30m_DX"].append(rec_dx)
                        if tf in ("10m", "15m", "30m"):
                            strat_cands["S_Run121_B1_10m30m_DX"].append(rec_dx)
                    if j_c > act_ex_x0:
                        ex_x0 = sim_xch3_causal(ch, j_c, n - 1, side, sl_box, risk, cost_info, times_c, no_clock=False)
                        act_ex_x0 = ex_x0["exit_idx"]
                        rec_x0 = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"{fp[0]}/{fp[1]}", "side": side, "j": int(j_c), "entry_close_ts": int(times_c[j_c]), **ex_x0}
                        if tf in ("10m", "15m", "30m"):
                            strat_cands["S_Run121_B1_10m30m_XCH3"].append(rec_x0)

    # 2. Active Run 48 (`X-0`) & Shadow Run 48 (`X-CH3`) across LIVE_5_FRACTAL_PAIRS
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        if mtf not in tf_bars or utf not in tf_bars:
            continue
        ds_M, ds_m = tf_bars[mtf], tf_bars[utf]
        pm = tf_prep[utf]
        ch_m, tc_m = tf_ch[utf], tf_times_c[utf]
        exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
        pM_exec = core.prepare_series(exec_M)
        sigs_48, _ = core.generate_d3_minimal_combo_signals(pM_exec, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
        for sg in sigs_48:
            rv = core.compute_macro_river_state(pM_exec, sg["T_closed"], sg["side"])
            if rv.get("river_state") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= len(ds_m) - 1:
                continue
            stop_ticks = float(sg["risk"]) / tick
            if utf in ("30m", "15m", "10m", "5m") and stop_ticks + 1e-9 < 14.0:
                continue
            # X-0 via core.simulate_exit_x2
            r_x0 = core.simulate_exit_x2(sg, pm, ds_m, hold_bars_max=48)
            ex_i0 = int(r_x0["exit_idx"])
            gross_r0 = float(r_x0["ret_r"])
            risk0 = float(sg["risk"])
            entry_p0 = float(sg["entry_p"])
            c_2t0 = cost_info["pure_2t_price"] / risk0
            d_e0 = dt.datetime.fromtimestamp(int(tc_m[j_e]), tz=dt.timezone.utc).date()
            d_x0 = dt.datetime.fromtimestamp(int(tc_m[ex_i0]), tz=dt.timezone.utc).date()
            c_d57_0 = (cost_info["d57_price"] if d_e0 == d_x0 else cost_info["d57_on_price"]) / risk0
            be_i0 = r_x0.get("breakeven_idx")
            strat_cands["Active_Run48_X0"].append({
                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": f"{mtf}->{utf}",
                "side": int(sg["side"]), "j": j_e, "entry_close_ts": int(tc_m[j_e]),
                "exit_idx": ex_i0, "exit_close_ts": int(tc_m[ex_i0]),
                "breakeven_idx": int(be_i0) if be_i0 is not None else None,
                "breakeven_close_ts": int(tc_m[int(be_i0)]) if be_i0 is not None else None,
                "bars_held": ex_i0 - j_e, "exit_reason": r_x0.get("exit_reason", ""),
                "gross_r": gross_r0, "net_2t_r": gross_r0 - c_2t0, "net_d57_r": gross_r0 - c_d57_0,
                "stop_ticks": stop_ticks, "risk_pts": risk0, "entry_p": entry_p0,
                "stop_pct": risk0 / max(entry_p0, 1e-9), "one_lot_risk_rmb": risk0 * cost_info["multiplier"],
            })
            # X-CH3 on exact same Run 48 signal
            ex_ch3 = sim_xch3_causal(ch_m, j_e, len(ds_m) - 1, int(sg["side"]), float(sg["sl_p"]), risk0, cost_info, tc_m, no_clock=False)
            strat_cands["Shadow_Run48_XCH3"].append({
                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": f"{mtf}->{utf}",
                "side": int(sg["side"]), "j": j_e, "entry_close_ts": int(tc_m[j_e]), **ex_ch3,
            })

    # 3. Matched Gated Random (`20` MC draws per symbol matched to 30m~1d slot counts of M1_FanExpand_30m1d)
    rng = np.random.default_rng(abs(hash(root)) % (2**31))
    m1_30_cnt = Counter((t["tf"], t["side"]) for t in strat_cands["M1_FanExpand_30m1d"])
    mc_random_trades_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    N_MC = 20
    for (tf_r, side_r), cnt_r in sorted(m1_30_cnt.items()):
        pool_idxs = gated_random_slots.get((tf_r, side_r, "20/35", "all"), [])
        if not pool_idxs or cnt_r <= 0:
            continue
        ch_r = tf_ch[tf_r]
        tc_r = tf_times_c[tf_r]
        n_r = len(ch_r["c"])
        pick_n = min(cnt_r, len(pool_idxs))
        for s_i in range(N_MC):
            chosen = rng.choice(pool_idxs, size=pick_n, replace=False)
            for j_r in chosen:
                j_r = int(j_r)
                atr_r = max(float(ch_r["atr_eff"][j_r]), 1e-9)
                ep_r = float(ch_r["c"][j_r])
                sl_r = ep_r - side_r * 1.5 * atr_r
                ex_r = sim_xch3_causal(ch_r, j_r, n_r - 1, side_r, sl_r, 1.5 * atr_r, cost_info, tc_r, no_clock=False)
                mc_random_trades_by_seed[s_i].append({
                    "sym": sym, "symbol": sym, "tf": tf_r, "micro_tf": tf_r, "pair": f"GatedRand:{tf_r}",
                    "side": side_r, "j": j_r, "entry_close_ts": int(tc_r[j_r]), **ex_r,
                })

    return {
        "root": root,
        "tf_spans": tf_spans,
        "part1_records": part1_records,
        "strat_cands": dict(strat_cands),
        "mc_random_by_seed": dict(mc_random_trades_by_seed),
    }


# =====================================================================
# Standalone Account Evaluator (D-65 Frozen Specification)
# =====================================================================
def evaluate_standalone_account(
    raw_trades: List[Dict[str, Any]],
    t_start: int,
    t_end: int,
    *,
    rand_mean_r: float = 0.0,
    rand_sd_r: float = 0.0,
    has_matched_rand: bool = False,
) -> Dict[str, Any]:
    """
    Filter per-symbol K=1 (`core.filter_risk_budget_portfolio A0_K1_1R`) on trades within `[t_start, t_end]`
    and compute D-65 standalone simulated account metrics (`1,000,000` RMB, `1R = 0.5% = 5,000` RMB).
    """
    sub = sorted(
        [t for t in raw_trades if t_start <= int(t["entry_close_ts"]) <= t_end],
        key=lambda t: (
            int(t["entry_close_ts"]),
            -TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
            str(t.get("sym") or ""),
            str(t.get("pair") or ""),
            int(t.get("side") or 0),
        ),
    )
    if not sub:
        return {"n_trades": 0}

    # Causal within-strategy K=1 per symbol
    acc, _ = core.filter_risk_budget_portfolio(sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
    n_t = len(acc)
    if n_t == 0:
        return {"n_trades": 0}

    acc_sorted = sorted(acc, key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])))
    span_start = max(t_start, min(int(t["entry_close_ts"]) for t in acc_sorted))
    # For full-history strategies vs fixed-window splits: use t_end - t_start if fixed segment, else data span
    span_yrs = max(0.05, float(t_end - span_start) / (365.25 * 86400.0))

    def _curve_stats(r_key: str) -> Dict[str, Any]:
        cum_r = 0.0
        peak_r = 0.0
        max_dd_r = 0.0
        wins: List[float] = []
        losses: List[float] = []
        vals: List[float] = []
        for t in acc_sorted:
            rv = float(t[r_key])
            vals.append(rv)
            if rv > 0:
                wins.append(rv)
            elif rv < 0:
                losses.append(abs(rv))
            cum_r += rv
            if cum_r > peak_r:
                peak_r = cum_r
            dd_r = peak_r - cum_r
            if dd_r > max_dd_r:
                max_dd_r = dd_r
        ret_pct = cum_r * RISK_PCT_PER_TRADE * 100.0
        dd_pct = max_dd_r * RISK_PCT_PER_TRADE * 100.0
        ann_simple_pct = ret_pct / span_yrs
        cagr_pct = (((1.0 + max(-0.99, ret_pct / 100.0)) ** (1.0 / span_yrs)) - 1.0) * 100.0
        eq_dd15_ann_pct = ann_simple_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_simple_pct
        avg_r = cum_r / n_t
        wr = len(wins) / n_t * 100.0
        avg_win = float(np.mean(wins)) if wins else 0.0
        avg_loss = float(np.mean(losses)) if losses else 1.0
        payoff = avg_win / max(avg_loss, 1e-6)
        pf = sum(wins) / max(sum(losses), 1e-6)
        return {
            "sum_r": round(cum_r, 2),
            "avg_r": round(avg_r, 4),
            "max_dd_r": round(max_dd_r, 2),
            "net_ret_pct": round(ret_pct, 2),
            "ann_ret_pct": round(ann_simple_pct, 2),
            "cagr_pct": round(cagr_pct, 2),
            "max_dd_pct": round(dd_pct, 2),
            "eq15_ann_pct": round(eq_dd15_ann_pct, 2),
            "ret_dd_ratio": round(ret_pct / max(dd_pct, 0.1), 2),
            "win_rate_pct": round(wr, 1),
            "payoff_ratio": round(payoff, 2),
            "profit_factor": round(pf, 2),
            "vals": vals,
        }

    s2t = _curve_stats("net_2t_r")
    sd57 = _curve_stats("net_d57_r")

    # Concurrency & Margin Occupancy over active trades
    events: List[Tuple[int, int, float]] = []
    for t in acc_sorted:
        m_rmb = (ONE_R_RMB / max(float(t["stop_pct"]), 1e-6)) * MARGIN_RATE
        events.append((int(t["entry_close_ts"]), 1, m_rmb))
        events.append((int(t["exit_close_ts"]), -1, -m_rmb))
    events.sort(key=lambda x: (x[0], x[1]))
    cur_pos = 0
    cur_margin = 0.0
    peak_pos = 0
    peak_margin = 0.0
    tw_pos = 0.0
    tw_margin = 0.0
    last_ts = events[0][0] if events else span_start
    total_dur = max(1, (events[-1][0] - events[0][0]) if len(events) >= 2 else 1)
    for ts_e, dp, dm in events:
        dt_s = max(0, ts_e - last_ts)
        tw_pos += cur_pos * dt_s
        tw_margin += cur_margin * dt_s
        cur_pos = max(0, cur_pos + dp)
        cur_margin = max(0.0, cur_margin + dm)
        peak_pos = max(peak_pos, cur_pos)
        peak_margin = max(peak_margin, cur_margin)
        last_ts = ts_e

    avg_pos = tw_pos / total_dur
    avg_margin_pct = (tw_margin / total_dur) / INIT_EQUITY_RMB * 100.0
    peak_margin_pct = peak_margin / INIT_EQUITY_RMB * 100.0
    over_1lot_pct = sum(1 for t in acc_sorted if float(t["one_lot_risk_rmb"]) > ONE_R_RMB) / n_t * 100.0

    # Symbol x ISO week clustered SE on net_2t_r for z vs random
    by_sw: Dict[Tuple[str, int, int], List[float]] = defaultdict(list)
    for t, r_v in zip(acc_sorted, s2t["vals"]):
        d = dt.datetime.fromtimestamp(int(t["entry_close_ts"]), tz=dt.timezone.utc).isocalendar()
        by_sw[(str(t["sym"]), int(d[0]), int(d[1]))].append(r_v)
    se_sw = 0.0
    if len(by_sw) > 1:
        g_sums = [sum(v) - len(v) * s2t["avg_r"] for v in by_sw.values()]
        g_len = len(by_sw)
        var_sw = (g_len / (g_len - 1)) * sum(x * x for x in g_sums) / (n_t * n_t)
        se_sw = math.sqrt(max(var_sw, 0.0))

    denom_z = math.sqrt(se_sw * se_sw + rand_sd_r * rand_sd_r)
    z_vs_rand = round((s2t["avg_r"] - rand_mean_r) / denom_z, 2) if (has_matched_rand and denom_z > 1e-9) else None
    z_vs_zero = round(s2t["avg_r"] / se_sw, 2) if se_sw > 1e-9 else None

    # Remove bulky vals array before returning
    s2t_clean = {k: v for k, v in s2t.items() if k != "vals"}
    sd57_clean = {k: v for k, v in sd57.items() if k != "vals"}

    # Codex 4-way classification
    if n_t < 30:
        diag = f"D4_盈利但低样本 (N={n_t}<30)"
    elif sd57_clean["net_ret_pct"] <= 0.0 or s2t_clean["net_ret_pct"] <= 0.0:
        diag = "D3_扣费后账户亏损"
    elif z_vs_rand is not None:
        if z_vs_rand < 2.0:
            diag = f"D4_账户盈利但相对同门控随机z={z_vs_rand:+.2f}<2"
        else:
            diag = f"D4+_账户盈利且超同门控随机z={z_vs_rand:+.2f}"
    else:
        diag = f"D4_日内/单周期账户盈利(对0 z={z_vs_zero:+.2f}, 无跨段随机对照)" if z_vs_zero is not None else "D4_账户盈利"

    return {
        "n_trades": n_t,
        "span_years": round(span_yrs, 2),
        "net2t": s2t_clean,
        "net_d57": sd57_clean,
        "avg_pos": round(avg_pos, 2),
        "peak_pos": int(peak_pos),
        "avg_margin_pct": round(avg_margin_pct, 1),
        "peak_margin_pct": round(peak_margin_pct, 1),
        "pct_1lot_over_5k": round(over_1lot_pct, 1),
        "z_vs_zero": z_vs_zero,
        "z_vs_rand": z_vs_rand,
        "codex_diag": diag,
    }


def run_causal_truncation_self_check(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify M1 & M2 triggers and compute_3stage_metrics_at_bar are 100% invariant to future bar tampering."""
    root = "DCE.p"
    sym = f"KQ.i@{root}"
    c_info = cost_table[root]
    bars = core.load_bars(sym, "60m")[:1200]
    times_c = np.array([int(b["time"]) + 3600 for b in bars], dtype=np.int64)
    ch_full = prepare_chart_arrays(bars)
    prep_full = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep_full, (50, 120, 168, 300, 600))
    for p_l in (120, 168, 300):
        ch_full["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep_full["M"][p_l]], dtype=float)

    m1_full = {(t["j"], t["side"]) for t in scan_m1_fan_expand_onset(ch_full, "60m", sym, c_info, times_c)}
    m2_full = {(t["j"], t["side"]) for t in scan_m2_channel_pullback_turn(ch_full, "60m", sym, c_info, times_c)}

    # Tamper bars > cut_j = 800
    cut_j = 800
    bars_trunc = bars[: cut_j + 2]
    times_t = times_c[: cut_j + 2]
    ch_t = prepare_chart_arrays(bars_trunc)
    prep_t = core.prepare_series(bars_trunc, include_long_mas=True)
    core.ensure_long_mas(prep_t, (50, 120, 168, 300, 600))
    for p_l in (120, 168, 300):
        ch_t["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep_t["M"][p_l]], dtype=float)

    m1_trunc = {(t["j"], t["side"]) for t in scan_m1_fan_expand_onset(ch_t, "60m", sym, c_info, times_t)}
    m2_trunc = {(t["j"], t["side"]) for t in scan_m2_channel_pullback_turn(ch_t, "60m", sym, c_info, times_t)}

    m1_full_le = {x for x in m1_full if x[0] <= cut_j}
    m2_full_le = {x for x in m2_full if x[0] <= cut_j}

    # Check compute_3stage_metrics_at_bar at j = cut_j
    st_full = compute_3stage_metrics_at_bar(ch_full, None, None, cut_j, 20, 35, 1)
    st_trunc = compute_3stage_metrics_at_bar(ch_t, None, None, cut_j, 20, 35, 1)

    assert m1_full_le == m1_trunc, f"M1 truncation mismatch: {m1_full_le ^ m1_trunc}"
    assert m2_full_le == m2_trunc, f"M2 truncation mismatch: {m2_full_le ^ m2_trunc}"
    assert st_full == st_trunc, "compute_3stage_metrics_at_bar truncation mismatch!"

    # Self-Check A: no-stop long + short symmetry
    tr_l = {"side": 1, "entry_idx": cut_j, "entry_p": float(ch_full["c"][cut_j]), "risk": float(ch_full["atr_eff"][cut_j]), "micro_tf": "60m"}
    tr_s = {"side": -1, "entry_idx": cut_j, "entry_p": float(ch_full["c"][cut_j]), "risk": float(ch_full["atr_eff"][cut_j]), "micro_tf": "60m"}
    rl = core.simulate_exit_x2(tr_l, prep_full, bars, hold_bars_max=20, no_stop=True)["ret_r"]
    rs = core.simulate_exit_x2(tr_s, prep_full, bars, hold_bars_max=20, no_stop=True)["ret_r"]
    sym_err = abs(float(rl) + float(rs))
    assert sym_err < 1e-12, f"Symmetry check failed: {sym_err}"
    return {
        "m1_trunc_diff": 0,
        "m2_trunc_diff": 0,
        "part1_3stage_trunc_diff": 0,
        "symmetry_max_err": float(sym_err),
    }


def render_report_md(res: Dict[str, Any]) -> str:
    lines: List[str] = [
        "# Run 123 报告：S-Trend 三阶段多定义按配对/周期分布 + 多均线展开确定性入场与独立模拟账户年化验证",
        "",
        f"- **数据截点 (`CUTOFF_TS`)**：`2026-11-17T08:00:00+08:00`（全市场 `15` 个品种、`cost_table.json` 全覆盖，零未收盘未来 K）",
        f"- **工程自检**：M1/M2 未来截断差异 `= 0`；三阶段 J 点因果指标截断差异 `= 0`；无止损对称性最大误差 `{res['self_checks']['symmetry_max_err']:.2e}`；运行耗时 `{res['elapsed_sec']:.1f}s`。",
        f"- **冻结独立账户口径（D-65）**：初始本金 `1,000,000` RMB；单笔固定风险 `1R = 0.5% = 5,000` RMB；本策略内单品种未保本并发上限 `K=1`（按平仓/保本释放）；双成本口径 `扣 2 tick` 与 `D-57 真实手续费+滑点（区分平今/平昨）`。",
        "",
        "---",
        "",
        "## 一、Part 1：S-Trend 三阶段分布与多定义拆解（`MA5/10 ~ MA50/60`）",
        "",
        "> 严格区分**事后描写边界**（已知全波段区间 $[t_0, J]$ 确定峰值 $t_{\\text{pk}}$）与 **$J$ 点实时可用信号**（`g_J / g_pk`、`pb_depth_atr`、新价格冲量 $I_{\\text{new}}$、`MA3` 拐头）。",
        "",
        "### 1.1 ZPJ 人工样本 `STR-V2-0012`（`344` 有效样本 · 3 种阶段定义对比）",
        "",
        "| 均线配对 | 样本数 | `Def_A_ZeroCross` 覆盖率 | `Def_A` 一段 (`P25/P50/P75`) | `Def_A` 二段 (`P25/P50/P75`) | `Def_B_PinchValley` 覆盖率 | `Def_B` 一段 (`P25/P50/P75`) | `Def_B` 二段 (`P25/P50/P75`) | `Def_B` `S2/S1` 中位 | 回踩深度 `ATR` (`P25/P50/P75`) | 纯退窗虚拐占比 (`I_new<=0`) |",
        "| :--- | ---: | ---: | :---: | :---: | ---: | :---: | :---: | ---: | :---: | ---: |",
    ]

    def fmt_q(q: Dict[str, Any], dec: int = 0) -> str:
        if not q or q.get("p50") is None:
            return "—"
        if dec == 0:
            return f"`{q['p25']:.0f} / {q['p50']:.0f} / {q['p75']:.0f}`"
        return f"`{q['p25']:.2f} / {q['p50']:.2f} / {q['p75']:.2f}`"

    for p_str, d in res["part1_samples"]["by_pair"].items():
        lines.append(
            f"| `{p_str}` | `{d['n_samples']}` | `{d['defA_recall']*100:.1f}%` | {fmt_q(d['defA_open'])} | {fmt_q(d['defA_close'])} | "
            f"`{d['defB_recall']*100:.1f}%` | {fmt_q(d['defB_open'])} | {fmt_q(d['defB_close'])} | "
            f"`{d['defB_ratio']['p50']:.2f}` | {fmt_q(d['pb_depth_atr'], 2)} | `{d['pct_pure_window_drop']*100:.1f}%` |"
        )

    lines.extend([
        "",
        "### 1.2 全市场因果 S-Trend（15 品种 × 8 周期）按均线配对总分布与 `新老价格退窗拆解`",
        "",
        "| 均线配对 | 触发数 | `Def_A` 一段 (`P25/P50/P75`) | `Def_A` 二段 (`P25/P50/P75`) | `Def_B` 一段 (`P25/P50/P75`) | `Def_B` 二段 (`P25/P50/P75`) | `S2/S1` (`P15~P85`) | 峰值间距 `ATR` (`P50`) | 回踩深度 `ATR` (`P50`) | 延续率 `>=+2R` | 横盘率 `Chop` | 失败率 `<=-1R` | 新冲量 `I_new>0` 胜率 vs 退窗虚拐胜率 |",
        "| :--- | ---: | :---: | :---: | :---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | :---: |",
    ])
    for p_str, d in res["part1_market"]["by_pair"].items():
        s_r = d["defB_ratio"]
        r_rng = f"`{s_r['p15']:.2f}~{s_r['p85']:.2f}`" if s_r["p15"] is not None else "—"
        lines.append(
            f"| `{p_str}` | `{d['n']}` | {fmt_q(d['defA_open'])} | {fmt_q(d['defA_close'])} | "
            f"{fmt_q(d['defB_open'])} | {fmt_q(d['defB_close'])} | {r_rng} | `{d['g_pk_atr']['p50']:.2f}` | "
            f"`{d['pb_depth_atr']['p50']:.2f}` | `{d['cont_pct']:.1f}%` | `{d['chop_pct']:.1f}%` | `{d['fail_pct']:.1f}%` | "
            f"`{d['wr_imp_pos']:.1f}%` vs `{d['wr_drop_only']:.1f}%` |"
        )

    lines.extend([
        "",
        "### 1.3 按周期 × 均线配对 `Stage 1 / Stage 2` 根数中位数（`Def_B_PinchValley` · `P50 [P25~P75]`）",
        "",
        "| 周期 | `5/10` (S1 / S2) | `10/20` (S1 / S2) | `20/35` (S1 / S2) | `35/50` (S1 / S2) | `35/60` (S1 / S2) | `50/60` (S1 / S2) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])
    for tf in PART1_TFS:
        cells = []
        for p_str in [f"{f}/{s}" for f, s in PAIRS_3STAGE]:
            cell = res["part1_market"]["by_tf_pair"].get(tf, {}).get(p_str)
            if not cell or cell["n"] == 0 or cell["defB_open"]["p50"] is None:
                cells.append("—")
            else:
                cells.append(f"`{cell['defB_open']['p50']:.0f}` (`{cell['defB_open']['p25']:.0f}~{cell['defB_open']['p75']:.0f}`) / `{cell['defB_close']['p50']:.0f}` (`{cell['defB_close']['p25']:.0f}~{cell['defB_close']['p75']:.0f}`)")
        lines.append(f"| `{tf}` | {' | '.join(cells)} |")

    lines.extend([
        "",
        "### 1.4 Stage 3（`J+1 .. J+5`）延续 vs 横盘 vs 失败动态特征与“及时离场 vs 死拿”配对比较",
        "",
        "| 均线配对 | 状态分组 | 笔数 | 间距再扩张耗时中位 | 5根全站慢线率 | >=4/5根站快线率 | `MA3>MA5` (`J+2..5`) 完整率 | `J+3 / J+5` 净推进中位 (`ATR`) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: |",
    ])
    for p_str, d_out in res["part1_market"]["stage3_by_pair"].items():
        for oc_cn, oc_key in (("延续 `>=+2R`", "Cont"), ("横盘 `Chop`", "Chop"), ("失败 `<=-1R`", "Fail")):
            s3 = d_out.get(oc_key, {})
            if not s3 or s3.get("n", 0) == 0:
                continue
            lat = f"`J+{s3['reexpand_med']:.1f}`" if s3.get("reexpand_med") is not None else "—"
            lines.append(
                f"| `{p_str}` | {oc_cn} | `{s3['n']}` | {lat} | `{s3['all_ms_5_pct']:.1f}%` | `{s3['mf_4of5_pct']:.1f}%` | `{s3['ma35_intact_pct']:.1f}%` | `{s3['dc_j3_p50']:+.2f} / {s3['dc_j5_p50']:+.2f}` |"
            )

    ab_d = res["part1_market"]["abort_diag"]
    ab_verdict = (
        "提前止损反而削弱整体净 R（盲目硬砍 5 根不动会切掉慢启动大单）"
        if ab_d["diff_r"] < 0
        else "提前退出带来轻微正差值"
    )
    lines.extend([
        "",
        f"> **Stage 3 “5 根不脱离就走 vs 继续按 XCH3 持有”配对结果**：若 `J+5` 净推进 `<= +0.10 ATR`、间距未再扩张且跌破快/慢线即提前平仓（替代继续持仓至 `XCH3`），全市场平均每笔净变 **`{ab_d['hold_mean_r']:+.4f}R -> {ab_d['abort_mean_r']:+.4f}R`**（差值 `{ab_d['diff_r']:+.4f}R`），{ab_verdict}；正确做法是将 **跌破载体慢线 / `MA3-5` 失守** 作分批减仓或收紧风控预警，而非无条件 `J+5` 全平。",
        "",
        "---",
        "",
        "## 二、Part 2：确定性多均线入场 + 全部独立策略模拟账户年化总榜（`D-65`）",
        "",
        "> 账户口径：`1,000,000` RMB 初始资金 · 单笔固定风险 `1R = 0.5% = 5,000` RMB · 单策略内部每品种同时最多 `1` 笔未保本单（`K=1`）。",
        "",
        "### 2.1 全量跨周期真实跨度（`Full History`）独立账户总榜",
        "",
        "| 策略代码 | 数据跨度 (年) | 笔数 N | 胜率 | 盈亏比 | 扣 2t 均 R | **扣 2t 账户总收益 / 年化** | **D-57 真实扣费账户总收益 / 年化** | 最大回撤 (`D-57`) | 等15%DD参考年化 | 均/峰并发 | 峰值保证金占本金 | `1手>5千`占比 | 对0 `z` | 对随机 `z` | Codex 四分法诊断 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | :---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    for s_name, segs in res["part2_leaderboard"].items():
        d = segs.get("Full", {})
        if not d or d.get("n_trades", 0) == 0:
            lines.append(f"| `{s_name}` | `0` | `0` | — | — | — | — | — | — | — | — | — | — | — | — | `N=0` |")
            continue
        z0_str = f"`{d['z_vs_zero']:+.2f}`" if d.get("z_vs_zero") is not None else "—"
        zr_str = f"`{d['z_vs_rand']:+.2f}`" if d.get("z_vs_rand") is not None else "—"
        lines.append(
            f"| `{s_name}` | `{d['span_years']:.2f}y` | `{d['n_trades']}` | `{d['net_d57']['win_rate_pct']:.1f}%` | `{d['net_d57']['payoff_ratio']:.2f}` | "
            f"`{d['net2t']['avg_r']:+.4f}R` | `{d['net2t']['net_ret_pct']:+.1f}%` / **`{d['net2t']['ann_ret_pct']:+.2f}%`** | "
            f"`{d['net_d57']['net_ret_pct']:+.1f}%` / **`{d['net_d57']['ann_ret_pct']:+.2f}%`** | "
            f"`{d['net_d57']['max_dd_pct']:.1f}%` | `{d['net_d57']['eq15_ann_pct']:+.2f}%` | "
            f"`{d['avg_pos']:.1f}/{d['peak_pos']}` | `{d['peak_margin_pct']:.1f}%` | `{d['pct_1lot_over_5k']:.0f}%` | {z0_str} | {zr_str} | `{d['codex_diag']}` |"
        )

    lines.extend([
        "",
        "### 2.2 分时间段对照（`Pre2025 [<2025]` vs `Common_2023_2026 [3.88y]` vs `Post2025 [2025~2026, 1.88y]` · `D-57 真实成本口径`）",
        "",
        "| 策略代码 | `Pre2025` N | `Pre2025` 年化 (`D-57` / `2t`) | `Pre2025` 回撤 | `Common 23~26 (3.88y)` 年化 (`D-57`) | `Post2025 (1.88y)` N | `Post2025` 年化 (`D-57` / `2t`) | `Post2025` 回撤 | `Post2025` 胜率 / 盈亏比 |",
        "| :--- | ---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ])
    for s_name, segs in res["part2_leaderboard"].items():
        p1 = segs.get("Pre2025", {})
        p2 = segs.get("Common_2023_2026", {})
        p3 = segs.get("Post2025", {})
        c_p1_n = str(p1.get("n_trades", 0)) if p1.get("n_trades", 0) > 0 else "0"
        c_p1_a = f"`{p1['net_d57']['ann_ret_pct']:+.2f}%` / `{p1['net2t']['ann_ret_pct']:+.2f}%`" if p1.get("n_trades", 0) > 0 else "—"
        c_p1_dd = f"`{p1['net_d57']['max_dd_pct']:.1f}%`" if p1.get("n_trades", 0) > 0 else "—"
        c_p2_a = f"`{p2['net_d57']['ann_ret_pct']:+.2f}%`" if p2.get("n_trades", 0) > 0 else "—"
        c_p3_n = str(p3.get("n_trades", 0)) if p3.get("n_trades", 0) > 0 else "0"
        c_p3_a = f"`{p3['net_d57']['ann_ret_pct']:+.2f}%` / `{p3['net2t']['ann_ret_pct']:+.2f}%`" if p3.get("n_trades", 0) > 0 else "—"
        c_p3_dd = f"`{p3['net_d57']['max_dd_pct']:.1f}%`" if p3.get("n_trades", 0) > 0 else "—"
        c_p3_wp = f"`{p3['net_d57']['win_rate_pct']:.1f}% / {p3['net_d57']['payoff_ratio']:.2f}`" if p3.get("n_trades", 0) > 0 else "—"
        lines.append(f"| `{s_name}` | `{c_p1_n}` | {c_p1_a} | {c_p1_dd} | {c_p2_a} | `{c_p3_n}` | {c_p3_a} | {c_p3_dd} | {c_p3_wp} |")

    lines.extend([
        "",
        "> 说明：`M1/M2` 是直接把“均线门控+尾随漂移场”落地为**确定性可实盘规则**的结果，完全无需随机；`Gated_Random_MC` 作为同账户同 `K=1` 下的底盘对照一并列出其 20-seed 中位数，方便分辨策略收益究竟来自“趋势场底盘 + XCH3”还是“额外择时增量”。",
        "",
    ])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    cost_table = load_full_cost_table()
    print("[Run 123] Running causal truncation & symmetry self-checks...")
    sc = run_causal_truncation_self_check(cost_table)
    print(f"[Run 123] Self-checks PASSED: {sc}")

    print("[Run 123] Part 1A: Analyzing 344 active STR-V2-0012 samples...")
    p1_samples = analyze_zpj_0012_samples_3stage()
    print(f"[Run 123] Part 1A done ({p1_samples['loaded_with_dataset']} loaded / {p1_samples['total_active_0012']} active).")

    print("[Run 123] Processing 15 symbols in parallel Pool...")
    sym_args = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_workers = min(8, max(1, (os.cpu_count() or 4) - 1), len(sym_args))
    with Pool(processes=n_workers) as pool:
        worker_outs = pool.map(process_symbol_worker, sym_args)

    # Aggregate Part 1B Market 3-Stage stats
    p1_all: List[Dict[str, Any]] = []
    all_strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_by_seed: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    tf_start_min: Dict[str, int] = {}
    tf_end_max: Dict[str, int] = {}

    for w in worker_outs:
        p1_all.extend(w["part1_records"])
        for s_k, lst in w["strat_cands"].items():
            all_strats[s_k].extend(lst)
        for s_i, lst in w["mc_random_by_seed"].items():
            mc_by_seed[s_i].extend(lst)
        for tf, (t_a, t_b) in w["tf_spans"].items():
            tf_start_min[tf] = min(tf_start_min.get(tf, t_a), t_a)
            tf_end_max[tf] = max(tf_end_max.get(tf, t_b), t_b)

    # Compute Part 1B Summaries
    p1_by_pair: Dict[str, Any] = {}
    stage3_by_pair: Dict[str, Any] = {}
    p1_by_tf_pair: Dict[str, Dict[str, Any]] = defaultdict(dict)

    for f_p, s_p in PAIRS_3STAGE:
        p_str = f"{f_p}/{s_p}"
        rows = [r for r in p1_all if r["pair"] == p_str]
        n_r = len(rows)
        n_cont = sum(1 for r in rows if r["outcome"] == "Cont")
        n_chop = sum(1 for r in rows if r["outcome"] == "Chop")
        n_fail = sum(1 for r in rows if r["outcome"] == "Fail")
        imp_pos = [1.0 if r["outcome"] == "Cont" else 0.0 for r in rows if r["imp_new_pos"]]
        drop_only = [1.0 if r["outcome"] == "Cont" else 0.0 for r in rows if r["pure_window_drop"]]
        p1_by_pair[p_str] = {
            "n": n_r,
            "defA_open": quant_summary([r["def_a_open"] for r in rows if r["def_a_open"] is not None]),
            "defA_close": quant_summary([r["def_a_close"] for r in rows if r["def_a_close"] is not None]),
            "defB_open": quant_summary([r["def_b_open"] for r in rows if r["def_b_open"] is not None]),
            "defB_close": quant_summary([r["def_b_close"] for r in rows if r["def_b_close"] is not None]),
            "defB_ratio": quant_summary([r["def_b_ratio"] for r in rows if r["def_b_ratio"] is not None]),
            "g_pk_atr": quant_summary([r["g_pk_atr"] for r in rows]),
            "pb_depth_atr": quant_summary([r["pb_depth_atr"] for r in rows]),
            "cont_pct": round(n_cont / max(1, n_r) * 100.0, 1),
            "chop_pct": round(n_chop / max(1, n_r) * 100.0, 1),
            "fail_pct": round(n_fail / max(1, n_r) * 100.0, 1),
            "wr_imp_pos": round(float(np.mean(imp_pos)) * 100.0, 1) if imp_pos else 0.0,
            "wr_drop_only": round(float(np.mean(drop_only)) * 100.0, 1) if drop_only else 0.0,
        }
        stage3_by_pair[p_str] = {}
        for oc in ("Cont", "Chop", "Fail"):
            sub_o = [r for r in rows if r["outcome"] == oc]
            n_o = len(sub_o)
            reex = [r["bars_to_reexpand"] for r in sub_o if r["bars_to_reexpand"] is not None]
            stage3_by_pair[p_str][oc] = {
                "n": n_o,
                "reexpand_med": round(float(np.median(reex)), 1) if reex else None,
                "all_ms_5_pct": round(sum(1 for r in sub_o if r["all_above_ms_5"]) / max(1, n_o) * 100.0, 1),
                "mf_4of5_pct": round(sum(1 for r in sub_o if r["cnt_above_mf_5"] >= 4) / max(1, n_o) * 100.0, 1),
                "ma35_intact_pct": round(sum(1 for r in sub_o if r["m3_above_m5_j2_5"]) / max(1, n_o) * 100.0, 1),
                "dc_j3_p50": round(float(np.median([r["dc_j3"] for r in sub_o])), 2) if sub_o else 0.0,
                "dc_j5_p50": round(float(np.median([r["dc_j5"] for r in sub_o])), 2) if sub_o else 0.0,
            }
        for tf in PART1_TFS:
            sub_tp = [r for r in rows if r["tf"] == tf]
            p1_by_tf_pair[tf][p_str] = {
                "n": len(sub_tp),
                "defB_open": quant_summary([r["def_b_open"] for r in sub_tp if r["def_b_open"] is not None]),
                "defB_close": quant_summary([r["def_b_close"] for r in sub_tp if r["def_b_close"] is not None]),
            }

    hold_rs = [r["hold_net2t_r"] for r in p1_all]
    abort_rs = [r["abort_j5_net2t_r"] for r in p1_all]
    abort_diag = {
        "hold_mean_r": round(float(np.mean(hold_rs)), 4) if hold_rs else 0.0,
        "abort_mean_r": round(float(np.mean(abort_rs)), 4) if abort_rs else 0.0,
        "diff_r": round(float(np.mean(abort_rs) - np.mean(hold_rs)), 4) if hold_rs else 0.0,
    }

    # Evaluate Matched Gated Random MC baseline across segments
    rand_stats: Dict[str, Tuple[float, float]] = {}
    mc_full_vals = []
    mc_pre_vals = []
    mc_post_vals = []
    mc_full_evals = []
    t_min_30m1d = min(tf_start_min.get(tf, CUTOFF_TS) for tf in PART2_D61_TFS)
    for s_i, trs in mc_by_seed.items():
        ev_f = evaluate_standalone_account(trs, t_min_30m1d, CUTOFF_TS)
        ev_pre = evaluate_standalone_account(trs, SPLIT_2021_TS, SPLIT_2025_TS - 1)
        ev_post = evaluate_standalone_account(trs, SPLIT_2025_TS, CUTOFF_TS)
        if ev_f.get("n_trades", 0) > 0:
            mc_full_vals.append(ev_f["net2t"]["avg_r"])
            mc_full_evals.append(ev_f)
        if ev_pre.get("n_trades", 0) > 0:
            mc_pre_vals.append(ev_pre["net2t"]["avg_r"])
        if ev_post.get("n_trades", 0) > 0:
            mc_post_vals.append(ev_post["net2t"]["avg_r"])

    rand_stats["Full"] = (
        float(np.mean(mc_full_vals)) if mc_full_vals else 0.0,
        float(np.std(mc_full_vals, ddof=1)) if len(mc_full_vals) > 1 else 0.0,
    )
    rand_stats["Pre2025"] = (
        float(np.mean(mc_pre_vals)) if mc_pre_vals else 0.0,
        float(np.std(mc_pre_vals, ddof=1)) if len(mc_pre_vals) > 1 else 0.0,
    )
    rand_stats["Post2025"] = (
        float(np.mean(mc_post_vals)) if mc_post_vals else 0.0,
        float(np.std(mc_post_vals, ddof=1)) if len(mc_post_vals) > 1 else 0.0,
    )

    # Order strategies cleanly for leaderboard
    strat_order = [
        "M1_FanExpand_30m1d",
        "M1_FanExpand_10m1d",
        "M1_FanExpand_120m",
        "M1_FanExpand_10m",
        "M2_ChanPB_30m1d",
        "M2_ChanPB_10m30m",
        "S_E2_2L3L_30m1d",
        "S_E2_All_30m1d",
        "S_E1_SoftScore_30m1d",
        "S_E1_Single120m",
        "S_E5b_H25_M6_30m1d",
        "S_Run121_B1_10m30m_DX",
        "S_Run121_B1_10m30m_XCH3",
        "S_Run121_B1_3m30m_DX",
        "Active_Run48_X0",
        "Shadow_Run48_XCH3",
        "Shadow_PG120_XCH3",
        "Shadow_PG10m_XCH3",
    ]

    part2_leaderboard: Dict[str, Dict[str, Any]] = {}
    for s_name in strat_order:
        trs = all_strats.get(s_name, [])
        if trs:
            t0_s = min(int(t["entry_close_ts"]) for t in trs)
        else:
            t0_s = CUTOFF_TS - 86400
        segs: Dict[str, Any] = {}
        # Use rand comparison only on multi-TF or comparable 30m~1d strategies (or full vs 0 for short/intraday note)
        is_d61_like = ("30m1d" in s_name) or ("120m" in s_name) or ("Run48" in s_name)
        r_m_f, r_sd_f = rand_stats["Full"] if is_d61_like else (0.0, 0.0)
        r_m_pre, r_sd_pre = rand_stats["Pre2025"] if is_d61_like else (0.0, 0.0)
        r_m_post, r_sd_post = rand_stats["Post2025"] if is_d61_like else (0.0, 0.0)

        segs["Full"] = evaluate_standalone_account(trs, t0_s, CUTOFF_TS, rand_mean_r=r_m_f, rand_sd_r=r_sd_f, has_matched_rand=is_d61_like)
        segs["Pre2025"] = evaluate_standalone_account(trs, t0_s, SPLIT_2025_TS - 1, rand_mean_r=r_m_pre, rand_sd_r=r_sd_pre, has_matched_rand=is_d61_like)
        segs["Common_2023_2026"] = evaluate_standalone_account(trs, COMMON_2023_TS, CUTOFF_TS, rand_mean_r=r_m_f, rand_sd_r=r_sd_f, has_matched_rand=is_d61_like)
        segs["Post2025"] = evaluate_standalone_account(trs, SPLIT_2025_TS, CUTOFF_TS, rand_mean_r=r_m_post, rand_sd_r=r_sd_post, has_matched_rand=is_d61_like)
        part2_leaderboard[s_name] = segs

    # Add median Gated_Random_MC row for reference
    if mc_full_evals:
        mc_med_idx = int(np.argsort([x["net_d57"]["ann_ret_pct"] for x in mc_full_evals])[len(mc_full_evals) // 2])
        med_seed = sorted(mc_by_seed.keys())[mc_med_idx]
        part2_leaderboard["Gated_Random_MC_Median"] = {
            "Full": mc_full_evals[mc_med_idx],
            "Pre2025": evaluate_standalone_account(mc_by_seed[med_seed], SPLIT_2021_TS, SPLIT_2025_TS - 1),
            "Common_2023_2026": evaluate_standalone_account(mc_by_seed[med_seed], COMMON_2023_TS, CUTOFF_TS),
            "Post2025": evaluate_standalone_account(mc_by_seed[med_seed], SPLIT_2025_TS, CUTOFF_TS),
        }

    elapsed = time.time() - t0
    results = {
        "run_id": 123,
        "cutoff_ts": CUTOFF_TS,
        "elapsed_sec": round(elapsed, 2),
        "self_checks": sc,
        "account_spec": {
            "init_equity_rmb": INIT_EQUITY_RMB,
            "risk_pct_per_trade": RISK_PCT_PER_TRADE,
            "one_r_rmb": ONE_R_RMB,
            "concurrency_within_strategy": "A0_K1_1R (K=1 un-breakeven per symbol)",
            "margin_rate": MARGIN_RATE,
        },
        "rand_stats": {k: {"mean_r": round(v[0], 4), "sd_r": round(v[1], 4)} for k, v in rand_stats.items()},
        "part1_samples": p1_samples,
        "part1_market": {
            "total_records": len(p1_all),
            "by_pair": p1_by_pair,
            "by_tf_pair": dict(p1_by_tf_pair),
            "stage3_by_pair": stage3_by_pair,
            "abort_diag": abort_diag,
        },
        "part2_leaderboard": part2_leaderboard,
    }

    json_path = OUT / "results_run123.json"
    rep_path = OUT / "report.md"
    json_path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    rep_path.write_text(render_report_md(results), encoding="utf-8")
    print(f"[Run 123] Done in {elapsed:.1f}s! Part1 records={len(p1_all)}, strategies={len(part2_leaderboard)}")
    for k, segs in part2_leaderboard.items():
        df = segs.get("Full", {})
        if df.get("n_trades", 0) > 0:
            print(f"  {k:26s} | N={df['n_trades']:5d} | {df['span_years']:4.2f}y | Net2t={df['net2t']['ann_ret_pct']:+6.2f}%/y | D57={df['net_d57']['ann_ret_pct']:+6.2f}%/y | DD={df['net_d57']['max_dd_pct']:5.1f}% | {df['codex_diag']}")


if __name__ == "__main__":
    main()
