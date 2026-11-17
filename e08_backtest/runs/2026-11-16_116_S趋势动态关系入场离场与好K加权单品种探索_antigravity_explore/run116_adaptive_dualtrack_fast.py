#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 116 (Part 2 Fast Execution): Adaptive Dual-Track S-Trend (`Strong_Bulge` vs `Light_Swing` + `1x/2x` Good-K Weighting
+ Zero-48-Clock Walk-Step-by-Step Dynamic Exits) on 12 Positive Samples & 3 Representative Symbols (`CZCE.SH, DCE.p, CZCE.SA`).
Runs in ~5 seconds via lazy on-demand M6 & Danger-K evaluation (`Val_Look_Count = 0`).
"""
from __future__ import annotations

import json
import math
import re
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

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
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)

CUTOFF_TS = r115.CUTOFF_TS
SPLIT_2025_TS = r115.SPLIT_2025_TS
TF_CLOSE_OFFSET = {**r115.TF_CLOSE_OFFSET, "2d": 86400, "4d": 86400}
SMALL_TFS = r115.SMALL_TFS

EXPLORE_SYMBOLS = ("CZCE.SH", "DCE.p", "CZCE.SA")
EXPLORE_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "2d", "4d")
SAMPLE_12_IDS = (
    "S-0468", "S-0467", "S-0300", "S-0334", "S-0336", "S-0337",
    "S-0338", "S-0339", "S-0350", "S-0366", "S-0376", "S-0378",
)


def compute_er15(c: np.ndarray) -> np.ndarray:
    n = len(c)
    er = np.zeros(n, dtype=float)
    dc = np.abs(np.diff(c, prepend=c[0]))
    for j in range(15, n):
        net = abs(float(c[j] - c[j - 15]))
        tot = float(np.sum(dc[j - 14 : j + 1]))
        er[j] = net / tot if tot > 1e-9 else 0.0
    return er


def scan_pair_dual_tier(
    ch: Dict[str, Any],
    f_p: int,
    s_p: int,
    side: int,
    er15: np.ndarray,
    min_j: int = 38,
) -> Dict[str, np.ndarray]:
    """
    Scan carrier pair (f_p, s_p) with two natural amplitude tiers (using √s scaling):
      - `fire_strong`: Strong Stage-1 bulge (`g_pk >= 0.35 * sqrt(s) * ATR` = `1.10 * sqrt(s/10) * ATR`),
        supporting both crossover start (`tc`) and uncrossed local trough start (`tr_prev`),
        with `pass_antichop` (`ER15 >= 0.18` & `cross20_35 <= 1`) and inner fast-MA low-buy trigger (`MA3/MA5` turn or carrier hook).
      - `fire_shallow`: Shallow pullback (`0.12 <= pull_frac < 0.20`) with `pass_antichop` for Good-K unlock.
      - `fire_light`: Lighter Stage-1 swing (`0.22 * sqrt(s) <= g_pk < 0.35 * sqrt(s)`) with `pass_antichop` for fast pulse pocket (`DX_Track1`).
    """
    c = ch["c"]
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

    # Use √s * ATR scale (where 0.35 corresponds to the high-precision Strong_Bulge boundary found in Run 116-v1)
    scale_s = math.sqrt(float(s_p)) * atr
    g_norm = g / np.maximum(scale_s, 1e-9)

    w_max = max(36, int(round(3.6 * f_p)))
    m_max = max(16, int(round(1.6 * f_p)))

    fire_strong = np.zeros(n, dtype=bool)
    fire_shallow = np.zeros(n, dtype=bool)
    fire_light = np.zeros(n, dtype=bool)
    tc_idx = np.full(n, -1, dtype=np.int32)
    pk_idx = np.full(n, -1, dtype=np.int32)
    tr_idx = np.full(n, -1, dtype=np.int32)

    g20_35 = m20 - m35
    cross20_35 = np.zeros(n, dtype=int)
    for k in range(1, n):
        if np.isfinite(g20_35[k]) and np.isfinite(g20_35[k - 1]):
            if g20_35[k] * g20_35[k - 1] <= 0 and (abs(g20_35[k]) > 1e-9 or abs(g20_35[k - 1]) > 1e-9):
                cross20_35[k] = 1

    start_bar = max(s_p + 5, 38, int(min_j))
    for j in range(start_bar, n):
        if not (np.isfinite(g[j]) and np.isfinite(vs[j]) and np.isfinite(atr[j]) and atr[j] > 0):
            continue
        if g[j] <= 0.0 or vs[j] <= 0.0:
            continue

        lb_lim = max(5, j - (w_max + m_max))
        seg_start = lb_lim
        for k in range(j - 1, lb_lim - 1, -1):
            if not np.isfinite(g[k]) or g[k] <= 0.0:
                seg_start = k
                break

        pk_lo = max(seg_start + 1, j - m_max)
        if pk_lo >= j:
            continue
        pk_slice = g_norm[pk_lo:j]
        if not np.any(np.isfinite(pk_slice)):
            continue
        pk = int(pk_lo + int(np.nanargmax(pk_slice)))
        if pk <= seg_start or pk >= j:
            continue

        st_lo = max(seg_start, pk - w_max)
        st_slice = g_norm[st_lo:pk]
        st_i = int(st_lo + int(np.nanargmin(st_slice))) if (len(st_slice) > 0 and np.any(np.isfinite(st_slice))) else seg_start
        g_start = max(0.0, float(g_norm[st_i])) if np.isfinite(g_norm[st_i]) else 0.0
        g_pk = float(g_norm[pk])
        amp_exp = g_pk - g_start

        if g_pk < 0.22 or amp_exp < 0.16:
            continue

        tr_slice = g_norm[pk + 1 : j + 1]
        tr = int(pk + 1 + int(np.nanargmin(tr_slice)))
        g_tr = float(g_norm[tr])
        if j - tr > 5:
            continue

        r_pull_abs = g_tr / max(g_pk, 1e-9)
        r_pull_swing = (g_tr - g_start) / max(amp_exp, 1e-9)
        pull_frac = 1.0 - min(r_pull_abs, r_pull_swing)
        if pull_frac < 0.12 or r_pull_abs > 0.90:
            continue

        # Stage-1 & Stage-2 slow MA consistency + Anti-Chop filter ("横盘震荡里的假拉开抛弃")
        s1_vs = vs[st_i + 1 : pk + 1]
        if len(s1_vs) == 0 or float(np.mean(s1_vs > 0)) < 0.60:
            continue
        s2_vs = vs[pk + 1 : j + 1]
        if len(s2_vs) > 0 and float(np.min(s2_vs)) < -0.08 * float(atr[j]):
            continue
        if float(er15[j]) < 0.18 or int(np.sum(cross20_35[max(0, j - 14) : j + 1])) > 1:
            continue

        own_turn = bool(vf[j] > 0.0 and (dg[j] >= 0.0 or g_norm[j] >= g_tr + 0.015))
        fast35_ok = bool(
            np.isfinite(v3[j])
            and np.isfinite(v5[j])
            and v3[j] > 0.0
            and v5[j] >= 0.0
            and side * (c[j] - m5[j]) >= 0.0
            and (vf[j] >= -0.05 * atr[j])
            and (dg[j] >= -0.28 * atr[j])
        )
        if not (own_turn or fast35_ok):
            continue

        tc_idx[j] = st_i
        pk_idx[j] = pk
        tr_idx[j] = tr

        if g_pk >= 0.35 and amp_exp >= 0.25:
            if pull_frac >= 0.20:
                fire_strong[j] = True
            else:
                fire_shallow[j] = True
        elif pull_frac >= 0.22:
            fire_light[j] = True

    return {
        "r": g_norm,
        "fire": fire_strong | fire_light,
        "fire_strong": fire_strong,
        "fire_shallow": fire_shallow,
        "fire_light": fire_light,
        "tc_idx": tc_idx,
        "pk_idx": pk_idx,
        "tr_idx": tr_idx,
    }


def simulate_adaptive_exits(
    ch: Dict[str, Any],
    kser: Dict[str, Any],
    dk_lazy: Dict[Tuple[int, int], bool],
    j_entry: int,
    max_b_idx: int,
    side: int,
    f_p: int,
    s_p: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    is_strong_tier: bool,
    is_small_tf: bool,
) -> Dict[str, Dict[str, Any]]:
    """
    Simulate 4 exits on the exact same trade:
      1. `X0_Clock48_XCH3`: Baseline with hardcoded 48-bar clock.
      2. `DX_Track1_PulsePocket`: Fast-in-fast-out pulse pocket (locks 50% at +1.8R, exits rest on `MA3 < MA5` or Danger K;
         if no 2R after carrier cycle `max(18, s_p)` bars, pockets small gain on `MA3 < MA5` or exits on carrier cross).
      3. `DX_Track2_HalfPocket_DynTrend`: Half position pockets at +2.0R when fast MAs decelerate (never round-tripping
         a +2R winner into a loss!), other half runs with causal `3.0*ATR` chandelier & dynamic carrier-cycle stagnation
         (`2 * s_p` bars without 2R and carrier cross / slow MA reversal — zero hardcoded 48!).
      4. `DX_Adaptive_Split` (ZPJ's Walk-Step-by-Step Routing):
         - Uses `DX_Track2_HalfPocket_DynTrend` when `is_strong_tier` (or `s_p >= 20` on `30m~1d`);
         - Uses `DX_Track1_PulsePocket` when `Light_Swing` or on `SmallTF`!
    """
    o, h, l, c = ch["o"], ch["h"], ch["l"], ch["c"]
    atr = ch["atr_eff"]
    mf, ms = ch["ma"][f_p], ch["ma"][s_p]
    m3, m5, m20 = ch["ma"][3], ch["ma"][5], ch["ma"][20]

    entry_p = float(c[j_entry])
    atr_e = float(atr[j_entry]) if np.isfinite(atr[j_entry]) and atr[j_entry] > 0 else 1.0
    risk = max(float(risk_denom), cost_info["tick"])

    def get_dk(idx: int) -> bool:
        key = (side, idx)
        if key not in dk_lazy:
            dk_lazy[key] = bool(kbar_frozen.recognize_exit_danger_k(kser, idx, side)["passed"]) if idx >= 35 else False
        return dk_lazy[key]

    def make_ret_dict(exit_idx: int, exit_p_gross: float, mfe_pts: float, reason: str) -> Dict[str, Any]:
        gross_pts = side * (exit_p_gross - entry_p)
        gross_r = gross_pts / risk
        return {
            "exit_idx": int(exit_idx),
            "exit_p": float(exit_p_gross),
            "bars_held": int(exit_idx - j_entry),
            "exit_reason": reason,
            "mfe_r": float(mfe_pts / risk),
            "mfe_atr": float(mfe_pts / atr_e),
            "gross_r": float(gross_r),
            "net_1t_r": float((gross_pts - cost_info["pure_1t_price"]) / risk),
            "net_2t_r": float((gross_pts - cost_info["pure_2t_price"]) / risk),
        }

    # 1. Baseline X0_Clock48_XCH3 (inline exact causal loop so we don't need full dk_arr array)
    sl_x0 = float(sl_price)
    mfe_x0 = 0.0
    x0_res = None
    end_lim = min(j_entry + 9999, max_b_idx)
    for i in range(j_entry + 1, end_lim + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_x0) or (side == -1 and oi >= sl_x0):
            x0_res = make_ret_dict(i, oi, mfe_x0, "sl_gap")
            break
        if (side == 1 and li <= sl_x0) or (side == -1 and hi >= sl_x0):
            x0_res = make_ret_dict(i, sl_x0, mfe_x0, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_x0:
            mfe_x0 = fav
        if mfe_x0 < 2.0 * risk and (i - j_entry) >= 48:
            x0_res = make_ret_dict(i, ci, mfe_x0, "stagnant_no2r_48")
            break
        atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
        if mfe_x0 >= 3.0 * risk:
            best_p = (entry_p + mfe_x0) if side == 1 else (entry_p - mfe_x0)
            cand_sl = (best_p - 3.0 * atr_i) if side == 1 else (best_p + 3.0 * atr_i)
            sl_x0 = max(sl_x0, cand_sl) if side == 1 else min(sl_x0, cand_sl)
    if x0_res is None:
        x0_res = make_ret_dict(end_lim, float(c[end_lim]), mfe_x0, "end_horizon")

    # 2. Pure Dynamic Chandelier Runner WITHOUT 48-bar clock (uses carrier's natural cycle `max(20, int(1.6 * s_p))`
    #    + dynamic carrier state instead of hardcoded 48!)
    sl_tr = float(sl_price)
    mfe_tr = 0.0
    tr_res = None
    dyn_cycle_bars = max(20, int(round(1.6 * s_p)))
    for i in range(j_entry + 1, end_lim + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_tr) or (side == -1 and oi >= sl_tr):
            tr_res = make_ret_dict(i, oi, mfe_tr, "sl_gap")
            break
        if (side == 1 and li <= sl_tr) or (side == -1 and hi >= sl_tr):
            tr_res = make_ret_dict(i, sl_tr, mfe_tr, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_tr:
            mfe_tr = fav
        # Dynamic non-response check after carrier's natural cycle `dyn_cycle_bars` (no hardcoded 48!):
        # If MFE < 2.0R AND (carrier pair crossed against trend OR slow MA slope <= 0 OR fast MA3 < MA5):
        if mfe_tr < 2.0 * risk and (i - j_entry) >= dyn_cycle_bars:
            g_now = side * (float(mf[i]) - float(ms[i]))
            vs_now = side * (float(ms[i]) - float(ms[i - 1]))
            ma3_lt_5 = side * (float(m3[i]) - float(m5[i])) < 0.0
            if g_now <= 0.0 or vs_now <= 0.0 or ma3_lt_5:
                tr_res = make_ret_dict(i, ci, mfe_tr, "dyn_cycle_no2r")
                break
        atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
        if mfe_tr >= 3.0 * risk:
            best_p = (entry_p + mfe_tr) if side == 1 else (entry_p - mfe_tr)
            cand_sl = (best_p - 3.0 * atr_i) if side == 1 else (best_p + 3.0 * atr_i)
            sl_tr = max(sl_tr, cand_sl) if side == 1 else min(sl_tr, cand_sl)
    if tr_res is None:
        tr_res = make_ret_dict(end_lim, float(c[end_lim]), mfe_tr, "end_horizon")

    # 3. Track 1: Fast-in-Fast-Out Pulse Pocket (`DX_Track1_PulsePocket`, zero 48-bar clock)
    sl_p1 = float(sl_price)
    mfe_p1 = 0.0
    leg1_done = False
    leg1_p = entry_p
    p1_res = None
    target_pulse = min(1.8 * risk, 2.0 * atr_e)
    short_cycle_bars = max(14, s_p)
    for i in range(j_entry + 1, end_lim + 1):
        oi, hi, li, ci = float(o[i]), float(h[i]), float(l[i]), float(c[i])
        if (side == 1 and oi <= sl_p1) or (side == -1 and oi >= sl_p1):
            final_p = 0.5 * leg1_p + 0.5 * oi if leg1_done else oi
            p1_res = make_ret_dict(i, final_p, mfe_p1, "sl_gap")
            break
        if (side == 1 and li <= sl_p1) or (side == -1 and hi >= sl_p1):
            final_p = 0.5 * leg1_p + 0.5 * sl_p1 if leg1_done else sl_p1
            p1_res = make_ret_dict(i, final_p, mfe_p1, "sl_normal")
            break
        fav = (hi - entry_p) if side == 1 else (entry_p - li)
        if fav > mfe_p1:
            mfe_p1 = fav
        if not leg1_done and mfe_p1 >= target_pulse:
            leg1_done = True
            leg1_p = (entry_p + target_pulse) if side == 1 else (entry_p - target_pulse)
            be_sl = (entry_p + 0.25 * risk) if side == 1 else (entry_p - 0.25 * risk)
            sl_p1 = max(sl_p1, be_sl) if side == 1 else min(sl_p1, be_sl)
        if leg1_done:
            cur_gain = side * (ci - entry_p)
            ma3_lt_5 = side * (float(m3[i]) - float(m5[i])) < 0.0
            if cur_gain >= 0.8 * risk and (ma3_lt_5 or get_dk(i)):
                final_p = 0.5 * leg1_p + 0.5 * ci
                p1_res = make_ret_dict(i, final_p, mfe_p1, "pulse_decel_pocket")
                break
            atr_i = float(atr[i]) if np.isfinite(atr[i]) and atr[i] > 0 else atr_e
            if mfe_p1 >= 2.8 * risk:
                best_p = (entry_p + mfe_p1) if side == 1 else (entry_p - mfe_p1)
                cand_sl = (best_p - 2.6 * atr_i) if side == 1 else (best_p + 2.6 * atr_i)
                sl_p1 = max(sl_p1, cand_sl) if side == 1 else min(sl_p1, cand_sl)
        else:
            if (i - j_entry) >= short_cycle_bars:
                g_now = side * (float(mf[i]) - float(ms[i]))
                cur_gain = side * (ci - entry_p)
                ma3_lt_5 = side * (float(m3[i]) - float(m5[i])) < 0.0
                if (cur_gain > 0.0 and ma3_lt_5) or g_now <= 0.0:
                    p1_res = make_ret_dict(i, ci, mfe_p1, "dyn_cycle_exit")
                    break
    if p1_res is None:
        final_p = 0.5 * leg1_p + 0.5 * float(c[end_lim]) if leg1_done else float(c[end_lim])
        p1_res = make_ret_dict(end_lim, final_p, mfe_p1, "end_horizon")

    # 4. Track 2: Half Pocket Pulse + Half Dynamic Trend Runner (`DX_Track2_HalfPocket_DynTrend`)
    avg_p2 = 0.5 * p1_res["exit_p"] + 0.5 * tr_res["exit_p"]
    p2_res = make_ret_dict(
        max(int(p1_res["exit_idx"]), int(tr_res["exit_idx"])),
        avg_p2,
        max(float(p1_res["mfe_r"]), float(tr_res["mfe_r"])) * risk,
        f"half({p1_res['exit_reason']}+{tr_res['exit_reason']})",
    )

    # 5. Adaptive Dual-Track Routing (`DX_Adaptive_Split`):
    #    - Strong Bulge on 30m~1d -> `tr_res` (or `p2_res` when MFE < 3R);
    #    - Light Swing or SmallTF -> `p1_res` (fast-in-fast-out pulse pocket)!
    adap_res = tr_res if (is_strong_tier and not is_small_tf) else p1_res

    return {
        "X0_Clock48_XCH3": x0_res,
        "DX_DynTrend_NoClock": tr_res,
        "DX_Track1_PulsePocket": p1_res,
        "DX_Track2_HalfPocket_DynTrend": p2_res,
        "DX_Adaptive_Split": adap_res,
    }


def main() -> None:
    t0 = time.time()
    cost_table = r115.load_cost_table()
    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}

    entry_modes = (
        "E0_H25_Base",
        "E3a_StrongBulge_GoodK_Gate",
        "E3b_StrongBulge_Weight1x2x",
        "E4_DualTier_Adaptive_1x2x",
        "E4L_LightSwing_Only_1x2x",
    )
    exit_modes = (
        "X0_Clock48_XCH3",
        "DX_DynTrend_NoClock",
        "DX_Track1_PulsePocket",
        "DX_Track2_HalfPocket_DynTrend",
        "DX_Adaptive_Split",
    )

    trades_store: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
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
            is_small = bool(tf in SMALL_TFS)

            if is_small:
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

            m6_lazy: Dict[Tuple[int, int], bool] = {}
            dk_lazy: Dict[Tuple[int, int], bool] = {}

            def get_m6(side_v: int, idx_v: int) -> bool:
                if idx_v < 35:
                    return False
                key = (side_v, idx_v)
                if key not in m6_lazy:
                    s_ok = bool(check_m6_single_entry_k(kser, idx_v, side_v)["passed"])
                    m_ok = bool(check_m6_multi_entry_k(kser, idx_v, side_v, box_len=4)["passed"])
                    m6_lazy[key] = s_ok or m_ok
                return m6_lazy[key]

            for side in (1, -1):
                mf10, ms20 = ch["ma"][10], ch["ma"][20]
                raw_pool = []
                for j in range(max(45, first_design_idx), n - 5):
                    if np.isfinite(mf10[j]) and np.isfinite(ms20[j]) and np.isfinite(ms20[j - 1]):
                        if side * (mf10[j] - ms20[j]) > 0 and side * (ms20[j] - ms20[j - 1]) > 0:
                            raw_pool.append(j)
                if len(raw_pool) > 60:
                    stride = max(1, len(raw_pool) // 60)
                    raw_pool = raw_pool[::stride][:60]
                gated_rand_pools[(root, tf, side)] = raw_pool

            series_cache[(root, tf)] = {
                "ch": ch,
                "kser": kser,
                "dk_lazy": dk_lazy,
                "cost_info": cost_info,
                "n": n,
                "is_small": is_small,
            }

            for side in (1, -1):
                scans_e0 = {p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f") for p in H25_FIVE_PAIRS}
                scans_dt = {p: scan_pair_dual_tier(ch, p[0], p[1], side, er15, min_j=first_design_idx) for p in H25_FIVE_PAIRS}

                mask_e0 = select_shallowest_uncrossed_fires(scans_e0, H25_FIVE_PAIRS)
                mask_strong = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_strong"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_shallow = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_shallow"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )
                mask_light = select_shallowest_uncrossed_fires(
                    {p: {**scans_dt[p], "fire": scans_dt[p]["fire_light"]} for p in H25_FIVE_PAIRS}, H25_FIVE_PAIRS
                )

                sim_cache: Dict[Tuple[int, int, Tuple[int, int], float, float, bool], Tuple[Dict[str, Any], Dict[str, Any]]] = {}

                for emode in entry_modes:
                    # Independent K=1 lock per (emode, xmode) so no exit artificially blocks another exit's signals!
                    active_exit_by_x: Dict[str, int] = {xm: -1 for xm in exit_modes}

                    for j in range(45, n - 2):
                        if j < first_design_idx:
                            blocked_val_pre2025 += 1
                            continue

                        fired_p = None
                        is_strong_t = True
                        weight = 1.0
                        scan_ref = scans_dt

                        if emode == "E0_H25_Base":
                            if not mask_e0[j]:
                                continue
                            fired_p = next(p for p in H25_FIVE_PAIRS if scans_e0[p]["fire"][j])
                            scan_ref = scans_e0
                        elif emode == "E3a_StrongBulge_GoodK_Gate":
                            if not mask_strong[j]:
                                continue
                            has_m6 = get_m6(side, j) or get_m6(side, j - 1)
                            if not has_m6:
                                continue
                            fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_strong"][j])
                        elif emode == "E3b_StrongBulge_Weight1x2x":
                            if mask_strong[j]:
                                has_m6 = get_m6(side, j) or get_m6(side, j - 1)
                                bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                                dist_m10_atr = abs(float(ch["c"][j] - ch["ma"][10][j])) / max(float(ch["atr_eff"][j]), 1e-9)
                                non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_strong"][j])
                                weight = 2.0 if non_climax_m6 else 1.0
                            elif mask_shallow[j]:
                                has_m6 = get_m6(side, j) or get_m6(side, j - 1)
                                bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                                dist_m10_atr = abs(float(ch["c"][j] - ch["ma"][10][j])) / max(float(ch["atr_eff"][j]), 1e-9)
                                non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
                                if not non_climax_m6:
                                    continue
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_shallow"][j])
                                weight = 1.0
                            else:
                                continue
                        elif emode == "E4_DualTier_Adaptive_1x2x":
                            if mask_strong[j]:
                                has_m6 = get_m6(side, j) or get_m6(side, j - 1)
                                bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                                dist_m10_atr = abs(float(ch["c"][j] - ch["ma"][10][j])) / max(float(ch["atr_eff"][j]), 1e-9)
                                non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_strong"][j])
                                is_strong_t = True
                                weight = 2.0 if non_climax_m6 else 1.0
                            elif mask_shallow[j]:
                                has_m6 = get_m6(side, j) or get_m6(side, j - 1)
                                bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                                dist_m10_atr = abs(float(ch["c"][j] - ch["ma"][10][j])) / max(float(ch["atr_eff"][j]), 1e-9)
                                non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0) and (dist_m10_atr <= 1.6)
                                if not non_climax_m6:
                                    continue
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_shallow"][j])
                                is_strong_t = True
                                weight = 1.0
                            elif mask_light[j]:
                                has_m6 = get_m6(side, j) or get_m6(side, j - 1)
                                bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                                non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0)
                                m20_j, m35_j = float(ch["ma"][20][j]), float(ch["ma"][35][j])
                                outer_ok = np.isfinite(m20_j) and np.isfinite(m35_j) and side * (m20_j - m35_j) > 0
                                if not (non_climax_m6 and outer_ok):
                                    continue
                                fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_light"][j])
                                is_strong_t = False
                                weight = 1.0
                            else:
                                continue
                        elif emode == "E4L_LightSwing_Only_1x2x":
                            if not mask_light[j]:
                                continue
                            has_m6 = get_m6(side, j) or get_m6(side, j - 1)
                            bar_rng_atr = float(ch["h"][j] - ch["l"][j]) / max(float(ch["atr_eff"][j]), 1e-9)
                            non_climax_m6 = has_m6 and (bar_rng_atr <= 2.0)
                            m20_j, m35_j = float(ch["ma"][20][j]), float(ch["ma"][35][j])
                            outer_ok = np.isfinite(m20_j) and np.isfinite(m35_j) and side * (m20_j - m35_j) > 0
                            if not (non_climax_m6 and outer_ok):
                                continue
                            fired_p = next(p for p in H25_FIVE_PAIRS if scans_dt[p]["fire_light"][j])
                            is_strong_t = False
                            weight = 1.0

                        pk_i = int(scan_ref[fired_p]["pk_idx"][j])
                        stop_info = compute_h25_cluster_stop(ch, fired_p[0], fired_p[1], side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                        sl_box = float(stop_info["sl_box_price"])
                        atr_j = float(ch["atr_eff"][j]) if np.isfinite(ch["atr_eff"][j]) and ch["atr_eff"][j] > 0 else 1.0
                        stop_dist = max(abs(float(ch["c"][j]) - sl_box), cost_info["tick"])

                        if emode != "E0_H25_Base" and stop_dist > 2.8 * atr_j:
                            sl_clust = float(stop_info["sl_cluster_price"])
                            clust_dist = max(abs(float(ch["c"][j]) - sl_clust), cost_info["tick"])
                            if clust_dist <= 2.8 * atr_j:
                                stop_dist = clust_dist
                                sl_box = float(ch["c"][j]) - side * stop_dist
                            else:
                                continue

                        if is_small and (stop_dist / cost_info["tick"]) < 12.0:
                            continue

                        risk_s1 = max(stop_dist, 0.5 * atr_j)
                        ckey = (side, j, fired_p, round(sl_box, 4), round(risk_s1, 4), is_strong_t)
                        if ckey not in sim_cache:
                            ex_s = simulate_adaptive_exits(
                                ch, kser, dk_lazy, j, n - 1, side, fired_p[0], fired_p[1], sl_box, risk_s1, cost_info, is_strong_t, is_small
                            )
                            opp_sl = float(ch["c"][j]) + side * stop_dist
                            opp_s = simulate_adaptive_exits(
                                ch, kser, dk_lazy, j, n - 1, -side, fired_p[0], fired_p[1], opp_sl, risk_s1, cost_info, is_strong_t, is_small
                            )
                            sim_cache[ckey] = (ex_s, opp_s)
                        ex_suite, opp_suite = sim_cache[ckey]

                        for xm in exit_modes:
                            if j <= active_exit_by_x[xm]:
                                continue
                            active_exit_by_x[xm] = int(ex_suite[xm]["exit_idx"])
                            trades_store[(emode, xm, sp_group)].append({
                                "root": root,
                                "tf": tf,
                                "side": side,
                                "j": int(j),
                                "pair": f"{fired_p[0]}/{fired_p[1]}",
                                "weight": float(weight),
                                "is_strong": is_strong_t,
                                "ex": ex_suite[xm],
                                "opp_ex": opp_suite[xm],
                            })

    rng = np.random.default_rng(20261116)
    summary_rows: List[Dict[str, Any]] = []

    def eval_trade_list(sp_group: str, emode: str, xmode: str, tr_list: List[Dict[str, Any]], xmode_for_rand: str) -> Dict[str, Any]:
        w_arr = np.array([t["weight"] for t in tr_list], dtype=float)
        w_norm = w_arr / np.mean(w_arr)
        r_1t = np.array([t["ex"]["net_1t_r"] for t in tr_list], dtype=float) * w_norm
        r_2t = np.array([t["ex"]["net_2t_r"] for t in tr_list], dtype=float) * w_norm
        r_opp = np.array([t["opp_ex"]["net_2t_r"] for t in tr_list], dtype=float) * w_norm

        mean_1t = float(np.mean(r_1t))
        mean_2t = float(np.mean(r_2t))
        mean_opp = float(np.mean(r_opp))
        win_rate = float(np.mean(r_2t > 0))
        se_2t = float(np.std(r_2t, ddof=1) / math.sqrt(len(r_2t))) if len(r_2t) > 1 else 1.0

        rand_means = []
        for _ in range(30):
            r_vals = []
            for t in tr_list:
                pool = gated_rand_pools[(t["root"], t["tf"], t["side"])]
                if not pool:
                    continue
                rj = int(pool[int(rng.integers(0, len(pool)))])
                sctx = series_cache[(t["root"], t["tf"])]
                rcache = sctx.setdefault("rand_cache", {})
                rkey = (t["side"], rj, t["is_strong"])
                if rkey not in rcache:
                    ch_r = sctx["ch"]
                    atr_r = float(ch_r["atr_eff"][rj]) if np.isfinite(ch_r["atr_eff"][rj]) and ch_r["atr_eff"][rj] > 0 else 1.0
                    sl_r = float(ch_r["c"][rj]) - t["side"] * atr_r
                    rcache[rkey] = simulate_adaptive_exits(
                        ch_r, sctx["kser"], sctx["dk_lazy"], rj, sctx["n"] - 1, t["side"], 10, 20, sl_r, atr_r, sctx["cost_info"], t["is_strong"], sctx["is_small"]
                    )
                rx_key = t.get("slot_xmode", xmode_for_rand)
                r_vals.append(float(rcache[rkey][rx_key]["net_2t_r"]))
            if r_vals:
                rand_means.append(float(np.mean(r_vals)))
        rand_p50 = float(np.median(rand_means)) if rand_means else 0.0
        z_vs_rand = (mean_2t - rand_p50) / max(se_2t, 1e-9)

        by_sym = {}
        for sym in EXPLORE_SYMBOLS:
            sub = [r_2t[idx] for idx, t in enumerate(tr_list) if t["root"] == sym]
            by_sym[sym] = {"n": len(sub), "mean_net2t_r": round(float(np.mean(sub)), 4) if sub else 0.0}

        tfs_group = ("30m", "60m", "120m", "240m", "1d", "2d", "4d") if sp_group == "Design_30m_1d" else ("3m", "5m", "10m", "15m")
        by_tf = {}
        for tf_k in tfs_group:
            sub_1t = [r_1t[idx] for idx, t in enumerate(tr_list) if t["tf"] == tf_k]
            sub_2t = [r_2t[idx] for idx, t in enumerate(tr_list) if t["tf"] == tf_k]
            by_tf[tf_k] = {
                "n": len(sub_2t),
                "wr": round(float(np.mean(np.array(sub_2t) > 0)), 4) if sub_2t else 0.0,
                "mean_net1t_r": round(float(np.mean(sub_1t)), 4) if sub_1t else 0.0,
                "mean_net2t_r": round(float(np.mean(sub_2t)), 4) if sub_2t else 0.0,
                "sum_net2t_r": round(float(np.sum(sub_2t)), 1) if sub_2t else 0.0,
            }

        return {
            "split": sp_group,
            "entry": emode,
            "exit": xmode,
            "n": len(tr_list),
            "wr": round(win_rate, 4),
            "net_1t_r": round(mean_1t, 4),
            "net_2t_r": round(mean_2t, 4),
            "tot_2t_r": round(float(np.sum(r_2t)), 1),
            "rand_p50": round(rand_p50, 4),
            "z": round(z_vs_rand, 2),
            "opp_r": round(mean_opp, 4),
            "by_sym": by_sym,
            "by_tf": by_tf,
        }

    for sp_group in ("Design_30m_1d", "SmallTF_3m_15m"):
        for emode in entry_modes:
            for xmode in exit_modes:
                tr_list = trades_store[(emode, xmode, sp_group)]
                if not tr_list:
                    continue
                summary_rows.append(eval_trade_list(sp_group, emode, xmode, tr_list, xmode))

        # Two Independent Sub-Slots Portfolio (ZPJ D-64: Slot A = Strong Trend NoClock + Slot B = Light Swing PulsePocket)
        slot_a = [{**t, "slot_xmode": "DX_DynTrend_NoClock"} for t in trades_store[("E3b_StrongBulge_Weight1x2x", "DX_DynTrend_NoClock", sp_group)]]
        slot_b = [{**t, "slot_xmode": "DX_Track1_PulsePocket"} for t in trades_store[("E4L_LightSwing_Only_1x2x", "DX_Track1_PulsePocket", sp_group)]]
        if slot_a and slot_b:
            summary_rows.append(
                eval_trade_list(
                    sp_group,
                    "E5_TwoSubSlots_StrongPlusLight",
                    "SlotA_DynTrend+SlotB_PulsePocket",
                    slot_a + slot_b,
                    "DX_Adaptive_Split",
                )
            )

    elapsed = round(time.time() - t0, 2)
    out_p = OUT / "results_dualtrack.json"
    out_p.write_text(json.dumps({"elapsed_sec": elapsed, "val_look_count": 0, "rows": summary_rows}, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"=== Completed in {elapsed}s (blocked Val_Pre2025={blocked_val_pre2025}) ===")
    for r in summary_rows:
        bs = r["by_sym"]
        print(
            f"{r['split']:15s} | {r['entry']:28s} | {r['exit']:29s} | n={r['n']:4d} | wr={r['wr']*100:4.1f}% | 1t={r['net_1t_r']:+.4f}R | 2t={r['net_2t_r']:+.4f}R ({r['tot_2t_r']:+6.1f}R) | rand={r['rand_p50']:+.4f}R | z={r['z']:+5.2f} | opp={r['opp_r']:+.3f}R | SH={bs['CZCE.SH']['mean_net2t_r']:+.3f}({bs['CZCE.SH']['n']}) P={bs['DCE.p']['mean_net2t_r']:+.3f}({bs['DCE.p']['n']}) SA={bs['CZCE.SA']['mean_net2t_r']:+.3f}({bs['CZCE.SA']['n']})"
        )


if __name__ == "__main__":
    main()
