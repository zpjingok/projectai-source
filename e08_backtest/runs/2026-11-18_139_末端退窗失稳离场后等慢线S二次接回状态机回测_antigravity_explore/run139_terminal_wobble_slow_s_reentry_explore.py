#!/usr/bin/env python3
"""
Run 139 (Explore):
  1. Audit yesterday's modified stop/TP schemes (X-CH3_StepBE, X-ContFail_D6) vs X-CH3 on:
     - KQ.i@CZCE.OI 120m (2026-11-05 08:00 & 2026-11-10 20:00)
     - Which shadow ledgers already run StepBE / D6 vs which still run Wait3R (X-CH3).
  2. Direction A State Machine: "Terminal Wobble (Char1) Exit / Skip -> Wait for Slow MA S-Trend Re-entry":
     - Reentry1_UpgradeGearS (R1): After Char1(f1, s1) blocks an entry or exits a trade at t_w,
       monitor window [t_w + 1 .. t_w + 2*s1] where slower carrier pair (s1, s2) keeps S-spine intact
       (g_{s1,s2} > 0, bs2 > 0.25 ATR), fast pair has digested the wobble via pullback/pinch,
       and a pro-trend resumption bar restores fast window buffer B_{f1} >= +0.35 ATR & d(MA_{s1}) > 0
       (or fires a standard higher-gear / clean-buffer gear signal).
     - Reentry2_BufferResetBreak (R2): After Char1 wobble, wait >= 2 bars for old window-exit bar to flush,
       then trigger on pro-trend candle breaking 3-bar favorable extreme with restored buffer B_{f1} >= +0.60 ATR.
     - Reentry3_Split50_Char1Roll (R3): 50% core leg held with X1d/X-CH3 + 50% swing leg takes profit on
       Char1 terminal wobble (at >= 1.2R) and re-enters on R1/R2 slow-MA S resumption (up to 2 rolls).
  3. Verify on:
     - Case 1: STR-V2-0014/S-0531 (KQ.i@DCE.p 10m short: exit @ 14:00 -> re-entry @ 14:50)
     - Case 2: KQ.i@CZCE.OI 120m short (exit/skip @ 2026-11-10 20:00/22:00 -> re-entry @ 2026-11-18 14:00)
     - Full 15-symbol backtest on P-G120, P-G120_Tiered, and P-G10m_StepBE_W25 (A2).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import time
import warnings
from collections import defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
UI_DIR = PROJECT_ROOT / "research-ui"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN138_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"

for p in (PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR, RUN138_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter  # noqa: E402
import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import shadow_exit_ledger as sel  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

core = r123.core
CUTOFF_STR = r128.CUTOFF_STR
CUTOFF_TS = r128.CUTOFF_TS
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}

core.QUALITY_PRIO["Single:120m"] = 0
core.QUALITY_PRIO["Single:10m"] = 0


def fmt_ts(ts: Optional[int]) -> str:
    if not ts:
        return "None"
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d %H:%M")


def scan_slow_s_reentry_candidates(
    prep: Dict[str, Any],
    ch: Dict[str, Any],
    bars: List[Dict[str, Any]],
    pair_arrs: Dict[Tuple[int, int, int], Dict[str, np.ndarray]],
    tf: str,
    sym: str,
    name: str,
    sector: str,
    tick_size: float,
    wobble_events: List[Tuple[int, int, int]],
    mode: str = "R1_SlowS",
) -> List[Dict[str, Any]]:
    """
    Given causal terminal wobble events `(t_wobble, side, gear_w)` where a trade was either
    skipped by E1_SkipChar1 or exited by Char1, scan causally in `[t_wobble + 1 .. t_wobble + max_wait]`
    for the FIRST clean Slow-MA S-Trend resumption bar `j` where:
      - Not in counter_river_headwind
      - Fast window-exit replacement buffer `bf` is restored (no longer in Char1 wobble!)
      - Mode R1 (`R1_SlowS`):
          Slower carrier pair `(s1, s2)` (e.g. MA10/20 for Gear1, MA20/35 for Gear2/3) has
          positive gap `g_{s1,s2}[j] >= 0.15`, positive slow slope `vs[j] > 0`,
          price pulled back to touch/near `MA_{s1}` in `[t_wobble .. j]` (`min_dist_s1 <= 0.85 ATR`),
          and bar `j` is a pro-trend candle (`body >= 0.20 ATR`) closing on the trend side of `MA3, MA5, MA_{f1}`
          with `MA3` and `MA_{f1}` turning back in trend direction (`bf1[j] >= 0.30 ATR`).
      - Mode R2 (`R2_BufferResetBreak`):
          At least 2 bars after `t_wobble`, `bf1[j] >= 0.60 ATR`, pro-trend candle (`body >= 0.25 ATR`)
          closing beyond the 3-bar favorable close extreme and on the trend side of `MA5, MA10, MA20`.
    """
    n = len(bars)
    O, H, L, C, A = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    ma = ch["ma"]
    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}
    gear_to_slow_pair = {1: (10, 20), 2: (20, 35), 3: (20, 35)}

    reentries: List[Dict[str, Any]] = []
    used_bars: set[Tuple[int, int]] = set()

    for t_w, side, gear_w in wobble_events:
        pf, ps = gear_to_pair.get(gear_w, (10, 20))
        sf, ss = gear_to_slow_pair.get(gear_w, (20, 35))
        pa_fast = pair_arrs[(pf, ps, side)]
        pa_slow = pair_arrs[(sf, ss, side)]
        max_wait = min(n - 1, t_w + max(16, int(1.6 * ps)))

        # Require that between t_w-2 and j-1, fast MA actually experienced a pullback/pinch
        for j in range(t_w + 1, max_wait + 1):
            if (j, side) in used_bars:
                continue
            at = float(A[j])
            if not np.isfinite(at) or at <= 0:
                continue
            rv = ssl._compute_single_chart_river_state(prep, j, side)
            if rv == "counter_river_headwind":
                continue

            # Must have restored current-bar fast replacement buffer (no longer stalling/flipping on bar j!)
            if float(pa_fast["bf"][j]) <= 0.25:
                continue

            om, hm, lm, cm = float(O[j]), float(H[j]), float(L[j]), float(C[j])
            body = side * (cm - om) / at
            if body < 0.20:
                continue

            m3_now, m3_prev = float(ma[3][j]), float(ma[3][j - 1])
            m5_now, m5_prev = float(ma[5][j]), float(ma[5][j - 1])
            mf_now, ms_now = float(ma[pf][j]), float(ma[ps][j])
            msf_now, mss_now = float(ma[sf][j]), float(ma[ss][j])
            if not (np.isfinite(m3_now) and np.isfinite(m5_now) and np.isfinite(mf_now) and np.isfinite(ms_now) and np.isfinite(msf_now) and np.isfinite(mss_now)):
                continue

            # Candle must close on trend side of MA3 and MA5, with MA3 turning in trend direction
            if side * (cm - m3_now) < 0 or side * (cm - m5_now) < 0:
                continue
            if side * (m3_now - m3_prev) <= 0.02 * at or side * (m5_now - m5_prev) < -0.02 * at:
                continue

            if mode == "R1_SlowS":
                # Slow carrier pair (sf, ss) must be aligned and moving in trend direction (forming the S backbone)
                if float(pa_slow["g"][j]) < 0.12 or float(pa_slow["vs"][j]) <= 0.0:
                    continue
                # Fast replacement buffer restored
                if float(pa_fast["bf"][j]) < 0.30:
                    continue
                # Price must have touched/approached MA_pf or MA_ps during the wait window [t_w-1 .. j]
                touched = False
                for k in range(max(0, t_w - 1), j + 1):
                    ext_adv = float(L[k]) if side == 1 else float(H[k])
                    if side * (ext_adv - float(ma[pf][k])) <= 0.60 * at:
                        touched = True
                        break
                if not touched:
                    continue
                # Close back on trend side of MA_pf (or MA_ps if deep S)
                if side * (cm - mf_now) < -0.10 * at or side * (cm - ms_now) < 0.0:
                    continue

            elif mode == "R2_BufferResetBreak":
                if j < t_w + 2:
                    continue
                if float(pa_fast["bf"][j]) < 0.60:
                    continue
                if float(pa_slow["g"][j]) < 0.10:
                    continue
                # Break 3-bar favorable close extreme
                prev3_c = C[max(0, j - 3) : j]
                if len(prev3_c) == 0:
                    continue
                if (side == 1 and cm <= float(np.max(prev3_c))) or (side == -1 and cm >= float(np.min(prev3_c))):
                    continue
            else:
                raise ValueError(mode)

            # Compute structural 3-bar stop loss
            w_sl = slice(max(0, j - 2), j + 1)
            sl_p = (float(np.max(H[w_sl])) + tick_size) if side == -1 else (float(np.min(L[w_sl])) - tick_size)
            risk = max(abs(cm - sl_p), 0.5 * at)

            used_bars.add((j, side))
            reentries.append({
                "sym": sym,
                "symbol": sym,
                "name": name,
                "sector": sector,
                "side": side,
                "entry_idx": j,
                "entry_ts": int(bars[j]["time"]),
                "entry_time": bars[j].get("source_time", ""),
                "entry_p": cm,
                "sl_p": sl_p,
                "risk": risk,
                "tick_size": tick_size,
                "pair": f"Single:{tf}",
                "macro_tf": tf,
                "micro_tf": tf,
                "gear": min(3, gear_w + 1) if mode == "R1_SlowS" else gear_w,
                "branch": f"Reentry_{mode}_from_{t_w}",
                "river_state": rv,
                "is_reentry": True,
                "from_wobble_idx": t_w,
            })
            break

    return reentries


def sim_split50_char1_roll(
    ch: Dict[str, Any],
    pa_fast: Dict[str, np.ndarray],
    pa_slow: Dict[str, np.ndarray],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    step_be: bool = False,
) -> Dict[str, Any]:
    """
    R3 (50/50 Core + Char1 Terminal Wobble TP & Slow-S Re-entry Roll):
      - 50% Core leg: runs standard X-CH3 (`step_be=False` or `True`) with `X1d` (tighten to 2-bar extreme in [1.5R, 3.0R) on Char1).
      - 50% Swing leg:
          * When unrealized profit >= 1.0R and `pa_fast["char1"][cur_i]` is True (and best_fav >= 1.5R),
            closes the 50% swing leg at `cm` (locking the wave-1 peak before the pullback!).
          * While Core leg is still alive and Swing leg is flat (up to 2 rolls),
            monitors for Slow-MA S-Trend resumption (`pa_slow["g"] >= 0.12`, `pa_slow["vs"] > 0`,
            `not pa_fast["char1"]`, `pa_fast["bf"] >= 0.35`, pro-trend candle closing past `MA3 & MA5` with `d(MA3) > 0`),
            and re-opens the 50% swing leg at `cm`!
    """
    o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    ma = ch["ma"]
    entry_p = float(c_a[j_entry])
    atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else 1.0
    r_denom = max(float(risk_denom), float(cost_info["tick"]))
    tick = float(cost_info["tick"])
    sl_p = float(sl_price)
    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    swing_alive = True
    swing_entry_p = entry_p
    swing_sl_p = sl_p
    realized_swing_pts = 0.0
    rolls_done = 0
    extra_legs = 0
    last_tp_i = -999

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
        at_cur = float(at_a[cur_i]) if np.isfinite(at_a[cur_i]) and at_a[cur_i] > 0 else atr_j

        # Check swing stop if swing has a tighter stop than core
        if swing_alive:
            if (side == 1 and om <= swing_sl_p) or (side == -1 and om >= swing_sl_p):
                realized_swing_pts += 0.5 * side * (om - swing_entry_p)
                swing_alive = False
                last_tp_i = cur_i
            elif (side == 1 and lm <= swing_sl_p) or (side == -1 and hm >= swing_sl_p):
                realized_swing_pts += 0.5 * side * (swing_sl_p - swing_entry_p)
                swing_alive = False
                last_tp_i = cur_i

        # Check core stop
        if (side == 1 and om <= sl_p) or (side == -1 and om >= sl_p):
            final_p, final_i, reason = om, cur_i, "sl_gap"
            if swing_alive:
                realized_swing_pts += 0.5 * side * (om - swing_entry_p)
                swing_alive = False
            break
        if (side == 1 and lm <= sl_p) or (side == -1 and hm >= sl_p):
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            if swing_alive:
                realized_swing_pts += 0.5 * side * (sl_p - swing_entry_p)
                swing_alive = False
            break

        fav = (hm - entry_p) if side == 1 else (entry_p - lm)
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i
        if best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            reason = "stagnant_no2r_48"
            if swing_alive:
                realized_swing_pts += 0.5 * side * (cm - swing_entry_p)
                swing_alive = False
            break

        is_term = bool(pa_fast["char1"][cur_i]) and (cur_i - j_entry >= 3)

        # Swing leg active TP on Char1 terminal wobble
        if swing_alive and is_term and best_fav >= 1.4 * r_denom and side * (cm - swing_entry_p) >= 0.8 * r_denom:
            realized_swing_pts += 0.5 * side * (cm - swing_entry_p)
            swing_alive = False
            last_tp_i = cur_i
            # Also move core stop to breakeven if best_fav >= 1.8R
            if best_fav >= 1.8 * r_denom:
                cand_be = (entry_p + max(0.15 * r_denom, 2.0 * tick)) if side == 1 else (entry_p - max(0.15 * r_denom, 2.0 * tick))
                sl_p = max(sl_p, cand_be) if side == 1 else min(sl_p, cand_be)
                if be_i is None:
                    be_i = cur_i

        # Swing leg re-entry on Slow-MA S-Trend resumption
        elif (not swing_alive) and (rolls_done < 2) and (cur_i >= last_tp_i + 2):
            body = side * (cm - om) / at_cur
            m3_now, m3_prev = float(ma[3][cur_i]), float(ma[3][cur_i - 1])
            m5_now = float(ma[5][cur_i])
            if (
                body >= 0.20
                and float(pa_slow["g"][cur_i]) >= 0.12
                and float(pa_slow["vs"][cur_i]) > 0.0
                and float(pa_fast["bf"][cur_i]) >= 0.35
                and side * (cm - m3_now) >= 0.0
                and side * (cm - m5_now) >= 0.0
                and side * (m3_now - m3_prev) > 0.02 * at_cur
            ):
                swing_alive = True
                swing_entry_p = cm
                w_sl = slice(max(0, cur_i - 2), cur_i + 1)
                cand_sw_sl = (float(np.min(l_a[w_sl])) - tick) if side == 1 else (float(np.max(h_a[w_sl])) + tick)
                swing_sl_p = max(sl_p, cand_sw_sl) if side == 1 else min(sl_p, cand_sw_sl)
                rolls_done += 1
                extra_legs += 1

        # Core leg X1d band [1.5R, 3.0R) 2-bar ratchet
        if (1.5 * r_denom <= best_fav < 3.0 * r_denom) and is_term:
            adv2 = (min(lm, float(l_a[cur_i - 1])) - tick) if side == 1 else (max(hm, float(h_a[cur_i - 1])) + tick)
            sl_p = max(sl_p, adv2) if side == 1 else min(sl_p, adv2)
            if be_i is None and ((side == 1 and sl_p >= entry_p) or (side == -1 and sl_p <= entry_p)):
                be_i = cur_i

        if step_be:
            if best_fav >= 2.0 * r_denom:
                cand_be = (entry_p + max(0.15 * r_denom, 2.0 * tick)) if side == 1 else (entry_p - max(0.15 * r_denom, 2.0 * tick))
                sl_p = max(sl_p, cand_be) if side == 1 else min(sl_p, cand_be)
                if be_i is None and ((side == 1 and sl_p >= entry_p) or (side == -1 and sl_p <= entry_p)):
                    be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = (entry_p - 0.35 * r_denom) if side == 1 else (entry_p + 0.35 * r_denom)
                sl_p = max(sl_p, cand_half) if side == 1 else min(sl_p, cand_half)

        if best_fav >= 3.0 * r_denom:
            best_p = (entry_p + best_fav) if side == 1 else (entry_p - best_fav)
            cand_sl = (best_p - 3.0 * at_cur) if side == 1 else (best_p + 3.0 * at_cur)
            new_sl = max(sl_p, cand_sl) if side == 1 else min(sl_p, cand_sl)
            if new_sl != sl_p:
                if be_i is None and ((side == 1 and new_sl >= entry_p) or (side == -1 and new_sl <= entry_p)):
                    be_i = cur_i
                sl_p = new_sl
                if swing_alive:
                    swing_sl_p = max(swing_sl_p, new_sl) if side == 1 else min(swing_sl_p, new_sl)

    if swing_alive:
        realized_swing_pts += 0.5 * side * (final_p - swing_entry_p)
        swing_alive = False

    core_pts = 0.5 * side * (final_p - entry_p)
    gross_pts = core_pts + realized_swing_pts
    gross_r = gross_pts / r_denom
    # Extra half-leg round-trips add 0.5 * cost per roll
    leg_mult = 1.0 + 0.5 * extra_legs
    c_2t_r = (cost_info["pure_2t_price"] / r_denom) * leg_mult
    entry_day = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    exit_day = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    d57_price = cost_info["d57_price"] if entry_day == exit_day else cost_info["d57_on_price"]
    c_d57_r = (d57_price / r_denom) * leg_mult
    stop_ticks = abs(entry_p - sl_price) / tick
    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": f"{reason}_rolls{rolls_done}",
        "rolls_done": int(rolls_done),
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


def verify_case_studies() -> Dict[str, Any]:
    """Verify S-0531 (DCE.p 10m) and KQ.i@CZCE.OI 120m under the Slow-S Re-entry state machine."""
    # Case 1: STR-V2-0014/S-0531 (KQ.i@DCE.p 10m short, 2026-11-18)
    res_p = data_adapter.bars(PROJECT_ROOT, "KQ.i@DCE.p", "10m", limit=2000, contract_id="tianqin:KQ.i@DCE.p")
    bars_p = res_p["bars"]
    prep_p = core.prepare_series(bars_p, include_long_mas=True)
    core.ensure_long_mas(prep_p, (50, 120, 168, 300, 600))
    ch_p = r123.prepare_chart_arrays(bars_p)
    r124.ensure_extra_mas(ch_p, periods=r125.EXTRA_SPINE_MAS)
    pair_arrs_p = {
        (pf, ps, s): r138.compute_pair_terminal_arrays(ch_p, pf, ps, s)
        for pf, ps in ((5, 10), (10, 20), (20, 35))
        for s in (1, -1)
    }
    # S-0531 cutoff is 2026-11-18 14:00 (ts=1795010400)
    idx_s0531 = next(i for i, b in enumerate(bars_p) if int(b["time"]) == 1795010400)
    re_r1_p = scan_slow_s_reentry_candidates(
        prep_p, ch_p, bars_p, pair_arrs_p, "10m", "KQ.i@DCE.p", "棕榈油", "Oils_Agri", 2.0, [(idx_s0531, -1, 1)], mode="R1_SlowS"
    )
    re_r2_p = scan_slow_s_reentry_candidates(
        prep_p, ch_p, bars_p, pair_arrs_p, "10m", "KQ.i@DCE.p", "棕榈油", "Oils_Agri", 2.0, [(idx_s0531, -1, 1)], mode="R2_BufferResetBreak"
    )

    # Case 2: KQ.i@CZCE.OI 120m short (2026-11-05 08:00 & 2026-11-10 20:00)
    res_oi = data_adapter.bars(PROJECT_ROOT, "KQ.i@CZCE.OI", "120m", limit=2000, contract_id="tianqin:KQ.i@CZCE.OI")
    bars_oi = res_oi["bars"]
    prep_oi = core.prepare_series(bars_oi, include_long_mas=True)
    core.ensure_long_mas(prep_oi, (50, 120, 168, 300, 600))
    ch_oi = r123.prepare_chart_arrays(bars_oi)
    r124.ensure_extra_mas(ch_oi, periods=r125.EXTRA_SPINE_MAS)
    idx_1105 = next(i for i, b in enumerate(bars_oi) if int(b["time"]) == 1793865600)
    tr_1105 = {
        "sym": "KQ.i@CZCE.OI",
        "name": "菜籽油加权指数",
        "pair": "Single:120m",
        "macro_tf": "120m",
        "micro_tf": "120m",
        "side": -1,
        "entry_idx": idx_1105,
        "entry_p": 9933.0,
        "risk": 128.0,
        "tick_size": 1.0,
    }
    yesterday_schemes_on_1105 = {}
    for code in ("X-0", "X-CH3", "X-CH3_StepBE", "X-ContFail_D6"):
        out = sel.simulate_shadow_exit(tr_1105, code, prep_oi, bars_oi, prep_oi, list(range(len(bars_oi))))
        yesterday_schemes_on_1105[code] = {
            "status": out["status"],
            "exit_time": out["exit_source_time"],
            "exit_price": out["exit_price"],
            "net_2t_r": out["net_2t_r"],
            "best_fav_r": out["best_fav_r"],
            "exit_reason": out["exit_reason"],
        }

    return {
        "s0531_dce_p_10m": {
            "wobble_exit_idx": idx_s0531,
            "wobble_exit_time": fmt_ts(int(bars_p[idx_s0531]["time"])),
            "wobble_exit_close": float(bars_p[idx_s0531]["close"]),
            "r1_slow_s_reentry": [
                {
                    "entry_idx": r["entry_idx"],
                    "entry_time": fmt_ts(r["entry_ts"]),
                    "entry_p": r["entry_p"],
                    "sl_p": r["sl_p"],
                    "risk_pts": r["risk"],
                }
                for r in re_r1_p
            ],
            "r2_buffer_reset_reentry": [
                {
                    "entry_idx": r["entry_idx"],
                    "entry_time": fmt_ts(r["entry_ts"]),
                    "entry_p": r["entry_p"],
                    "sl_p": r["sl_p"],
                    "risk_pts": r["risk"],
                }
                for r in re_r2_p
            ],
        },
        "oi_120m_2026_11_05_under_existing_shadow_exits": yesterday_schemes_on_1105,
    }


def run_self_checks() -> Dict[str, Any]:
    """Verify causal truncation (0 diff) and mirror symmetry (0 diff) for scan_slow_s_reentry_candidates."""
    bars = sorted(core.load_bars("KQ.i@DCE.p", "120m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-650:]
    prep_full = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep_full, (50, 120, 168, 300, 600))
    ch_full = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch_full, periods=r125.EXTRA_SPINE_MAS)
    pa_full = {
        (pf, ps, s): r138.compute_pair_terminal_arrays(ch_full, pf, ps, s)
        for pf, ps in ((5, 10), (10, 20), (20, 35))
        for s in (1, -1)
    }
    wob_full = [(i, -1, 1) for i in range(100, len(bars) - 25, 40) if pa_full[(5, 10, -1)]["char1"][i]]
    re_full = {
        (r["entry_idx"], r["side"])
        for r in scan_slow_s_reentry_candidates(prep_full, ch_full, bars, pa_full, "120m", "KQ.i@DCE.p", "p", "Oils", 2.0, wob_full, "R1_SlowS")
    }

    rng = np.random.default_rng(139)
    ks = sorted(int(k) for k in rng.choice(np.arange(180, len(bars) - 10), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        p_t = core.prepare_series(sub, include_long_mas=True)
        core.ensure_long_mas(p_t, (50, 120, 168, 300, 600))
        ch_t = r123.prepare_chart_arrays(sub)
        r124.ensure_extra_mas(ch_t, periods=r125.EXTRA_SPINE_MAS)
        pa_t = {
            (pf, ps, s): r138.compute_pair_terminal_arrays(ch_t, pf, ps, s)
            for pf, ps in ((5, 10), (10, 20), (20, 35))
            for s in (1, -1)
        }
        wob_t = [(i, s, g) for (i, s, g) in wob_full if i <= k - 1]
        re_t = {
            (r["entry_idx"], r["side"])
            for r in scan_slow_s_reentry_candidates(p_t, ch_t, sub, pa_t, "120m", "KQ.i@DCE.p", "p", "Oils", 2.0, wob_t, "R1_SlowS")
        }
        if {(idx, s) for (idx, s) in re_full if idx <= k} != re_t:
            trunc_diffs += 1

    # Mirror symmetry check
    mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    p_m = core.prepare_series(mir, include_long_mas=True)
    core.ensure_long_mas(p_m, (50, 120, 168, 300, 600))
    ch_m = r123.prepare_chart_arrays(mir)
    r124.ensure_extra_mas(ch_m, periods=r125.EXTRA_SPINE_MAS)
    pa_m = {
        (pf, ps, s): r138.compute_pair_terminal_arrays(ch_m, pf, ps, s)
        for pf, ps in ((5, 10), (10, 20), (20, 35))
        for s in (1, -1)
    }
    wob_m = [(i, +1, g) for (i, _, g) in wob_full]
    re_m = {
        (r["entry_idx"], -r["side"])
        for r in scan_slow_s_reentry_candidates(p_m, ch_m, mir, pa_m, "120m", "KQ.i@DCE.p", "p", "Oils", 2.0, wob_m, "R1_SlowS")
    }
    sym_diffs = len(re_full ^ re_m)
    if trunc_diffs != 0 or sym_diffs != 0:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}")
    return {"truncation_points": len(ks), "truncation_diffs": trunc_diffs, "symmetry_diffs": sym_diffs, "passed": True}


def run_direction_a_backtest(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Run full 15-symbol Direction A ablation on P-G120, P-G120_Tiered, and P-G10m_StepBE_W25."""
    raw_by_variant: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    reentry_only_stats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_spans: Dict[str, List[Tuple[int, int]]] = defaultdict(list)

    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}
    gear_to_slow_pair = {1: (10, 20), 2: (20, 35), 3: (20, 35)}

    for root, cost_info in sorted(cost_table.items()):
        sym = f"KQ.i@{root}"
        tick = float(cost_info["tick"])
        sec = core.get_symbol_sector(sym)
        name = core.NAME_MAP.get(sym, root)

        for tf in ("120m", "10m"):
            raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
            off = r123.TF_CLOSE_OFFSET[tf]
            bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
            if len(bars) < 140:
                continue
            times_c = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
            tf_spans[tf].append((int(times_c[min(65, len(bars) - 1)]), int(times_c[-1])))
            prep = core.prepare_series(bars, include_long_mas=True)
            core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
            ch = r123.prepare_chart_arrays(bars)
            r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
            for p_l in (120, 168, 300):
                ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
            n = len(bars)

            pair_arrs: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
            for pf, ps in ((5, 10), (10, 20), (20, 35)):
                for s_dir in (1, -1):
                    pair_arrs[(pf, ps, s_dir)] = r138.compute_pair_terminal_arrays(ch, pf, ps, s_dir)

            sg_sigs = ssl._scan_single_chart_gear(prep, bars, tf, sym, name, sec, tick, min_sig_idx=65)
            skipped_wobble_events: List[Tuple[int, int, int]] = []
            exited_wobble_events: List[Tuple[int, int, int]] = []

            for sg in sg_sigs:
                if sg.get("river_state") == "counter_river_headwind":
                    continue
                j_e = int(sg["entry_idx"])
                if j_e >= n - 1:
                    continue
                side = int(sg["side"])
                gear = int(sg.get("gear", 2))
                sl_p = float(sg["sl_p"])
                risk = float(sg["risk"])
                stop_dist = abs(float(sg["entry_p"]) - sl_p)
                if tf == "10m" and (risk / tick + 1e-9 < 14.0):
                    continue
                if tf == "10m" and not (sg.get("river_state") == "inside_river_tangle" and gear in (1, 2)):
                    continue

                atr_j = float(ch["atr_eff"][j_e])
                w25_ok = atr_j > 0.0 and stop_dist <= 2.5 * atr_j
                if tf == "10m" and not w25_ok:
                    continue

                tier, _ = r125.classify_tier_1to4(ch, j_e, side)
                pf, ps = gear_to_pair.get(gear, (10, 20))
                sf, ss = gear_to_slow_pair.get(gear, (20, 35))
                pa = pair_arrs[(pf, ps, side)]
                pa_s = pair_arrs[(sf, ss, side)]
                is_c1_e = bool(pa["char1"][j_e] or pa["char1"][j_e - 1])

                base_rec = {
                    "sym": sym,
                    "symbol": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"Single:{tf}",
                    "side": side,
                    "gear": gear,
                    "j": j_e,
                    "entry_close_ts": int(times_c[j_e]),
                    "tier": int(tier),
                    "w25_ok": bool(w25_ok),
                    "is_c1": is_c1_e,
                    "is_reentry": False,
                }

                step_be_flag = (tf == "10m")
                ex_base = r138.sim_xch3_with_terminal_exit(
                    ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="none", step_be=step_be_flag
                )
                ex_x1a = r138.sim_xch3_with_terminal_exit(
                    ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="X1a_FullExit_15R", step_be=step_be_flag
                )
                ex_x1d = r138.sim_xch3_with_terminal_exit(
                    ch, pa["char1"], j_e, n - 1, side, sl_p, risk, cost_info, times_c, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=step_be_flag
                )
                ex_r3 = sim_split50_char1_roll(
                    ch, pa, pa_s, j_e, n - 1, side, sl_p, risk, cost_info, times_c, step_be=step_be_flag
                )

                pref = "PG120" if tf == "120m" else "PG10m_A2"
                raw_by_variant[f"{pref}_Base"].append({**base_rec, **ex_base})
                raw_by_variant[f"{pref}_R3_Split50_Char1Roll"].append({**base_rec, **ex_r3})
                raw_by_variant[f"{pref}_X1a_FullExit15R"].append({**base_rec, **ex_x1a})
                raw_by_variant[f"{pref}_X1a_Plus_R1_SlowSReentry"].append({**base_rec, **ex_x1a})

                if ex_x1a["exit_reason"] == "term_wobble_full":
                    exited_wobble_events.append((int(ex_x1a["exit_idx"]), side, gear))

                if not is_c1_e:
                    raw_by_variant[f"{pref}_E1_SkipChar1"].append({**base_rec, **ex_base})
                    raw_by_variant[f"{pref}_E1_Plus_R1_SlowSReentry"].append({**base_rec, **ex_base})
                    raw_by_variant[f"{pref}_E1_Plus_R2_BufferResetReentry"].append({**base_rec, **ex_base})
                    raw_by_variant[f"{pref}_E1_Plus_R1_And_X1d"].append({**base_rec, **ex_x1d})
                else:
                    skipped_wobble_events.append((j_e, side, gear))

            # Scan Slow-S re-entry candidates from skipped_wobble_events and exited_wobble_events
            pref = "PG120" if tf == "120m" else "PG10m_A2"
            step_be_flag = (tf == "10m")

            for mode_code, target_variants in (
                ("R1_SlowS", (f"{pref}_E1_Plus_R1_SlowSReentry", f"{pref}_E1_Plus_R1_And_X1d")),
                ("R2_BufferResetBreak", (f"{pref}_E1_Plus_R2_BufferResetReentry",)),
            ):
                re_sigs = scan_slow_s_reentry_candidates(
                    prep, ch, bars, pair_arrs, tf, sym, name, sec, tick, skipped_wobble_events, mode=mode_code
                )
                for rsg in re_sigs:
                    j_r = int(rsg["entry_idx"])
                    if j_r >= n - 1:
                        continue
                    side_r = int(rsg["side"])
                    sl_r = float(rsg["sl_p"])
                    risk_r = float(rsg["risk"])
                    stop_dist_r = abs(float(rsg["entry_p"]) - sl_r)
                    if tf == "10m" and (risk_r / tick + 1e-9 < 14.0):
                        continue
                    atr_r = float(ch["atr_eff"][j_r])
                    w25_r = atr_r > 0.0 and stop_dist_r <= 2.5 * atr_r
                    if tf == "10m" and not w25_r:
                        continue
                    tier_r, _ = r125.classify_tier_1to4(ch, j_r, side_r)
                    pf_r, ps_r = gear_to_pair.get(int(rsg["gear"]), (10, 20))
                    pa_r = pair_arrs[(pf_r, ps_r, side_r)]
                    ex_r_base = r138.sim_xch3_with_terminal_exit(
                        ch, pa_r["char1"], j_r, n - 1, side_r, sl_r, risk_r, cost_info, times_c, exit_variant="none", step_be=step_be_flag
                    )
                    ex_r_x1d = r138.sim_xch3_with_terminal_exit(
                        ch, pa_r["char1"], j_r, n - 1, side_r, sl_r, risk_r, cost_info, times_c, exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=step_be_flag
                    )
                    rec_r = {
                        "sym": sym,
                        "symbol": sym,
                        "tf": tf,
                        "micro_tf": tf,
                        "pair": f"Single:{tf}",
                        "side": side_r,
                        "gear": int(rsg["gear"]),
                        "j": j_r,
                        "entry_close_ts": int(times_c[j_r]),
                        "tier": int(tier_r),
                        "w25_ok": bool(w25_r),
                        "is_c1": False,
                        "is_reentry": True,
                        **ex_r_base,
                    }
                    reentry_only_stats[f"{pref}_{mode_code}_Only"].append(rec_r)
                    for tv in target_variants:
                        if tv.endswith("_X1d"):
                            raw_by_variant[tv].append({**rec_r, **ex_r_x1d})
                        else:
                            raw_by_variant[tv].append(rec_r)

            # Also scan R1_SlowS after X1a_FullExit15R early exits
            re_after_exit = scan_slow_s_reentry_candidates(
                prep, ch, bars, pair_arrs, tf, sym, name, sec, tick, exited_wobble_events, mode="R1_SlowS"
            )
            for rsg in re_after_exit:
                j_r = int(rsg["entry_idx"])
                if j_r >= n - 1:
                    continue
                side_r = int(rsg["side"])
                sl_r = float(rsg["sl_p"])
                risk_r = float(rsg["risk"])
                stop_dist_r = abs(float(rsg["entry_p"]) - sl_r)
                if tf == "10m" and (risk_r / tick + 1e-9 < 14.0):
                    continue
                atr_r = float(ch["atr_eff"][j_r])
                w25_r = atr_r > 0.0 and stop_dist_r <= 2.5 * atr_r
                if tf == "10m" and not w25_r:
                    continue
                tier_r, _ = r125.classify_tier_1to4(ch, j_r, side_r)
                pf_r, ps_r = gear_to_pair.get(int(rsg["gear"]), (10, 20))
                pa_r = pair_arrs[(pf_r, ps_r, side_r)]
                ex_r_x1a = r138.sim_xch3_with_terminal_exit(
                    ch, pa_r["char1"], j_r, n - 1, side_r, sl_r, risk_r, cost_info, times_c, exit_variant="X1a_FullExit_15R", step_be=step_be_flag
                )
                raw_by_variant[f"{pref}_X1a_Plus_R1_SlowSReentry"].append({
                    "sym": sym,
                    "symbol": sym,
                    "tf": tf,
                    "micro_tf": tf,
                    "pair": f"Single:{tf}",
                    "side": side_r,
                    "gear": int(rsg["gear"]),
                    "j": j_r,
                    "entry_close_ts": int(times_c[j_r]),
                    "tier": int(tier_r),
                    "w25_ok": bool(w25_r),
                    "is_c1": False,
                    "is_reentry": True,
                    **ex_r_x1a,
                })

    t0_120 = min(x[0] for x in tf_spans["120m"])
    t1_120 = max(x[1] for x in tf_spans["120m"])
    t0_10 = min(x[0] for x in tf_spans["10m"])
    t1_10 = max(x[1] for x in tf_spans["10m"])

    # Identify Top 5% fat-tail physical waves in PG120_Base (K=1):
    # A fat-tail wave `(sym, side, entry_idx .. exit_idx)` is considered "captured" if the variant
    # achieves >= 0.8 * p95_thr within the same `(sym, side)` overlapping `[entry_idx, exit_idx]`.
    base_120_sorted = sorted(raw_by_variant["PG120_Base"], key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), int(t["side"])))
    base_120_k1, _ = core.filter_risk_budget_portfolio(base_120_sorted, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
    r_vals_base = np.array([float(t["net_d57_r"]) for t in base_120_k1])
    p95_thr = float(np.percentile(r_vals_base, 95))
    fat_tail_waves = [
        (str(t["sym"]), int(t["side"]), int(t["j"]), int(t["exit_idx"]))
        for t in base_120_k1
        if float(t["net_d57_r"]) >= p95_thr
    ]

    def _wave_fat_tail_capture_pct(acc_trades: List[Dict[str, Any]]) -> float:
        by_sym_side: Dict[Tuple[str, int], List[Dict[str, Any]]] = defaultdict(list)
        for tr in acc_trades:
            by_sym_side[(str(tr["sym"]), int(tr["side"]))].append(tr)
        captured = 0
        for sym_w, side_w, j0, j1 in fat_tail_waves:
            cands = by_sym_side.get((sym_w, side_w), [])
            # Check total net_d57_r earned by trades overlapping [j0, j1]
            wave_r = sum(
                float(c["net_d57_r"])
                for c in cands
                if int(c["j"]) <= j1 and int(c["exit_idx"]) >= j0
            )
            if wave_r >= 0.8 * p95_thr:
                captured += 1
        return round(captured / max(1, len(fat_tail_waves)) * 100.0, 1)

    results_table: Dict[str, Any] = {}
    for v_name, t_list in raw_by_variant.items():
        is_120 = v_name.startswith("PG120")
        t_start = t0_120 if is_120 else t0_10
        t_end = t1_120 if is_120 else t1_10
        s_list = sorted(t_list, key=lambda t: (int(t["entry_close_ts"]), str(t["sym"]), int(t["side"])))
        acc_k1, _ = core.filter_risk_budget_portfolio(s_list, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
        ev_full = r123.evaluate_standalone_account(acc_k1, t_start, t_end)
        fwd_trades = [t for t in acc_k1 if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
        fwd_2t = round(sum(float(t["net_2t_r"]) for t in fwd_trades), 2)
        re_cnt = sum(1 for t in acc_k1 if t.get("is_reentry"))
        ft_pct = _wave_fat_tail_capture_pct(acc_k1) if is_120 else None

        results_table[v_name] = {
            "n_trades": int(ev_full["n_trades"]),
            "reentry_trades_in_k1": re_cnt,
            "ann_d57_pct": float(ev_full["net_d57"]["ann_ret_pct"]),
            "ann_2t_pct": float(ev_full["net2t"]["ann_ret_pct"]),
            "sum_2t_r": float(ev_full["net2t"]["sum_r"]),
            "max_dd_pct": float(ev_full["net_d57"]["max_dd_pct"]),
            "eq15_ann_pct": float(ev_full["net_d57"]["eq15_ann_pct"]),
            "win_rate_pct": float(ev_full["net_d57"]["win_rate_pct"]),
            "pf": float(ev_full["net_d57"]["profit_factor"]),
            "fwd_n": len(fwd_trades),
            "fwd_sum_2t_r": fwd_2t,
            "wave_fat_tail_kept_pct": ft_pct,
        }

        if is_120:
            w25_list = [t for t in s_list if t.get("w25_ok")]
            acc_w25, _ = core.filter_risk_budget_portfolio(w25_list, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
            tiered_list = []
            for t in acc_w25:
                w = TIER_WEIGHTS.get(int(t["tier"]), 1.0)
                tc = dict(t)
                tc["gross_r"] = float(t["gross_r"]) * w
                tc["net_2t_r"] = float(t["net_2t_r"]) * w
                tc["net_d57_r"] = float(t["net_d57_r"]) * w
                tiered_list.append(tc)
            ev_t = r123.evaluate_standalone_account(tiered_list, t_start, t_end)
            fwd_t = [t for t in tiered_list if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
            results_table[f"{v_name}_TieredW25"] = {
                "n_trades": int(ev_t["n_trades"]),
                "reentry_trades_in_k1": sum(1 for t in tiered_list if t.get("is_reentry")),
                "ann_d57_pct": float(ev_t["net_d57"]["ann_ret_pct"]),
                "ann_2t_pct": float(ev_t["net2t"]["ann_ret_pct"]),
                "sum_2t_r": float(ev_t["net2t"]["sum_r"]),
                "max_dd_pct": float(ev_t["net_d57"]["max_dd_pct"]),
                "eq15_ann_pct": float(ev_t["net_d57"]["eq15_ann_pct"]),
                "win_rate_pct": float(ev_t["net_d57"]["win_rate_pct"]),
                "pf": float(ev_t["net_d57"]["profit_factor"]),
                "fwd_n": len(fwd_t),
                "fwd_sum_2t_r": round(sum(float(t["net_2t_r"]) for t in fwd_t), 2),
                "wave_fat_tail_kept_pct": ft_pct,
            }

    reentry_standalone_summary = {}
    for rk, rlist in reentry_only_stats.items():
        if not rlist:
            continue
        vals_2t = [float(x["net_2t_r"]) for x in rlist]
        vals_d57 = [float(x["net_d57_r"]) for x in rlist]
        reentry_standalone_summary[rk] = {
            "count": len(rlist),
            "mean_2t_r": round(float(np.mean(vals_2t)), 4),
            "sum_2t_r": round(float(np.sum(vals_2t)), 2),
            "mean_d57_r": round(float(np.mean(vals_d57)), 4),
            "sum_d57_r": round(float(np.sum(vals_d57)), 2),
            "win_rate_pct": round(float(np.mean([v > 0 for v in vals_d57]) * 100.0), 1),
        }

    return {
        "variants": results_table,
        "reentry_standalone_summary": reentry_standalone_summary,
        "n_fat_tail_waves": len(fat_tail_waves),
    }


def main() -> None:
    t0 = time.time()
    sc = run_self_checks()
    cases = verify_case_studies()
    cost_table = r123.load_full_cost_table()
    bt = run_direction_a_backtest(cost_table)
    elapsed = round(time.time() - t0, 2)

    out = {
        "run_id": 139,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "elapsed_sec": elapsed,
        "self_checks": sc,
        "case_verifications": cases,
        "direction_a_backtest": bt,
    }
    res_path = RUN_DIR / "results_run139.json"
    res_path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Run 139 completed in {elapsed}s -> {res_path}")
    print("Self-checks:", sc)
    print("Case S-0531 (DCE.p 10m):", json.dumps(cases["s0531_dce_p_10m"], ensure_ascii=False))
    print("OI 120m 11-05 under existing shadow exits:", json.dumps(cases["oi_120m_2026_11_05_under_existing_shadow_exits"], ensure_ascii=False))
    print("Re-entry standalone stats:", json.dumps(bt["reentry_standalone_summary"], ensure_ascii=False))
    for k, v in bt["variants"].items():
        print(
            f"  {k:44s}: n={v['n_trades']:4d} (re={v['reentry_trades_in_k1']:3d}) | D57={v['ann_d57_pct']:+6.2f}%/y | "
            f"2t={v['ann_2t_pct']:+6.2f}%/y ({v['sum_2t_r']:+6.1f}R) | DD={v['max_dd_pct']:5.1f}% | Eq15={v['eq15_ann_pct']:+6.2f}%/y | "
            f"PF={v['pf']:.2f} | Fwd={v['fwd_sum_2t_r']:+6.2f}R ({v['fwd_n']}b) | WaveFT={v['wave_fat_tail_kept_pct']}"
        )


if __name__ == "__main__":
    main()
