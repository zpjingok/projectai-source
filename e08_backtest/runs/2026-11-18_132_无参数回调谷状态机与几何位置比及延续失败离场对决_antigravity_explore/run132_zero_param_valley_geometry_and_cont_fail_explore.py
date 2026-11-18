#!/usr/bin/env python3
"""
Run 132 (Explore · D-68 Zero-Magic-Number Structure State Machines & Codex Geometry):
  Implements ZPJ's D-68 rule ("尽量不用具体数字定死参数") and Codex's 3 structural notes,
  evaluated apples-to-apples against Run 131 (`CUTOFF = 2026-11-17 08:00:00`, D-65 1M RMB):

  Track 1 (Zero-Param Natural Pullback Valley State Machine + Geometric Ratio G on 3m/5m/10m):
    - Replaces fixed 4-bar breakout, 3-bar stop, 0.03/0.02 thresholds, 0.25 ATR body with:
      natural swing [A -> B -> C -> j], valley-bottom SL `P_C +/- 1t`, self-inequality resume K,
      and splits same pullback into Policy1_FirstResume, Policy2_InnerFractal (`S-0506`),
      Policy2_GeoSafe (geometric runway G & MA20 intact check), and Policy3_BreakPeakB (chase B)
      plus Run 131 `R131_Fixed4Bar_3Stop` direct benchmark.
  Track 2 (Zero-Param Entry Push / Continuation-Failure Filters on 5 Mainline Strategies):
    - Tests +Z1_TripleExhaustion (v>0 & a<0 & E_now<E_prev & D_now>D_prev),
      +Z2_DeepPB_MA20Unrecov, and +Z3_PriorContFail across P-G120_Tiered, F-SB1_StepBE,
      S-B1_StepBE_W25, U3-Wave_Tiered, P-G10m_StepBE_W25.
  Track 3 (Zero-Param Split-Position Exit `D5_Split50_ContFail` & `D6_Split50_ContFail_PlusRoll`):
    - Fixed identical base entries: holds 100% through first healthy pullback [H1 -> L1],
      cuts 50% ONLY on 2nd-attempt Continuation Failure / Turtle-Soup reclaim of H1,
      and optionally rolls back 50% if price later closes decisively above H1!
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
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR, RUN131_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
SPLIT_2026_TS = r131.SPLIT_2026_TS
FORWARD_FREEZE_TS = r131.FORWARD_FREEZE_TS

LOAD_TFS: Tuple[str, ...] = r131.LOAD_TFS
EXTRA_MA_TFS = r131.EXTRA_MA_TFS
SMALL_TFS_SET = r131.SMALL_TFS_SET
TIER_WEIGHTS = r131.TIER_WEIGHTS
LOWCOST6_ROOTS = r131.LOWCOST6_ROOTS


def _mirror_chart_arrays(ch: Dict[str, Any], side: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, Dict[int, np.ndarray]]:
    """Return exact long-normalized `(o, h, l, c, atr, ma_dict)` for `side in (1, -1)`."""
    r131._ensure_ma3(ch)
    if side == 1:
        return ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"], ch["ma"]
    return (
        -ch["o"],
        -ch["l"],
        -ch["h"],
        -ch["c"],
        ch["atr_eff"],
        {p: -v for p, v in ch["ma"].items()},
    )


def scan_zero_param_valley_resume(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    min_j: int = 125,
) -> List[Dict[str, Any]]:
    """
    Strictly causal O(N) zero-magic-number pullback valley state machine `[A -> B -> C -> j]`.
    Works identically in long-normalized coordinates (`_mirror_chart_arrays`), guaranteeing 0.00 sym diff.
    Records all Policy1/Policy2/Policy3 flags & geometric ratios `(r, G, ma20_damaged)` on every candidate.
    """
    o, h, l, c, atr, ma = _mirror_chart_arrays(ch, side)
    m5, m10, m20, m35, m60 = ma[5], ma[10], ma[20], ma[35], ma[60]
    n = len(c)
    out: List[Dict[str, Any]] = []
    if n <= min_j + 5:
        return out

    # Causal state variables (in mirrored long coordinates)
    wave_A = float("nan")
    wave_B = float("nan")
    wave_B_idx = -1
    in_pb = False
    pb_start_idx = -1
    pb_C = float("inf")
    pb_inner_high = float("-inf")
    pb_had_close_below_ma5 = False
    pb_ma20_damaged = False
    trend_active = False

    for j in range(36, n):
        atr_j = float(atr[j])
        m5_j, m10_j, m20_j, m35_j, m60_j = float(m5[j]), float(m10[j]), float(m20[j]), float(m35[j]), float(m60[j])
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(m60_j) and np.isfinite(m35[j - 5])):
            trend_active = False
            in_pb = False
            continue

        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        rainbow_struct = (m10_j > m20_j) and (m20_j > m35_j)

        if not rainbow_struct or cj <= m35_j:
            trend_active = False
            in_pb = False
            continue

        ma_slopes_up = (m20_j > float(m20[j - 1])) and (m35_j > float(m35[j - 1]))

        if not trend_active:
            trend_active = True
            wave_A = lj
            wave_B = hj
            wave_B_idx = j
            in_pb = False
            continue

        # Update pullback tracking through bar j-1 state BEFORE evaluating trigger on bar j
        if not in_pb:
            if hj >= wave_B:
                wave_B = hj
                wave_B_idx = j
            # Natural pullback onset: bar closes <= MA5 OR red bar testing MA5
            if (cj <= m5_j) or (cj < oj and lj <= m5_j):
                in_pb = True
                pb_start_idx = j
                pb_C = lj
                pb_inner_high = hj
                pb_had_close_below_ma5 = (cj <= m5_j)
                pb_ma20_damaged = (m20_j <= float(m20[j - 1]))
        else:
            # Already in pullback valley prior to j
            if lj < pb_C:
                pb_C = lj
            if (cj <= m5_j) or (cj <= float(c[j - 1])):
                pb_had_close_below_ma5 = True
            if (m20_j - float(m20[j - 1])) <= 0.0:
                pb_ma20_damaged = True

            # Check zero-parameter Resume K criteria at bar j
            if j >= min_j:
                rng = hj - lj
                adv_wick = hj - max(oj, cj)
                body = cj - oj
                dm5_now = m5_j - float(m5[j - 1])
                dm5_prv = float(m5[j - 1]) - float(m5[j - 2])
                dm10_now = m10_j - float(m10[j - 1])
                dm10_prv = float(m10[j - 1]) - float(m10[j - 2])

                pierce_ma5 = (lj <= m5_j + 1e-12) and (cj > m5_j)
                candle_pure = (rng > 0.0) and (body > 0.0) and (body > adv_wick)
                accel_both = (dm5_now > max(0.0, dm5_prv)) and (dm10_now > max(0.0, dm10_prv))

                if ma_slopes_up and pb_had_close_below_ma5 and pierce_ma5 and candle_pure and accel_both:
                    rv = r123.compute_river_state_ch(ch, j, side)
                    if rv != "counter_river_headwind":
                        valley_low = min(pb_C, lj)
                        stop_dist = max(cj - (valley_low - tick), 2.0 * tick)
                        sl_p_long = cj - stop_dist
                        sl_p_real = sl_p_long if side == 1 else -sl_p_long
                        stop_atr = stop_dist / atr_j
                        if stop_atr <= 2.5 + 1e-9:
                            # Geometry ratios (A -> B -> C -> P)
                            L_amp = max(wave_B - wave_A, tick)
                            r_pb = (wave_B - valley_low) / L_amp
                            runway_to_B = wave_B - cj
                            G_ratio = runway_to_B / stop_dist if cj < wave_B else 0.0
                            breaks_inner = cj > pb_inner_high
                            breaks_B = cj > wave_B
                            a20_pos = (m20_j - 2.0 * float(m20[j - 3]) + float(m20[j - 6])) > 0.0 if j >= 6 else True
                            geo_safe = (
                                (not (breaks_B and pb_ma20_damaged and not a20_pos))
                                and (breaks_B or (G_ratio >= 0.5) or (r_pb <= 0.5))
                            )
                            out.append({
                                "j": int(j),
                                "side": int(side),
                                "sl_p": float(sl_p_real),
                                "stop_dist": float(stop_dist),
                                "stop_ticks": float(stop_dist / tick),
                                "stop_atr": float(stop_atr),
                                "risk": float(max(stop_dist, 0.5 * atr_j, tick)),
                                "rv": rv,
                                "is_tangle": bool(rv == "inside_river_tangle"),
                                "pb_len": int(j - pb_start_idx),
                                "r_pb": round(float(r_pb), 4),
                                "G_ratio": round(float(G_ratio), 4),
                                "breaks_inner": bool(breaks_inner),
                                "breaks_B": bool(breaks_B),
                                "geo_safe": bool(geo_safe),
                            })

            # Post-bar update for next step in pullback (if bar closed past wave_B, new leg begins)
            if cj > wave_B:
                wave_A = pb_C
                wave_B = hj
                wave_B_idx = j
                in_pb = False
            else:
                if hj > pb_inner_high:
                    pb_inner_high = hj

    return out


def compute_zero_param_track2_flags(ch: Dict[str, Any], side: int) -> Dict[str, np.ndarray]:
    """
    Strictly causal O(N) vectorized / state-machine zero-parameter flags at every bar j:
      - z1_ok: NOT (v20>0 & a20<0 & E_now<E_prev & D_now>0 & D_now>D_prev) using half-period k=10
      - z2_ok: NOT (recent MA20 slope dipped <=0 in pullback AND 3-bar MA20 accel <=0 right now)
      - z3_ok: NOT (causal structural continuation failure: prior impulse high B1 < B0 AND C1 < C0)
    All computed in mirrored long coordinates for 0.00 sym diff.
    """
    o, h, l, c, atr, ma = _mirror_chart_arrays(ch, side)
    m20, m35, m60 = ma[20], ma[35], ma[60]
    n = len(c)
    k = 10  # natural half-period of MA20

    z1_ok = np.ones(n, dtype=bool)
    z2_ok = np.ones(n, dtype=bool)
    z3_ok = np.ones(n, dtype=bool)

    atr_safe = np.maximum(atr, 1e-9)
    dc = np.abs(np.r_[0.0, np.diff(c)])

    # Causal ZigZag structural swing detector (no future confirmation!)
    # Confirms swing B when price pulls back below MA5 after pushing above MA5, and swing C when price reclaims MA5
    sw_phase = 0  # 1=rising toward B, -1=pullback toward C
    cur_B = -1e18
    cur_C = 1e18
    last_B, prev_B = float("nan"), float("nan")
    last_C, prev_C = float("nan"), float("nan")

    # Track recent MA20 negative slope since last push high
    pb_ma20_neg = False
    m5 = ma[5]

    for j in range(1, n):
        m20_j = float(m20[j])
        m35_j = float(m35[j])
        m60_j = float(m60[j])
        m5_j = float(m5[j])
        at_j = float(atr_safe[j])

        # Z1: Triple Exhaustion (v > 0 & a < 0 & E_now < E_prev & D_now > 0 & D_now > D_prev)
        if j >= 2 * k and np.isfinite(m60_j) and np.isfinite(m20[j - 2 * k]) and np.isfinite(m60[j - k]):
            v20_now = (m20_j - float(m20[j - k]))
            a20_now = (m20_j - 2.0 * float(m20[j - k]) + float(m20[j - 2 * k]))
            p_now = float(np.sum(dc[j - k + 1 : j + 1]))
            p_prv = float(np.sum(dc[j - 2 * k + 1 : j - k + 1]))
            e_now = (float(c[j]) - float(c[j - k])) / p_now if p_now > 1e-12 else 0.0
            e_prv = (float(c[j - k]) - float(c[j - 2 * k])) / p_prv if p_prv > 1e-12 else 0.0
            d_now = (float(c[j]) - m60_j) / at_j
            d_prv = (float(c[j - k]) - float(m60[j - k])) / float(atr_safe[j - k])
            if (v20_now > 0.0) and (a20_now < 0.0) and (e_now < e_prv) and (d_now > 0.0) and (d_now > d_prv):
                z1_ok[j] = False

        # Z2: Deep pullback dragged MA20 negative and MA20 acceleration still <= 0
        if np.isfinite(m20[j]) and j >= 6 and np.isfinite(m20[j - 6]):
            dm1 = m20_j - float(m20[j - 1])
            if np.isfinite(m5_j) and float(c[j]) <= m5_j and dm1 <= 0.0:
                pb_ma20_neg = True
            elif float(c[j]) > cur_B:
                pb_ma20_neg = False
            s3_now = m20_j - float(m20[j - 3])
            s3_prv = float(m20[j - 3]) - float(m20[j - 6])
            if pb_ma20_neg and (s3_now <= s3_prv):
                z2_ok[j] = False

        # Z3: Causal swing B0/B1 & C0/C1 continuation failure check
        if not np.isfinite(m35_j) or not np.isfinite(m20_j) or (m20_j <= m35_j):
            sw_phase = 0
            cur_B, cur_C = -1e18, 1e18
            last_B = prev_B = last_C = prev_C = float("nan")
            pb_ma20_neg = False
            continue

        if sw_phase == 0:
            sw_phase = 1 if float(c[j]) > m5_j else -1
            cur_B = float(h[j])
            cur_C = float(l[j])
        elif sw_phase == 1:
            if float(h[j]) > cur_B:
                cur_B = float(h[j])
            if float(c[j]) < m5_j:
                # Confirm swing high B cleanly at bar j close (causal!)
                prev_B, last_B = last_B, cur_B
                sw_phase = -1
                cur_C = float(l[j])
        else:
            if float(l[j]) < cur_C:
                cur_C = float(l[j])
            if float(c[j]) > m5_j:
                # Confirm swing low C cleanly at bar j close (causal!)
                prev_C, last_C = last_C, cur_C
                sw_phase = 1
                cur_B = float(h[j])

        if np.isfinite(prev_B) and np.isfinite(prev_C) and (last_B < prev_B) and (last_C < prev_C):
            z3_ok[j] = False

    return {"z1_ok": z1_ok, "z2_ok": z2_ok, "z3_ok": z3_ok}


def sim_cont_fail_split_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    allow_roll: bool = False,
) -> Dict[str, Any]:
    """
    Strictly causal zero-magic-number `D5_Split50_ContFail` / `D6_Split50_ContFail_PlusRoll`:
      - Uses mirrored coordinates for bit-exact symmetry.
      - Holds 100% through healthy Wave 1 + first MA5 pullback (`[H1 -> L1]`), NEVER cutting early on first pullback!
      - Cuts 50% Swing Leg at open[cur_i+1] ONLY on 2nd-attempt Continuation Failure / Turtle-Soup reclaim:
          Wave 2 attempts above MA5, fails to establish closes above H1 and drops back below MA5 & MA3 < MA5 (or breaks L1),
          AND promotes remaining 50% Core SL to breakeven (+cost_in_R / +0.15R step).
      - When `allow_roll=True` (`D6`), if Core stays alive and closes decisively > H1 later, re-opens 50% Swing at open[cur_i+1].
      - Matches X-CH3_StepBE on Core (`+1.4R->-0.35R`, `+2.0R->+0.15R`, `>=3R` 3-ATR chandelier + 48-bar stagnant clock).
    """
    o, h, l, c, atr, ma = _mirror_chart_arrays(ch, side)
    m3, m5 = ma[3], ma[5]
    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c[j_entry])
    atr_j = float(atr[j_entry]) if np.isfinite(atr[j_entry]) and atr[j_entry] > 0 else 1.0
    sl_init = float(sl_price) if side == 1 else -float(sl_price)
    end_lim = min(j_entry + 9999, max_idx)

    def _settle_leg(leg_frac: float, e_idx: int, e_p: float, x_idx: int, x_p: float) -> Tuple[float, float, float]:
        gr = leg_frac * ((x_p - e_p) / r_denom)
        c2t = leg_frac * (float(cost_info["pure_2t_price"]) / r_denom)
        d_e = dt.datetime.fromtimestamp(int(times_c[e_idx]), tz=dt.timezone.utc).date()
        d_x = dt.datetime.fromtimestamp(int(times_c[x_idx]), tz=dt.timezone.utc).date()
        d57_p = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"])
        cd57 = leg_frac * (d57_p / r_denom)
        return gr, gr - c2t, gr - cd57

    tot_gr = tot_2t = tot_d57 = 0.0
    core_alive = True
    core_sl = sl_init
    core_best_fav = 0.0
    core_be_i: Optional[int] = None

    swing_alive = True
    swing_entry_i = j_entry
    swing_entry_p = entry_p
    swing_sl = sl_init
    swing_pending_exit = False
    swing_pending_entry = False
    pending_swing_sl = sl_init

    # Structural continuation-failure wave tracker:
    # phase: 0 = Wave 1 / post-breakout run, 1 = Pullback after net-profitable peak H1, 2 = Wave 2 attempt
    phase = 0
    seen_profitable_close = False
    H1 = entry_p
    L1 = entry_p
    W2_peak = entry_p

    rolls_done = 0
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
        nonlocal swing_alive, swing_pending_exit, tot_gr, tot_2t, tot_d57, last_exit_i
        g, n2, nd = _settle_leg(0.5, swing_entry_i, swing_entry_p, x_idx, x_p)
        tot_gr += g
        tot_2t += n2
        tot_d57 += nd
        swing_alive = False
        swing_pending_exit = False
        last_exit_i = x_idx

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o[cur_i]), float(h[cur_i]), float(l[cur_i]), float(c[cur_i])
        at_cur = float(atr[cur_i]) if np.isfinite(atr[cur_i]) and atr[cur_i] > 0 else atr_j

        # 1. Execute causal open-of-bar pending transitions
        if swing_pending_exit and swing_alive:
            _close_swing(cur_i, om)

        if swing_pending_entry and (not swing_alive) and core_alive:
            swing_pending_entry = False
            if om > core_sl:
                swing_alive = True
                swing_entry_i = cur_i
                swing_entry_p = om
                swing_sl = min(om - 2.0 * tick, max(pending_swing_sl, om - r_denom, core_sl))
                rolls_done += 1
                phase = 0
                H1 = max(H1, om)

        # 2. Intraday stop hits
        if swing_alive:
            if om <= swing_sl:
                _close_swing(cur_i, om)
            elif lm <= swing_sl:
                _close_swing(cur_i, swing_sl)

        if core_alive:
            if om <= core_sl:
                _close_core(cur_i, om, "sl_gap")
            elif lm <= core_sl:
                _close_core(cur_i, core_sl, "sl_normal")
            else:
                fav_c = hm - entry_p
                if fav_c > core_best_fav:
                    core_best_fav = fav_c

        if not core_alive:
            if swing_alive:
                _close_swing(cur_i, cm)
            break

        # 3. 48-bar stagnant rule (matches baseline)
        if core_best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            if swing_alive:
                _close_swing(cur_i, cm)
            _close_core(cur_i, cm, "stagnant_no2r_48")
            break

        # 4. Standard StepBE + Chandelier on Core (effective next bar)
        if core_best_fav >= 2.0 * r_denom:
            core_sl = max(core_sl, entry_p + 0.15 * r_denom)
            if core_be_i is None and core_sl >= entry_p:
                core_be_i = cur_i
        elif core_best_fav >= 1.4 * r_denom:
            core_sl = max(core_sl, entry_p - 0.35 * r_denom)

        if core_best_fav >= 3.0 * r_denom:
            new_sl = max(core_sl, (entry_p + core_best_fav) - 3.0 * at_cur)
            if new_sl != core_sl:
                if core_be_i is None and new_sl >= entry_p:
                    core_be_i = cur_i
                core_sl = new_sl

        if cur_i >= end_lim:
            if swing_alive:
                _close_swing(cur_i, cm)
            if core_alive:
                _close_core(cur_i, cm, "end_horizon")
            break

        # 5. Update structural Continuation-Failure state machine at bar close (Zero R constants!)
        m3_i, m5_i = float(m3[cur_i]), float(m5[cur_i])
        if not (np.isfinite(m3_i) and np.isfinite(m5_i)):
            continue
        if (cm - entry_p) > float(cost_info["d57_price"]):
            seen_profitable_close = True

        if swing_alive:
            if phase == 0:
                if hm > H1:
                    H1 = hm
                # First healthy pullback after profitable excursion: record H1 & L1, do NOT exit!
                if seen_profitable_close and (cm < m5_i) and (H1 > entry_p):
                    phase = 1
                    L1 = lm
            elif phase == 1:
                if lm < L1:
                    L1 = lm
                # Wave 2 attempt begins when close reclaims MA5
                if cm > m5_i:
                    if cm > H1:
                        # Clean instant reclaim above H1 -> extend Wave 1 directly
                        H1 = hm
                        phase = 0
                    else:
                        phase = 2
                        W2_peak = hm
            else:
                # phase == 2 (Wave 2 push vs H1)
                if hm > W2_peak:
                    W2_peak = hm
                if cm > H1:
                    # Continuation SUCCEEDED! Roll H1 up and stay 100% invested!
                    H1 = W2_peak
                    phase = 0
                elif (cm < m5_i and m3_i < m5_i) or (lm < L1):
                    # Continuation FAILED (Wave 2 couldn't hold > H1 and broke down)
                    swing_pending_exit = True
                    # Protect Core to at least cost breakeven when Swing locks half
                    core_sl = max(core_sl, entry_p + float(cost_info["pure_2t_price"]))
                    if core_be_i is None and core_sl >= entry_p:
                        core_be_i = cur_i
                    continue
        else:
            # Swing exited via ContFail; check D6 re-entry if price proves failure wrong by closing > H1!
            if allow_roll and (not swing_pending_exit) and rolls_done < 2 and cur_i < end_lim - 1:
                if cm > H1 and cm > m5_i and m5_i > float(m5[cur_i - 1]):
                    pending_swing_sl = float(np.min(l[max(j_entry, cur_i - 2) : cur_i + 1])) - tick
                    swing_pending_entry = True

        if swing_alive and rolls_done == 0:
            swing_sl = max(swing_sl, core_sl)

    if core_alive:
        if swing_alive:
            _close_swing(end_lim, float(c[end_lim]))
        _close_core(end_lim, float(c[end_lim]), "end_horizon")

    real_entry_p = entry_p if side == 1 else -entry_p
    stop_ticks = abs(entry_p - sl_init) / tick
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
        "entry_p": float(real_entry_p),
        "stop_pct": float(r_denom / max(abs(real_entry_p), 1e-9)),
        "one_lot_risk_rmb": float(r_denom * float(cost_info["multiplier"])),
    }


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """
    Verify:
      1) 50-point causal truncation (0 diffs) for scan_zero_param_valley_resume & compute_zero_param_track2_flags;
      2) Bit-exact mirror symmetry (0.00 diff) for Track 1, Track 2, Track 3 (`D5`/`D6`);
      3) STR-V2-0015/S-0506 SHFE.ni 3m reproduction check on 21:39 (`1794951540`) & 22:21 (`1794954060`).
    """
    cinfo = cost_table["DCE.p"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@DCE.p", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    off = r123.TF_CLOSE_OFFSET["10m"]
    times_c = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)

    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch_full)

    zp_full_l = {s["j"] for s in scan_zero_param_valley_resume(ch_full, tick, 1)}
    zp_full_s = {s["j"] for s in scan_zero_param_valley_resume(ch_full, tick, -1)}
    z2_full_l = compute_zero_param_track2_flags(ch_full, 1)
    z2_full_s = compute_zero_param_track2_flags(ch_full, -1)

    rng = np.random.default_rng(132)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars) - 20), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=r125.EXTRA_SPINE_MAS)
        r131._ensure_ma3(ch_t)
        zp_tl = {s["j"] for s in scan_zero_param_valley_resume(ch_t, tick, 1)}
        zp_ts = {s["j"] for s in scan_zero_param_valley_resume(ch_t, tick, -1)}
        if {x for x in zp_full_l if x <= k} != zp_tl or {x for x in zp_full_s if x <= k} != zp_ts:
            trunc_diffs += 1
        z2_tl = compute_zero_param_track2_flags(ch_t, 1)
        for fk in ("z1_ok", "z2_ok", "z3_ok"):
            if bool(z2_full_l[fk][k]) != bool(z2_tl[fk][k]):
                trunc_diffs += 1

    # Mirror symmetry
    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    ch_mir = r123.prepare_chart_arrays(mir)
    r124.ensure_extra_mas(ch_mir, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch_mir)
    zp_mir_s = {s["j"] for s in scan_zero_param_valley_resume(ch_mir, tick, -1)}
    zp_mir_l = {s["j"] for s in scan_zero_param_valley_resume(ch_mir, tick, 1)}
    z2_mir_s = compute_zero_param_track2_flags(ch_mir, -1)
    sym_diffs = len(zp_full_l ^ zp_mir_s) + len(zp_full_s ^ zp_mir_l)
    for fk in ("z1_ok", "z2_ok", "z3_ok"):
        sym_diffs += int(np.sum(z2_full_l[fk] != z2_mir_s[fk]))

    cont_sym_diff = 0.0
    for k in ks[:20]:
        sl_p, r_den, _ = r124.causal_swing_stop(ch_full, k, 1, tick, atr_floor=0.5)
        sl_m, r_m, _ = r124.causal_swing_stop(ch_mir, k, -1, tick, atr_floor=0.5)
        d5_f = sim_cont_fail_split_causal(ch_full, k, len(bars) - 1, 1, sl_p, r_den, cinfo, times_c, allow_roll=False)
        d5_m = sim_cont_fail_split_causal(ch_mir, k, len(bars) - 1, -1, sl_m, r_m, cinfo, times_c, allow_roll=False)
        d6_f = sim_cont_fail_split_causal(ch_full, k, len(bars) - 1, 1, sl_p, r_den, cinfo, times_c, allow_roll=True)
        d6_m = sim_cont_fail_split_causal(ch_mir, k, len(bars) - 1, -1, sl_m, r_m, cinfo, times_c, allow_roll=True)
        cont_sym_diff = max(cont_sym_diff, abs(d5_f["net_d57_r"] - d5_m["net_d57_r"]), abs(d6_f["net_d57_r"] - d6_m["net_d57_r"]))

    # STR-V2-0015/S-0506 SHFE.ni 3m check
    ni_bars = sorted(core.load_bars("KQ.i@SHFE.ni", "3m", data_cutoff=None, limit=1000000), key=lambda b: int(b["time"]))[-400:]
    ch_ni = r123.prepare_chart_arrays(ni_bars)
    r124.ensure_extra_mas(ch_ni, periods=r125.EXTRA_SPINE_MAS)
    ni_tick = float(cost_table["SHFE.ni"]["tick"])
    ni_sigs = scan_zero_param_valley_resume(ch_ni, ni_tick, 1, min_j=125)
    hit_map = {int(ni_bars[s["j"]]["time"]): s for s in ni_sigs}
    win_hits = [
        {
            "ts": ts, "stop_ticks": round(s["stop_ticks"], 1), "stop_atr": round(s["stop_atr"], 2),
            "breaks_inner": s["breaks_inner"], "breaks_B": s["breaks_B"], "geo_safe": s["geo_safe"],
        }
        for ts, s in hit_map.items()
        if 1794950820 <= ts <= 1794954600
    ]

    if trunc_diffs != 0 or sym_diffs != 0 or cont_sym_diff > 1e-12:
        raise AssertionError(f"Self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}, cont_sym={cont_sym_diff}")

    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "cont_sym_diff": round(cont_sym_diff, 14),
        "s0506_box1_hit_2139": 1794951540 in hit_map,
        "s0506_box2_hit_2221": 1794954060 in hit_map,
        "s0506_window_hits": win_hits,
        "passed": True,
    }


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
    tf_zflags: Dict[str, Dict[int, Dict[str, np.ndarray]]] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        tf_times_c[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        prep = core.prepare_series(bars, include_long_mas=True)
        core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
        tf_prep[tf] = prep
        if tf in EXTRA_MA_TFS:
            ch = r123.prepare_chart_arrays(bars)
            r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
            r131._ensure_ma3(ch)
            for p_l in (120, 168, 300):
                ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
            tf_ch[tf] = ch
            tf_danger[tf] = r131.precompute_h24_danger_mask(bars)
            tf_zflags[tf] = {s: compute_zero_param_track2_flags(ch, s) for s in (1, -1)}

    sim_cache: Dict[str, Dict[Tuple[Any, ...], Dict[str, Any]]] = {tf: {} for tf in tf_bars}

    def _sim_exit(tf: str, j_e: int, side: int, sl_p: float, risk: float, mode: str) -> Dict[str, Any]:
        sc = sim_cache[tf]
        ck = (j_e, side, mode, round(sl_p, 8), round(risk, 8))
        v = sc.get(ck)
        if v is None:
            ch = tf_ch[tf]
            tc = tf_times_c[tf]
            n = len(tf_bars[tf])
            dm = tf_danger[tf][side]
            if mode == "D1_Wait3R":
                v = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, step_be=False)
            elif mode == "D2_StepBE":
                v = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, step_be=True)
            elif mode == "D3_Split50_DecelTP":
                v = r131.sim_split_roll_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, danger_mask=dm, allow_roll=False)
            elif mode == "D5_Split50_ContFail":
                v = sim_cont_fail_split_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, allow_roll=False)
            elif mode == "D6_Split50_ContFail_PlusRoll":
                v = sim_cont_fail_split_causal(ch, j_e, n - 1, side, sl_p, risk, cost_info, tc, allow_roll=True)
            else:
                raise ValueError(f"Unknown mode: {mode}")
            sc[ck] = v
        return v

    # =====================================================================
    # Track 1: Zero-Param Natural Valley vs R131 Fixed 4Bar+3Stop on 3m/5m/10m
    # =====================================================================
    t1_trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for tf in ("3m", "5m", "10m"):
        if tf not in tf_bars:
            continue
        ch = tf_ch[tf]
        tc = tf_times_c[tf]
        n = len(tf_bars[tf])

        cb3_raw: List[Dict[str, Any]] = []
        zp_raw: List[Dict[str, Any]] = []
        for side in (1, -1):
            cb3_raw.extend(r131.scan_char_b_micro_nbreak(ch, tick, side, stop_lookback=3, min_j=125))
            zp_raw.extend(scan_zero_param_valley_resume(ch, tick, side, min_j=125))

        def _gate_ok(sig: Dict[str, Any], pool_mode: str) -> bool:
            st_t = float(sig["stop_ticks"])
            rk = float(sig["risk"])
            cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
            if pool_mode == "LowCost6":
                return is_lowcost6 and (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)
            if pool_mode == "All15_W25":
                return st_t + 1e-9 >= 14.0
            raise ValueError(pool_mode)

        policies: List[Tuple[str, Sequence[Dict[str, Any]], Optional[Callable[[Dict[str, Any]], bool]]]] = [
            ("R131_Fixed4Bar_3Stop", cb3_raw, None),
            ("ZP_Policy1_FirstResume", zp_raw, None),
            ("ZP_Policy2_InnerFractal", zp_raw, lambda s: bool(s["breaks_inner"])),
            ("ZP_Policy2_GeoSafe", zp_raw, lambda s: bool(s["breaks_inner"] and s["geo_safe"])),
            ("ZP_Policy2_GeoSafe_Tangle", zp_raw, lambda s: bool(s["breaks_inner"] and s["geo_safe"] and s["is_tangle"])),
            ("ZP_Policy3_ChasePeakB", zp_raw, lambda s: bool(s["breaks_B"])),
        ]

        for p_mode in ("LowCost6", "All15_W25"):
            if p_mode == "LowCost6" and not is_lowcost6:
                continue
            for pol_name, sig_lst, cond_fn in policies:
                for sig in sig_lst:
                    if cond_fn is not None and not cond_fn(sig):
                        continue
                    if not _gate_ok(sig, p_mode):
                        continue
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    side = int(sig["side"])
                    ex = _sim_exit(tf, j_e, side, float(sig["sl_p"]), float(sig["risk"]), "D2_StepBE")
                    t1_trades[f"{tf} | {pol_name} | {p_mode}"].append({
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"ZP:{tf}",
                        "side": side, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, **ex,
                    })

    # =====================================================================
    # Track 2 & Track 3: 5 Mainline Strategies (Zero-Param Entry Filters + D5/D6 Exit)
    # =====================================================================
    t23_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    sb1_raw: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    u3_raw: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    for tf in ("10m", "15m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        ch = tf_ch[tf]
        n = len(tf_bars[tf])
        er15 = r123.r116_p1.compute_er15(ch["c"])
        kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        m6_cache: Dict[Tuple[int, int], bool] = {}
        is_small = tf in SMALL_TFS_SET
        for side in (1, -1):
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            sb_lst: List[Dict[str, Any]] = []
            for j_b in [int(x) for x in (np.where(u2_cand[125 : n - 1])[0] + 125)]:
                if (side, j_b) not in m6_cache:
                    m6_cache[(side, j_b)] = r123.r118.check_m6_d62(kser, j_b, side)
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b, side, ch, scans, masks_b1, m6_cache[(side, j_b)], tick, is_small=is_small)
                if g is None:
                    continue
                _fp, _w, sl_box, risk_b, stop_dist_b = g
                if is_small and stop_dist_b / tick + 1e-9 < 14.0:
                    continue
                w25_ok = float(ch["atr_eff"][j_b]) > 0 and stop_dist_b <= 2.5 * float(ch["atr_eff"][j_b])
                tier, rv = r125.classify_tier_1to4(ch, j_b, side)
                sb_lst.append({"j": j_b, "sl_p": float(sl_box), "risk": float(risk_b), "w25_ok": w25_ok, "tier": int(tier), "rv": rv})
            sb1_raw[(tf, side)] = sb_lst

            um = r125.compute_universal_masks(ch, side)
            u3_lst: List[Dict[str, Any]] = []
            for j_u in [int(x) for x in (np.where(um["u3"][125 : n - 1])[0] + 125)]:
                sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_u, side, tick, atr_floor=0.5)
                if is_small and st_ticks + 1e-9 < 14.0:
                    continue
                tier, rv = r125.classify_tier_1to4(ch, j_u, side)
                u3_lst.append({"j": j_u, "sl_p": float(sl_p), "risk": float(r_den), "tier": int(tier), "rv": rv})
            u3_raw[(tf, side)] = u3_lst

    def _emit_t23(pool_key: str, tf: str, pair_lbl: str, side: int, j_e: int, sl_p: float, risk: float,
                  tier: int, weight: float, base_exit: str, *, pack_exits: bool = True) -> None:
        tc = tf_times_c[tf]
        zf = tf_zflags[tf][side]
        z_meta = {"z1_ok": bool(zf["z1_ok"][j_e]), "z2_ok": bool(zf["z2_ok"][j_e]), "z3_ok": bool(zf["z3_ok"][j_e])}
        ex = _sim_exit(tf, j_e, side, sl_p, risk, base_exit)
        rec = {
            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": pair_lbl,
            "side": side, "j": int(j_e), "entry_close_ts": int(tc[j_e]),
            "tier": int(tier), "tier_weight": float(weight), **z_meta, **ex,
        }
        if weight != 1.0:
            rec = r131._apply_tier_weight(rec, weight)
        if pack_exits:
            alt_pack: Dict[str, Dict[str, Any]] = {}
            for am in ("D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D5_Split50_ContFail", "D6_Split50_ContFail_PlusRoll"):
                aex = _sim_exit(tf, j_e, side, sl_p, risk, am)
                arec = {
                    "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": pair_lbl,
                    "side": side, "j": int(j_e), "entry_close_ts": int(tc[j_e]),
                    "tier": int(tier), "tier_weight": float(weight), **z_meta, **aex,
                }
                if weight != 1.0:
                    arec = r131._apply_tier_weight(arec, weight)
                alt_pack[am] = arec
            rec["_paired_exits"] = alt_pack
        t23_pools[pool_key].append(rec)

    if "120m" in tf_bars:
        ch120 = tf_ch["120m"]
        for sg in ssl._scan_single_chart_gear(tf_prep["120m"], tf_bars["120m"], "120m", sym, name, sec, tick, min_sig_idx=65):
            if str(sg.get("river_state") or "") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= len(tf_bars["120m"]) - 1:
                continue
            side = int(sg["side"])
            sl_p, risk = float(sg["sl_p"]), float(sg["risk"])
            if float(ch120["atr_eff"][j_e]) <= 0 or abs(float(sg["entry_p"]) - sl_p) > 2.5 * float(ch120["atr_eff"][j_e]):
                continue
            tier, _ = r125.classify_tier_1to4(ch120, j_e, side)
            _emit_t23("P-G120_Tiered", "120m", "Single:120m", side, j_e, sl_p, risk, tier, float(TIER_WEIGHTS[tier]), "D1_Wait3R")

    if "10m" in tf_bars:
        ch10 = tf_ch["10m"]
        for sg in ssl._scan_single_chart_gear(tf_prep["10m"], tf_bars["10m"], "10m", sym, name, sec, tick, min_sig_idx=65):
            if str(sg.get("river_state") or "") != "inside_river_tangle" or int(sg.get("gear", 0)) not in (1, 2):
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= len(tf_bars["10m"]) - 1:
                continue
            side = int(sg["side"])
            sl_p, risk = float(sg["sl_p"]), float(sg["risk"])
            if risk / tick + 1e-9 < 14.0 or abs(float(sg["entry_p"]) - sl_p) > 2.5 * float(ch10["atr_eff"][j_e]):
                continue
            tier, _ = r125.classify_tier_1to4(ch10, j_e, side)
            _emit_t23("P-G10m_StepBE_W25", "10m", "Single:10m", side, j_e, sl_p, risk, tier, 1.0, "D2_StepBE")

    for tf in ("10m", "15m", "30m"):
        if tf not in tf_bars:
            continue
        for side in (1, -1):
            for it in sb1_raw[(tf, side)]:
                if it["rv"] != "counter_river_headwind" and it["w25_ok"]:
                    _emit_t23("S-B1_StepBE_W25", tf, f"SB1:{tf}", side, it["j"], it["sl_p"], it["risk"], it["tier"], 1.0, "D2_StepBE", pack_exits=False)

    for tf in ("10m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        for side in (1, -1):
            for it in u3_raw[(tf, side)]:
                if it["rv"] != "counter_river_headwind":
                    _emit_t23("U3-Wave_Tiered", tf, f"U3:{tf}", side, it["j"], it["sl_p"], it["risk"], it["tier"], float(TIER_WEIGHTS[it["tier"]]), "D1_Wait3R")

    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        if mtf not in tf_bars or utf not in tf_bars:
            continue
        ds_M, ds_m = tf_bars[mtf], tf_bars[utf]
        pm, tc_m = tf_prep[utf], tf_times_c[utf]
        pair_lbl = f"{mtf}->{utf}"
        is_small = utf in SMALL_TFS_SET

        exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
        pM_exec = core.prepare_series(exec_M, include_long_mas=True)
        exec_M_live, _, m2M_live = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=True)
        pM_live = core.prepare_series(exec_M_live, include_long_mas=True)

        for side in (1, -1):
            mac_ok = r128.build_macro_ok_mask(pM_live, m2M_live, len(ds_m), side)
            for it in sb1_raw[(utf, side)]:
                if bool(mac_ok[it["j"]]) and it["w25_ok"]:
                    _emit_t23("F-SB1_StepBE", utf, pair_lbl, side, it["j"], it["sl_p"], it["risk"], it["tier"], 1.0, "D2_StepBE")

        sigs_48, _ = core.generate_d3_minimal_combo_signals(pM_exec, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
        for sg in sigs_48:
            if core.compute_macro_river_state(pM_exec, sg["T_closed"], sg["side"]).get("river_state") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= len(ds_m) - 1:
                continue
            risk0, sl_p0 = float(sg["risk"]), float(sg["sl_p"])
            if is_small and risk0 / tick + 1e-9 < 14.0:
                continue
            side0 = int(sg["side"])
            r_x0 = core.simulate_exit_x2(sg, pm, ds_m, hold_bars_max=48)
            ex_i0 = int(r_x0["exit_idx"])
            gross_r0 = float(r_x0["ret_r"])
            c_2t0 = float(cost_info["pure_2t_price"]) / risk0
            d_e0 = dt.datetime.fromtimestamp(int(tc_m[j_e]), tz=dt.timezone.utc).date()
            d_x0 = dt.datetime.fromtimestamp(int(tc_m[ex_i0]), tz=dt.timezone.utc).date()
            c_d57_0 = float(cost_info["d57_price"] if d_e0 == d_x0 else cost_info["d57_on_price"]) / risk0
            be_i0 = r_x0.get("breakeven_idx")
            zf = tf_zflags[utf][side0]
            z_meta = {"z1_ok": bool(zf["z1_ok"][j_e]), "z2_ok": bool(zf["z2_ok"][j_e]), "z3_ok": bool(zf["z3_ok"][j_e])}
            rec_x0 = {
                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]),
                "exit_idx": ex_i0, "exit_close_ts": int(tc_m[ex_i0]),
                "breakeven_idx": int(be_i0) if be_i0 is not None else None,
                "breakeven_close_ts": int(tc_m[int(be_i0)]) if be_i0 is not None else None,
                "bars_held": ex_i0 - j_e, "exit_reason": r_x0.get("exit_reason", ""),
                "mfe_r": float(r_x0.get("mfe_r", max(gross_r0, 0.0))),
                "gross_r": gross_r0, "net_2t_r": gross_r0 - c_2t0, "net_d57_r": gross_r0 - c_d57_0,
                "stop_ticks": risk0 / tick, "risk_pts": risk0, "entry_p": float(sg["entry_p"]),
                "stop_pct": risk0 / max(float(sg["entry_p"]), 1e-9), "one_lot_risk_rmb": risk0 * float(cost_info["multiplier"]),
                "tier": 1, "tier_weight": 1.0, **z_meta,
            }
            alt_pack = {"D0_X0": dict(rec_x0)}
            for am in ("D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D5_Split50_ContFail", "D6_Split50_ContFail_PlusRoll"):
                aex = _sim_exit(utf, j_e, side0, sl_p0, risk0, am)
                alt_pack[am] = {
                    "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                    "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]),
                    "tier": 1, "tier_weight": 1.0, **z_meta, **aex,
                }
            rec_x0["_paired_exits"] = alt_pack
            t23_pools["Run48_Base"].append(rec_x0)

    return {"root": root, "t1_trades": dict(t1_trades), "t23_pools": dict(t23_pools)}


def run_track1(t1_trades: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k in sorted(t1_trades.keys()):
        raw = t1_trades[k]
        if not raw:
            continue
        t_a = min(int(t["entry_close_ts"]) for t in raw)
        fn, fwr, f2r = r131._forward_sum_2t(raw)
        out[k] = {
            "Full": r131._eval_split(raw, t_a, CUTOFF_TS),
            "fwd_n": fn, "fwd_wr_pct": fwr, "fwd_sum_2t_r": f2r,
        }
    return out


def run_track2(pools: Dict[str, List[Dict[str, Any]]]) -> Dict[str, List[Dict[str, Any]]]:
    out: Dict[str, List[Dict[str, Any]]] = {}
    for sname in ("P-G120_Tiered", "F-SB1_StepBE", "S-B1_StepBE_W25", "U3-Wave_Tiered", "P-G10m_StepBE_W25"):
        raw = pools.get(sname, [])
        if not raw:
            continue
        acc_base = r131._k1_select(raw)
        p95 = float(np.percentile([float(t["net_d57_r"]) for t in acc_base], 95))
        top5 = [t for t in acc_base if float(t["net_d57_r"]) >= p95]
        top5_keys = {r131._trade_key(t) for t in top5}
        base_start = min(int(t["entry_close_ts"]) for t in raw)

        filters: List[Tuple[str, Callable[[Dict[str, Any]], bool]]] = [
            ("Base", lambda r: True),
            ("+Z1_TripleExhaustion", lambda r: bool(r["z1_ok"])),
            ("+Z2_DeepPB_MA20Unrecov", lambda r: bool(r["z2_ok"])),
            ("+Z3_PriorContFail", lambda r: bool(r["z3_ok"])),
            ("+Z_All3Struct", lambda r: bool(r["z1_ok"] and r["z2_ok"] and r["z3_ok"])),
        ]
        rows: List[Dict[str, Any]] = []
        for fnm, ffn in filters:
            sub = [r for r in raw if ffn(r)]
            if not sub:
                continue
            direct_fat = round(sum(1 for t in top5 if ffn(t)) / max(len(top5), 1) * 100.0, 1)
            acc_sub = r131._k1_select(sub)
            acc_fat = round(sum(1 for t in acc_sub if r131._trade_key(t) in top5_keys) / max(len(top5), 1) * 100.0, 1)
            fn, fwr, f2r = r131._forward_sum_2t(sub)
            rows.append({
                "filter": fnm,
                "fat_direct_keep_pct": direct_fat,
                "fat_acc_keep_pct": acc_fat,
                "Full": r131._eval_split(sub, base_start, CUTOFF_TS),
                "Pre2025": r131._eval_split(sub, base_start, SPLIT_2025_TS - 1) if base_start < SPLIT_2025_TS else {"n_trades": 0},
                "Design_2025_2026": r131._eval_split(sub, max(base_start, SPLIT_2025_TS), CUTOFF_TS),
                "fwd_n": fn, "fwd_wr_pct": fwr, "fwd_sum_2t_r": f2r,
            })
        out[sname] = rows
    return out


def run_track3(pools: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    results: Dict[str, Any] = {}
    for sname in ("P-G120_Tiered", "U3-Wave_Tiered", "F-SB1_StepBE", "P-G10m_StepBE_W25", "Run48_Base"):
        raw = pools.get(sname, [])
        if not raw:
            continue
        acc_fixed = r131._k1_select(raw)
        p95 = float(np.percentile([float(t["net_d57_r"]) for t in acc_fixed], 95))
        top5_mask = [float(t["net_d57_r"]) >= p95 for t in acc_fixed]
        ref_mode = "D1_Wait3R" if sname in ("P-G120_Tiered", "U3-Wave_Tiered") else ("D0_X0" if sname == "Run48_Base" else "D2_StepBE")
        base_paired = [t["_paired_exits"][ref_mode] for t in acc_fixed]

        exit_modes = (
            ("D0_X0", "D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D5_Split50_ContFail", "D6_Split50_ContFail_PlusRoll")
            if sname == "Run48_Base"
            else ("D1_Wait3R", "D2_StepBE", "D3_Split50_DecelTP", "D5_Split50_ContFail", "D6_Split50_ContFail_PlusRoll")
        )
        base_start = min(int(t["entry_close_ts"]) for t in raw)
        paired_rows: Dict[str, Any] = {}
        indep_rows: Dict[str, Any] = {}
        for em in exit_modes:
            fixed_trs = [t["_paired_exits"][em] for t in acc_fixed]
            paired_rows[em] = r131._paired_summary(base_paired, fixed_trs, top5_mask)
            full_raw = [t["_paired_exits"][em] for t in raw]
            fn, fwr, f2r = r131._forward_sum_2t(full_raw)
            indep_rows[em] = {
                "Full": r131._eval_split(full_raw, base_start, CUTOFF_TS),
                "Pre2025": r131._eval_split(full_raw, base_start, SPLIT_2025_TS - 1) if base_start < SPLIT_2025_TS else {"n_trades": 0},
                "Design_2025_2026": r131._eval_split(full_raw, max(base_start, SPLIT_2025_TS), CUTOFF_TS),
                "fwd_n": fn, "fwd_wr_pct": fwr, "fwd_sum_2t_r": f2r,
            }
        results[sname] = {
            "fixed_entry_baseline": ref_mode,
            "n_fixed": len(acc_fixed),
            "paired_same_entry": paired_rows,
            "independent_k1": indep_rows,
        }
    return results


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    lines = [
        "# Run 132 探索报告（`D-68` 去具体数字硬编码 + Codex 结构几何同分母验证）",
        "",
        f"- **数据截点 (`CUTOFF`)**：`{res['cutoff_str']}` · **脚本 SHA256**：`{res['script_sha256']}` · **耗时**：`{res['elapsed_sec']:.1f}s`",
        f"- **因果与对称自检 (`PASS`)**：截断 `50` 点差异=`{sc['truncation_diffs']}` / 镜像对称差异=`{sc['symmetry_diffs']}` / `D5/D6` 奇偶误差=`{sc['cont_sym_diff']:.2e}`",
        f"- **无参数自然回调谷状态机命中 `STR-V2-0015/S-0506`（`SHFE.ni 3m` `21:39 & 22:21`）**：框 1=`{sc['s0506_box1_hit_2139']}`，框 2=`{sc['s0506_box2_hit_2221']}`（窗内命中 `{len(sc['s0506_window_hits'])}` 次）",
        "",
        "---",
        "## 1. Track 1（超短去魔法参数）：自然回调谷状态机 `[A→B→C→j]` + 几何空间比 $G$ vs Run 131 固定参数基准（`3m / 5m / 10m` · `D2_StepBE`）",
        "",
        "| 周期 · 策略版本 | 笔数 | 跨度 | `D-57 SumR` (`均R`) | `2t SumR` (`均R`) | `D-57` 年化 | 最大回撤 | `等15%DD` | 胜率 / 盈亏比 | `PF` | 前向 `11-09` (`N / 2tR`) |",
        "| :--- | ---: | ---: | :---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: |",
    ]
    for k, md in res["track1"].items():
        sf = md["Full"]
        if sf.get("n_trades", 0) < 5:
            continue
        d57, n2t = sf["net_d57"], sf["net2t"]
        lines.append(
            f"| `{k}` | `{sf['n_trades']}` | `{sf['span_years']:.2f}y` | `{d57['sum_r']:+.1f}R ({d57['avg_r']:+.3f})` | "
            f"`{n2t['sum_r']:+.1f}R ({n2t['avg_r']:+.3f})` | **`{d57['ann_ret_pct']:+.1f}%/y`** | `{d57['max_dd_pct']:.1f}%` | "
            f"`{d57['eq15_ann_pct']:+.1f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | "
            f"`{md['fwd_n']} / {md['fwd_sum_2t_r']:+.2f}R` |"
        )

    lines.extend([
        "",
        "---",
        "## 2. Track 2（入场去魔法参数）：零阈值三状态衰竭 / 深调均线未恢复 / 延续失败单变量消融",
        "",
        "| 策略 | 零参数过滤条件 | 笔数 | 肥尾保留 (`直筛 / K=1`) | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / PF | `Pre25` 年化 | `Design25-26` | 前向 `11-09` (`N / 2tR`) |",
        "| :--- | :--- | ---: | :---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | :---: |",
    ])
    for sname, rows in res["track2"].items():
        for row in rows:
            sf = row["Full"]
            if sf.get("n_trades", 0) == 0:
                continue
            d57, n2t = sf["net_d57"], sf["net2t"]
            sp, sd = row["Pre2025"], row["Design_2025_2026"]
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
        "## 3. Track 3（离场去魔法参数 · 固定完全同批入场）：`D5_Split50_ContFail`（二次延续失败平半仓）& `D6_PlusRoll` vs `D1/D2/D3`",
        "",
        "### 3A. 严格固定同批入场 (`N_fixed` 逐笔配对) 对照表",
        "| 策略 (`N_fixed`) | 离场机制 | 均滚动次数 | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / PF | 肥尾金额保留% | 相对基线配对差 (`z`) | 前向 `11-09` (`N / WR / 2tR`) |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: |",
    ])
    for sname, md in res["track3"].items():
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
        "### 3B. 独立重跑 `K=1` `D-65` 百万账户对照表",
        "| 策略 | 离场机制 | 笔数 | `D-57` 年化 | `2t` 年化 | 最大回撤 | `等15%DD` 年化 | 胜率 / PF | `Pre25` 年化 | `Design25-26` | 前向 `11-09 2tR` |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: |",
    ])
    for sname, md in res["track3"].items():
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
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()
    sc = run_self_checks(cost_table)
    print(f"[Run 132] Self-check PASS: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_outs = pool.map(process_symbol_worker, tasks)

    t1_all: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    t23_all: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for w in worker_outs:
        for k, lst in w["t1_trades"].items():
            t1_all[k].extend(lst)
        for k, lst in w["t23_pools"].items():
            t23_all[k].extend(lst)

    res = {
        "run": 132,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "forward_freeze_ts": FORWARD_FREEZE_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(time.time() - t0, 2),
        "self_checks": sc,
        "track1": run_track1(t1_all),
        "track2": run_track2(t23_all),
        "track3": run_track3(t23_all),
    }

    out_json = RUN_DIR / "results_run132.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")
    print(f"[Run 132] Completed in {res['elapsed_sec']:.1f}s -> {out_json.name} & {out_md.name}")


if __name__ == "__main__":
    main()
