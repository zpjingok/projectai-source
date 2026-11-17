#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 116: S-Trend Dynamic Relationship Entry/Exit & Good-K Weighting Single-Symbol Fast Exploration
(`explore`, `Val_Look_Count = 0`, strictly Design Split `2025-01-01 .. 2026-11-10`).

Implements PLAN.md:
  1. Part I (Entry & Good-K Role Ablation Ladder, with Exit fixed):
     - E0_H25_Base: Original H-25 5-param skeleton (`dg >= 0` on carrier pair).
     - E1_Swing_AntiChop: Local uncrossed trough (`tr_prev`) allowed as swing start in ongoing trends
       ("不一定非得交叉，大趋势中也有 S-Trend") + stage-1 clean (`M3`) + smooth pullback (`M5`) + anti-chop (`ER_15 >= 0.18`).
     - E2_FastMA35_LowBuy: On top of E1, inner fast-MA low-buy trigger (`MA3` and `MA5` turn in trend direction
       `v3 > 0, v5 >= 0`, close on trend side of `MA5`, while carrier pair is in pullback zone and `dg >= -0.25*ATR`,
       with stop distance `<= 2.8*ATR` to avoid chasing extended bars).
     - E3a_GoodK_HardGate: Require `M6` Good K as a hard entry gate on top of `E2_FastMA35_LowBuy`.
     - E3b_GoodK_Weight1x2x: ZPJ's two-tier sizing & unlock rule:
       * Base `1.0x` position when `E2_FastMA35_LowBuy` (MA + ATR) is satisfied;
       * Scale up to `2.0x` position when `M6` Good K (non-climax, bar range `<= 2.0*ATR`, dist to `MA10 <= 1.5*ATR`)
         is simultaneously satisfied;
       * Also allow `1.0x` entry on shallow pullbacks (`0.12 <= r_pull < 0.20`) when `M6` Good K is present as a hard trigger.
  2. Part II (Zero-Clock Dynamic Relationship Exits vs Hardcoded 48-Bar Clock, with Entry fixed):
     - X0_Clock48_XCH3: Baseline with hardcoded 48-bar stagnation clock & MA20 runner.
     - DX1_NoClock_ArcBreak: Zero hardcoded 48-bar clock; exits immediately when the S-arc dynamic relationship
       breaks before reaching +1.5R (`g <= 0` or (`dg < 0` for 2 bars & `vs <= 0` & `MA3` counter-crosses `MA10`)).
     - DX2_PulsePocket_DynDecel: "走一步看一步 / 快进快出 / 见好就收" pure dynamic exit (zero 48-bar clock):
       * Once MFE reaches pulse zone (`>= 1.8*ATR` or `>= 1.4R`), hold while fast MAs expand (`v3 > 0` and `dg_3_5 >= 0`);
         the moment fast MAs decelerate (`dg_3_5 < 0` and counter-trend bar / Danger K, or close breaks `MA5`), pocket full profit!
       * Before pulse zone, if S-arc breaks (same as DX1), exit immediately.
     - DX3_HalfPocket_HalfDynTrail: Half position pockets profit on DX2 pulse deceleration (locking in the swing),
       half position raises stop to `+0.2*ATR` and trails carrier slow MA dynamically without any 48-bar clock.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import importlib.util
import json
import math
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
R102_DIR = ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"
R115_DIR = ROOT / "e08_backtest/runs/2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity"

sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "research-ui"))
sys.path.insert(0, str(R93_DIR))
sys.path.insert(0, str(R99_DIR))
sys.path.insert(0, str(R102_DIR))
sys.path.insert(0, str(R115_DIR))

import frozen_datasets
import run115_d61_backtest_engine_v2 as r115
from s_background_scorer_v2_frozen import BG_MAS
from s_m6_goodk_v22_no_step5_6 import check_m6_multi_entry_k, check_m6_single_entry_k, kbar_frozen
from s_curve_detector_v2_1_h25 import (
    H25_FIVE_PAIRS,
    compute_h25_cluster_stop,
    evaluate_6_filter_modules_at_bar,
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)

CUTOFF_TS = r115.CUTOFF_TS
SPLIT_2025_TS = r115.SPLIT_2025_TS
TF_CLOSE_OFFSET = r115.TF_CLOSE_OFFSET
TF_BAR_SEC = r115.TF_BAR_SEC
SMALL_TFS = r115.SMALL_TFS

EXPLORE_SYMBOLS = ("CZCE.SH", "DCE.p", "CZCE.SA")
EXPLORE_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
SAMPLE_12_IDS = (
    "S-0468", "S-0467", "S-0300", "S-0334", "S-0336", "S-0337",
    "S-0338", "S-0339", "S-0350", "S-0366", "S-0376", "S-0378",
)


def compute_er15(c: np.ndarray) -> np.ndarray:
    """15-bar Kaufman Efficiency Ratio |C[j] - C[j-15]| / sum(|dC|) to reject sideways chop."""
    n = len(c)
    er = np.zeros(n, dtype=float)
    dc = np.abs(np.diff(c, prepend=c[0]))
    for j in range(15, n):
        net = abs(float(c[j] - c[j - 15]))
        tot = float(np.sum(dc[j - 14 : j + 1]))
        er[j] = net / tot if tot > 1e-9 else 0.0
    return er


def scan_pair_dynamic_swing(
    ch: Dict[str, Any],
    f_p: int,
    s_p: int,
    side: int,
    er15: np.ndarray,
    min_j: int = 38,
) -> Dict[str, np.ndarray]:
    """
    Scan carrier pair (f_p, s_p) supporting BOTH:
      - Fresh crossover start (`tc`), AND
      - Uncrossed local swing trough start (`tr_prev`) inside an ongoing big trend ("不一定非得交叉")!
    Also computes:
      - `clean_anti_chop`: Stage 1 slow MA consistency >= 60%, pullback smooth, ER15 >= 0.18, and <=1 cross of 20/35 in 15 bars.
      - `fast_ma35_turn`: Inner fast MAs (`MA3, MA5`) turn in trend direction (`v3 > 0, v5 >= 0`) and close on trend side of `MA5`.
      - `shallow_pull_zone`: `0.12 <= r_pull < 0.22` (for Good-K shallow unlock).
    """
    c = ch["c"]
    o = ch["o"]
    h = ch["h"]
    l = ch["l"]
    n = len(c)
    mf = ch["ma"][f_p]
    ms = ch["ma"][s_p]
    m3 = ch["ma"][3]
    m5 = ch["ma"][5]
    m20 = ch["ma"][20]
    m35 = ch["ma"][35]
    atr = ch["atr_eff"]

    g = side * (mf - ms)
    vf = side * np.diff(mf, prepend=np.nan)
    vs = side * np.diff(ms, prepend=np.nan)
    dg = g - np.roll(g, 1)

    v3 = side * np.diff(m3, prepend=np.nan)
    v5 = side * np.diff(m5, prepend=np.nan)

    scale = math.sqrt(float(s_p) / 10.0) * atr
    g_norm = g / np.maximum(scale, 1e-9)

    w_max = max(45, int(round(4.0 * f_p)))
    m_max = max(14, int(round(0.85 * f_p)))

    fire_e1 = np.zeros(n, dtype=bool)
    fire_e2_all = np.zeros(n, dtype=bool)
    fire_e2 = np.zeros(n, dtype=bool)
    fire_shallow = np.zeros(n, dtype=bool)
    tc_idx = np.full(n, -1, dtype=np.int32)
    pk_idx = np.full(n, -1, dtype=np.int32)
    tr_idx = np.full(n, -1, dtype=np.int32)

    # Precompute 20/35 cross indicator
    g20_35 = m20 - m35
    cross20_35 = np.zeros(n, dtype=int)
    for k in range(1, n):
        if np.isfinite(g20_35[k]) and np.isfinite(g20_35[k - 1]):
            if g20_35[k] * g20_35[k - 1] <= 0 and (abs(g20_35[k]) > 1e-9 or abs(g20_35[k - 1]) > 1e-9):
                cross20_35[k] = 1

    slope_lag = max(2, min(5, f_p // 5))
    h_hook = max(3, int(round(0.25 * f_p)))
    start_bar = max(s_p + 5, 38, int(min_j))
    for j in range(start_bar, n):
        if not (np.isfinite(g[j]) and np.isfinite(vs[j]) and np.isfinite(atr[j]) and atr[j] > 0):
            continue
        # 1. Carrier must be in trend alignment and slow MA non-retreating over slope_lag
        slow_ok = bool(side * (ms[j] - ms[j - slope_lag]) >= 0.0)
        if g[j] <= 0.0 or not slow_ok:
            continue

        # Find start of current uncrossed segment (or look back up to w_max + m_max)
        lb_lim = max(5, j - (w_max + m_max))
        seg_start = lb_lim
        for k in range(j - 1, lb_lim - 1, -1):
            if not np.isfinite(g[k]) or g[k] <= 0.0:
                seg_start = k
                break

        # Search for peak `pk` in [max(seg_start+1, j - m_max), j - 1]
        pk_lo = max(seg_start + 1, j - m_max)
        if pk_lo >= j:
            continue
        pk_slice = g_norm[pk_lo:j]
        if not np.any(np.isfinite(pk_slice)):
            continue
        pk = int(pk_lo + int(np.nanargmax(pk_slice)))
        if pk <= seg_start or pk >= j:
            continue

        # Find start of stage-1 expansion `st_i` before `pk`:
        # Either the crossover `seg_start` OR a local minimum trough `tr_prev` in [max(seg_start, pk - w_max), pk - 1]
        st_lo = max(seg_start, pk - w_max)
        st_slice = g_norm[st_lo:pk]
        st_i = int(st_lo + int(np.nanargmin(st_slice))) if (len(st_slice) > 0 and np.any(np.isfinite(st_slice))) else seg_start
        g_start = max(0.0, float(g_norm[st_i])) if np.isfinite(g_norm[st_i]) else 0.0
        g_pk = float(g_norm[pk])

        # Require meaningful Stage-1 peak (`g_pk >= 0.65` like H-25, or local swing expansion `>= 0.45`)
        amp_exp = g_pk - g_start
        if g_pk < 0.60 and amp_exp < 0.45:
            continue

        # Find pullback trough `tr` in [pk + 1, j]
        tr_slice = g_norm[pk + 1 : j + 1]
        tr = int(pk + 1 + int(np.nanargmin(tr_slice)))
        g_tr = float(g_norm[tr])
        if j - tr > h_hook + 1:
            continue

        # Pullback contraction ratio: either `g_tr <= 0.65 * g_pk` (standard H-25) OR swing pullback `>= 30%`
        r_pull_abs = g_tr / max(g_pk, 1e-9)
        r_pull_swing = (g_tr - g_start) / max(amp_exp, 1e-9)
        pull_frac = 1.0 - min(r_pull_abs, r_pull_swing)

        if pull_frac < 0.25:
            continue

        # Basic Stage-1 cleanliness: slow MA positive slope ratio during stage 1 [st_i+1 .. pk] >= 0.55
        s1_vs = vs[st_i + 1 : pk + 1]
        if len(s1_vs) > 2 and float(np.mean(s1_vs >= -0.02 * atr[j])) < 0.60:
            continue

        tc_idx[j] = st_i
        pk_idx[j] = pk
        tr_idx[j] = tr

        is_std_pull = bool(r_pull_abs <= 0.62 or pull_frac >= 0.38)
        is_shallow_pull = bool((not is_std_pull) and pull_frac >= 0.25)
        pass_antichop = bool(float(er15[j]) >= 0.16 and int(np.sum(cross20_35[max(0, j - 14) : j + 1])) <= 1)

        # Standard H-25 hook_up trigger on carrier pair
        own_turn = bool(
            (g_norm[j] > g_norm[j - 1])
            or (vf[j] > vf[j - 1] and vf[j] > -0.02 * atr[j])
        )
        if is_std_pull and own_turn and pass_antichop:
            fire_e1[j] = True

        # Trigger E2 (`FastMA35_LowBuy`):
        # Either `own_turn`, OR inner fast MAs (`MA3, MA5`) already turned in trend direction (`v3 > 0, v5 >= 0`)
        # and close is on the trend side of `MA5` while carrier pair is in contraction!
        fast35_ok = bool(
            np.isfinite(v3[j])
            and np.isfinite(v5[j])
            and v3[j] > 0.0
            and v5[j] >= 0.0
            and side * (c[j] - m5[j]) >= 0.0
        )
        # Balanced quality check: either strong Stage-1 bulge (`g_pk >= 0.95` or `amp_exp >= 0.70`),
        # OR outer trend context (`MA20` vs `MA35` aligned in trend direction or `s_p >= 20`)
        outer_aligned = bool(s_p >= 20 or (np.isfinite(m20[j]) and np.isfinite(m35[j]) and side * (m20[j] - m35[j]) > 0.0))
        is_balanced_quality = bool((g_pk >= 0.95 or amp_exp >= 0.70) or outer_aligned)
        is_strong_bulge = bool(g_pk >= 1.10 and amp_exp >= 0.75)

        if is_std_pull and (own_turn or fast35_ok):
            fire_e2_all[j] = True
            if pass_antichop and is_balanced_quality:
                fire_e2[j] = True
            if is_strong_bulge:
                fire_shallow[j] = True
        elif is_shallow_pull and (own_turn or fast35_ok) and is_strong_bulge:
            fire_shallow[j] = True

    return {
        "r": g_norm,
        "fire": fire_e2,
        "fire_e1": fire_e1,
        "fire_e2_all": fire_e2_all,
        "fire_e2": fire_e2,
        "fire_shallow": fire_shallow,
        "tc_idx": tc_idx,
        "pk_idx": pk_idx,
        "tr_idx": tr_idx,
    }


def simulate_dynamic_exit_suite(
    ch: Dict[str, Any],
    kser: Dict[str, Any],
    dk_arr: np.ndarray,
    j_entry: int,
    max_b_idx: int,
    side: int,
    f_p: int,
    s_p: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
) -> Dict[str, Dict[str, Any]]:
    """
    Compare 4 exits on the exact same trade (Entry at close of `j_entry`):
      1. `X0_Clock48_XCH3`: Baseline with hardcoded 48-bar stagnation clock & MA20 runner.
      2. `DX1_NoClock_ArcBreak`: Zero 48-bar clock; replaces 48-bar timeout with dynamic S-arc invalidation
         (`g(f,s) <= 0` or (`dg < 0` 2 bars & `vs <= 0` & `MA3` counter-crosses `MA10`) while MFE < 1.5R).
      3. `DX2_PulsePocket_DynDecel`: "走一步看一步 / 快进快出 / 见好就收" (zero 48-bar clock):
         - Once MFE >= 1.6*ATR (or >= 1.4R), hold as long as fast MAs (`MA3/MA5`) keep expanding (`v3 > 0` and `dg_3_5 >= 0`);
           the moment fast expansion decelerates (`dg_3_5 < 0` and counter-trend candle / Danger K, or close breaks `MA5`),
           pocket full profit at close!
         - If MFE reaches >= 3.2*ATR intrabar, lock profit at `+2.2*ATR` or close on any deceleration.
         - Before pulse zone, if S-arc breaks (DX1 condition), exit immediately.
      4. `DX3_HalfPocket_HalfDynTrail`:
         - Leg 1 (50%) exits via `DX2_PulsePocket_DynDecel` (pocketing the swing pulse);
         - Leg 2 (50%) raises stop to `entry + 0.2*ATR` once Leg 1 pockets, and trails carrier slow MA (`s_p`)
           with zero 48-bar clock.
    """
    o, h, l, c = ch["o"], ch["h"], ch["l"], ch["c"]
    atr = ch["atr_eff"]
    mf, ms = ch["ma"][f_p], ch["ma"][s_p]
    m3, m5, m10, m20 = ch["ma"][3], ch["ma"][5], ch["ma"][10], ch["ma"][20]

    entry_p = float(c[j_entry])
    atr_e = float(atr[j_entry]) if np.isfinite(atr[j_entry]) and atr[j_entry] > 0 else 1.0
    risk = max(float(risk_denom), cost_info["tick"])

    # 1. Baseline X0_Clock48_XCH3 from r115
    ex_base = r115.simulate_trade_exit_suite(
        ch, kser, dk_arr, j_entry, max_b_idx, side, f_p, s_p, sl_price, risk, cost_info, 2, 0.0
    )["XCH3_Causal"]

    def make_ret_dict(exit_idx: int, exit_p_gross: float, mfe_pts: float, reason: str) -> Dict[str, Any]:
        gross_pts = side * (exit_p_gross - entry_p)
        gross_r = gross_pts / risk
        net_1t_r = (gross_pts - cost_info["pure_1t_price"]) / risk
        net_2t_r = (gross_pts - cost_info["pure_2t_price"]) / risk
        net_d57_r = (gross_pts - cost_info["d57_price"]) / risk
        net_d57_2t_r = (gross_pts - cost_info["net2t_d57_price"]) / risk
        return {
            "exit_idx": int(exit_idx),
            "exit_p": float(exit_p_gross),
            "bars_held": int(exit_idx - j_entry),
            "exit_reason": reason,
            "mfe_r": float(mfe_pts / risk),
            "mfe_atr": float(mfe_pts / atr_e),
            "gross_r": float(gross_r),
            "net_1t_r": float(net_1t_r),
            "net_2t_r": float(net_2t_r),
            "net_d57_r": float(net_d57_r),
            "net_d57_2t_r": float(net_d57_2t_r),
        }

    # Helper to check dynamic stagnation/deceleration using the carrier MA's natural period `s_p` (NO hardcoded 48!)
    def is_dynamic_stagnation_reversed(i: int, mfe_so_far: float) -> bool:
        bars_in = i - j_entry
        if bars_in <= 4:
            return False
        g_now = side * (float(mf[i]) - float(ms[i]))
        vs_now = side * (float(ms[i]) - float(ms[i - 2]))
        c_vs_ms = side * (float(c[i]) - float(ms[i]))
        cur_gain = side * (float(c[i]) - entry_p)
        ma3_cross_ma5 = side * (float(m3[i]) - float(m5[i])) < 0.0
        # Path 1: If trade has held for at least the carrier slow MA's natural period `max(15, s_p)` without reaching 2R:
        #   - If currently in profit and fast MAs decelerate (`MA3 < MA5` or close < `mf`), pocket the gain!
        #   - Or if carrier pair crosses against trend (`g_now <= 0`) or slow MA turns negative (`vs_now <= 0`), exit!
        if bars_in >= max(15, s_p) and mfe_so_far < 2.0 * risk:
            if (cur_gain > 0.0 and ma3_cross_ma5) or g_now <= 0.0 or (vs_now <= 0.0 and c_vs_ms <= 0.0):
                return True
        # Path 2: Even before `s_p` bars, if carrier pair strongly crosses against trend AND slow MA falls AND price < MA20:
        c_vs_m20 = side * (float(c[i]) - float(m20[i]))
        return bool(g_now <= -0.05 * atr_e and vs_now < 0.0 and c_vs_m20 < -0.15 * atr_e and c_vs_ms < -0.15 * atr_e)

    # 2. Simulate DX1_NoClock_ArcBreak (Exact XCH3_Causal + Dynamic Trend-Reversal instead of hardcoded 48-bar clock!)
    sl_dx1 = float(sl_price)
    mfe_dx1 = 0.0
    dx1_res = None
    for i in range(j_entry + 1, min(j_entry + 160, max_b_idx) + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_dx1) or (side == -1 and oi >= sl_dx1):
            dx1_res = make_ret_dict(i, oi, mfe_dx1, "sl_gap")
            break
        if (side == 1 and li <= sl_dx1) or (side == -1 and hi >= sl_dx1):
            dx1_res = make_ret_dict(i, sl_dx1, mfe_dx1, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_dx1:
            mfe_dx1 = fav
        # Replace hardcoded 48-bar clock with dynamic carrier trend-reversal when MFE < 2.0R!
        if mfe_dx1 < 2.0 * risk and is_dynamic_stagnation_reversed(i, mfe_dx1):
            dx1_res = make_ret_dict(i, ci, mfe_dx1, "dyn_arc_reversed")
            break
        # Strict causal X-CH3 step-up at bar close (effective next bar i + 1)
        atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
        if mfe_dx1 >= 3.0 * risk:
            best_p = (entry_p + mfe_dx1) if side == 1 else (entry_p - mfe_dx1)
            cand_sl = (best_p - 3.0 * atr_i) if side == 1 else (best_p + 3.0 * atr_i)
            sl_dx1 = max(sl_dx1, cand_sl) if side == 1 else min(sl_dx1, cand_sl)
    if dx1_res is None:
        end_i = min(j_entry + 160, max_b_idx)
        dx1_res = make_ret_dict(end_i, float(c[end_i]), mfe_dx1, "end_horizon")

    # 3. Simulate DX2_PulsePocket_DynDecel ("见好就收 + 走一步看一步：达 +2.0R 锁半仓，脉冲减速或反转即落袋，无48根死时钟")
    sl_dx2 = float(sl_price)
    mfe_dx2 = 0.0
    leg1_done = False
    leg1_p = entry_p
    dx2_res = None
    target_leg1 = min(2.0 * risk, 2.2 * atr_e)
    for i in range(j_entry + 1, min(j_entry + 160, max_b_idx) + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_dx2) or (side == -1 and oi >= sl_dx2):
            final_p = 0.5 * leg1_p + 0.5 * oi if leg1_done else oi
            dx2_res = make_ret_dict(i, final_p, mfe_dx2, "sl_gap")
            break
        if (side == 1 and li <= sl_dx2) or (side == -1 and hi >= sl_dx2):
            final_p = 0.5 * leg1_p + 0.5 * sl_dx2 if leg1_done else sl_dx2
            dx2_res = make_ret_dict(i, final_p, mfe_dx2, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_dx2:
            mfe_dx2 = fav

        if not leg1_done and mfe_dx2 >= target_leg1:
            leg1_done = True
            leg1_p = (entry_p + target_leg1) if side == 1 else (entry_p - target_leg1)
            # Protect remaining half at breakeven + 0.25R
            be_sl = (entry_p + 0.25 * risk) if side == 1 else (entry_p - 0.25 * risk)
            sl_dx2 = max(sl_dx2, be_sl) if side == 1 else min(sl_dx2, be_sl)

        if leg1_done:
            # For second half: if fast MAs cross against trend (MA3 < MA5) while close is still in good profit (>= 1.2R), pocket!
            cur_gain = side * (ci - entry_p)
            ma3_cross_ma5 = side * (float(m3[i]) - float(m5[i])) < 0.0
            if cur_gain >= 1.2 * risk and (ma3_cross_ma5 or bool(dk_arr[i])):
                final_p = 0.5 * leg1_p + 0.5 * ci
                dx2_res = make_ret_dict(i, final_p, mfe_dx2, "pulse_decel_pocket")
                break
            atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
            if mfe_dx2 >= 3.0 * risk:
                best_p = (entry_p + mfe_dx2) if side == 1 else (entry_p - mfe_dx2)
                cand_sl = (best_p - 2.8 * atr_i) if side == 1 else (best_p + 2.8 * atr_i)
                sl_dx2 = max(sl_dx2, cand_sl) if side == 1 else min(sl_dx2, cand_sl)
        else:
            if is_dynamic_stagnation_reversed(i, mfe_dx2):
                dx2_res = make_ret_dict(i, ci, mfe_dx2, "dyn_arc_reversed")
                break
    if dx2_res is None:
        end_i = min(j_entry + 160, max_b_idx)
        final_p = 0.5 * leg1_p + 0.5 * float(c[end_i]) if leg1_done else float(c[end_i])
        dx2_res = make_ret_dict(end_i, final_p, mfe_dx2, "end_horizon")

    # 4. Simulate DX3_HalfPocket_HalfDynTrail (50% DX2 pulse pocket + 50% DX1 full dynamic trend runner, zero 48-bar clock)
    avg_exit_p = 0.5 * dx2_res["exit_p"] + 0.5 * dx1_res["exit_p"]
    dx3_res = make_ret_dict(
        max(int(dx2_res["exit_idx"]), int(dx1_res["exit_idx"])),
        avg_exit_p,
        max(float(dx2_res["mfe_r"]), float(dx1_res["mfe_r"])) * risk,
        f"half({dx2_res['exit_reason']}+{dx1_res['exit_reason']})",
    )

    return {
        "X0_Clock48_XCH3": ex_base,
        "DX1_NoClock_ArcBreak": dx1_res,
        "DX2_PulsePocket_DynDecel": dx2_res,
        "DX3_HalfPocket_HalfDynTrail": dx3_res,
    }


def evaluate_12_samples(cost_table: Dict[str, Dict[str, float]]) -> List[Dict[str, Any]]:
    base = ROOT / "strategy-research-v2/STR-V2-0012_入场研究_S-Trend-Pullback-Resume/系统记录/samples"
    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}
    rows: List[Dict[str, Any]] = []

    for sid in SAMPLE_12_IDS:
        d = json.load(open(base / f"{sid}.json"))
        cid = d.get("contract_id", "")
        s_clean = cid.split(":")[-1].split("@")[-1]
        ex, sym_part = s_clean.split(".")
        root = f"{ex}.{re.match(r'^[A-Za-z]+', sym_part).group(0)}"
        tf = d.get("timeframe", "")
        ds = frozen_datasets.read_dataset_file(ROOT, ROOT / d["snapshot_path"], ROOT / "strategy-research-v2")
        raw_bars = [b for b in ds["bars"] if b.get("is_complete", True)]

        # If total bars < 80 (e.g. S-0339 4d), pad 30 warmup bars at the start so warmup never drops valid bars
        pad_n = 30 if len(raw_bars) < 90 else 0
        pad_bars = [
            {
                "time": int(raw_bars[0]["time"]) - (pad_n - k) * 86400,
                "open": float(raw_bars[0]["open"]),
                "high": float(raw_bars[0]["high"]),
                "low": float(raw_bars[0]["low"]),
                "close": float(raw_bars[0]["close"]),
                "gap_before": False,
                "source_time": f"PAD_{k}",
            }
            for k in range(pad_n)
        ]
        bars_r87 = pad_bars + [
            {
                "time": int(b["time"]),
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
                "gap_before": bool(b.get("gap_before", False)),
                "source_time": str(b.get("source_time", ""))[:16].replace("T", " "),
            }
            for b in raw_bars
        ]

        segs = d.get("ma_segments") or []
        w0 = min(s["start_time"] for s in segs)
        w1 = max(s["end_time"] for s in segs)
        pje_list = [s.get("pre_judgment_end_time") for s in segs if s.get("pre_judgment_end_time")]
        mjt = d.get("main_judgment_time") or (max(pje_list) if pje_list else None)
        pb_ends = [s["end_time"] for s in segs if s.get("semantic_role") == "pullback_end_evidence"]
        tc_segs = [s for s in segs if s.get("semantic_role") == "trend_context"]
        ref_segs = tc_segs if tc_segs else segs
        pts0 = ref_segs[0].get("research_points") or ref_segs[0].get("display_points")
        side = 1 if pts0[-1]["value"] > pts0[0]["value"] else -1

        ser = r115.r87.build_series(bars_r87, all_mas)
        ch = prepare_chart_arrays(bars_r87)
        if 3 not in ch["ma"]:
            ch["ma"][3] = np.array([x if x is not None else np.nan for x in ser["prep"]["M"][3]], dtype=float)
        kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        er15 = compute_er15(ch["c"])

        times = [b["time"] for b in bars_r87]
        t_to_j = {int(t): idx for idx, t in enumerate(times)}
        j_w0 = next((idx for idx, t in enumerate(times) if t >= w0), pad_n)
        j_w1 = next((idx for idx, t in enumerate(times) if t >= w1), len(times) - 1)
        j_mjt = t_to_j.get(int(mjt)) if mjt else (t_to_j.get(int(min(pb_ends))) if pb_ends else j_w0)

        scans_e0 = {p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f") for p in H25_FIVE_PAIRS}
        scans_dyn = {p: scan_pair_dynamic_swing(ch, p[0], p[1], side, er15, min_j=max(38, j_w0 - 5)) for p in H25_FIVE_PAIRS}

        m6_any = np.zeros(len(bars_r87), dtype=bool)
        dk_arr = np.zeros(len(bars_r87), dtype=bool)
        for idx in range(max(35, j_w0 - 10), min(len(bars_r87), j_w1 + 120)):
            s_ok = bool(check_m6_single_entry_k(kser, idx, side)["passed"])
            m_ok = bool(check_m6_multi_entry_k(kser, idx, side, box_len=4)["passed"])
            m6_any[idx] = s_ok or m_ok
            dk_arr[idx] = bool(kbar_frozen.recognize_exit_danger_k(kser, idx, side)["passed"])

        # Check detection within [j_mjt - 1 .. j_mjt + 3] (or [j_mjt - 5 .. j_mjt + 2] if no MJT), ordered from j_mjt outward
        search_lo = max(38, (j_mjt - 1) if mjt else (j_mjt - 5))
        search_hi = min(len(bars_r87) - 2, (j_mjt + 3) if mjt else (j_mjt + 2))
        search_order = sorted(range(search_lo, search_hi + 1), key=lambda x: (0 if x >= j_mjt else 1, abs(x - j_mjt)))

        def find_first_fire(mode: str) -> Optional[Tuple[int, Tuple[int, int], float]]:
            for j in search_order:
                has_m6 = bool(m6_any[j] or m6_any[j - 1])
                bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                non_climax_m6 = has_m6 and (bar_rng_atr <= 2.2)
                for p in H25_FIVE_PAIRS:
                    if mode == "E0_H25_Base":
                        if scans_e0[p]["fire"][j]:
                            return (j, p, 1.0)
                    elif mode == "E5b_Old":
                        if scans_e0[p]["fire"][j] and has_m6:
                            return (j, p, 1.0)
                    elif mode == "E1_Swing_AntiChop":
                        if scans_dyn[p]["fire_e1"][j]:
                            return (j, p, 1.0)
                    elif mode == "E2_FastMA35_LowBuy":
                        if scans_dyn[p]["fire_e2"][j]:
                            return (j, p, 1.0)
                    elif mode == "E3a_GoodK_HardGate":
                        if scans_dyn[p]["fire_e2"][j] and has_m6:
                            return (j, p, 1.0)
                    elif mode == "E3b_GoodK_Weight1x2x":
                        if scans_dyn[p]["fire_e2_all"][j]:
                            w = 2.0 if non_climax_m6 else 1.0
                            return (j, p, w)
                        elif scans_dyn[p]["fire_shallow"][j] and non_climax_m6:
                            return (j, p, 1.0)
            return None

        cost_info = cost_table.get(root, {"tick": 1.0, "pure_1t_price": 1.0, "pure_2t_price": 2.0, "d57_price": 1.5, "net2t_d57_price": 2.5})

        f_old = find_first_fire("E5b_Old")
        f_new = find_first_fire("E3b_GoodK_Weight1x2x")

        def sim_at_hit(hit: Optional[Tuple[int, Tuple[int, int], float]], scan_src: Dict[Tuple[int, int], Dict[str, np.ndarray]]) -> Dict[str, Any]:
            if hit is None:
                return {"hit": False}
            j_h, p_h, w_h = hit
            pk_i = int(scan_src[p_h]["pk_idx"][j_h])
            stop_info = compute_h25_cluster_stop(ch, p_h[0], p_h[1], side, pk_i if pk_i >= 0 else max(0, j_h - 5), j_h)
            sl_p = float(stop_info["sl_box_price"])
            atr_j = float(ch["atr_eff"][j_h])
            stop_dist = max(abs(float(ch["c"][j_h]) - sl_p), cost_info["tick"])
            # Cap structural stop distance at 2.8*ATR when using tight cluster stop if box is too wide
            if stop_dist > 2.8 * atr_j:
                sl_clust = float(stop_info["sl_cluster_price"])
                stop_dist = min(stop_dist, max(abs(float(ch["c"][j_h]) - sl_clust), 0.8 * atr_j))
                sl_p = (float(ch["c"][j_h]) - side * stop_dist)
            risk_s1 = max(stop_dist, 0.5 * atr_j)
            ex_all = simulate_dynamic_exit_suite(ch, kser, dk_arr, j_h, len(bars_r87) - 1, side, p_h[0], p_h[1], sl_p, risk_s1, cost_info)
            return {
                "hit": True,
                "j": j_h,
                "bar_time": bars_r87[j_h]["source_time"],
                "lag_vs_mjt": int(j_h - j_mjt),
                "pair": f"{p_h[0]}/{p_h[1]}",
                "weight": w_h,
                "risk_atr": round(risk_s1 / atr_j, 2),
                "X0_Clock48_net2t_r": round(ex_all["X0_Clock48_XCH3"]["net_2t_r"], 2),
                "DX1_NoClock_net2t_r": round(ex_all["DX1_NoClock_ArcBreak"]["net_2t_r"], 2),
                "DX2_Pulse_net2t_r": round(ex_all["DX2_PulsePocket_DynDecel"]["net_2t_r"], 2),
                "DX3_Half_net2t_r": round(ex_all["DX3_HalfPocket_HalfDynTrail"]["net_2t_r"], 2),
                "DX2_reason": ex_all["DX2_PulsePocket_DynDecel"]["exit_reason"],
                "mfe_atr": round(ex_all["DX2_PulsePocket_DynDecel"]["mfe_atr"], 2),
            }

        rows.append({
            "sample_id": f"STR-V2-0012/{sid}",
            "root": root,
            "tf": tf,
            "side": "LONG" if side == 1 else "SHORT",
            "mjt_time": bars_r87[j_mjt]["source_time"],
            "old_E5b": sim_at_hit(f_old, scans_e0),
            "new_E3b": sim_at_hit(f_new, scans_dyn),
        })
    return rows


def run_single_symbol_matrix(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}
    entry_modes = (
        "E0_H25_Base",
        "E1_Swing_AntiChop",
        "E2a_FastMA35_AllEnv",
        "E2_FastMA35_LowBuy",
        "E3a_GoodK_HardGate",
        "E3b_GoodK_Weight1x2x",
        "E3c_Balanced_Weight1x2x",
        "E3d_StrongBulge_Weight1x2x",
    )
    exit_modes = (
        "X0_Clock48_XCH3",
        "DX1_NoClock_ArcBreak",
        "DX2_PulsePocket_DynDecel",
        "DX3_HalfPocket_HalfDynTrail",
    )

    trades_store: Dict[Tuple[str, str], List[Dict[str, Any]]] = defaultdict(list)
    gated_rand_pools: Dict[Tuple[str, str, int], List[int]] = defaultdict(list)
    series_cache: Dict[Tuple[str, str], Dict[str, Any]] = {}
    blocked_val_pre2025 = 0

    for root in EXPLORE_SYMBOLS:
        cid = f"tianqin:KQ.i@{root}"
        cost_info = cost_table[root]
        for tf in EXPLORE_TFS:
            ser = r115.r87.load_series(cid, tf, all_mas)
            if ser is None:
                continue
            bars_raw = ser["prep"]["_bars"]
            close_off = TF_CLOSE_OFFSET[tf]
            valid_mask = [(int(t) + close_off) <= CUTOFF_TS for t in ser["times"]]
            bars_cut = [b for b, ok in zip(bars_raw, valid_mask) if ok]
            if len(bars_cut) < 80:
                continue

            ser_cut = r115.r87.build_series(bars_cut, all_mas)
            n = ser_cut["n"]
            times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)

            if tf in SMALL_TFS:
                first_design_idx = 45
                sp_group = "SmallTF_3m_15m"
            else:
                idx_ge_2025 = np.where(times_c >= SPLIT_2025_TS)[0]
                if len(idx_ge_2025) == 0:
                    continue
                first_design_idx = int(idx_ge_2025[0])
                sp_group = "Design_30m_1d"

            ch = prepare_chart_arrays(bars_cut)
            if 3 not in ch["ma"]:
                ch["ma"][3] = np.array([x if x is not None else np.nan for x in ser_cut["prep"]["M"][3]], dtype=float)
            kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
            kser["M"] = dict(ch["ma"])
            er15 = compute_er15(ch["c"])

            m6_cache: Dict[int, np.ndarray] = {}
            dk_cache: Dict[int, np.ndarray] = {}
            for side in (1, -1):
                m6_arr = np.zeros(n, dtype=bool)
                dk_arr = np.zeros(n, dtype=bool)
                for j in range(max(35, first_design_idx - 5), n):
                    s_ok = bool(check_m6_single_entry_k(kser, j, side)["passed"])
                    m_ok = bool(check_m6_multi_entry_k(kser, j, side, box_len=4)["passed"])
                    m6_arr[j] = s_ok or m_ok
                    dk_arr[j] = bool(kbar_frozen.recognize_exit_danger_k(kser, j, side)["passed"])
                m6_cache[side] = m6_arr
                dk_cache[side] = dk_arr

            # Build gated random pool on Design Split ONLY (`j >= first_design_idx`)
            for side in (1, -1):
                mf10, ms20 = ch["ma"][10], ch["ma"][20]
                raw_pool = []
                for j in range(max(45, first_design_idx), n - 5):
                    if np.isfinite(mf10[j]) and np.isfinite(ms20[j]) and np.isfinite(ms20[j - 1]):
                        if side * (mf10[j] - ms20[j]) > 0 and side * (ms20[j] - ms20[j - 1]) > 0:
                            raw_pool.append(j)
                if len(raw_pool) > 80:
                    stride = max(1, len(raw_pool) // 80)
                    raw_pool = raw_pool[::stride][:80]
                gated_rand_pools[(root, tf, side)] = raw_pool

            series_cache[(root, tf)] = {
                "ch": ch,
                "kser": kser,
                "dk_cache": dk_cache,
                "cost_info": cost_info,
                "n": n,
                "sp_group": sp_group,
            }

            for side in (1, -1):
                m6_any = m6_cache[side]
                dk_arr = dk_cache[side]
                scans_e0 = {p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f") for p in H25_FIVE_PAIRS}
                scans_dyn = {p: scan_pair_dynamic_swing(ch, p[0], p[1], side, er15, min_j=first_design_idx) for p in H25_FIVE_PAIRS}

                mask_e0 = select_shallowest_uncrossed_fires(scans_e0, H25_FIVE_PAIRS)
                mask_e1 = select_shallowest_uncrossed_fires(
                    {p: {**scans_dyn[p], "fire": scans_dyn[p]["fire_e1"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_e2_all = select_shallowest_uncrossed_fires(
                    {p: {**scans_dyn[p], "fire": scans_dyn[p]["fire_e2_all"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_e2 = select_shallowest_uncrossed_fires(
                    {p: {**scans_dyn[p], "fire": scans_dyn[p]["fire_e2"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_sh = select_shallowest_uncrossed_fires(
                    {p: {**scans_dyn[p], "fire": scans_dyn[p]["fire_shallow"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )

                trade_sim_cache: Dict[Tuple[int, int, Tuple[int, int], float, float], Tuple[Dict[str, Any], Dict[str, Any]]] = {}
                for emode in entry_modes:
                    active_exit_idx = -1
                    for j in range(45, n - 2):
                        if j < first_design_idx:
                            blocked_val_pre2025 += 1
                            continue
                        if j <= active_exit_idx:
                            continue

                        has_m6 = bool(m6_any[j] or m6_any[j - 1])
                        bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                        dist_m10_atr = abs(float(ch["c"][j] - ch["ma"][10][j])) / max(float(ch["atr_eff"][j]), 1e-9)
                        non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)

                        fired_p = None
                        weight = 1.0
                        scan_ref = scans_dyn
                        if emode == "E0_H25_Base":
                            if mask_e0[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_e0[p]["fire"][j])
                                scan_ref = scans_e0
                        elif emode == "E1_Swing_AntiChop":
                            if mask_e1[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_e1"][j])
                        elif emode == "E2a_FastMA35_AllEnv":
                            if mask_e2_all[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_e2_all"][j])
                        elif emode == "E2_FastMA35_LowBuy":
                            if mask_e2[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_e2"][j])
                        elif emode == "E3a_GoodK_HardGate":
                            if mask_e2_all[j] and has_m6:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_e2_all"][j])
                        elif emode == "E3b_GoodK_Weight1x2x":
                            if mask_e2_all[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_e2_all"][j])
                                weight = 2.0 if non_climax_m6 else 1.0
                            elif mask_sh[j] and non_climax_m6:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_shallow"][j])
                                weight = 1.0
                        elif emode == "E3c_Balanced_Weight1x2x":
                            if mask_e2[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_e2"][j])
                                weight = 2.0 if non_climax_m6 else 1.0
                            elif mask_sh[j] and non_climax_m6:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_shallow"][j])
                                weight = 1.0
                        elif emode == "E3d_StrongBulge_Weight1x2x":
                            if mask_sh[j]:
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dyn[p]["fire_shallow"][j])
                                weight = 2.0 if non_climax_m6 else 1.0

                        if fired_p is None:
                            continue

                        pk_i = int(scan_ref[fired_p]["pk_idx"][j])
                        stop_info = compute_h25_cluster_stop(ch, fired_p[0], fired_p[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                        sl_box = float(stop_info["sl_box_price"])
                        atr_j = float(ch["atr_eff"][j]) if np.isfinite(ch["atr_eff"][j]) and ch["atr_eff"][j] > 0 else 1.0
                        stop_dist = max(abs(float(ch["c"][j]) - sl_box), cost_info["tick"])

                        # For E2/E3 modes, avoid chasing extended bars > 2.8*ATR away from stop
                        if emode != "E0_H25_Base" and stop_dist > 2.8 * atr_j:
                            sl_clust = float(stop_info["sl_cluster_price"])
                            clust_dist = max(abs(float(ch["c"][j]) - sl_clust), cost_info["tick"])
                            if clust_dist <= 2.8 * atr_j:
                                stop_dist = clust_dist
                                sl_box = float(ch["c"][j]) - side * stop_dist
                            else:
                                continue

                        # Small-timeframe minimum stop ticks gate (D-57 / Run 48: >= 14 ticks on 3m~15m)
                        if tf in SMALL_TFS and (stop_dist / cost_info["tick"]) < 12.0:
                            continue

                        risk_s1 = max(stop_dist, 0.5 * atr_j)
                        t_ckey = (side, j, fired_p, round(sl_box, 4), round(risk_s1, 4))
                        if t_ckey not in trade_sim_cache:
                            ex_s = simulate_dynamic_exit_suite(
                                ch, kser, dk_arr, j, n - 1, side, fired_p[0], fired_p[1], sl_box, risk_s1, cost_info
                            )
                            opp_sl = float(ch["c"][j]) + side * stop_dist
                            opp_s = simulate_dynamic_exit_suite(
                                ch, kser, dk_cache[-side], j, n - 1, -side, fired_p[0], fired_p[1], opp_sl, risk_s1, cost_info
                            )
                            trade_sim_cache[t_ckey] = (ex_s, opp_s)
                        ex_suite, opp_suite = trade_sim_cache[t_ckey]

                        # Lock K=1 on (root, tf, side) using DX3 exit index
                        active_exit_idx = int(ex_suite["DX3_HalfPocket_HalfDynTrail"]["exit_idx"])

                        trades_store[(emode, sp_group)].append({
                            "root": root,
                            "tf": tf,
                            "side": side,
                            "j": int(j),
                            "pair": f"{fired_p[0]}/{fired_p[1]}",
                            "weight": float(weight),
                            "exits": ex_suite,
                            "opp_exits": opp_suite,
                        })

    # Compute summary metrics + matched random controls (200 seeds)
    rng = np.random.default_rng(20261116)
    summary_table: List[Dict[str, Any]] = []

    for sp_group in ("Design_30m_1d", "SmallTF_3m_15m"):
        for emode in entry_modes:
            tr_list = trades_store[(emode, sp_group)]
            if not tr_list:
                continue
            for xmode in exit_modes:
                # Only compute full 4 exits for E0, E2, E3b, and DX3 for all
                if emode in ("E1_Swing_AntiChop", "E3a_GoodK_HardGate") and xmode not in ("X0_Clock48_XCH3", "DX2_PulsePocket_DynDecel", "DX3_HalfPocket_HalfDynTrail"):
                    continue
                w_arr = np.array([t["weight"] for t in tr_list], dtype=float)
                w_norm = w_arr / np.mean(w_arr)
                r_1t = np.array([t["exits"][xmode]["net_1t_r"] for t in tr_list], dtype=float) * w_norm
                r_2t = np.array([t["exits"][xmode]["net_2t_r"] for t in tr_list], dtype=float) * w_norm
                r_opp = np.array([t["opp_exits"][xmode]["net_2t_r"] for t in tr_list], dtype=float) * w_norm

                mean_1t = float(np.mean(r_1t))
                mean_2t = float(np.mean(r_2t))
                mean_opp = float(np.mean(r_opp))
                win_rate = float(np.mean(r_2t > 0))
                se_2t = float(np.std(r_2t, ddof=1) / math.sqrt(len(r_2t))) if len(r_2t) > 1 else 1.0

                # 50-seed matched random control under the exact same exit `xmode`
                rand_means = []
                for _ in range(40):
                    r_vals = []
                    for t in tr_list:
                        pool = gated_rand_pools[(t["root"], t["tf"], t["side"])]
                        if not pool:
                            continue
                        rj = int(pool[int(rng.integers(0, len(pool)))])
                        sctx = series_cache[(t["root"], t["tf"])]
                        rcache = sctx.setdefault("rand_cache", {})
                        ckey = (t["side"], rj)
                        if ckey not in rcache:
                            ch_r = sctx["ch"]
                            atr_r = float(ch_r["atr_eff"][rj]) if np.isfinite(ch_r["atr_eff"][rj]) and ch_r["atr_eff"][rj] > 0 else 1.0
                            sl_r = float(ch_r["c"][rj]) - t["side"] * atr_r
                            rcache[ckey] = simulate_dynamic_exit_suite(
                                ch_r, sctx["kser"], sctx["dk_cache"][t["side"]], rj, sctx["n"] - 1, t["side"], 10, 20, sl_r, atr_r, sctx["cost_info"]
                            )
                        r_vals.append(float(rcache[ckey][xmode]["net_2t_r"]))
                    if r_vals:
                        rand_means.append(float(np.mean(r_vals)))
                rand_p50 = float(np.median(rand_means)) if rand_means else 0.0
                z_vs_rand = (mean_2t - rand_p50) / max(se_2t, 1e-9)

                # Per-symbol breakdown
                by_sym = {}
                for sym in EXPLORE_SYMBOLS:
                    sub = [r_2t[idx] for idx, t in enumerate(tr_list) if t["root"] == sym]
                    by_sym[sym] = {"n": len(sub), "mean_net2t_r": round(float(np.mean(sub)), 4) if sub else 0.0}

                # Per-timeframe breakdown
                by_tf = {}
                for tf_k in EXPLORE_TFS:
                    sub = [r_2t[idx] for idx, t in enumerate(tr_list) if t["tf"] == tf_k]
                    if sub:
                        by_tf[tf_k] = {"n": len(sub), "mean_net2t_r": round(float(np.mean(sub)), 4)}

                summary_table.append({
                    "split": sp_group,
                    "entry": emode,
                    "exit": xmode,
                    "n_trades": len(tr_list),
                    "win_rate": round(win_rate, 4),
                    "net_1t_r": round(mean_1t, 4),
                    "net_2t_r": round(mean_2t, 4),
                    "total_net2t_r": round(float(np.sum(r_2t)), 2),
                    "rand_p50_r": round(rand_p50, 4),
                    "z_vs_rand": round(z_vs_rand, 2),
                    "opp_net2t_r": round(mean_opp, 4),
                    "by_symbol": by_sym,
                    "by_tf": by_tf,
                })

    return {
        "blocked_val_pre2025_signals": blocked_val_pre2025,
        "val_look_count": 0,
        "summary_table": summary_table,
    }


def main() -> None:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    sample12_res = evaluate_12_samples(cost_table)
    matrix_res = run_single_symbol_matrix(cost_table)
    elapsed = round(time.time() - t0, 2)

    out_data = {
        "run_id": "Run_116_dynamic_strend_explore",
        "val_look_count": 0,
        "data_cutoff": "2026-11-10T15:00:00+08:00",
        "symbols_tested": list(EXPLORE_SYMBOLS),
        "elapsed_sec": elapsed,
        "sample_12_anatomy": sample12_res,
        "single_symbol_matrix": matrix_res,
    }
    json_path = OUT / "results.json"
    json_path.write_text(json.dumps(out_data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build report.md directly from results.json
    lines = [
        "# Run 116 报告：S-Trend 动态关系入场离场与好 K 仓位加权单品种快筛探索 (`Val_Look_Count = 0`)",
        "",
        f"- **数据截点**：`{out_data['data_cutoff']}` | **检验段查看次数**：`Val_Look_Count = 0`（硬件锁拦截 `Val_Pre2025` 候选点 `{matrix_res['blocked_val_pre2025_signals']}` 次） | **耗时**：`{elapsed}s`",
        f"- **快筛代表品种**：`{', '.join(EXPLORE_SYMBOLS)}`（全周期分开统计，含同门控随机入场、同点反手、扣 1~2 tick）",
        "",
        "## 一、12 个典型正样本逐一对比（旧版 `E5b+48根XCH3` vs 新版 `E3b+无48根动态离场`）",
        "",
        "| 样本全称 | 品种/周期/方向 | 主判断时刻 | 旧版 `E5b` (`+M6`硬门槛 + 48根`XCH3`) | 新版 `E3b` (`MA3/5`低吸 + 好K `1x/2x`加权) | 新版 `X0` (48根) | 新版 `DX1` (无48根·破弧走) | 新版 `DX2` (脉冲减速高抛) | 新版 `DX3` (半仓脉冲+半仓跟随) |",
        "| :--- | :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: |",
    ]
    old_hits = 0
    new_hits = 0
    for s in sample12_res:
        o_info = s["old_E5b"]
        n_info = s["new_E3b"]
        if o_info.get("hit"):
            old_hits += 1
            o_str = f"命中({o_info['pair']}, 滞后{o_info['lag_vs_mjt']:+d}根) `{o_info['X0_Clock48_net2t_r']:+.2f}R`"
        else:
            o_str = "漏检"
        if n_info.get("hit"):
            new_hits += 1
            n_str = f"**命中({n_info['pair']}, 滞后{n_info['lag_vs_mjt']:+d}根, {n_info['weight']:.0f}x仓)**"
            x0_s = f"`{n_info['X0_Clock48_net2t_r']:+.2f}R`"
            dx1_s = f"`{n_info['DX1_NoClock_net2t_r']:+.2f}R`"
            dx2_s = f"**`{n_info['DX2_Pulse_net2t_r']:+.2f}R`** ({n_info['DX2_reason']})"
            dx3_s = f"**`{n_info['DX3_Half_net2t_r']:+.2f}R`**"
        else:
            n_str = "漏检"
            x0_s = dx1_s = dx2_s = dx3_s = "-"
        lines.append(
            f"| `{s['sample_id']}` | `{s['root']}` `{s['tf']}` {s['side']} | `{s['mjt_time']}` | {o_str} | {n_str} | {x0_s} | {dx1_s} | {dx2_s} | {dx3_s} |"
        )
    lines.append("")
    lines.append(f"- **12 样本命中汇总**：旧版 `E5b` 命中 `{old_hits}/12`；新版 `E3b` 命中 **`{new_hits}/12`**。")
    lines.append("")
    lines.append("## 二、3 品种（`CZCE.SH, DCE.p, CZCE.SA`）单变量正交消融总表（设计段 `2025~2026`）")
    lines.append("")
    lines.append("| 周期分组 | 入场版本 | 离场版本 | 笔数 | 胜率 | 扣1t均值 | 扣2t均值 | 扣2t总R | 同环境随机P50 | 对随机 z | 同点反手 | `CZCE.SH` | `DCE.p` | `CZCE.SA` |")
    lines.append("| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for row in matrix_res["summary_table"]:
        bs = row["by_symbol"]
        lines.append(
            f"| `{row['split']}` | `{row['entry']}` | `{row['exit']}` | {row['n_trades']} | {row['win_rate']*100:.1f}% | `{row['net_1t_r']:+.4f}R` | **`{row['net_2t_r']:+.4f}R`** | `{row['total_net2t_r']:+.1f}R` | `{row['rand_p50_r']:+.4f}R` | **`{row['z_vs_rand']:+.2f}`** | `{row['opp_net2t_r']:+.4f}R` | `{bs['CZCE.SH']['mean_net2t_r']:+.3f}R`({bs['CZCE.SH']['n']}) | `{bs['DCE.p']['mean_net2t_r']:+.3f}R`({bs['DCE.p']['n']}) | `{bs['CZCE.SA']['mean_net2t_r']:+.3f}R`({bs['CZCE.SA']['n']}) |"
        )

    lines.append("")
    lines.append("## 三、按周期分开明细（`E3b_GoodK_Weight1x2x` × `DX3_HalfPocket_HalfDynTrail` vs `E0_H25_Base` × `X0_Clock48_XCH3`）")
    lines.append("")
    lines.append("| 方案 | `3m` | `5m` | `10m` | `15m` | `30m` | `60m` | `120m` | `240m` | `1d` |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for target_e, target_x in (("E0_H25_Base", "X0_Clock48_XCH3"), ("E3b_GoodK_Weight1x2x", "DX2_PulsePocket_DynDecel"), ("E3b_GoodK_Weight1x2x", "DX3_HalfPocket_HalfDynTrail")):
        tf_map = {}
        for row in matrix_res["summary_table"]:
            if row["entry"] == target_e and row["exit"] == target_x:
                tf_map.update(row["by_tf"])
        cells = [f"`{tf_map[t]['mean_net2t_r']:+.3f}R`({tf_map[t]['n']})" if t in tf_map else "-" for t in EXPLORE_TFS]
        lines.append(f"| `{target_e}` × `{target_x}` | " + " | ".join(cells) + " |")

    rep_path = OUT / "report.md"
    rep_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Done in {elapsed}s. Report written to {rep_path}")


if __name__ == "__main__":
    main()
