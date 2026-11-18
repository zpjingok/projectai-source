#!/usr/bin/env python3
"""
Run 131 (Explore · D-67 Steps 1 ~ 3):
  Module 1 (Step 1 · Slot A Push Diagnostics vs Top 5% Fat-Tail & Forward Whipsaws):
    - On P-G120_Tiered, F-SB1_StepBE, S-B1_StepBE_W25, U3-Wave_Tiered, P-G10m_A2:
      1A) Anatomy of Historical Top 5% Fat-Tail Winners (>= P95) vs Instant Full Stops
          vs Recent 2026-11-09~17 Forward Whipsaw Losses across 4 causal metrics:
          trend_age_bars, slope_keep_ratio (+ ma35_accel), impulse_push_atr, river/TF phase.
      1B) Single-variable filter ablation fixing exits:
          Base, +F0_ShortAgeOnly, +F1_SlopeKeep, +F2_ImpulsePush, +F3_TangleOrFreshPush,
          +F4_No30m (for S-B1 & U3-Wave), +F5_BestCombo. Checks FatTail retention >= 85%.
  Module 2 (Step 2 · Slot D Split Core + S-Trend Mobile Roll):
    - Strictly fixed exact same entry candidates on P-G120_Tiered, U3-Wave_Tiered,
      F-SB1_StepBE, P-G10m_StepBE_W25 (A2), and Run48_Base:
      Compare D1_Wait3R, D2_StepBE, D3_Split50_DecelTP, and D4_Split50_CorePlusSTrendRoll.
      Reports BOTH 1-to-1 paired identical-entry stats and D-65 standalone account metrics.
  Module 3 (Step 3 · 3m / 5m / 10m Ultra-Short Sniper · S-0506 Char_B + 3-Bar Stop):
    - Reproduces STR-V2-0015/S-0506 boxes (21:39 & 22:21 SHFE.ni 3m), checks 0-diff
      causality & mirror symmetry, then tests CharB_Strict, CharB_Tangle, CharB_PushOK,
      SB1_3BarStop, and CharB_Stop6Bar across LowCost6 vs All15_W25 and 3 exits
      (D2_StepBE, D3_Split50_DecelTP, D_MA3_5_10_Stagger) on 3m, 5m, 10m separately.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import sys
import time
import warnings
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN126_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN126_DIR, RUN128_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
kbar_frozen = r123.r118.kbar_frozen

CUTOFF_STR = r128.CUTOFF_STR
CUTOFF_TS = r128.CUTOFF_TS
SPLIT_2025_TS = r128.SPLIT_2025_TS
SPLIT_2026_TS = int(dt.datetime(2026, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS

LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m")
EXTRA_MA_TFS = {"3m", "5m", "10m", "15m", "30m", "60m", "120m"}
SMALL_TFS_SET = set(r123.SMALL_STOP14_TFS)
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}
LOWCOST6_ROOTS = {"SHFE.ni", "INE.sc", "GFEX.lc", "SHFE.sn", "CFFEX.IM", "SHFE.br"}

for _tf_nm in ("3m", "5m", "10m", "15m", "30m", "60m", "120m"):
    core.QUALITY_PRIO[f"Single:{_tf_nm}"] = 0
    core.QUALITY_PRIO[f"CharB:{_tf_nm}"] = 0
    core.QUALITY_PRIO[f"SB1:{_tf_nm}"] = 0
    core.QUALITY_PRIO[f"U3:{_tf_nm}"] = 0


def _ensure_ma3(ch: Dict[str, Any]) -> None:
    """Ensure MA3 is populated in `ch['ma']`."""
    if 3 not in ch["ma"]:
        c = ch["c"]
        n = len(c)
        arr = np.full(n, np.nan, dtype=float)
        if n >= 3:
            cs = np.cumsum(np.insert(c, 0, 0.0))
            arr[2:] = (cs[3:] - cs[:-3]) / 3.0
        ch["ma"][3] = arr


def compute_entry_push_diagnostics(ch: Dict[str, Any], j: int, side: int, rv_state: str) -> Dict[str, Any]:
    """
    Strictly causal (`<= j`) trend push diagnostics at decision bar `j` close:
      - trend_age_bars: consecutive bars with `side * (MA20 - MA35) > 0` up to `j` (max lookback 200)
      - slope_keep_ratio: current 3-bar carrier MA20 slope / recent 12-bar peak MA20 slope
      - ma35_accel: 3-bar change in normalized MA35 slope
      - impulse_push_atr: (latest 9-bar extreme vs prior 12-bar extreme) / ATR[j]
      - is_tangle: `rv_state == 'inside_river_tangle'`
    """
    m20 = ch["ma"][20]
    m35 = ch["ma"][35]
    atr = ch["atr_eff"]
    h = ch["h"]
    l = ch["l"]

    atr_j = float(atr[j])
    if not (np.isfinite(atr_j) and atr_j > 0.0):
        atr_j = 1e-9

    age = 0
    k_lim = max(35, j - 200)
    for k in range(j, k_lim - 1, -1):
        mv20, mv35 = float(m20[k]), float(m35[k])
        if not (np.isfinite(mv20) and np.isfinite(mv35)) or side * (mv20 - mv35) <= 0.0:
            break
        age += 1

    def _norm_slope(ma_arr: np.ndarray, idx: int) -> float:
        if idx < 3 or not (np.isfinite(ma_arr[idx]) and np.isfinite(ma_arr[idx - 3])):
            return 0.0
        at_i = float(atr[idx])
        if not (np.isfinite(at_i) and at_i > 0.0):
            return 0.0
        return float(side * (ma_arr[idx] - ma_arr[idx - 3]) / at_i)

    v20_now = _norm_slope(m20, j)
    v20_peak = 0.05
    for t in range(max(3, j - 12), j + 1):
        s_t = _norm_slope(m20, t)
        if s_t > v20_peak:
            v20_peak = s_t
    slope_keep = v20_now / max(v20_peak, 0.05)

    v35_now = _norm_slope(m35, j)
    v35_prev3 = _norm_slope(m35, j - 3)
    ma35_accel = v35_now - v35_prev3

    if j >= 20:
        if side == 1:
            rec_ext = float(np.max(h[j - 8 : j + 1]))
            prv_ext = float(np.max(h[j - 20 : j - 8]))
            push_atr = (rec_ext - prv_ext) / atr_j
        else:
            rec_ext = float(np.min(l[j - 8 : j + 1]))
            prv_ext = float(np.min(l[j - 20 : j - 8]))
            push_atr = (prv_ext - rec_ext) / atr_j
    else:
        push_atr = 0.0

    return {
        "trend_age_bars": int(age),
        "ma20_slope_atr": round(v20_now, 4),
        "slope_keep_ratio": round(slope_keep, 4),
        "ma35_accel": round(ma35_accel, 4),
        "impulse_push_atr": round(push_atr, 4),
        "river_state": rv_state,
        "is_tangle": bool(rv_state == "inside_river_tangle"),
    }


def precompute_h24_danger_mask(bars: Sequence[Dict[str, Any]], kser: Optional[Dict[str, Any]] = None) -> Dict[int, np.ndarray]:
    """Strictly causal boolean mask of H-24 Danger K for `side in (1, -1)`."""
    n = len(bars)
    if kser is None:
        o = np.array([float(b["open"]) for b in bars], dtype=float)
        h = np.array([float(b["high"]) for b in bars], dtype=float)
        l = np.array([float(b["low"]) for b in bars], dtype=float)
        c = np.array([float(b["close"]) for b in bars], dtype=float)
        kser = kbar_frozen.prepare_kbar_series(o, h, l, c)
    masks: Dict[int, np.ndarray] = {1: np.zeros(n, dtype=bool), -1: np.zeros(n, dtype=bool)}
    for side in (1, -1):
        arr = masks[side]
        for idx in range(25, n):
            if kbar_frozen.recognize_exit_danger_k(kser, idx, side)["passed"]:
                arr[idx] = True
    return masks


def sim_split_roll_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    danger_mask: Optional[np.ndarray] = None,
    allow_roll: bool = False,
    swing_trig_r: float = 1.2,
    half2_ma10_trail: bool = False,
    disable_decel_for_parity: bool = False,
) -> Dict[str, Any]:
    """
    Strictly causal 50/50 split-leg simulator:
      - Core leg (50%): X-CH3_StepBE (+1.4R->-0.35R, +2.0R->+0.15R, >=3R 3-ATR chandelier),
        OR if `half2_ma10_trail=True`, exits on close wrong side of MA10 after Half 1 TP.
        When Swing leg exits via DecelTP, Core SL is promoted to at least entry + 0.15R.
      - Swing leg (50%): exits at open[t+1] when MFE >= `swing_trig_r` AND
        (MA3 crosses wrong side of MA5 OR Close drops wrong side of MA5 OR H-24 Danger K).
      - When `allow_roll=True` (D4): while Core is alive & in profit >= +0.4R and Swing is flat,
        re-enters 50% Swing leg at open[t+1] on pro-trend S-Trend pullback-resumption breakout
        (<= 2 rolls, capped at <= 0.5*1R initial risk via 3-bar fractal stop).
    All PnL and costs are summed in original trade 1R units (`risk_denom`).
    """
    _ensure_ma3(ch)
    o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    m3_a, m5_a, m10_a, m20_a, m35_a = ch["ma"][3], ch["ma"][5], ch["ma"][10], ch["ma"][20], ch["ma"][35]

    tick = float(cost_info["tick"])
    entry_p = float(c_a[j_entry])
    atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else 1.0
    r_denom = max(float(risk_denom), tick)
    end_lim = min(j_entry + 9999, max_idx)

    # Precompute UTC dates helper
    def _settle_leg(leg_frac: float, e_idx: int, e_p: float, x_idx: int, x_p: float) -> Tuple[float, float, float]:
        gr = leg_frac * (side * (x_p - e_p) / r_denom)
        c2t = leg_frac * (float(cost_info["pure_2t_price"]) / r_denom)
        d_e = dt.datetime.fromtimestamp(int(times_c[e_idx]), tz=dt.timezone.utc).date()
        d_x = dt.datetime.fromtimestamp(int(times_c[x_idx]), tz=dt.timezone.utc).date()
        d57_p = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"])
        cd57 = leg_frac * (d57_p / r_denom)
        return gr, gr - c2t, gr - cd57

    tot_gr = 0.0
    tot_2t = 0.0
    tot_d57 = 0.0

    core_alive = True
    core_sl = float(sl_price)
    core_best_fav = 0.0
    core_be_i: Optional[int] = None

    swing_alive = True
    swing_entry_i = j_entry
    swing_entry_p = entry_p
    swing_sl = float(sl_price)
    swing_best_fav = 0.0
    swing_pending_exit = False
    swing_pending_entry = False
    pending_swing_sl = float(sl_price)

    rolls_done = 0
    swing_exits = 0
    half2_ma10_armed = False
    last_exit_i = j_entry
    last_reason = "end_horizon"

    def _close_core(x_idx: int, x_p: float, rsn: str) -> None:
        nonlocal core_alive, tot_gr, tot_2t, tot_d57, last_exit_i, last_reason
        g, n2, nd = _settle_leg(0.5, j_entry, entry_p, x_idx, x_p)
        tot_gr += g
        tot_2t += n2
        tot_d57 += nd
        core_alive = False
        last_exit_i = x_idx
        last_reason = rsn

    def _close_swing(x_idx: int, x_p: float) -> None:
        nonlocal swing_alive, swing_pending_exit, tot_gr, tot_2t, tot_d57, last_exit_i, swing_exits, half2_ma10_armed
        g, n2, nd = _settle_leg(0.5, swing_entry_i, swing_entry_p, x_idx, x_p)
        tot_gr += g
        tot_2t += n2
        tot_d57 += nd
        swing_alive = False
        swing_pending_exit = False
        swing_exits += 1
        last_exit_i = x_idx
        if half2_ma10_trail:
            half2_ma10_armed = True

    core_pending_ma10_exit = False

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
        at_cur = float(at_a[cur_i]) if np.isfinite(at_a[cur_i]) and at_a[cur_i] > 0 else atr_j

        # 1. Execute causal open-of-bar pending transitions scheduled at cur_i - 1 close
        if core_pending_ma10_exit and core_alive:
            if (side == 1 and om <= core_sl) or (side == -1 and om >= core_sl):
                _close_core(cur_i, om, "sl_gap")
            else:
                _close_core(cur_i, om, "ma10_trail")
            if swing_alive:
                _close_swing(cur_i, om)
            break

        if swing_pending_exit and swing_alive:
            # Stop gap takes precedence if worse
            if (side == 1 and om <= swing_sl) or (side == -1 and om >= swing_sl):
                _close_swing(cur_i, om)
            else:
                _close_swing(cur_i, om)

        if swing_pending_entry and (not swing_alive) and core_alive:
            swing_pending_entry = False
            # Do not open roll leg if Core gaps out on this very bar open
            if not ((side == 1 and om <= core_sl) or (side == -1 and om >= core_sl)):
                swing_alive = True
                swing_entry_i = cur_i
                swing_entry_p = om
                swing_sl = float(pending_swing_sl)
                # Bound initial risk of the rolled 0.5x leg to <= 0.5 * 1R
                if side == 1:
                    swing_sl = max(swing_sl, om - r_denom, core_sl)
                    swing_sl = min(swing_sl, om - 2.0 * tick)
                else:
                    swing_sl = min(swing_sl, om + r_denom, core_sl)
                    swing_sl = max(swing_sl, om + 2.0 * tick)
                swing_best_fav = 0.0
                rolls_done += 1

        # 2. Check stop hits during bar cur_i
        if swing_alive:
            if (side == 1 and om <= swing_sl) or (side == -1 and om >= swing_sl):
                _close_swing(cur_i, om)
            elif (side == 1 and lm <= swing_sl) or (side == -1 and hm >= swing_sl):
                _close_swing(cur_i, swing_sl)
            else:
                fav_s = (hm - swing_entry_p) if side == 1 else (swing_entry_p - lm)
                if fav_s > swing_best_fav:
                    swing_best_fav = fav_s

        if core_alive:
            if (side == 1 and om <= core_sl) or (side == -1 and om >= core_sl):
                _close_core(cur_i, om, "sl_gap")
            elif (side == 1 and lm <= core_sl) or (side == -1 and hm >= core_sl):
                _close_core(cur_i, core_sl, "sl_normal")
            else:
                fav_c = (hm - entry_p) if side == 1 else (entry_p - lm)
                if fav_c > core_best_fav:
                    core_best_fav = fav_c

        if not core_alive:
            if swing_alive:
                _close_swing(cur_i, cm)
            break

        # 3. 48-bar stagnant check (matches sim_xch3_stepbe_causal on Core MFE)
        if core_best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            if swing_alive:
                _close_swing(cur_i, cm)
            _close_core(cur_i, cm, "stagnant_no2r_48")
            break

        # 4. Core StepBE + Chandelier ratcheting at bar close (effective cur_i + 1)
        if core_best_fav >= 2.0 * r_denom:
            cand_be = (entry_p + 0.15 * r_denom) if side == 1 else (entry_p - 0.15 * r_denom)
            core_sl = max(core_sl, cand_be) if side == 1 else min(core_sl, cand_be)
            if core_be_i is None and ((side == 1 and core_sl >= entry_p) or (side == -1 and core_sl <= entry_p)):
                core_be_i = cur_i
        elif core_best_fav >= 1.4 * r_denom:
            cand_half = (entry_p - 0.35 * r_denom) if side == 1 else (entry_p + 0.35 * r_denom)
            core_sl = max(core_sl, cand_half) if side == 1 else min(core_sl, cand_half)

        if core_best_fav >= 3.0 * r_denom:
            best_p = (entry_p + core_best_fav) if side == 1 else (entry_p - core_best_fav)
            cand_sl = (best_p - 3.0 * at_cur) if side == 1 else (best_p + 3.0 * at_cur)
            new_sl = max(core_sl, cand_sl) if side == 1 else min(core_sl, cand_sl)
            if new_sl != core_sl:
                if core_be_i is None and ((side == 1 and new_sl >= entry_p) or (side == -1 and new_sl <= entry_p)):
                    core_be_i = cur_i
                core_sl = new_sl

        # 5. End of horizon check
        if cur_i >= end_lim:
            if swing_alive:
                _close_swing(cur_i, cm)
            if core_alive:
                _close_core(cur_i, cm, "end_horizon")
            break

        # Optional Half 2 MA10 trail exit (for Module 3 Staggered exit)
        if half2_ma10_armed and np.isfinite(m10_a[cur_i]) and side * (cm - float(m10_a[cur_i])) < 0.0:
            core_pending_ma10_exit = True
            continue

        # 6. Check Swing DecelTP signal at bar close (effective next bar open)
        if swing_alive and not disable_decel_for_parity:
            m3_i, m5_i = float(m3_a[cur_i]), float(m5_a[cur_i])
            req_fav = (swing_trig_r if rolls_done == 0 else 1.0) * r_denom
            if swing_best_fav >= req_fav and np.isfinite(m3_i) and np.isfinite(m5_i):
                decel_hit = (
                    (side * (m3_i - m5_i) < 0.0)
                    or (side * (cm - m5_i) < 0.0)
                    or (danger_mask is not None and bool(danger_mask[cur_i]))
                )
                if decel_hit:
                    swing_pending_exit = True
                    # Protect Core once half profit is scheduled to be banked
                    cand_be = (entry_p + 0.15 * r_denom) if side == 1 else (entry_p - 0.15 * r_denom)
                    core_sl = max(core_sl, cand_be) if side == 1 else min(core_sl, cand_be)
                    if core_be_i is None:
                        core_be_i = cur_i
                    continue

        # 7. Check D4 Re-Entry Roll while Core in profit >= +0.4R & Swing flat
        if (
            allow_roll
            and (not disable_decel_for_parity)
            and core_alive
            and (not swing_alive)
            and (not swing_pending_exit)
            and rolls_done < 2
            and cur_i < end_lim - 1
            and cur_i >= 35
        ):
            m20_i, m35_i, m5_i, m5_p, m10_i = (
                float(m20_a[cur_i]), float(m35_a[cur_i]), float(m5_a[cur_i]), float(m5_a[cur_i - 1]), float(m10_a[cur_i])
            )
            if (
                np.isfinite(m35_i)
                and side * (cm - entry_p) >= 0.4 * r_denom
                and side * (cm - m35_i) > 0.0
                and side * (m20_i - m35_i) > 0.0
            ):
                # Recent pullback within [cur_i-4..cur_i-1] without closing past MA35
                pb_recent = False
                for pt in range(max(j_entry + 1, cur_i - 4), cur_i):
                    pr_lv = float(l_a[pt] if side == 1 else h_a[pt])
                    if (side * (float(c_a[pt]) - float(m5_a[pt])) <= 0.0) or (side * (pr_lv - float(m10_a[pt])) <= 0.1 * at_cur):
                        pb_recent = True
                        break
                ext3 = float(np.max(h_a[cur_i - 3 : cur_i])) if side == 1 else float(np.min(l_a[cur_i - 3 : cur_i]))
                resume_ok = (
                    pb_recent
                    and (side * (cm - om) >= 0.15 * at_cur)
                    and (side * (cm - m5_i) > 0.0)
                    and (side * (m5_i - m5_p) > 0.0)
                    and (side * (cm - ext3) > 0.0)
                )
                if resume_ok:
                    pending_swing_sl = (
                        (float(np.min(l_a[cur_i - 2 : cur_i + 1])) - tick)
                        if side == 1
                        else (float(np.max(h_a[cur_i - 2 : cur_i + 1])) + tick)
                    )
                    swing_pending_entry = True

        # Ensure initial Swing stop keeps pace with Core StepBE if Swing still open
        if swing_alive and rolls_done == 0:
            swing_sl = max(swing_sl, core_sl) if side == 1 else min(swing_sl, core_sl)

    if core_alive:
        if swing_alive:
            _close_swing(end_lim, float(c_a[end_lim]))
        _close_core(end_lim, float(c_a[end_lim]), "end_horizon")

    stop_ticks = abs(entry_p - float(sl_price)) / tick
    return {
        "exit_idx": int(last_exit_i),
        "exit_close_ts": int(times_c[last_exit_i]),
        "breakeven_idx": int(core_be_i) if core_be_i is not None else None,
        "breakeven_close_ts": int(times_c[core_be_i]) if core_be_i is not None else None,
        "bars_held": int(last_exit_i - j_entry),
        "exit_reason": f"{last_reason}(r={rolls_done})",
        "mfe_r": float(core_best_fav / r_denom),
        "gross_r": float(tot_gr),
        "net_2t_r": float(tot_2t),
        "net_d57_r": float(tot_d57),
        "rolls_done": int(rolls_done),
        "stop_ticks": float(stop_ticks),
        "risk_pts": float(r_denom),
        "entry_p": float(entry_p),
        "stop_pct": float(r_denom / max(abs(entry_p), 1e-9)),
        "one_lot_risk_rmb": float(r_denom * float(cost_info["multiplier"])),
    }


def scan_char_b_micro_nbreak(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    stop_lookback: int = 3,
    min_j: int = 125,
) -> List[Dict[str, Any]]:
    """
    Strictly causal scanner for STR-V2-0015/S-0506 Characterization B (Char_B_MicroNBreak):
      1) Rainbow alignment: side*(MA10 - MA20) > 0, side*(MA20 - MA35) > 0,
         MA20 3-bar slope > 0, MA35 5-bar slope > 0, not counter_river_headwind;
      2) Micro pullback valley in [j-5..j-1] (close/bar paused near MA5/MA10 without closing past MA35);
      3) Pro-trend breakout bar j closing strictly past 4-bar extreme `max(H[j-4:j])` (or min L);
      4) Pierces MA5 (`L <= MA5 < C` for long, mirrored `H >= MA5 > C` for short) with body >= 0.25 ATR;
      5) No long adverse wick (`adverse_wick / range <= 0.30`);
      6) Simultaneously accelerates BOTH MA5 and MA10 (`v5[j] > max(0, v5[j-1] + 0.03)` and
         `v10[j] > max(0, v10[j-1] + 0.02)`).
      Stop: `stop_lookback`-bar extreme (`3` bars default) +/- 1 tick, requiring `stop_dist <= 2.5 ATR`.
    """
    o, h, l, c, atr = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    m5, m10, m20, m35 = ch["ma"][5], ch["ma"][10], ch["ma"][20], ch["ma"][35]
    n = len(c)
    out: List[Dict[str, Any]] = []
    if n <= min_j + 5:
        return out

    v5 = side * (m5 - r124._shift(m5, 1)) / np.maximum(atr, 1e-9)
    v10 = side * (m10 - r124._shift(m10, 1)) / np.maximum(atr, 1e-9)

    for j in range(max(min_j, 40), n):
        atr_j = float(atr[j])
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(m35[j - 5]) and np.isfinite(m10[j])):
            continue
        # 1. Rainbow alignment & slope
        if not (
            side * (float(m10[j]) - float(m20[j])) > 0.0
            and side * (float(m20[j]) - float(m35[j])) > 0.0
            and side * (float(m20[j]) - float(m20[j - 3])) > 0.0
            and side * (float(m35[j]) - float(m35[j - 5])) > 0.0
        ):
            continue

        # 2. Micro pullback in [j-4..j-1] without breaking MA35 close
        pb_ok = False
        ma35_hold = True
        for pt in range(j - 4, j):
            if side * (float(c[pt]) - float(m35[pt])) <= 0.0:
                ma35_hold = False
                break
            if (side * (float(c[pt]) - float(m5[pt])) <= 0.0) or (side * (float(c[pt]) - float(o[pt])) <= 0.0) or (v10[pt] <= 0.02):
                pb_ok = True
        if not (ma35_hold and pb_ok):
            continue

        # 3 & 4 & 5. Breakout, pierce MA5, body >= 0.25 ATR, no long adverse wick
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        rng = hj - lj
        if rng <= 0.0:
            continue
        body_atr = side * (cj - oj) / atr_j
        if body_atr < 0.25:
            continue
        m5_j = float(m5[j])
        if side == 1:
            ext4 = float(np.max(h[j - 4 : j]))
            pierce_ma5 = (lj <= m5_j + 1e-12) and (cj > m5_j)
            adv_wick = (hj - max(oj, cj)) / rng
            break_ok = cj > ext4
        else:
            ext4 = float(np.min(l[j - 4 : j]))
            pierce_ma5 = (hj >= m5_j - 1e-12) and (cj < m5_j)
            adv_wick = (min(oj, cj) - lj) / rng
            break_ok = cj < ext4
        if not (break_ok and pierce_ma5 and adv_wick <= 0.30):
            continue

        # 6. Accelerates BOTH MA5 and MA10
        v5_j, v5_p = float(v5[j]), float(v5[j - 1])
        v10_j, v10_p = float(v10[j]), float(v10[j - 1])
        if not (v5_j > 0.03 and v5_j > v5_p + 0.03 and v10_j > 0.02 and v10_j > v10_p + 0.02):
            continue

        rv = r123.compute_river_state_ch(ch, j, side)
        if rv == "counter_river_headwind":
            continue

        # Tight stop over stop_lookback bars (`3` or `6`)
        lo_k = max(0, j - stop_lookback + 1)
        if side == 1:
            sl_p = float(np.min(l[lo_k : j + 1])) - tick
            stop_dist = max(cj - sl_p, 2.0 * tick)
            sl_p = cj - stop_dist
        else:
            sl_p = float(np.max(h[lo_k : j + 1])) + tick
            stop_dist = max(sl_p - cj, 2.0 * tick)
            sl_p = cj + stop_dist
        stop_atr = stop_dist / atr_j
        if stop_atr > 2.5 + 1e-9:
            continue

        diag = compute_entry_push_diagnostics(ch, j, side, rv)
        tier, _ = r125.classify_tier_1to4(ch, j, side)
        out.append({
            "j": int(j),
            "side": int(side),
            "sl_p": float(sl_p),
            "stop_dist": float(stop_dist),
            "stop_ticks": float(stop_dist / tick),
            "stop_atr": float(stop_atr),
            "risk": float(max(stop_dist, 0.5 * atr_j, tick)),
            "tier": int(tier),
            **diag,
        })
    return out


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """
    Verify:
      1) 50-point causal truncation (0 diffs) for push diagnostics, H-24 mask, split/roll simulator, Char_B;
      2) Exact mirror symmetry (0 diffs) for push diagnostics, split/roll simulator, Char_B;
      3) Exact parity: sim_split_roll_causal(disable_decel_for_parity=True) == sim_xch3_stepbe_causal(step_be=True);
      4) H-24 precompute mask == kbar_frozen.recognize_exit_danger_k;
      5) STR-V2-0015/S-0506 SHFE.ni 3m reproduction check on 21:39 (`1794951540`) & 22:21 (`1794954060`).
    """
    cinfo = cost_table["DCE.p"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@DCE.p", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    off = r123.TF_CLOSE_OFFSET["10m"]
    times_c = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)

    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=r125.EXTRA_SPINE_MAS)
    _ensure_ma3(ch_full)
    dm_full = precompute_h24_danger_mask(bars)
    cb_full_l = {s["j"] for s in scan_char_b_micro_nbreak(ch_full, tick, 1)}
    cb_full_s = {s["j"] for s in scan_char_b_micro_nbreak(ch_full, tick, -1)}

    rng = np.random.default_rng(131)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars) - 20), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=r125.EXTRA_SPINE_MAS)
        _ensure_ma3(ch_t)
        dm_t = precompute_h24_danger_mask(sub)
        rv_f = r123.compute_river_state_ch(ch_full, k, 1)
        rv_t = r123.compute_river_state_ch(ch_t, k, 1)
        if compute_entry_push_diagnostics(ch_full, k, 1, rv_f) != compute_entry_push_diagnostics(ch_t, k, 1, rv_t):
            trunc_diffs += 1
        if bool(dm_full[1][k]) != bool(dm_t[1][k]) or bool(dm_full[-1][k]) != bool(dm_t[-1][k]):
            trunc_diffs += 1
        cb_tl = {s["j"] for s in scan_char_b_micro_nbreak(ch_t, tick, 1)}
        cb_ts = {s["j"] for s in scan_char_b_micro_nbreak(ch_t, tick, -1)}
        if {x for x in cb_full_l if x <= k} != cb_tl or {x for x in cb_full_s if x <= k} != cb_ts:
            trunc_diffs += 1

    # Mirror symmetry
    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    ch_mir = r123.prepare_chart_arrays(mir)
    r124.ensure_extra_mas(ch_mir, periods=r125.EXTRA_SPINE_MAS)
    _ensure_ma3(ch_mir)
    dm_mir = precompute_h24_danger_mask(mir)
    cb_mir_s = {s["j"] for s in scan_char_b_micro_nbreak(ch_mir, tick, -1)}
    cb_mir_l = {s["j"] for s in scan_char_b_micro_nbreak(ch_mir, tick, 1)}
    sym_diffs = len(cb_full_l ^ cb_mir_s) + len(cb_full_s ^ cb_mir_l) + int(np.sum(dm_full[1] != dm_mir[-1]))

    parity_max_diff = 0.0
    roll_sym_diff = 0.0
    for k in ks[:20]:
        rv_f = r123.compute_river_state_ch(ch_full, k, 1)
        rv_m = r123.compute_river_state_ch(ch_mir, k, -1)
        df = compute_entry_push_diagnostics(ch_full, k, 1, rv_f)
        dm_diag = compute_entry_push_diagnostics(ch_mir, k, -1, rv_m)
        if any(abs(float(df[fk]) - float(dm_diag[fk])) > 1e-9 for fk in ("trend_age_bars", "slope_keep_ratio", "ma35_accel", "impulse_push_atr")):
            sym_diffs += 1

        sl_p, r_den, _ = r124.causal_swing_stop(ch_full, k, 1, tick, atr_floor=0.5)
        ref = r128.sim_xch3_stepbe_causal(ch_full, k, len(bars) - 1, 1, sl_p, r_den, cinfo, times_c, step_be=True)
        par = sim_split_roll_causal(
            ch_full, k, len(bars) - 1, 1, sl_p, r_den, cinfo, times_c, disable_decel_for_parity=True
        )
        parity_max_diff = max(parity_max_diff, abs(ref["net_d57_r"] - par["net_d57_r"]))

        # D4 roll simulator symmetry
        d4_f = sim_split_roll_causal(
            ch_full, k, len(bars) - 1, 1, sl_p, r_den, cinfo, times_c, danger_mask=dm_full[1], allow_roll=True
        )
        sl_m, r_m, _ = r124.causal_swing_stop(ch_mir, k, -1, tick, atr_floor=0.5)
        d4_m = sim_split_roll_causal(
            ch_mir, k, len(bars) - 1, -1, sl_m, r_m, cinfo, times_c, danger_mask=dm_mir[-1], allow_roll=True
        )
        roll_sym_diff = max(roll_sym_diff, abs(d4_f["net_d57_r"] - d4_m["net_d57_r"]))

    # STR-V2-0015/S-0506 SHFE.ni 3m check (using latest 3m bars including 2026-11-17 night session)
    ni_bars = sorted(core.load_bars("KQ.i@SHFE.ni", "3m", data_cutoff=None, limit=1000000), key=lambda b: int(b["time"]))[-400:]
    ch_ni = r123.prepare_chart_arrays(ni_bars)
    r124.ensure_extra_mas(ch_ni, periods=r125.EXTRA_SPINE_MAS)
    ni_tick = float(cost_table["SHFE.ni"]["tick"])
    ni_sigs = scan_char_b_micro_nbreak(ch_ni, ni_tick, 1, stop_lookback=3, min_j=125)
    hit_ts = {int(ni_bars[s["j"]]["time"]): s for s in ni_sigs}
    in_window_hits = [
        {"ts": ts, "stop_ticks": round(s["stop_ticks"], 1), "stop_atr": round(s["stop_atr"], 2), "is_tangle": s["is_tangle"]}
        for ts, s in hit_ts.items()
        if 1794950820 <= ts <= 1794954600
    ]

    if trunc_diffs != 0 or sym_diffs != 0 or parity_max_diff > 1e-12 or roll_sym_diff > 1e-12:
        raise AssertionError(
            f"Self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}, parity={parity_max_diff}, roll_sym={roll_sym_diff}"
        )

    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "parity_max_diff": round(parity_max_diff, 14),
        "roll_sym_diff": round(roll_sym_diff, 14),
        "s0506_box1_hit_2139": 1794951540 in hit_ts,
        "s0506_box2_hit_2221": 1794954060 in hit_ts,
        "s0506_window_hits": in_window_hits,
        "passed": True,
    }


def _apply_tier_weight(rec: Dict[str, Any], weight: float) -> Dict[str, Any]:
    """Apply fixed tier weight identically to `r125.scale_trades_by_tier`."""
    nt = dict(rec)
    nt["gross_r"] = float(nt["gross_r"]) * weight
    nt["net_2t_r"] = float(nt["net_2t_r"]) * weight
    nt["net_d57_r"] = float(nt["net_d57_r"]) * weight
    nt["one_lot_risk_rmb"] = float(nt["one_lot_risk_rmb"]) * weight
    nt["stop_pct"] = float(nt["stop_pct"]) / max(weight, 1e-6)
    return nt


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    sec = core.get_symbol_sector(sym)
    name = core.NAME_MAP.get(sym, root)
    is_lowcost6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_times_c: Dict[str, np.ndarray] = {}
    tf_danger: Dict[str, Dict[int, np.ndarray]] = {}
    tf_spans: Dict[str, Tuple[int, int]] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        times_c = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        tf_times_c[tf] = times_c
        tf_spans[tf] = (int(times_c[min(65, len(bars) - 1)]), int(times_c[-1]))
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        tf_prep[tf] = prep
        if tf in EXTRA_MA_TFS:
            ch = r123.prepare_chart_arrays(bars)
            r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
            _ensure_ma3(ch)
            for p_l in (120, 168, 300):
                ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
            tf_ch[tf] = ch
            tf_danger[tf] = precompute_h24_danger_mask(bars)

    # Helpers to cache exit simulations per TF within symbol
    sim_cache: Dict[str, Dict[Tuple[Any, ...], Dict[str, Any]]] = {tf: {} for tf in tf_bars}

    def _sim_exit(tf: str, j_e: int, side: int, sl_p: float, risk: float, mode: str) -> Dict[str, Any]:
        sc = sim_cache[tf]
        ck = (j_e, side, mode, round(sl_p, 8), round(risk, 8))
        v = sc.get(ck)
        if v is None:
            ch = tf_ch[tf]
            tc = tf_times_c[tf]
            bars = tf_bars[tf]
            prep = tf_prep[tf]
            n = len(bars)
            dm = tf_danger[tf][side]
            if mode == "D0_X0":
                v = r124.simulate_x0_record(prep, bars, j_e, side, risk, cost_info, tc, risk / tick)
            elif mode == "D1_Wait3R":
                v = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, step_be=False)
            elif mode == "D2_StepBE":
                v = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, step_be=True)
            elif mode == "D3_Split50_DecelTP":
                v = sim_split_roll_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, danger_mask=dm, allow_roll=False)
            elif mode == "D4_Split50_CorePlusSTrendRoll":
                v = sim_split_roll_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, danger_mask=dm, allow_roll=True)
            elif mode == "D_MA3_5_10_Stagger":
                v = sim_split_roll_causal(
                    ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, danger_mask=dm,
                    allow_roll=False, swing_trig_r=1.0, half2_ma10_trail=True,
                )
            else:
                raise ValueError(f"Unknown mode: {mode}")
            sc[ck] = v
        return v

    # Candidate pools for Module 1 & Module 2:
    # Each entry dict contains metadata + causal entry push diagnostics + base/alt exit results
    m12_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    # Precompute S-B1 and U3 candidates on ("10m", "15m", "30m", "60m")
    sb1_raw: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    u3_raw: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}

    for tf in ("10m", "15m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        bars = tf_bars[tf]
        ch = tf_ch[tf]
        times_c = tf_times_c[tf]
        n = len(bars)
        er15 = r123.r116_p1.compute_er15(ch["c"])
        kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        m6_cache: Dict[Tuple[int, int], bool] = {}
        is_small = tf in SMALL_TFS_SET

        for side in (1, -1):
            # S-B1 raw
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            u2_js = [int(x) for x in (np.where(u2_cand[125 : n - 1])[0] + 125)]
            sb_lst: List[Dict[str, Any]] = []
            for j_b in u2_js:
                mk = (side, j_b)
                if mk not in m6_cache:
                    m6_cache[mk] = r123.r118.check_m6_d62(kser, j_b, side)
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b, side, ch, scans, masks_b1, m6_cache[mk], tick, is_small=is_small)
                if g is None:
                    continue
                _fp, _w, sl_box, risk_b, stop_dist_b = g
                st_ticks = stop_dist_b / tick
                if is_small and st_ticks + 1e-9 < 14.0:
                    continue
                atr_j = float(ch["atr_eff"][j_b])
                w25_ok = atr_j > 0.0 and stop_dist_b <= 2.5 * atr_j
                tier, rv = r125.classify_tier_1to4(ch, j_b, side)
                diag = compute_entry_push_diagnostics(ch, j_b, side, rv)
                sb_lst.append({
                    "j": j_b, "sl_p": float(sl_box), "risk": float(risk_b), "stop_dist": float(stop_dist_b),
                    "st_ticks": float(st_ticks), "w25_ok": w25_ok, "tier": int(tier), "rv": rv, "diag": diag,
                })
            sb1_raw[(tf, side)] = sb_lst

            # U3 raw
            um = r125.compute_universal_masks(ch, side)
            u3_js = [int(x) for x in (np.where(um["u3"][125 : n - 1])[0] + 125)]
            u3_lst: List[Dict[str, Any]] = []
            for j_u in u3_js:
                sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_u, side, tick, atr_floor=0.5)
                if is_small and st_ticks + 1e-9 < 14.0:
                    continue
                tier, rv = r125.classify_tier_1to4(ch, j_u, side)
                diag = compute_entry_push_diagnostics(ch, j_u, side, rv)
                u3_lst.append({
                    "j": j_u, "sl_p": float(sl_p), "risk": float(r_den), "stop_dist": float(r_den),
                    "st_ticks": float(st_ticks), "w25_ok": True, "tier": int(tier), "rv": rv, "diag": diag,
                })
            u3_raw[(tf, side)] = u3_lst

    def _emit_trade(pool_key: str, tf: str, pair_lbl: str, side: int, j_e: int, sl_p: float, risk: float,
                    tier: int, weight: float, diag: Dict[str, Any], exit_mode: str, *, also_pack_exits: bool = False) -> Dict[str, Any]:
        times_c = tf_times_c[tf]
        ex = _sim_exit(tf, j_e, side, sl_p, risk, exit_mode)
        rec = {
            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": pair_lbl,
            "side": side, "j": int(j_e), "entry_close_ts": int(times_c[j_e]),
            "sl_p": float(sl_p), "risk": float(risk), "tier": int(tier), "tier_weight": float(weight),
            **diag, **ex,
        }
        if weight != 1.0:
            rec = _apply_tier_weight(rec, weight)
        if also_pack_exits:
            alt_pack: Dict[str, Dict[str, Any]] = {}
            for am in ("D0_X0", "D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D4_Split50_CorePlusSTrendRoll"):
                if am == "D0_X0":
                    continue
                aex = _sim_exit(tf, j_e, side, sl_p, risk, am)
                arec = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": pair_lbl,
                    "side": side, "j": int(j_e), "entry_close_ts": int(times_c[j_e]),
                    "sl_p": float(sl_p), "risk": float(risk), "tier": int(tier), "tier_weight": float(weight),
                    **diag, **aex,
                }
                if weight != 1.0:
                    arec = _apply_tier_weight(arec, weight)
                alt_pack[am] = arec
            rec["_paired_exits"] = alt_pack
        m12_pools[pool_key].append(rec)
        return rec

    # 1) P-G120_Tiered (`120m` 3-gear + W25 + C2_Tiered + D1_Wait3R)
    if "120m" in tf_bars:
        sigs_120 = ssl._scan_single_chart_gear(tf_prep["120m"], tf_bars["120m"], "120m", sym, name, sec, tick, min_sig_idx=65)
        ch120 = tf_ch["120m"]
        for sg in sigs_120:
            rv = str(sg.get("river_state") or "")
            if rv == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= len(tf_bars["120m"]) - 1:
                continue
            side = int(sg["side"])
            sl_p = float(sg["sl_p"])
            risk = float(sg["risk"])
            stop_dist = abs(float(sg["entry_p"]) - sl_p)
            atr_j = float(ch120["atr_eff"][j_e])
            if not (atr_j > 0.0 and stop_dist <= 2.5 * atr_j):
                continue
            tier, _ = r125.classify_tier_1to4(ch120, j_e, side)
            w = float(TIER_WEIGHTS[tier])
            diag = compute_entry_push_diagnostics(ch120, j_e, side, rv)
            _emit_trade("P-G120_Tiered", "120m", "Single:120m", side, j_e, sl_p, risk, tier, w, diag, "D1_Wait3R", also_pack_exits=True)

    # 2) P-G10m_StepBE_W25 (`A2`: inside_river_tangle + Gear in (1,2) + W25 + D2_StepBE)
    if "10m" in tf_bars:
        sigs_10 = ssl._scan_single_chart_gear(tf_prep["10m"], tf_bars["10m"], "10m", sym, name, sec, tick, min_sig_idx=65)
        ch10 = tf_ch["10m"]
        for sg in sigs_10:
            rv = str(sg.get("river_state") or "")
            gear = int(sg.get("gear", 0))
            if rv != "inside_river_tangle" or gear not in (1, 2):
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= len(tf_bars["10m"]) - 1:
                continue
            side = int(sg["side"])
            sl_p = float(sg["sl_p"])
            risk = float(sg["risk"])
            stop_dist = abs(float(sg["entry_p"]) - sl_p)
            if risk / tick + 1e-9 < 14.0:
                continue
            atr_j = float(ch10["atr_eff"][j_e])
            if not (atr_j > 0.0 and stop_dist <= 2.5 * atr_j):
                continue
            tier, _ = r125.classify_tier_1to4(ch10, j_e, side)
            diag = compute_entry_push_diagnostics(ch10, j_e, side, rv)
            _emit_trade("P-G10m_StepBE_W25", "10m", "Single:10m", side, j_e, sl_p, risk, tier, 1.0, diag, "D2_StepBE", also_pack_exits=True)

    # 3) S-B1_StepBE_W25 (`10m, 15m, 30m` non-counter-river + W25 + D2_StepBE)
    for tf in ("10m", "15m", "30m"):
        if tf not in tf_bars:
            continue
        for side in (1, -1):
            for item in sb1_raw[(tf, side)]:
                if item["rv"] == "counter_river_headwind" or not item["w25_ok"]:
                    continue
                _emit_trade(
                    "S-B1_StepBE_W25", tf, f"SB1:{tf}", side, item["j"], item["sl_p"], item["risk"],
                    item["tier"], 1.0, item["diag"], "D2_StepBE", also_pack_exits=False
                )

    # 4) U3-Wave_Tiered (`10m, 30m, 60m` non-counter-river + C2_Tiered + D1_Wait3R)
    for tf in ("10m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        for side in (1, -1):
            for item in u3_raw[(tf, side)]:
                if item["rv"] == "counter_river_headwind":
                    continue
                w = float(TIER_WEIGHTS[item["tier"]])
                _emit_trade(
                    "U3-Wave_Tiered", tf, f"U3:{tf}", side, item["j"], item["sl_p"], item["risk"],
                    item["tier"], w, item["diag"], "D1_Wait3R", also_pack_exits=True
                )

    # 5) F-SB1_StepBE and Run48_Base (`LIVE_5_FRACTAL_PAIRS`)
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        if mtf not in tf_bars or utf not in tf_bars:
            continue
        ds_M, ds_m = tf_bars[mtf], tf_bars[utf]
        pm = tf_prep[utf]
        ch_m, tc_m = tf_ch[utf], tf_times_c[utf]
        pair_lbl = f"{mtf}->{utf}"
        is_small = utf in SMALL_TFS_SET

        exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
        pM_exec = core.prepare_series(exec_M, include_long_mas=True)
        exec_M_live, _, m2M_live = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=True)
        pM_live = core.prepare_series(exec_M_live, include_long_mas=True)

        # F-SB1_StepBE under A2 Macro M mask
        for side in (1, -1):
            mac_ok = r128.build_macro_ok_mask(pM_live, m2M_live, len(ds_m), side)
            for item in sb1_raw[(utf, side)]:
                j_e = item["j"]
                if not bool(mac_ok[j_e]) or not item["w25_ok"]:
                    continue
                _emit_trade(
                    "F-SB1_StepBE", utf, pair_lbl, side, j_e, item["sl_p"], item["risk"],
                    item["tier"], 1.0, item["diag"], "D2_StepBE", also_pack_exits=True
                )

        # Run48_Base exact signals
        sigs_48, _ = core.generate_d3_minimal_combo_signals(pM_exec, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
        for sg in sigs_48:
            rv_M = core.compute_macro_river_state(pM_exec, sg["T_closed"], sg["side"])
            if rv_M.get("river_state") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= len(ds_m) - 1:
                continue
            risk0 = float(sg["risk"])
            sl_p0 = float(sg["sl_p"])
            stop_ticks = risk0 / tick
            if is_small and stop_ticks + 1e-9 < 14.0:
                continue
            side0 = int(sg["side"])
            rv_micro = r123.compute_river_state_ch(ch_m, j_e, side0)
            diag = compute_entry_push_diagnostics(ch_m, j_e, side0, rv_micro)

            # Canonical Run48 X0
            r_x0 = core.simulate_exit_x2(sg, pm, ds_m, hold_bars_max=48)
            ex_i0 = int(r_x0["exit_idx"])
            gross_r0 = float(r_x0["ret_r"])
            c_2t0 = float(cost_info["pure_2t_price"]) / risk0
            d_e0 = dt.datetime.fromtimestamp(int(tc_m[j_e]), tz=dt.timezone.utc).date()
            d_x0 = dt.datetime.fromtimestamp(int(tc_m[ex_i0]), tz=dt.timezone.utc).date()
            c_d57_0 = float(cost_info["d57_price"] if d_e0 == d_x0 else cost_info["d57_on_price"]) / risk0
            be_i0 = r_x0.get("breakeven_idx")
            rec_x0 = {
                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]),
                "exit_idx": ex_i0, "exit_close_ts": int(tc_m[ex_i0]),
                "breakeven_idx": int(be_i0) if be_i0 is not None else None,
                "breakeven_close_ts": int(tc_m[int(be_i0)]) if be_i0 is not None else None,
                "bars_held": ex_i0 - j_e, "exit_reason": r_x0.get("exit_reason", ""),
                "mfe_r": float(r_x0.get("mfe_r", max(gross_r0, 0.0))),
                "gross_r": gross_r0, "net_2t_r": gross_r0 - c_2t0, "net_d57_r": gross_r0 - c_d57_0,
                "stop_ticks": stop_ticks, "risk_pts": risk0, "entry_p": float(sg["entry_p"]),
                "stop_pct": risk0 / max(float(sg["entry_p"]), 1e-9), "one_lot_risk_rmb": risk0 * float(cost_info["multiplier"]),
                "tier": 1, **diag,
            }
            alt_pack = {"D0_X0": dict(rec_x0)}
            for am in ("D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D4_Split50_CorePlusSTrendRoll"):
                aex = _sim_exit(utf, j_e, side0, sl_p0, risk0, am)
                alt_pack[am] = {
                    "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                    "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]),
                    "sl_p": float(sl_p0), "risk": float(risk0), "tier": 1, **diag, **aex,
                }
            rec_x0["_paired_exits"] = alt_pack
            m12_pools["Run48_Base"].append(rec_x0)

    # =====================================================================
    # Module 3: 3m / 5m / 10m Ultra-Short Sniper (S-0506 Char_B + 3-Bar Stop)
    # =====================================================================
    m3_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    for tf in ("3m", "5m", "10m"):
        if tf not in tf_bars:
            continue
        bars = tf_bars[tf]
        ch = tf_ch[tf]
        tc = tf_times_c[tf]
        n = len(bars)

        # Scan Char_B_3Bar, Char_B_6Bar, and SB1_3BarStop
        cb3_all: List[Dict[str, Any]] = []
        cb6_all: List[Dict[str, Any]] = []
        for side in (1, -1):
            cb3_all.extend(scan_char_b_micro_nbreak(ch, tick, side, stop_lookback=3, min_j=125))
            cb6_all.extend(scan_char_b_micro_nbreak(ch, tick, side, stop_lookback=6, min_j=125))

        er15 = r123.r116_p1.compute_er15(ch["c"])
        kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        sb1_3bar_all: List[Dict[str, Any]] = []
        for side in (1, -1):
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            for j_b in [int(x) for x in (np.where(u2_cand[125 : n - 1])[0] + 125)]:
                m6_ok = r123.r118.check_m6_d62(kser, j_b, side)
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b, side, ch, scans, masks_b1, m6_ok, tick, is_small=False)
                if g is None:
                    continue
                rv = r123.compute_river_state_ch(ch, j_b, side)
                if rv == "counter_river_headwind":
                    continue
                cj = float(ch["c"][j_b])
                atr_j = float(ch["atr_eff"][j_b])
                if side == 1:
                    sl_3 = float(np.min(ch["l"][max(0, j_b - 2) : j_b + 1])) - tick
                    sd_3 = max(cj - sl_3, 2.0 * tick)
                    sl_3 = cj - sd_3
                else:
                    sl_3 = float(np.max(ch["h"][max(0, j_b - 2) : j_b + 1])) + tick
                    sd_3 = max(sl_3 - cj, 2.0 * tick)
                    sl_3 = cj + sd_3
                if atr_j <= 0.0 or sd_3 > 2.5 * atr_j:
                    continue
                tier, _ = r125.classify_tier_1to4(ch, j_b, side)
                diag = compute_entry_push_diagnostics(ch, j_b, side, rv)
                sb1_3bar_all.append({
                    "j": j_b, "side": side, "sl_p": sl_3, "stop_dist": sd_3,
                    "stop_ticks": sd_3 / tick, "risk": max(sd_3, 0.5 * atr_j, tick),
                    "tier": int(tier), **diag,
                })

        def _gate_ok(sig: Dict[str, Any], pool_mode: str) -> bool:
            st_t = float(sig["stop_ticks"])
            rk = float(sig["risk"])
            cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
            if pool_mode == "LowCost6":
                return is_lowcost6 and (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)
            if pool_mode == "All15_CR18":
                return (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)
            if pool_mode == "All15_W25":
                return st_t + 1e-9 >= 14.0
            raise ValueError(pool_mode)

        def _push_m3(key: str, raw_list: Sequence[Dict[str, Any]], pool_mode: str, exit_mode: str, extra_cond: Optional[Callable[[Dict[str, Any]], bool]] = None) -> None:
            for sig in raw_list:
                if extra_cond is not None and not extra_cond(sig):
                    continue
                if not _gate_ok(sig, pool_mode):
                    continue
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                side = int(sig["side"])
                ex = _sim_exit(tf, j_e, side, float(sig["sl_p"]), float(sig["risk"]), exit_mode)
                m3_trades[f"{tf} | {key}"].append({
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"CharB:{tf}",
                    "side": side, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": int(sig["tier"]),
                    **{k: sig[k] for k in ("is_tangle", "slope_keep_ratio", "impulse_push_atr", "trend_age_bars", "river_state")},
                    **ex,
                })

        # Evaluate clean grid per TF (LowCost6 focus + All15 controls)
        for p_mode in ("LowCost6", "All15_CR18", "All15_W25"):
            if p_mode == "LowCost6" and not is_lowcost6:
                continue
            for ex_m in ("D2_StepBE", "D3_Split50_DecelTP", "D_MA3_5_10_Stagger"):
                _push_m3(f"CharB_3Bar | {p_mode} | {ex_m}", cb3_all, p_mode, ex_m)
                _push_m3(f"CharB_Tangle_3Bar | {p_mode} | {ex_m}", cb3_all, p_mode, ex_m, lambda s: bool(s["is_tangle"]))
                _push_m3(
                    f"CharB_PushOK_3Bar | {p_mode} | {ex_m}", cb3_all, p_mode, ex_m,
                    lambda s: (float(s["slope_keep_ratio"]) >= 0.40) and (float(s["impulse_push_atr"]) >= 0.0),
                )
            _push_m3(f"CharB_6BarCtrl | {p_mode} | D2_StepBE", cb6_all, p_mode, "D2_StepBE")
            _push_m3(f"SB1_3BarStop | {p_mode} | D2_StepBE", sb1_3bar_all, p_mode, "D2_StepBE")

    return {
        "root": root,
        "m12_pools": dict(m12_pools),
        "m3_trades": dict(m3_trades),
        "tf_spans": tf_spans,
    }


def _strip_vals(stat: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(stat)
    for rk in ("net2t", "net_d57"):
        if isinstance(out.get(rk), dict) and "vals" in out[rk]:
            sub = dict(out[rk])
            sub.pop("vals", None)
            out[rk] = sub
    return out


def _eval_split(trades: Sequence[Dict[str, Any]], t_a: int, t_b: int) -> Dict[str, Any]:
    ev = r123.evaluate_standalone_account(list(trades), t_a, t_b)
    return _strip_vals(ev) if ev.get("n_trades", 0) > 0 else {"n_trades": 0}


def _trade_key(t: Dict[str, Any]) -> Tuple[str, str, int, int]:
    return (str(t["sym"]), str(t["tf"]), int(t["side"]), int(t["entry_close_ts"]))


def _k1_select(raw_trades: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    sub = sorted(
        raw_trades,
        key=lambda t: (
            int(t["entry_close_ts"]),
            -r123.TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
            str(t.get("sym") or ""),
            str(t.get("pair") or ""),
            int(t.get("side") or 0),
        ),
    )
    acc, _ = core.filter_risk_budget_portfolio(sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
    return acc


def _group_stats(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not rows:
        return {"n": 0}
    def _med(k: str) -> float:
        return round(float(np.median([float(r[k]) for r in rows])), 3)
    def _p25(k: str) -> float:
        return round(float(np.percentile([float(r[k]) for r in rows], 25)), 3)
    def _p75(k: str) -> float:
        return round(float(np.percentile([float(r[k]) for r in rows], 75)), 3)
    return {
        "n": len(rows),
        "avg_d57_r": round(float(np.mean([float(r["net_d57_r"]) for r in rows])), 3),
        "sum_2t_r": round(sum(float(r["net_2t_r"]) for r in rows), 2),
        "tangle_pct": round(sum(1 for r in rows if r["is_tangle"]) / len(rows) * 100.0, 1),
        "age_med": _med("trend_age_bars"),
        "age_p75": _p75("trend_age_bars"),
        "slope_keep_med": _med("slope_keep_ratio"),
        "slope_keep_p25": _p25("slope_keep_ratio"),
        "push_atr_med": _med("impulse_push_atr"),
        "push_atr_p25": _p25("impulse_push_atr"),
        "ma35_acc_med": _med("ma35_accel"),
    }


def _forward_sum_2t(trades: Sequence[Dict[str, Any]]) -> Tuple[int, float, float]:
    """Run K=1 per symbol over accepted trades on >= FORWARD_FREEZE_TS and report (n, win_rate%, sum_net2t_r)."""
    acc = _k1_select([t for t in trades if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS])
    if not acc:
        return 0, 0.0, 0.0
    wins = sum(1 for t in acc if float(t["net_2t_r"]) > 0)
    return len(acc), round(wins / len(acc) * 100.0, 1), round(sum(float(t["net_2t_r"]) for t in acc), 2)


def run_module1(pools: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Module 1: Top 5% Fat-Tail vs Whipsaw Push Diagnostics Anatomy + Single-Variable Filter Ablation."""
    strat_order = ("P-G120_Tiered", "F-SB1_StepBE", "S-B1_StepBE_W25", "U3-Wave_Tiered", "P-G10m_StepBE_W25")
    anatomy: Dict[str, Any] = {}
    ablation: Dict[str, List[Dict[str, Any]]] = {}

    for sname in strat_order:
        raw = pools.get(sname, [])
        if not raw:
            continue
        acc_base = _k1_select(raw)
        p95 = float(np.percentile([float(t["net_d57_r"]) for t in acc_base], 95)) if acc_base else 999.0
        top5 = [t for t in acc_base if float(t["net_d57_r"]) >= p95]
        inst_stop = [t for t in acc_base if float(t.get("mfe_r", 0.0)) < 0.8 and float(t["net_d57_r"]) <= -0.9 * float(t.get("tier_weight", 1.0))]
        fwd_loss = [t for t in acc_base if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS and float(t["net_2t_r"]) < 0.0]

        tf_fwd = {}
        for tf_k in sorted({str(t["tf"]) for t in acc_base}):
            tf_fwd_list = [t for t in acc_base if str(t["tf"]) == tf_k and int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
            if tf_fwd_list:
                tf_fwd[tf_k] = {
                    "n": len(tf_fwd_list),
                    "sum_2t_r": round(sum(float(t["net_2t_r"]) for t in tf_fwd_list), 2),
                }

        anatomy[sname] = {
            "n_acc": len(acc_base),
            "p95_d57_r": round(p95, 2),
            "top5_fattail": _group_stats(top5),
            "instant_stop": _group_stats(inst_stop),
            "forward_loss": _group_stats(fwd_loss),
            "forward_by_tf": tf_fwd,
        }

        top5_keys = {_trade_key(t) for t in top5}
        base_start = min(int(t["entry_close_ts"]) for t in raw)

        # Single-variable filters
        filters: List[Tuple[str, Callable[[Dict[str, Any]], bool]]] = [
            ("Base", lambda r: True),
            ("+F0_ShortAgeOnly (age<=25)", lambda r: int(r["trend_age_bars"]) <= 25),
            ("+F1_SlopeKeep (ratio>=0.40)", lambda r: float(r["slope_keep_ratio"]) >= 0.40),
            ("+F2_ImpulsePush (push>=-0.15)", lambda r: float(r["impulse_push_atr"]) >= -0.15),
            (
                "+F3_TangleOrFreshPush",
                lambda r: bool(r["is_tangle"]) or (float(r["slope_keep_ratio"]) >= 0.55 and float(r["impulse_push_atr"]) >= 0.25),
            ),
        ]
        if sname in ("S-B1_StepBE_W25", "U3-Wave_Tiered"):
            filters.append(("+F4_No30m", lambda r: str(r["tf"]) != "30m"))
        filters.append(
            (
                "+F5_SlopeAndPush (ratio>=0.40 & push>=-0.15)",
                lambda r: (float(r["slope_keep_ratio"]) >= 0.40) and (float(r["impulse_push_atr"]) >= -0.15),
            )
        )
        if sname in ("S-B1_StepBE_W25", "U3-Wave_Tiered"):
            filters.append(
                (
                    "+F6_No30m+SlopeAndPush",
                    lambda r: (str(r["tf"]) != "30m") and (float(r["slope_keep_ratio"]) >= 0.40) and (float(r["impulse_push_atr"]) >= -0.15),
                )
            )

        rows: List[Dict[str, Any]] = []
        for f_name, f_fn in filters:
            sub = [r for r in raw if f_fn(r)]
            if not sub:
                continue
            direct_fat_keep = round(sum(1 for t in top5 if f_fn(t)) / max(len(top5), 1) * 100.0, 1)
            full_s = _eval_split(sub, base_start, CUTOFF_TS)
            pre_s = _eval_split(sub, base_start, SPLIT_2025_TS - 1) if base_start < SPLIT_2025_TS else {"n_trades": 0}
            des_s = _eval_split(sub, max(base_start, SPLIT_2025_TS), CUTOFF_TS)
            acc_sub = _k1_select(sub)
            acc_fat_keep = round(sum(1 for t in acc_sub if _trade_key(t) in top5_keys) / max(len(top5), 1) * 100.0, 1)
            fn, fwr, f2r = _forward_sum_2t(sub)
            rows.append({
                "filter": f_name,
                "fat_direct_keep_pct": direct_fat_keep,
                "fat_acc_keep_pct": acc_fat_keep,
                "Full": full_s,
                "Pre2025": pre_s,
                "Design_2025_2026": des_s,
                "fwd_n": fn,
                "fwd_wr_pct": fwr,
                "fwd_sum_2t_r": f2r,
            })
        ablation[sname] = rows

    return {"anatomy": anatomy, "ablation": ablation}


def _paired_summary(base_list: Sequence[Dict[str, Any]], test_list: Sequence[Dict[str, Any]], top5_mask: Sequence[bool]) -> Dict[str, Any]:
    """Compute exact 1-to-1 paired delta statistics & fat-tail preservation on fixed identical entries."""
    n = len(base_list)
    if n == 0:
        return {"n": 0}
    b_r = np.array([float(t["net_d57_r"]) for t in base_list], dtype=float)
    t_r = np.array([float(t["net_d57_r"]) for t in test_list], dtype=float)
    diff = t_r - b_r
    sd = float(np.std(diff, ddof=1)) if n > 1 else 0.0
    z_paired = round(float(np.mean(diff)) / (sd / math.sqrt(n)), 2) if sd > 1e-9 else 0.0

    # Top 5% fat-tail preservation ratio (`sum(t_r[top5]) / sum(b_r[top5])`)
    m5 = np.array(top5_mask, dtype=bool)
    fat_base = float(np.sum(b_r[m5])) if np.any(m5) else 1.0
    fat_test = float(np.sum(t_r[m5])) if np.any(m5) else 0.0
    fat_keep_pct = round(fat_test / max(fat_base, 1e-6) * 100.0, 1)

    fwd_idx = [i for i, t in enumerate(test_list) if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
    fwd_n = len(fwd_idx)
    fwd_2t = round(sum(float(test_list[i]["net_2t_r"]) for i in fwd_idx), 2)
    fwd_wr = round(sum(1 for i in fwd_idx if float(test_list[i]["net_2t_r"]) > 0) / fwd_n * 100.0, 1) if fwd_n else 0.0

    # Compute fixed-stream equity DD & D-57/2t returns directly on fixed N entries
    sorted_t = sorted(test_list, key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])))
    span_yrs = max(0.05, float(CUTOFF_TS - min(int(x["entry_close_ts"]) for x in sorted_t)) / (365.25 * 86400.0))

    def _fast_curve(rk: str) -> Dict[str, Any]:
        cum = 0.0
        pk = 0.0
        dd = 0.0
        w_l: List[float] = []
        l_l: List[float] = []
        for x in sorted_t:
            v = float(x[rk])
            if v > 0:
                w_l.append(v)
            elif v < 0:
                l_l.append(abs(v))
            cum += v
            if cum > pk:
                pk = cum
            if pk - cum > dd:
                dd = pk - cum
        ret_p = cum * 0.5
        dd_p = dd * 0.5
        ann = ret_p / span_yrs
        eq15 = ann * (15.0 / dd_p) if dd_p > 0.1 else ann
        wr = len(w_l) / len(sorted_t) * 100.0
        pf = sum(w_l) / max(sum(l_l), 1e-6)
        payoff = (float(np.mean(w_l)) if w_l else 0.0) / max(float(np.mean(l_l)) if l_l else 1.0, 1e-6)
        return {
            "sum_r": round(cum, 2), "avg_r": round(cum / len(sorted_t), 4),
            "ann_ret_pct": round(ann, 2), "max_dd_pct": round(dd_p, 2),
            "eq15_ann_pct": round(eq15, 2), "win_rate_pct": round(wr, 1),
            "payoff_ratio": round(payoff, 2), "profit_factor": round(pf, 2),
        }

    return {
        "n": n,
        "span_years": round(span_yrs, 2),
        "net_d57": _fast_curve("net_d57_r"),
        "net2t": _fast_curve("net_2t_r"),
        "paired_delta_d57_r": round(float(np.mean(diff)), 4),
        "paired_z": z_paired,
        "fattail_sum_keep_pct": fat_keep_pct,
        "avg_rolls": round(float(np.mean([float(t.get("rolls_done", 0)) for t in test_list])), 2),
        "fwd_n": fwd_n,
        "fwd_wr_pct": fwd_wr,
        "fwd_sum_2t_r": fwd_2t,
    }


def run_module2(pools: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Module 2: Strictly fixed entry stream across D1_Wait3R, D2_StepBE, D3_Split50_DecelTP, D4_Split50_CorePlusSTrendRoll."""
    strat_order = ("P-G120_Tiered", "U3-Wave_Tiered", "F-SB1_StepBE", "P-G10m_StepBE_W25", "Run48_Base")
    results: Dict[str, Any] = {}

    for sname in strat_order:
        raw = pools.get(sname, [])
        if not raw:
            continue
        # Fix exact same N entries via baseline K=1 per-symbol selection
        acc_fixed = _k1_select(raw)
        if not acc_fixed:
            continue
        p95 = float(np.percentile([float(t["net_d57_r"]) for t in acc_fixed], 95))
        top5_mask = [float(t["net_d57_r"]) >= p95 for t in acc_fixed]

        # Native reference exit for paired delta
        ref_mode = "D1_Wait3R" if sname in ("P-G120_Tiered", "U3-Wave_Tiered") else ("D0_X0" if sname == "Run48_Base" else "D2_StepBE")
        base_paired_list = [t["_paired_exits"][ref_mode] for t in acc_fixed]

        exit_modes = ("D0_X0", "D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D4_Split50_CorePlusSTrendRoll") if sname == "Run48_Base" else (
            "D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D4_Split50_CorePlusSTrendRoll"
        )
        base_start = min(int(t["entry_close_ts"]) for t in raw)

        paired_rows: Dict[str, Any] = {}
        indep_rows: Dict[str, Any] = {}
        for em in exit_modes:
            fixed_trades = [t["_paired_exits"][em] for t in acc_fixed]
            paired_rows[em] = _paired_summary(base_paired_list, fixed_trades, top5_mask)

            # Independent K=1 re-walked D-65 benchmark
            full_raw = [t["_paired_exits"][em] for t in raw]
            fn, fwr, f2r = _forward_sum_2t(full_raw)
            indep_rows[em] = {
                "Full": _eval_split(full_raw, base_start, CUTOFF_TS),
                "Pre2025": _eval_split(full_raw, base_start, SPLIT_2025_TS - 1) if base_start < SPLIT_2025_TS else {"n_trades": 0},
                "Design_2025_2026": _eval_split(full_raw, max(base_start, SPLIT_2025_TS), CUTOFF_TS),
                "fwd_n": fn,
                "fwd_wr_pct": fwr,
                "fwd_sum_2t_r": f2r,
            }

        results[sname] = {
            "fixed_entry_baseline": ref_mode,
            "n_fixed": len(acc_fixed),
            "paired_same_entry": paired_rows,
            "independent_k1": indep_rows,
        }
    return results


def run_module3(m3_trades: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    """Module 3: 3m / 5m / 10m Ultra-Short Sniper D-65 standalone evaluation by timeframe."""
    out: Dict[str, Any] = {}
    for k in sorted(m3_trades.keys()):
        raw = m3_trades[k]
        if not raw:
            continue
        t_start = min(int(t["entry_close_ts"]) for t in raw)
        full_s = _eval_split(raw, t_start, CUTOFF_TS)
        fn, fwr, f2r = _forward_sum_2t(raw)
        des_s = _eval_split(raw, max(t_start, SPLIT_2025_TS), CUTOFF_TS)
        y26_s = _eval_split(raw, max(t_start, SPLIT_2026_TS), CUTOFF_TS)
        out[k] = {
            "Full": full_s,
            "Design_2025_2026": des_s,
            "Y2026": y26_s,
            "fwd_n": fn,
            "fwd_wr_pct": fwr,
            "fwd_sum_2t_r": f2r,
        }
    return out


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    lines = [
        "# Run 131 探索报告：暴利大单与打脸单推进力对决、分仓滚动（底仓长拿+机动仓高抛低吸）与 3m/5m 超短分型回测",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **前向观察窗 (`Forward OOS`)**：`>= 2026-11-09 00:00:00`",
        f"- **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **因果与对称自检 (`PASS`)**：截断 `50` 点差异=`{sc['truncation_diffs']}` / 镜像对称差异=`{sc['symmetry_diffs']}` / `StepBE` 奇偶误差=`{sc['parity_max_diff']:.2e}` / `D4` 滚动对称误差=`{sc['roll_sym_diff']:.2e}`",
        f"- **`STR-V2-0015/S-0506`（`SHFE.ni 3m` 2026-11-17 21:39 & 22:21）样本命中核验**：框 1 (`21:39`) = **`{sc['s0506_box1_hit_2139']}`**，框 2 (`22:21`) = **`{sc['s0506_box2_hit_2221']}`**，窗内总触发 `{len(sc['s0506_window_hits'])}` 次。",
        "",
        "---",
        "## 1. Module 1（Step 1 · Codex 优先级 1）历史 Top 5% 暴利大单 vs 打脸止损单：3 个「趋势还推不推动」指标单变量对决",
        "",
        "### 1A. 四类关键样本组推进力特征解剖（已平仓 `K=1` 基线交易）",
        "| 策略 | 样本组 | 笔数 | 均 `D-57 R` | 年龄中位 (`P75`) | 斜率保持中位 (`P25`) | 新波段前推 ATR 中位 (`P25`) | 大河缠绕占比 | 前向周期分拆 (`>=11-09`) |",
        "| :--- | :--- | ---: | ---: | :---: | :---: | :---: | ---: | :--- |",
    ]

    anat = res["module1"]["anatomy"]
    for sname, ad in anat.items():
        fwd_str = ", ".join(f"{tf}:`{v['n']}笔 {v['sum_2t_r']:+.1f}R`" for tf, v in ad["forward_by_tf"].items()) or "`—`"
        for g_lbl, g_key in (("Top 5% 肥尾单 (>=P95)", "top5_fattail"), ("秒止损单 (MFE<0.8R)", "instant_stop"), ("前向亏损单 (>=11-09)", "forward_loss")):
            gd = ad[g_key]
            if gd["n"] == 0:
                lines.append(f"| `{sname}` (`P95={ad['p95_d57_r']:+.1f}R`) | {g_lbl} | `0` | `—` | `—` | `—` | `—` | `—` | {fwd_str if g_key=='top5_fattail' else ''} |")
            else:
                lines.append(
                    f"| `{sname}` (`P95={ad['p95_d57_r']:+.1f}R`) | {g_lbl} | `{gd['n']}` | `{gd['avg_d57_r']:+.2f}R` | "
                    f"`{gd['age_med']:.0f}` (`{gd['age_p75']:.0f}`) | `{gd['slope_keep_med']:.2f}` (`{gd['slope_keep_p25']:.2f}`) | "
                    f"`{gd['push_atr_med']:+.2f}` (`{gd['push_atr_p25']:+.2f}`) | `{gd['tangle_pct']:.1f}%` | {fwd_str if g_key=='top5_fattail' else ''} |"
                )

    lines.extend([
        "",
        "### 1B. 单变量推进力过滤消融表（固定离场 · 检验肥尾保留率 `>= 85%` 与 `D-65` 账户影响）",
        "| 策略 | 单变量过滤条件 | 笔数 | 肥尾保留 (`直筛 / K=1`) | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / PF | `Pre25` 年化 | `Design25-26` | 前向 `11-09` (`N / 2tR`) |",
        "| :--- | :--- | ---: | :---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | :---: |",
    ])
    for sname, rows in res["module1"]["ablation"].items():
        for row in rows:
            sf = row["Full"]
            if sf.get("n_trades", 0) == 0:
                continue
            d57, n2t = sf["net_d57"], sf["net2t"]
            sp = row["Pre2025"]
            sd = row["Design_2025_2026"]
            p_str = f"`{sp['net_d57']['ann_ret_pct']:+.2f}%`" if sp.get("n_trades") else "`—`"
            d_str = f"`{sd['net_d57']['ann_ret_pct']:+.2f}%`" if sd.get("n_trades") else "`—`"
            lines.append(
                f"| `{sname}` | `{row['filter']}` | `{sf['n_trades']}` | `{row['fat_direct_keep_pct']:.1f}% / {row['fat_acc_keep_pct']:.1f}%` | "
                f"**`{d57['ann_ret_pct']:+.2f}%/y`** | `{n2t['ann_ret_pct']:+.2f}%/y` | `{d57['max_dd_pct']:.1f}%` | "
                f"**`{d57['eq15_ann_pct']:+.2f}%/y`** | `{d57['win_rate_pct']:.1f}% / {d57['profit_factor']:.2f}` | "
                f"{p_str} | {d_str} | `{row['fwd_n']} / {row['fwd_sum_2t_r']:+.2f}R` |"
            )

    lines.extend([
        "",
        "---",
        "## 2. Module 2（Step 2 · Codex 优先级 2）槽位 D 进化：固定同批入场，对比 `50%` 底仓长拿 + `50%` 机动仓高抛低吸滚动",
        "",
        "### 2A. 严格固定完全同批入场 (`N_fixed` 逐笔配对) 对照表",
        "| 策略 (`固定入场N`) | 离场机制 | 均滚动次数 | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / PF | 肥尾金额保留% | 相对基线配对差 (`z`) | 前向 `11-09` (`N / WR / 2tR`) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: |",
    ])
    for sname, md in res["module2"].items():
        for em, pr in md["paired_same_entry"].items():
            d57, n2t = pr["net_d57"], pr["net2t"]
            lines.append(
                f"| `{sname}` (`{md['n_fixed']}`) | `{em}` | `{pr['avg_rolls']:.2f}` | "
                f"**`{d57['ann_ret_pct']:+.2f}%/y`** | `{n2t['ann_ret_pct']:+.2f}%/y` | `{d57['max_dd_pct']:.1f}%` | "
                f"**`{d57['eq15_ann_pct']:+.2f}%/y`** | `{d57['win_rate_pct']:.1f}% / {d57['profit_factor']:.2f}` | "
                f"`{pr['fattail_sum_keep_pct']:.1f}%` | `{pr['paired_delta_d57_r']:+.4f}R ({pr['paired_z']:+.2f})` | "
                f"`{pr['fwd_n']} / {pr['fwd_wr_pct']:.1f}% / {pr['fwd_sum_2t_r']:+.2f}R` |"
            )

    lines.extend([
        "",
        "### 2B. 独立重跑 `K=1` `D-65` 百万账户对照表",
        "| 策略 | 离场机制 | 笔数 | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / PF | `Pre25` 年化 | `Design25-26` | 前向 `11-09 2tR` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: |",
    ])
    for sname, md in res["module2"].items():
        for em, ir in md["independent_k1"].items():
            sf = ir["Full"]
            if sf.get("n_trades", 0) == 0:
                continue
            d57, n2t = sf["net_d57"], sf["net2t"]
            sp, sd = ir["Pre2025"], ir["Design_2025_2026"]
            p_str = f"`{sp['net_d57']['ann_ret_pct']:+.2f}%`" if sp.get("n_trades") else "`—`"
            d_str = f"`{sd['net_d57']['ann_ret_pct']:+.2f}%`" if sd.get("n_trades") else "`—`"
            lines.append(
                f"| `{sname}` | `{em}` | `{sf['n_trades']}` | **`{d57['ann_ret_pct']:+.2f}%/y`** | `{n2t['ann_ret_pct']:+.2f}%/y` | "
                f"`{d57['max_dd_pct']:.1f}%` | **`{d57['eq15_ann_pct']:+.2f}%/y`** | `{d57['win_rate_pct']:.1f}% / {d57['profit_factor']:.2f}` | "
                f"{p_str} | {d_str} | `{ir['fwd_sum_2t_r']:+.2f}R` |"
            )

    lines.extend([
        "",
        "---",
        "## 3. Module 3（Step 3 · 槽位 B+C+D）`3m / 5m / 10m` 超短狙击：沪镍 `S-0506` 刻画 B + 3 根底分型紧止损",
        "",
        "> **重要口径说明**：硬盘上 `3m` / `5m` 行情连续跨度极短（约 `0.15 ~ 0.30y`），短窗折算年化波动极大，须优先核查总净 `R`、`均 R`、`PF` 与回撤后再看折算年化。",
        "",
        "| 周期 · 组合 (`Entry | Pool | Exit`) | 笔数 | 年限 | `D-57 SumR` (`均R`) | `2t SumR` (`均R`) | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` | 胜率 / 盈亏比 | PF | 前向 `11-09` (`N / 2tR`) |",
        "| :--- | ---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ])
    for k, md in res["module3"].items():
        sf = md["Full"]
        if sf.get("n_trades", 0) < 5:
            continue
        d57, n2t = sf["net_d57"], sf["net2t"]
        lines.append(
            f"| `{k}` | `{sf['n_trades']}` | `{sf['span_years']:.2f}y` | `{d57['sum_r']:+.1f}R ({d57['avg_r']:+.3f})` | "
            f"`{n2t['sum_r']:+.1f}R ({n2t['avg_r']:+.3f})` | **`{d57['ann_ret_pct']:+.1f}%/y`** | `{n2t['ann_ret_pct']:+.1f}%/y` | "
            f"`{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.1f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | "
            f"`{d57['profit_factor']:.2f}` | `{md['fwd_n']} / {md['fwd_sum_2t_r']:+.2f}R` |"
        )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()
    sc = run_self_checks(cost_table)
    print(f"[Run 131] Self-check PASS: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(process_symbol_worker, tasks)

    m12_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    m3_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in worker_outs:
        for k, lst in w["m12_pools"].items():
            m12_pools[k].extend(lst)
        for k, lst in w["m3_trades"].items():
            m3_trades[k].extend(lst)

    mod1 = run_module1(m12_pools)
    mod2 = run_module2(m12_pools)
    mod3 = run_module3(m3_trades)

    elapsed = time.time() - t0
    res = {
        "run": 131,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(elapsed, 2),
        "self_checks": sc,
        "module1": mod1,
        "module2": mod2,
        "module3": mod3,
    }

    out_json = RUN_DIR / "results_run131.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")

    print(f"[Run 131] Completed in {elapsed:.1f}s -> {out_json.name} & {out_md.name}")


if __name__ == "__main__":
    main()
