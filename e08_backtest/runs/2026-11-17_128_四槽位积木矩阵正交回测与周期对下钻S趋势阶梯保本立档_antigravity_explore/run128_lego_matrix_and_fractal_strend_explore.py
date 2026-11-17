#!/usr/bin/env python3
"""
Run 128 (Explore):
  1. Orthogonal 4-Slot Lego Matrix on A2_FractalPair_M2m (LIVE_5_FRACTAL_PAIRS):
       Slot B: B1_Run48_D3 / B2_STrend_SB1 / B3_STrend_U3 / B4_STrend_C1b / Ctrl_Fractal_Rand
       Slot C: C0_14t_Flat1R / C1_W25 (stop_dist <= 2.5*ATR) / C2_Tiered (0.5/0.8/1.1/1.4x) / CR20
       Slot D: D0_X0 / D1_Wait3R (X-CH3) / D2_StepBE (X-CH3_StepBE)
  2. D-65 Standalone Account Benchmarks (`standalone_strategies_d65`) for the 3 New Shadow Seats:
       - F-SB1_StepBE:    A2 5 pairs x B2_SB1 x C1_W25 x D2_StepBE (with D0_X0 / D1_Wait3R / C0 controls)
       - S-B1_StepBE_W25: A1 (10m/15m/30m) x B2_SB1+River x C1_W25 x D2_StepBE (with D0_X0 / D1_Wait3R controls)
       - U3-Wave_Tiered:  A1 (10m/30m/60m) x B3_U3+River x C2_Tiered x D1_Wait3R (with D0_X0 / D2_StepBE controls)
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
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

warnings.filterwarnings("ignore", category=RuntimeWarning)

RUN_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUN_DIR.parent.parent.parent
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN126_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_126_U3波长共振分级河道进化与C1b拐头成本占比门槛及15m亏损归因_antigravity_explore"

for p in (PROJECT_ROOT, RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN126_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run126_u3_evolution_c1b_costgate_15m_diag_explore as r126  # noqa: E402

core = r123.core
CUTOFF_STR = r124.CUTOFF_STR
CUTOFF_TS = r124.CUTOFF_TS
SPLIT_2025_TS = r124.SPLIT_2025_TS
LOAD_TFS: Tuple[str, ...] = ("10m", "15m", "30m", "60m", "120m", "240m", "1d")
MICRO_TFS: Tuple[str, ...] = ("10m", "15m", "30m", "60m")
SMALL_TFS_SET = set(r123.SMALL_STOP14_TFS)
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}


def sim_xch3_stepbe_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    step_be: bool = False,
    no_clock: bool = False,
) -> Dict[str, Any]:
    """Strict causal X-CH3 (`step_be=False`) or X-CH3_StepBE (`step_be=True`)."""
    if not step_be:
        return r123.sim_xch3_causal(
            ch, j_entry, max_idx, side, sl_price, risk_denom, cost_info, times_c, no_clock=no_clock
        )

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
        if (not no_clock) and best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            reason = "stagnant_no2r_48"
            break

        # Causal bar-close stop ratcheting (effective on bar cur_i + 1)
        if best_fav >= 2.0 * r_denom:
            cand_be = (entry_p + 0.15 * r_denom) if side == 1 else (entry_p - 0.15 * r_denom)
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


def build_macro_ok_mask(
    pM_exec: Dict[str, Any], m2M: Sequence[int], n_micro: int, side: int
) -> np.ndarray:
    """Strictly causal closed macro bar trend + non-counter-river mask mapped onto micro bars."""
    ma20 = pM_exec["M"][20]
    ma35 = pM_exec["M"][35]
    cM = pM_exec["C"]
    n_M = len(cM)
    ok_T: Dict[int, bool] = {}
    out = np.zeros(n_micro, dtype=bool)
    for j_c in range(n_micro):
        T_cl = int(m2M[j_c])
        if T_cl < 35 or T_cl >= n_M:
            continue
        cached = ok_T.get(T_cl)
        if cached is None:
            m20 = ma20[T_cl]
            m20_p = ma20[T_cl - 1]
            m35 = ma35[T_cl]
            c_val = cM[T_cl]
            if m20 is None or m20_p is None or m35 is None or c_val is None:
                cached = False
            else:
                v_ok = (side * (float(m20) - float(m35)) > 0.0) and (side * (float(m20) - float(m20_p)) > 0.0) and (side * (float(c_val) - float(m20)) > 0.0)
                if not v_ok:
                    cached = False
                else:
                    rv = core.compute_macro_river_state(pM_exec, T_cl, side)
                    cached = rv.get("river_state") != "counter_river_headwind"
            ok_T[T_cl] = cached
        out[j_c] = cached
    return out


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify causal truncation (0 diff), symmetry (0 diff), and SL0/SimXCH3 parity."""
    cinfo = cost_table["CZCE.SH"]
    tick = float(cinfo["tick"])
    bars_M = core.load_bars("KQ.i@CZCE.SH", "240m", data_cutoff=CUTOFF_STR, limit=1000000)
    bars_m = core.load_bars("KQ.i@CZCE.SH", "60m", data_cutoff=CUTOFF_STR, limit=1000000)
    bars_M = sorted(bars_M, key=lambda b: int(b["time"]))[-400:]
    bars_m = sorted(bars_m, key=lambda b: int(b["time"]))[-900:]
    off_M = r123.TF_CLOSE_OFFSET["240m"]
    off_m = r123.TF_CLOSE_OFFSET["60m"]

    exec_M_full, _, m2M_full = core.build_macro_to_micro_map(bars_M, bars_m, "240m", enable_live_tail=True)
    pM_full = core.prepare_series(exec_M_full, include_long_mas=True)
    ch_m_full = r123.prepare_chart_arrays(bars_m)
    r124.ensure_extra_mas(ch_m_full, periods=r125.EXTRA_SPINE_MAS)
    um_full = r125.compute_universal_masks(ch_m_full, 1)
    times_m_full = np.array([int(b["time"]) + off_m for b in bars_m], dtype=np.int64)

    macro_full_long = build_macro_ok_mask(pM_full, m2M_full, len(bars_m), 1)

    rng = np.random.default_rng(128)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(bars_m) - 20), size=50, replace=False))
    trunc_diffs = 0
    for k in ks:
        m_sub = bars_m[: k + 1]
        close_k = int(m_sub[-1]["time"]) + off_m
        M_sub = [b for b in bars_M if int(b["time"]) + off_M <= close_k]
        exec_M_t, _, m2M_t = core.build_macro_to_micro_map(M_sub, m_sub, "240m", enable_live_tail=True)
        pM_t = core.prepare_series(exec_M_t, include_long_mas=True)
        mac_t = build_macro_ok_mask(pM_t, m2M_t, len(m_sub), 1)
        if bool(mac_t[k]) != bool(macro_full_long[k]):
            trunc_diffs += 1
        ch_t = r123.prepare_chart_arrays(m_sub)
        r124.ensure_extra_mas(ch_t, periods=r125.EXTRA_SPINE_MAS)
        um_t = r125.compute_universal_masks(ch_t, 1)
        if bool(um_t["u3"][k]) != bool(um_full["u3"][k]):
            trunc_diffs += 1

    # Symmetry check on mirrored bars
    def _mirror(bs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [
            {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
            for b in bs
        ]

    m_mir = _mirror(bars_m)
    M_mir = _mirror(bars_M)
    exec_M_mir, _, m2M_mir = core.build_macro_to_micro_map(M_mir, m_mir, "240m", enable_live_tail=True)
    pM_mir = core.prepare_series(exec_M_mir, include_long_mas=True)
    macro_mir_short = build_macro_ok_mask(pM_mir, m2M_mir, len(m_mir), -1)
    ch_mir = r123.prepare_chart_arrays(m_mir)
    r124.ensure_extra_mas(ch_mir, periods=r125.EXTRA_SPINE_MAS)
    um_mir = r125.compute_universal_masks(ch_mir, -1)
    sym_diffs = int(np.sum(macro_full_long != macro_mir_short)) + int(np.sum(um_full["u3"] != um_mir["u3"]))

    # Parity check: sim_xch3_stepbe_causal(step_be=False) == r123.sim_xch3_causal
    parity_max_diff = 0.0
    for k in ks[:20]:
        sl_p, r_den, _ = r124.causal_swing_stop(ch_m_full, k, 1, tick, atr_floor=0.5)
        a = r123.sim_xch3_causal(ch_m_full, k, len(bars_m) - 1, 1, sl_p, r_den, cinfo, times_m_full)
        b = sim_xch3_stepbe_causal(ch_m_full, k, len(bars_m) - 1, 1, sl_p, r_den, cinfo, times_m_full, step_be=False)
        parity_max_diff = max(parity_max_diff, abs(a["net_d57_r"] - b["net_d57_r"]))

    if trunc_diffs != 0 or sym_diffs != 0 or parity_max_diff > 1e-12:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}, parity={parity_max_diff}")
    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "parity_max_diff": parity_max_diff,
        "passed": True,
    }


def _collect_walk(
    candidates: Sequence[Tuple[int, float, float, float, int, str]],
    sym: str,
    tf: str,
    side: int,
    pair_label: str,
    bars_m: Sequence[Dict[str, Any]],
    prep_m: Dict[str, Any],
    ch_m: Dict[str, Any],
    times_c: np.ndarray,
    cost_info: Dict[str, float],
    exit_mode: str,
    cache: Dict[Tuple[int, int, str, float, float], Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """Simulate non-overlapping trades over pre-validated entry tuples `(j_c, sl_p, r_denom, stop_ticks, tier, branch)`."""
    n_m = len(bars_m)
    out: List[Dict[str, Any]] = []
    act_exit = -1
    for (j_c, sl_p, r_denom, st_ticks, tier, branch) in candidates:
        if j_c <= act_exit or j_c >= n_m - 1:
            continue
        ck = (side, j_c, exit_mode, round(sl_p, 8), round(r_denom, 8))
        ex = cache.get(ck)
        if ex is None:
            if exit_mode == "D0_X0":
                ex = r124.simulate_x0_record(prep_m, bars_m, j_c, side, r_denom, cost_info, times_c, st_ticks)
            elif exit_mode == "D1_Wait3R":
                ex = sim_xch3_stepbe_causal(ch_m, j_c, n_m - 1, side, sl_p, r_denom, cost_info, times_c, step_be=False)
            elif exit_mode == "D2_StepBE":
                ex = sim_xch3_stepbe_causal(ch_m, j_c, n_m - 1, side, sl_p, r_denom, cost_info, times_c, step_be=True)
            else:
                raise ValueError(f"Unknown exit_mode: {exit_mode}")
            cache[ck] = ex
        act_exit = int(ex["exit_idx"])
        out.append({
            "sym": sym,
            "symbol": sym,
            "tf": tf,
            "micro_tf": tf,
            "pair": pair_label,
            "side": side,
            "j": int(j_c),
            "entry_close_ts": int(times_c[j_c]),
            "tier": int(tier),
            "branch": branch,
            **ex,
        })
    return out


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    sym_seed = sum(ord(c) * (i + 1) for i, c in enumerate(root))

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_times_c: Dict[str, np.ndarray] = {}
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
        if tf in MICRO_TFS:
            ch = r123.prepare_chart_arrays(bars)
            r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
            for p_l in (120, 168, 300):
                ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
            tf_ch[tf] = ch

    # Precompute micro signal candidates once per (tf, side)
    # Keys per micro tf & side:
    #   sb1_raw[tf][side]: list of (j_c, sl_box, risk, stop_dist, st_ticks, atr_j, tier, rv, fp_lbl)
    #   u3_raw[tf][side]:  list of (j_c, sl_p, r_denom, st_ticks, atr_j, tier, rv)
    #   c1b_raw[tf][side]: list of (j_c, sl_p, r_denom, st_ticks, cr_d57, atr_j, tier, rv)
    sb1_raw: Dict[Tuple[str, int], List[Tuple[int, float, float, float, float, float, int, str, str]]] = {}
    u3_raw: Dict[Tuple[str, int], List[Tuple[int, float, float, float, float, int, str]]] = {}
    c1b_raw: Dict[Tuple[str, int], List[Tuple[int, float, float, float, bool, float, int, str]]] = {}
    sim_cache_by_tf: Dict[str, Dict[Tuple[int, int, str, float, float], Dict[str, Any]]] = {tf: {} for tf in MICRO_TFS}

    strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_fractal_d1: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    mc_fractal_d2: Dict[int, List[Dict[str, Any]]] = defaultdict(list)

    for tf in MICRO_TFS:
        if tf not in tf_bars:
            continue
        bars = tf_bars[tf]
        prep = tf_prep[tf]
        ch = tf_ch[tf]
        times_c = tf_times_c[tf]
        n = len(bars)
        er15 = r123.r116_p1.compute_er15(ch["c"])
        kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        kser["M"] = dict(ch["ma"])
        m6_cache: Dict[Tuple[int, int], bool] = {}
        is_small = tf in SMALL_TFS_SET

        for side in (1, -1):
            tier_rv_memo: Dict[int, Tuple[int, str]] = {}

            def _tier_rv(jj: int) -> Tuple[int, str]:
                v = tier_rv_memo.get(jj)
                if v is None:
                    v = r125.classify_tier_1to4(ch, jj, side)
                    tier_rv_memo[jj] = v
                return v

            # B2_SB1 (Run 121 B1_FixOppK_MA35)
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            u2_js = [int(x) for x in (np.where(u2_cand[125 : n - 1])[0] + 125)]
            sb1_list: List[Tuple[int, float, float, float, float, float, int, str, str]] = []
            for j_b in u2_js:
                mk = (side, j_b)
                if mk not in m6_cache:
                    m6_cache[mk] = r123.r118.check_m6_d62(kser, j_b, side)
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b, side, ch, scans, masks_b1, m6_cache[mk], tick, is_small=is_small)
                if g is None:
                    continue
                fp, _w, sl_box, risk_b, stop_dist_b = g
                st_ticks = stop_dist_b / tick
                if is_small and st_ticks + 1e-9 < 14.0:
                    continue
                atr_j = float(ch["atr_eff"][j_b])
                tier, rv = _tier_rv(j_b)
                sb1_list.append((j_b, float(sl_box), float(risk_b), float(stop_dist_b), float(st_ticks), atr_j, tier, rv, f"{fp[0]}/{fp[1]}"))
            sb1_raw[(tf, side)] = sb1_list

            # B3_U3 (Run 125 U3_WaveResonant)
            um = r125.compute_universal_masks(ch, side)
            u3_js = [int(x) for x in (np.where(um["u3"][125 : n - 1])[0] + 125)]
            u3_list: List[Tuple[int, float, float, float, float, int, str]] = []
            for j_u in u3_js:
                sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_u, side, tick, atr_floor=0.5)
                if is_small and st_ticks + 1e-9 < 14.0:
                    continue
                atr_j = float(ch["atr_eff"][j_u])
                tier, rv = _tier_rv(j_u)
                u3_list.append((j_u, float(sl_p), float(r_den), float(st_ticks), atr_j, tier, rv))
            u3_raw[(tf, side)] = u3_list

            # B4_C1b (Run 124 c1_m10turn + cost gate cr20_min6t)
            cm = r124.compute_candidate_masks(ch, side)
            c1b_js = [int(x) for x in (np.where(cm["c1_m10turn"][125 : n - 1])[0] + 125)]
            c1b_list: List[Tuple[int, float, float, float, bool, float, int, str]] = []
            for j_c in c1b_js:
                sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_c, side, tick, atr_floor=0.5)
                _, r_s2, _ = r124.causal_swing_stop(ch, j_c, side, tick, atr_floor=1.0)
                if not r126.check_cost_gate(st_ticks, r_s2, tf, cost_info, "cr20_min6t"):
                    continue
                atr_j = float(ch["atr_eff"][j_c])
                tier, rv = _tier_rv(j_c)
                c1b_list.append((j_c, float(sl_p), float(r_den), float(st_ticks), True, atr_j, tier, rv))
            c1b_raw[(tf, side)] = c1b_list

        # ---- Single-TF Shadow Seat Scans ----
        sc_cache = sim_cache_by_tf[tf]
        # 1) S-B1_StepBE_W25 on ("10m", "15m", "30m"): A1 (not counter_river_headwind) x B2_SB1 x C1_W25 x D2_StepBE
        if tf in ("10m", "15m", "30m"):
            for side in (1, -1):
                cands_w25 = [
                    (j_c, sl_box, risk_b, st_t, tier, fp_lbl)
                    for (j_c, sl_box, risk_b, stop_d, st_t, atr_j, tier, rv, fp_lbl) in sb1_raw[(tf, side)]
                    if rv != "counter_river_headwind" and atr_j > 0 and stop_d <= 2.5 * atr_j
                ]
                strats["S-B1_StepBE_W25"].extend(_collect_walk(cands_w25, sym, tf, side, f"S-B1:{tf}", bars, prep, ch, times_c, cost_info, "D2_StepBE", sc_cache))
                strats["S-B1_W25_Wait3R"].extend(_collect_walk(cands_w25, sym, tf, side, f"S-B1:{tf}", bars, prep, ch, times_c, cost_info, "D1_Wait3R", sc_cache))
                strats["S-B1_W25_X0"].extend(_collect_walk(cands_w25, sym, tf, side, f"S-B1:{tf}", bars, prep, ch, times_c, cost_info, "D0_X0", sc_cache))

        # 2) U3-Wave_Tiered on ("10m", "30m", "60m"): A1 (not counter_river_headwind) x B3_U3 x C2_Tiered x D1_Wait3R
        if tf in ("10m", "30m", "60m"):
            for side in (1, -1):
                cands_u3 = [
                    (j_c, sl_p, r_den, st_t, tier, f"U3_T{tier}L")
                    for (j_c, sl_p, r_den, st_t, atr_j, tier, rv) in u3_raw[(tf, side)]
                    if rv != "counter_river_headwind"
                ]
                strats["U3-Wave_Tiered_FlatWait3R"].extend(_collect_walk(cands_u3, sym, tf, side, f"U3:{tf}", bars, prep, ch, times_c, cost_info, "D1_Wait3R", sc_cache))
                strats["U3-Wave_Tiered_FlatStepBE"].extend(_collect_walk(cands_u3, sym, tf, side, f"U3:{tf}", bars, prep, ch, times_c, cost_info, "D2_StepBE", sc_cache))
                strats["U3-Wave_Tiered_FlatX0"].extend(_collect_walk(cands_u3, sym, tf, side, f"U3:{tf}", bars, prep, ch, times_c, cost_info, "D0_X0", sc_cache))

    # ---- Matrix 1: A2_FractalPair_M2m (LIVE_5_FRACTAL_PAIRS) ----
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        if mtf not in tf_bars or utf not in tf_bars:
            continue
        ds_M, ds_m = tf_bars[mtf], tf_bars[utf]
        pm = tf_prep[utf]
        ch_m, tc_m = tf_ch[utf], tf_times_c[utf]
        sc_cache = sim_cache_by_tf[utf]
        pair_lbl = f"{mtf}->{utf}"
        is_small = utf in SMALL_TFS_SET

        exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
        pM_exec = core.prepare_series(exec_M, include_long_mas=True)
        exec_M_live, _, m2M_live = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=True)
        pM_live = core.prepare_series(exec_M_live, include_long_mas=True)

        # B1_Run48_D3 signals (exact canonical Run 48 rules)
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
            atr_j = float(ch_m["atr_eff"][j_e])

            # X-0 via core.simulate_exit_x2 (exact Active_Run48_X0)
            r_x0 = core.simulate_exit_x2(sg, pm, ds_m, hold_bars_max=48)
            ex_i0 = int(r_x0["exit_idx"])
            gross_r0 = float(r_x0["ret_r"])
            c_2t0 = cost_info["pure_2t_price"] / risk0
            d_e0 = dt.datetime.fromtimestamp(int(tc_m[j_e]), tz=dt.timezone.utc).date()
            d_x0 = dt.datetime.fromtimestamp(int(tc_m[ex_i0]), tz=dt.timezone.utc).date()
            c_d57_0 = (cost_info["d57_price"] if d_e0 == d_x0 else cost_info["d57_on_price"]) / risk0
            be_i0 = r_x0.get("breakeven_idx")
            rec_x0 = {
                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]),
                "exit_idx": ex_i0, "exit_close_ts": int(tc_m[ex_i0]),
                "breakeven_idx": int(be_i0) if be_i0 is not None else None,
                "breakeven_close_ts": int(tc_m[int(be_i0)]) if be_i0 is not None else None,
                "bars_held": ex_i0 - j_e, "exit_reason": r_x0.get("exit_reason", ""),
                "gross_r": gross_r0, "net_2t_r": gross_r0 - c_2t0, "net_d57_r": gross_r0 - c_d57_0,
                "stop_ticks": stop_ticks, "risk_pts": risk0, "entry_p": float(sg["entry_p"]),
                "stop_pct": risk0 / max(float(sg["entry_p"]), 1e-9), "one_lot_risk_rmb": risk0 * cost_info["multiplier"],
                "tier": 1, "branch": "Run48_D3",
            }
            strats["F_Run48 | C0_14t | D0_X0"].append(rec_x0)

            ex_d1 = sim_xch3_stepbe_causal(ch_m, j_e, len(ds_m) - 1, side0, sl_p0, risk0, cost_info, tc_m, step_be=False)
            rec_d1 = {"sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl, "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]), "tier": 1, "branch": "Run48_D3", **ex_d1}
            strats["F_Run48 | C0_14t | D1_Wait3R"].append(rec_d1)

            ex_d2 = sim_xch3_stepbe_causal(ch_m, j_e, len(ds_m) - 1, side0, sl_p0, risk0, cost_info, tc_m, step_be=True)
            rec_d2 = {"sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl, "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]), "tier": 1, "branch": "Run48_D3", **ex_d2}
            strats["F_Run48 | C0_14t | D2_StepBE"].append(rec_d2)
            if atr_j > 0 and risk0 <= 2.5 * atr_j:
                strats["F_Run48 | C1_W25 | D2_StepBE"].append(rec_d2)

        # Orthogonal micro triggers under A2 Macro M mask
        for side in (1, -1):
            mac_ok = build_macro_ok_mask(pM_live, m2M_live, len(ds_m), side)

            # B2_SB1 under Macro M
            sb1_c0 = [
                (j_c, sl_box, risk_b, st_t, tier, fp_lbl)
                for (j_c, sl_box, risk_b, stop_d, st_t, atr_j, tier, rv, fp_lbl) in sb1_raw[(utf, side)]
                if bool(mac_ok[j_c])
            ]
            sb1_c1 = [
                (j_c, sl_box, risk_b, st_t, tier, fp_lbl)
                for (j_c, sl_box, risk_b, stop_d, st_t, atr_j, tier, rv, fp_lbl) in sb1_raw[(utf, side)]
                if bool(mac_ok[j_c]) and atr_j > 0 and stop_d <= 2.5 * atr_j
            ]
            f_sb1_c0_d1 = _collect_walk(sb1_c0, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D1_Wait3R", sc_cache)
            strats["F_SB1 | C0_14t | D0_X0"].extend(_collect_walk(sb1_c0, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D0_X0", sc_cache))
            strats["F_SB1 | C0_14t | D1_Wait3R"].extend(f_sb1_c0_d1)
            strats["F_SB1 | C0_14t | D2_StepBE"].extend(_collect_walk(sb1_c0, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D2_StepBE", sc_cache))

            strats["F_SB1 | C1_W25 | D0_X0"].extend(_collect_walk(sb1_c1, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D0_X0", sc_cache))
            strats["F_SB1 | C1_W25 | D1_Wait3R"].extend(_collect_walk(sb1_c1, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D1_Wait3R", sc_cache))
            strats["F_SB1 | C1_W25 | D2_StepBE"].extend(_collect_walk(sb1_c1, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D2_StepBE", sc_cache))

            # B3_U3 under Macro M
            u3_c0 = [
                (j_c, sl_p, r_den, st_t, tier, f"U3_T{tier}L")
                for (j_c, sl_p, r_den, st_t, atr_j, tier, rv) in u3_raw[(utf, side)]
                if bool(mac_ok[j_c])
            ]
            u3_c1 = [
                (j_c, sl_p, r_den, st_t, tier, f"U3_T{tier}L")
                for (j_c, sl_p, r_den, st_t, atr_j, tier, rv) in u3_raw[(utf, side)]
                if bool(mac_ok[j_c]) and atr_j > 0 and r_den <= 2.5 * atr_j
            ]
            strats["F_U3 | C0_14t | D0_X0"].extend(_collect_walk(u3_c0, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D0_X0", sc_cache))
            strats["F_U3 | C0_14t | D1_Wait3R"].extend(_collect_walk(u3_c0, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D1_Wait3R", sc_cache))
            strats["F_U3 | C0_14t | D2_StepBE"].extend(_collect_walk(u3_c0, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D2_StepBE", sc_cache))
            strats["F_U3 | C1_W25 | D2_StepBE"].extend(_collect_walk(u3_c1, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D2_StepBE", sc_cache))

            # B4_C1b under Macro M
            c1b_cr = [
                (j_c, sl_p, r_den, st_t, tier, "C1b")
                for (j_c, sl_p, r_den, st_t, _, atr_j, tier, rv) in c1b_raw[(utf, side)]
                if bool(mac_ok[j_c])
            ]
            strats["F_C1b | CR20 | D1_Wait3R"].extend(_collect_walk(c1b_cr, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D1_Wait3R", sc_cache))
            strats["F_C1b | CR20 | D2_StepBE"].extend(_collect_walk(c1b_cr, sym, utf, side, pair_lbl, ds_m, pm, ch_m, tc_m, cost_info, "D2_StepBE", sc_cache))

            # Matched Macro Random Control (10 seeds matching f_sb1_c0_d1 count in macro_ok pool)
            n_target = len(f_sb1_c0_d1)
            mac_pool = np.where(mac_ok[125 : len(ds_m) - 1])[0] + 125
            if n_target > 0 and len(mac_pool) > 0:
                pair_idx = core.LIVE_5_FRACTAL_PAIRS.index((mtf, utf))
                for s_i in range(10):
                    rng = np.random.default_rng(128000 + s_i * 997 + sym_seed * 17 + pair_idx * 31 + (1 if side == 1 else 2))
                    perm = rng.permutation(mac_pool)
                    occ_1: List[Tuple[int, int]] = []
                    occ_2: List[Tuple[int, int]] = []
                    c_picked = 0
                    for jr_np in perm:
                        jr = int(jr_np)
                        if any(a <= jr <= b for a, b in occ_1):
                            continue
                        sl_r, r_r, st_r = r124.causal_swing_stop(ch_m, jr, side, tick, atr_floor=0.5)
                        if is_small and st_r + 1e-9 < 14.0:
                            continue
                        ex1 = sim_xch3_stepbe_causal(ch_m, jr, len(ds_m) - 1, side, sl_r, r_r, cost_info, tc_m, step_be=False)
                        occ_1.append((jr, int(ex1["exit_idx"])))
                        mc_fractal_d1[s_i].append({
                            "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                            "side": side, "j": jr, "entry_close_ts": int(tc_m[jr]), "tier": 1, **ex1,
                        })
                        if not any(a <= jr <= b for a, b in occ_2):
                            ex2 = sim_xch3_stepbe_causal(ch_m, jr, len(ds_m) - 1, side, sl_r, r_r, cost_info, tc_m, step_be=True)
                            occ_2.append((jr, int(ex2["exit_idx"])))
                            mc_fractal_d2[s_i].append({
                                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                                "side": side, "j": jr, "entry_close_ts": int(tc_m[jr]), "tier": 1, **ex2,
                            })
                        c_picked += 1
                        if c_picked >= n_target:
                            break

    return {
        "root": root,
        "strats": dict(strats),
        "mc_fractal_d1": dict(mc_fractal_d1),
        "mc_fractal_d2": dict(mc_fractal_d2),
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


def _eval_split(
    trades: Sequence[Dict[str, Any]],
    t_a: int,
    t_b: int,
    rand_mean: float = 0.0,
    rand_sd: float = 0.0,
    has_rand: bool = False,
) -> Dict[str, Any]:
    ev = r123.evaluate_standalone_account(
        list(trades), t_a, t_b, rand_mean_r=rand_mean, rand_sd_r=rand_sd, has_matched_rand=has_rand
    )
    return _strip_vals(ev) if ev.get("n_trades", 0) > 0 else {"n_trades": 0}


def _median_rand_stats(
    mc_by_seed: Dict[int, List[Dict[str, Any]]], t_a: int, t_b: int
) -> Tuple[Dict[str, Any], float, float]:
    seed_evals: List[Dict[str, Any]] = []
    avg_rs: List[float] = []
    for s_i in sorted(mc_by_seed):
        ev = r123.evaluate_standalone_account(mc_by_seed[s_i], t_a, t_b)
        if ev.get("n_trades", 0) > 0:
            seed_evals.append(_strip_vals(ev))
            avg_rs.append(float(ev["net2t"]["avg_r"]))
    if not seed_evals:
        return {"n_trades": 0}, 0.0, 0.0
    seed_evals.sort(key=lambda x: float(x["net_d57"]["sum_r"]))
    med = seed_evals[len(seed_evals) // 2]
    rm = float(np.mean(avg_rs))
    rs = float(np.std(avg_rs, ddof=1)) if len(avg_rs) > 1 else 0.0
    return med, rm, rs


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    lines: List[str] = [
        "# Run 128（探索轮）：四槽位积木（Lego）正交回测与周期对下钻 S-Trend + 阶梯保本立档",
        "",
        f"- **数据截点**：`{res['cutoff_str']}`（`{res['elapsed_sec']:.1f}s` · 脚本 SHA256 `{res['script_sha256']}`）",
        f"- **自检验证**：因果截断 `{sc['truncation_points']}` 点差异=`{sc['truncation_diffs']}` · 镜像对称差异=`{sc['symmetry_diffs']}` · `SL0/X-CH3` 奇偶误差=`{sc['parity_max_diff']:.2e}` → **PASS**",
        "- **统一账户口径（D-65）**：初始资金 `1,000,000` RMB · 基准 `1R = 0.5% = 5,000` RMB · 同流同品种并发 `K=1`（按平仓/保本释放）· 全天勤 `15` 主连品种。",
        "",
        "## 1. Matrix 1 — `A2_FractalPair_M2m`（实盘 5 组跨周期对）正交积木全量对照（Full）",
        "| 组合编码（Slot B × Slot C × Slot D） | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | `D-57` 总 R | 最大回撤 (`D57`) | 等 15% DD 年化 | 胜率 / 盈亏比 | PF | 峰值并发 / 峰值保证金% | 对随机 z |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | :--- | ---: |",
    ]
    mat1_order = [
        "F_Run48 | C0_14t | D0_X0",
        "F_Run48 | C0_14t | D1_Wait3R",
        "F_Run48 | C0_14t | D2_StepBE",
        "F_Run48 | C1_W25 | D2_StepBE",
        "F_SB1 | C0_14t | D0_X0",
        "F_SB1 | C0_14t | D1_Wait3R",
        "F_SB1 | C0_14t | D2_StepBE",
        "F_SB1 | C1_W25 | D0_X0",
        "F_SB1 | C1_W25 | D1_Wait3R",
        "F_SB1 | C1_W25 | D2_StepBE",
        "F_U3 | C0_14t | D0_X0",
        "F_U3 | C0_14t | D1_Wait3R",
        "F_U3 | C0_14t | D2_StepBE",
        "F_U3 | C2_Tiered | D1_Wait3R",
        "F_U3 | C2_Tiered | D2_StepBE",
        "F_U3 | C1_W25 | D2_StepBE",
        "F_C1b | CR20 | D1_Wait3R",
        "F_C1b | CR20 | D2_StepBE",
        "Ctrl_Fractal_Rand | D1_Wait3R",
        "Ctrl_Fractal_Rand | D2_StepBE",
    ]
    m1 = res["matrix1_fractal"]
    for name in mat1_order:
        st = m1.get(name, {}).get("Full", {})
        if not st or st.get("n_trades", 0) == 0:
            continue
        d57, n2t = st["net_d57"], st["net2t"]
        has_zr = ("z_vs_rand" in st) and ("D1_" in name or "D2_" in name) and ("CR20" not in name) and ("Ctrl" not in name)
        zr = f"`{st['z_vs_rand']:+.2f}`" if has_zr else "`—`"
        lines.append(
            f"| `{name}` | `{st['n_trades']}` | `{st['span_years']:.2f}y` | **`{d57['ann_ret_pct']:+.2f}%/y`** | `{n2t['ann_ret_pct']:+.2f}%/y` | "
            f"`{d57['sum_r']:+.1f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | "
            f"`{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | "
            f"`{st['peak_pos']} / {st['peak_margin_pct']:.1f}%` | {zr} |"
        )

    lines.extend([
        "",
        "### 1.1 `A2_FractalPair_M2m` 时间分段样本内外对照（`Pre2025` vs `Design_2025_2026`）",
        "| 组合编码 | `Pre2025` 笔数 | `Pre2025 D-57` 年化 | `Pre2025 2t` 均 R | `Design25-26` 笔数 | `Design D-57` 年化 | `Design 2t` 均 R |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for name in mat1_order:
        sp_p = m1.get(name, {}).get("Pre2025", {})
        sp_d = m1.get(name, {}).get("Design_2025_2026", {})
        if not sp_p.get("n_trades") and not sp_d.get("n_trades"):
            continue
        ps = f"`{sp_p['n_trades']}` | `{sp_p['net_d57']['ann_ret_pct']:+.2f}%/y` | `{sp_p['net2t']['avg_r']:+.4f}R`" if sp_p.get("n_trades") else "`0` | `—` | `—`"
        ds = f"`{sp_d['n_trades']}` | `{sp_d['net_d57']['ann_ret_pct']:+.2f}%/y` | `{sp_d['net2t']['avg_r']:+.4f}R`" if sp_d.get("n_trades") else "`0` | `—` | `—`"
        lines.append(f"| `{name}` | {ps} | {ds} |")

    lines.extend([
        "",
        "### 1.2 实盘 5 组跨周期对分拆（`F_Run48|D0_X0` vs `F_SB1|C1_W25|D2_StepBE` vs `F_U3|C2_Tiered|D1_Wait3R` · Full）",
        "| 周期对 | `Run48_X0` (`N / D57年化 / DD / 均2t`) | `F-SB1_StepBE` (`N / D57年化 / DD / 均2t`) | `F_U3|C2|D1` (`N / D57年化 / DD / 均2t`) |",
        "| :--- | :--- | :--- | :--- |",
    ])
    pp = res["per_pair_breakdown"]
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pl = f"{mtf}->{utf}"
        cells = []
        for sk in ("F_Run48 | C0_14t | D0_X0", "F_SB1 | C1_W25 | D2_StepBE", "F_U3 | C2_Tiered | D1_Wait3R"):
            row = pp.get(pl, {}).get(sk, {})
            if row.get("n_trades", 0) > 0:
                cells.append(f"`{row['n_trades']}` / `{row['net_d57']['ann_ret_pct']:+.2f}%` / `{row['net_d57']['max_dd_pct']:.1f}%` / `{row['net2t']['avg_r']:+.3f}R`")
            else:
                cells.append("`0`")
        lines.append(f"| `{pl}` | {' | '.join(cells)} |")

    lines.extend([
        "",
        "## 2. Matrix 2 — 3 个新影子席位 `standalone_strategies_d65` 全量与分段立档",
        "| 策略席位 (`Shadow Seat`) | 定位与积木拼装 | 笔数 | 年限 | `D-57` 年化 | `2t` 年化 | 最大回撤 | 等 15% DD 年化 | 胜率 / 盈亏比 | `Pre2025` 年化 | `Design25-26` 年化 |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :---: | ---: | ---: |",
    ])
    lb_meta = [
        ("F-SB1_StepBE", "`A2 5对 × B2_SB1 × C1_W25 × D2_StepBE` (主推)"),
        ("F-SB1_Wait3R", "`A2 5对 × B2_SB1 × C1_W25 × D1_Wait3R` (对照)"),
        ("F-SB1_X0", "`A2 5对 × B2_SB1 × C1_W25 × D0_X0` (对照)"),
        ("S-B1_StepBE_W25", "`A1(10/15/30m) × B2_SB1+River × C1_W25 × D2_StepBE` (主推)"),
        ("S-B1_W25_Wait3R", "`A1(10/15/30m) × B2_SB1+River × C1_W25 × D1_Wait3R` (对照)"),
        ("S-B1_W25_X0", "`A1(10/15/30m) × B2_SB1+River × C1_W25 × D0_X0` (对照)"),
        ("U3-Wave_Tiered", "`A1(10/30/60m) × B3_U3+River × C2_Tiered × D1_Wait3R` (主推)"),
        ("U3-Wave_Tiered_StepBE", "`A1(10/30/60m) × B3_U3+River × C2_Tiered × D2_StepBE` (对照)"),
        ("U3-Wave_Tiered_X0", "`A1(10/30/60m) × B3_U3+River × C2_Tiered × D0_X0` (对照)"),
        ("Run48_X0", "`A2 5对 × B1_Run48 × C0_14t × D0_X0` (现役基准)"),
        ("Run48_Wait3R", "`A2 5对 × B1_Run48 × C0_14t × D1_Wait3R` (Run48 换 XCH3)"),
        ("Run48_StepBE", "`A2 5对 × B1_Run48 × C0_14t × D2_StepBE` (Run48 换 StepBE)"),
    ]
    sd65 = res["standalone_strategies_d65"]
    for sk, desc in lb_meta:
        sf = sd65.get(sk, {}).get("Full", {})
        if not sf or sf.get("n_trades", 0) == 0:
            continue
        sp = sd65[sk].get("Pre2025", {})
        sd = sd65[sk].get("Design_2025_2026", {})
        p_ann = f"`{sp['net_d57']['ann_ret_pct']:+.2f}%/y`" if sp.get("n_trades") else "`—`"
        d_ann = f"`{sd['net_d57']['ann_ret_pct']:+.2f}%/y`" if sd.get("n_trades") else "`—`"
        lines.append(
            f"| `{sk}` | {desc} | `{sf['n_trades']}` | `{sf['span_years']:.2f}y` | **`{sf['net_d57']['ann_ret_pct']:+.2f}%/y`** | "
            f"`{sf['net2t']['ann_ret_pct']:+.2f}%/y` | `{sf['net_d57']['max_dd_pct']:.1f}%` | `{sf['net_d57']['eq15_ann_pct']:+.2f}%/y` | "
            f"`{sf['net_d57']['win_rate_pct']:.1f}% / {sf['net_d57']['payoff_ratio']:.2f}` | {p_ann} | {d_ann} |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    cost_table = r123.load_full_cost_table()
    sc = run_self_checks(cost_table)
    print(f"[Run 128] Self-check PASS: {sc}")

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    n_procs = min(8, os.cpu_count() or 4, len(tasks))
    with Pool(processes=n_procs) as pool:
        worker_out = pool.map(process_symbol_worker, tasks)

    all_strats: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    mc_d1: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    mc_d2: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    tf_start_min: Dict[str, int] = {}
    tf_end_max: Dict[str, int] = {}

    for w in worker_out:
        for k, lst in w["strats"].items():
            all_strats[k].extend(lst)
        for s_i, lst in w["mc_fractal_d1"].items():
            mc_d1[s_i].extend(lst)
        for s_i, lst in w["mc_fractal_d2"].items():
            mc_d2[s_i].extend(lst)
        for tf, (ta, tb) in w["tf_spans"].items():
            tf_start_min[tf] = min(tf_start_min.get(tf, ta), ta)
            tf_end_max[tf] = max(tf_end_max.get(tf, tb), tb)

    # Apply C2_Tiered 0.5/0.8/1.1/1.4x lot scaling cleanly via r125 helper
    all_strats["F_U3 | C2_Tiered | D1_Wait3R"] = r125.scale_trades_by_tier(all_strats["F_U3 | C0_14t | D1_Wait3R"], TIER_WEIGHTS)
    all_strats["F_U3 | C2_Tiered | D2_StepBE"] = r125.scale_trades_by_tier(all_strats["F_U3 | C0_14t | D2_StepBE"], TIER_WEIGHTS)
    all_strats["U3-Wave_Tiered"] = r125.scale_trades_by_tier(all_strats["U3-Wave_Tiered_FlatWait3R"], TIER_WEIGHTS)
    all_strats["U3-Wave_Tiered_StepBE"] = r125.scale_trades_by_tier(all_strats["U3-Wave_Tiered_FlatStepBE"], TIER_WEIGHTS)
    all_strats["U3-Wave_Tiered_X0"] = r125.scale_trades_by_tier(all_strats["U3-Wave_Tiered_FlatX0"], TIER_WEIGHTS)

    # Aliases for standalone_strategies_d65
    all_strats["F-SB1_StepBE"] = all_strats["F_SB1 | C1_W25 | D2_StepBE"]
    all_strats["F-SB1_Wait3R"] = all_strats["F_SB1 | C1_W25 | D1_Wait3R"]
    all_strats["F-SB1_X0"] = all_strats["F_SB1 | C1_W25 | D0_X0"]
    all_strats["Run48_X0"] = all_strats["F_Run48 | C0_14t | D0_X0"]
    all_strats["Run48_Wait3R"] = all_strats["F_Run48 | C0_14t | D1_Wait3R"]
    all_strats["Run48_StepBE"] = all_strats["F_Run48 | C0_14t | D2_StepBE"]

    global_start = min(tf_start_min.values())
    global_end = min(CUTOFF_TS, max(tf_end_max.values()))
    split_ranges: Dict[str, Tuple[int, int]] = {
        "Full": (global_start, global_end),
        "Pre2025": (global_start, SPLIT_2025_TS - 1),
        "Design_2025_2026": (SPLIT_2025_TS, global_end),
    }

    # Evaluate Matched Random Controls on Matrix 1 splits
    rand_d1: Dict[str, Tuple[Dict[str, Any], float, float]] = {}
    rand_d2: Dict[str, Tuple[Dict[str, Any], float, float]] = {}
    for sp_name, (ta, tb) in split_ranges.items():
        rand_d1[sp_name] = _median_rand_stats(mc_d1, ta, tb)
        rand_d2[sp_name] = _median_rand_stats(mc_d2, ta, tb)

    matrix1_keys = [
        "F_Run48 | C0_14t | D0_X0", "F_Run48 | C0_14t | D1_Wait3R", "F_Run48 | C0_14t | D2_StepBE", "F_Run48 | C1_W25 | D2_StepBE",
        "F_SB1 | C0_14t | D0_X0", "F_SB1 | C0_14t | D1_Wait3R", "F_SB1 | C0_14t | D2_StepBE",
        "F_SB1 | C1_W25 | D0_X0", "F_SB1 | C1_W25 | D1_Wait3R", "F_SB1 | C1_W25 | D2_StepBE",
        "F_U3 | C0_14t | D0_X0", "F_U3 | C0_14t | D1_Wait3R", "F_U3 | C0_14t | D2_StepBE",
        "F_U3 | C2_Tiered | D1_Wait3R", "F_U3 | C2_Tiered | D2_StepBE", "F_U3 | C1_W25 | D2_StepBE",
        "F_C1b | CR20 | D1_Wait3R", "F_C1b | CR20 | D2_StepBE",
    ]
    matrix1_fractal: Dict[str, Dict[str, Any]] = {}
    for mk in matrix1_keys:
        matrix1_fractal[mk] = {}
        is_d2 = "D2_StepBE" in mk
        for sp_name, (ta, tb) in split_ranges.items():
            med, rm, rs = (rand_d2[sp_name] if is_d2 else rand_d1[sp_name])
            has_r = (not ("C0_14t | D0" in mk or "CR20" in mk or "C1_W25 | D0" in mk)) and rs > 0.0
            matrix1_fractal[mk][sp_name] = _eval_split(all_strats[mk], ta, tb, rand_mean=rm, rand_sd=rs, has_rand=has_r)
        matrix1_fractal[mk]["Post2025"] = matrix1_fractal[mk]["Design_2025_2026"]

    matrix1_fractal["Ctrl_Fractal_Rand | D1_Wait3R"] = {sp: rand_d1[sp][0] for sp in split_ranges}
    matrix1_fractal["Ctrl_Fractal_Rand | D2_StepBE"] = {sp: rand_d2[sp][0] for sp in split_ranges}

    # Per-pair breakdown for key Fractal strategies
    per_pair_breakdown: Dict[str, Dict[str, Any]] = {}
    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        pl = f"{mtf}->{utf}"
        per_pair_breakdown[pl] = {}
        for mk in ("F_Run48 | C0_14t | D0_X0", "F_SB1 | C1_W25 | D2_StepBE", "F_U3 | C2_Tiered | D1_Wait3R"):
            sub = [t for t in all_strats[mk] if t.get("pair") == pl]
            per_pair_breakdown[pl][mk] = _eval_split(sub, global_start, global_end)

    # Standalone D-65 Benchmarks for 3 New Shadow Seats + controls
    lb_keys = [
        "F-SB1_StepBE", "F-SB1_Wait3R", "F-SB1_X0",
        "S-B1_StepBE_W25", "S-B1_W25_Wait3R", "S-B1_W25_X0",
        "U3-Wave_Tiered", "U3-Wave_Tiered_StepBE", "U3-Wave_Tiered_X0",
        "Run48_X0", "Run48_Wait3R", "Run48_StepBE",
    ]
    standalone_strategies_d65: Dict[str, Dict[str, Any]] = {}
    for lk in lb_keys:
        standalone_strategies_d65[lk] = {}
        is_frac = lk.startswith("F-") or lk.startswith("Run48")
        is_d2 = "StepBE" in lk
        for sp_name, (ta, tb) in split_ranges.items():
            if is_frac:
                _, rm, rs = (rand_d2[sp_name] if is_d2 else rand_d1[sp_name])
                standalone_strategies_d65[lk][sp_name] = _eval_split(all_strats[lk], ta, tb, rand_mean=rm, rand_sd=rs, has_rand=(rs > 0))
            else:
                standalone_strategies_d65[lk][sp_name] = _eval_split(all_strats[lk], ta, tb)
        standalone_strategies_d65[lk]["Post2025"] = standalone_strategies_d65[lk]["Design_2025_2026"]

    elapsed = time.time() - t0
    res = {
        "run": 128,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha256": script_sha,
        "elapsed_sec": round(elapsed, 2),
        "self_checks": sc,
        "matrix1_fractal": matrix1_fractal,
        "per_pair_breakdown": per_pair_breakdown,
        "standalone_strategies_d65": standalone_strategies_d65,
    }

    out_json = RUN_DIR / "results_run128.json"
    out_md = RUN_DIR / "report.md"
    out_json.write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md.write_text(render_report_md(res) + "\n", encoding="utf-8")

    print(f"[Run 128] Completed in {elapsed:.1f}s -> {out_json.name} & {out_md.name}")
    for sk in ("F-SB1_StepBE", "S-B1_StepBE_W25", "U3-Wave_Tiered", "Run48_X0"):
        sf = standalone_strategies_d65[sk]["Full"]
        print(
            f"  {sk:18s}: n={sf['n_trades']:4d} span={sf['span_years']:.2f}y "
            f"D57={sf['net_d57']['ann_ret_pct']:+6.2f}%/y 2t={sf['net2t']['ann_ret_pct']:+6.2f}%/y "
            f"DD={sf['net_d57']['max_dd_pct']:5.1f}% Eq15={sf['net_d57']['eq15_ann_pct']:+6.2f}%/y"
        )


if __name__ == "__main__":
    main()
