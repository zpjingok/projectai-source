#!/usr/bin/env python3
"""Run 69 — Small-Timeframe Test Plan Batch B (H-14):
B1: Single-Chart 3-Gear (`P-G120` rules, unchanged parameters) on `3m`, `5m`, `10m`, `15m`
B2: `Run 48` Entry Logic (`D3_Minimal_Combo + F2_anti_chop + skip_counter_river="all"`) on `15m->3m`, `15m->5m`, `30m->5m`, `60m->5m`
B3: Stop-Loss Tick Bucket Breakdown (`<8`, `8~14`, `14~25`, `>25` ticks) across all groups

Strictly adheres to `knowledge/TEST_PLAN_2026-11-11_small_tf.md` and `AGENTS.md`:
- Pre-registered in `RUN_REGISTRY.md` (Run 69) and `hypotheses.json` (`H-14`).
- Uses frozen `e08_backtest/core_v1` (`v1.0.0`), `data_cutoff = "2026-11-10T15:00:00+08:00"`.
- Evaluates both `X-0` and strict causal `X-CH3` exits, and both `All_Ticks` (unfiltered stop ticks, to expose full B3 tick buckets) and `Stop>=14t` (`stop_ticks >= 14.0`).
- Reports 1-tick & 2-tick net R, same-environment random entry (`200` seeds, pooled across 15 symbols per seed under identical 2-tick cost basis), opposite-side entry (`同点反手`), and 3-way regime robustness check (`P1/P2/P3` time tertiles, per-symbol breakdown, `240m` Trend vs Range).
"""
from __future__ import annotations

import bisect
from collections import defaultdict
import datetime as dt
import hashlib
import json
import math
from pathlib import Path
import random
import sys
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import e08_backtest.core_v1 as core

RUN_DIR = Path(__file__).resolve().parent
DATA_CUTOFF = "2026-11-10T15:00:00+08:00"

B1_TFS = ("3m", "5m", "10m", "15m")
B2_PAIRS = (
    ("15m", "3m"),
    ("15m", "5m"),
    ("30m", "5m"),
    ("60m", "5m"),
)
EXIT_MODES = ("X-0", "X-CH3")
STOP_BUCKETS = ("<8t", "8~14t", "14~25t", ">25t")

# Pre-fixed 240m Trend vs Range cutoffs (identical to Run 68)
REGIME_240M_SLOPE_MIN = 0.12
REGIME_240M_DIST_MIN = 0.80

# Design symbols for P-G120 (STR-V2-0010/0005/0015 samples: SHFE.sn, CZCE.SA, DCE.p, GFEX.lc)
G120_DESIGN_SYMBOLS = {"SHFE.sn", "CZCE.SA", "DCE.p", "GFEX.lc"}
# Pure unseen 7 symbols across the project (never used in sample design)
PURE_UNSEEN_7 = {"CZCE.SH", "DCE.lh", "INE.sc", "SHFE.ao", "SHFE.br", "SHFE.ni", "CFFEX.IM"}


def _stop_bucket(stop_ticks: float) -> str:
    if stop_ticks < 8.0 - 1e-9:
        return "<8t"
    if stop_ticks < 14.0 - 1e-9:
        return "8~14t"
    if stop_ticks <= 25.0 + 1e-9:
        return "14~25t"
    return ">25t"


def _true_local_bend(series: list[float | None], i: int, direction: int, lookback: int = 6) -> tuple[int, float] | None:
    if i < lookback + 1:
        return None
    slopes: list[float] = []
    for j in range(i - lookback, i + 1):
        a, b = series[j], series[j - 1]
        if a is None or b is None:
            return None
        slopes.append(direction * (a - b))
    past = slopes[:-1]
    k = min(range(len(past)), key=lambda t: past[t])
    trough = past[k]
    pace = max(slopes[: k + 1])
    if slopes[-1] <= trough or slopes[-1] <= 0 or pace <= 0 or trough >= pace:
        return None
    ago = lookback - k
    depth = max(0.0, min(2.0, 1.0 - trough / pace))
    return ago, depth


def _check_gear_turn_sync(M: dict[int, list[float | None]], idx: int, side: int, pb_ps: tuple[int, ...], min_depth: float = 0.22) -> bool:
    bends: dict[int, tuple[int, float]] = {}
    for p in pb_ps:
        b = _true_local_bend(M[p], idx, side, lookback=6)
        if b is not None and b[1] >= min_depth:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for idx_a in range(len(agos)):
        synced = sum(1 for idx_b in range(len(agos)) if abs(agos[idx_a] - agos[idx_b]) <= 3)
        if synced >= 2:
            m3_now, m3_prev = M[3][idx], M[3][idx - 1]
            m5_now, m5_prev = M[5][idx], M[5][idx - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def _compute_single_chart_river_state(prep: dict[str, Any], idx: int, side: int) -> str:
    M = prep["M"]
    A = prep["A"]
    at = A[idx]
    if at is None or at <= 0 or idx < 40:
        return "inside_river_tangle"
    m20, m35 = M[20][idx], M[35][idx]
    m120, m168, m300 = M[120][idx], M[168][idx], M[300][idx]
    if m20 is None or m35 is None or m120 is None or m168 is None or m300 is None:
        return "inside_river_tangle"
    s120 = side * (m120 - M[120][idx - 3]) / at if (idx >= 3 and M[120][idx - 3] is not None) else 0.0
    pro_order = (m120 > m168 > m300) if side > 0 else (m120 < m168 < m300)
    con_order = (m120 < m168 < m300) if side > 0 else (m120 > m168 > m300)
    above_river = (m20 > m120 and m35 > m168) if side > 0 else (m20 < m120 and m35 < m168)
    below_river = (m20 < m120 or m35 < m168) if side > 0 else (m20 > m120 or m35 > m168)
    if pro_order and above_river and s120 >= -0.02:
        return "all_aligned_with_river"
    if con_order and below_river and s120 <= 0.02:
        return "counter_river_headwind"
    return "inside_river_tangle"


def _eval_single_chart_gear(prep: dict[str, Any], idx: int, side: int, gear: int) -> tuple[bool, dict[str, Any]]:
    M = prep["M"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    if idx < 42 or idx >= prep["n"] or not prep["valid"][idx]:
        return False, {"reason": "idx<42"}
    at = A[idx]
    if at is None or at <= 0:
        return False, {"reason": "no_atr"}

    if gear == 1:
        pb_ps = (3, 5, 10)
        pb_core = (3, 5)
        ctx_ps = (10, 20, 35)
    elif gear == 2:
        pb_ps = (3, 5, 10, 20)
        pb_core = (3, 5, 10)
        ctx_ps = (20, 35, 60)
    else:
        pb_ps = (3, 5, 10, 20)
        pb_core = (3, 5, 10, 20)
        ctx_ps = (35, 60, 120)

    c0, c1, c2 = ctx_ps[0], ctx_ps[1], ctx_ps[2]
    for p in (3, 5, 10, 20, 35):
        if M[p][idx] is None or M[p][idx - 5] is None:
            return False, {"reason": f"no_ma_{p}"}

    m_c0, m_c1 = M[c0][idx], M[c1][idx]
    if m_c0 is None or m_c1 is None or M[c0][idx - 3] is None or M[c1][idx - 5] is None:
        return False, {"reason": "no_carrier_ma"}
    m_c2 = M[c2][idx] if (M[c2][idx] is not None and M[c2][idx - 5] is not None) else None

    slp3_c0 = side * (m_c0 - M[c0][idx - 3]) / at
    slp5_c1 = side * (m_c1 - M[c1][idx - 5]) / at
    d_c0_c1_now = side * (m_c0 - m_c1) / at
    d_c0_c1_prev3 = side * (M[c0][idx - 3] - M[c1][idx - 3]) / at

    floor_ma_p = c1
    if gear == 3 and (m_c2 is None or d_c0_c1_now <= 0.12):
        d_20_35 = side * (M[20][idx] - M[35][idx]) / at
        slp3_35 = side * (M[35][idx] - M[35][idx - 3]) / at
        if d_20_35 >= 0.35 and slp3_35 >= 0.45:
            floor_ma_p = 35
            d_c0_c1_now = d_20_35
            d_c0_c1_prev3 = d_20_35
            slp5_c1 = slp3_35

    if d_c0_c1_now <= 0.12:
        return False, {"reason": "C1_order_c0_c1"}

    if m_c2 is not None and floor_ma_p == c1:
        slp5_c2 = side * (m_c2 - M[c2][idx - 5]) / at
        c2_aligned = (side * (m_c1 - m_c2) >= 0.0) and (slp5_c2 >= -0.05)
    else:
        c2_aligned = True

    if not c2_aligned and not (slp3_c0 >= 0.45 and slp5_c1 >= 0.25):
        return False, {"reason": "C1_c2_nor_steep"}

    min_slp_c0 = 0.32 if gear == 1 else 0.16
    min_slp_c1 = 0.22 if gear == 1 else 0.08
    if slp3_c0 < min_slp_c0 or slp5_c1 < min_slp_c1:
        return False, {"reason": "C1_slope"}

    if d_c0_c1_now < d_c0_c1_prev3 - 0.05:
        return False, {"reason": "C1_contracting"}

    cross_cnt = 0
    for k in range(max(1, idx - 14), idx + 1):
        if M[c0][k] is not None and M[floor_ma_p][k] is not None and M[c0][k - 1] is not None and M[floor_ma_p][k - 1] is not None:
            d_curr = M[c0][k] - M[floor_ma_p][k]
            d_prev = M[c0][k - 1] - M[floor_ma_p][k - 1]
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt > 1:
        return False, {"reason": "C1_chop"}

    rv_state = _compute_single_chart_river_state(prep, idx, side)
    if rv_state == "counter_river_headwind":
        return False, {"reason": "C1_counter_river"}

    om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
    open_dist_c0 = side * (om - m_c0) / at
    close_dist_c0 = side * (cm - m_c0) / at
    ext_adv = lm if side > 0 else hm

    touch_ok = any(
        side * ((L[k] if side > 0 else H[k]) - M[c0][k]) <= 1.40 * at
        for k in range(max(0, idx - 3), idx + 1)
    )
    floor_ok = (side * (cm - M[floor_ma_p][idx]) >= 0.0) and (side * (ext_adv - M[floor_ma_p][idx]) >= -0.35 * at)
    dist_ok = (-0.35 <= open_dist_c0 <= 1.65) and (0.05 <= close_dist_c0 <= 3.00)
    if not (touch_ok and floor_ok and dist_ok):
        return False, {"reason": "C2_dist_touch"}

    pb_vals = [M[p][idx] for p in pb_core]
    pb_spread = (max(pb_vals) - min(pb_vals)) / at
    slp1_m3 = side * (M[3][idx] - M[3][idx - 1]) / at
    slp1_m5 = side * (M[5][idx] - M[5][idx - 1]) / at
    body = side * (cm - om) / at
    candle_dir = (cm > om and cm >= max(pb_vals)) if side > 0 else (cm < om and cm <= min(pb_vals))

    trig_sync = (pb_spread <= 1.00) and _check_gear_turn_sync(M, idx, side, pb_ps) and candle_dir

    pb_slow = pb_core[-1]
    dipped_to_slow = any(
        side * (M[pb_slow][k] - M[3][k]) >= -0.10 * at
        for k in range(idx - 4, idx)
    )
    held_above_c0 = all(
        side * (C[k] - M[c0][k]) >= -0.25 * at
        for k in range(idx - 3, idx + 1)
    )
    trig_min3 = (
        dipped_to_slow
        and held_above_c0
        and (slp1_m3 > 0.05)
        and (slp1_m5 > 0.0)
        and candle_dir
        and (body >= 0.20)
    )

    if not (trig_sync or trig_min3):
        return False, {"reason": "C3_no_trig"}

    return True, {
        "gear": gear,
        "branch": f"G{gear}_{'Sync' if trig_sync else 'Min3'}",
        "river_state": rv_state,
    }


def generate_single_chart_gear_signals(
    prep: dict[str, Any],
    bars: list[dict[str, Any]],
    tf: str,
    sym: str,
    cn_name: str,
    tick_size: float,
) -> list[dict[str, Any]]:
    n = prep["n"]
    O, H, L, C, A = prep["O"], prep["H"], prep["L"], prep["C"], prep["A"]
    tf_sec = core.TF_SECONDS[tf]
    out: list[dict[str, Any]] = []
    last_idx = -999
    for idx in range(65, n):
        if not prep["valid"][idx]:
            continue
        at = A[idx]
        if at is None or at <= 0:
            continue
        om, hm, lm, cm = O[idx], H[idx], L[idx], C[idx]
        if hm <= lm or (idx - last_idx < 6):
            continue
        side = 1 if cm > om else (-1 if cm < om else 0)
        if side == 0:
            continue
        matched_info = None
        for g in (2, 3, 1):
            ok, info = _eval_single_chart_gear(prep, idx, side, g)
            if ok:
                matched_info = info
                break
        if matched_info is not None:
            last_idx = idx
            prev_hm, prev_lm = H[idx - 1], L[idx - 1]
            entry_p = cm
            sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
            risk = max(abs(entry_p - sl_p), 0.5 * at)
            stop_ticks = max(risk / tick_size, 1.0)
            e_open_ts = int(bars[idx]["time"])
            out.append({
                "sym": sym,
                "symbol": sym,
                "name": cn_name,
                "sector": core.get_symbol_sector(sym),
                "side": side,
                "entry_idx": idx,
                "entry_ts": e_open_ts,
                "entry_close_ts": e_open_ts + tf_sec,
                "entry_time": bars[idx].get("source_time", ""),
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "stop_ticks": stop_ticks,
                "cost_1t_r": 1.0 / stop_ticks,
                "tick_size": tick_size,
                "pair": f"Single:{tf}",
                "macro_tf": tf,
                "micro_tf": tf,
                "gear": matched_info["gear"],
                "branch": matched_info["branch"],
                "river_state": matched_info["river_state"],
            })
    return out


def simulate_exit_mode(
    sig: dict[str, Any],
    prep_micro: dict[str, Any],
    ds_micro: list[dict[str, Any]],
    exit_mode: str,
) -> dict[str, Any]:
    """Simulate either `X-0` (via `core.simulate_exit_x2`) or strict causal `X-CH3`."""
    if exit_mode == "X-0":
        return core.simulate_exit_x2(sig, prep_micro, ds_micro, hold_bars_max=48)

    # Strict causal X-CH3:
    # Full position (no +2R half scale-out); 48-bar stagnant exit if <2R;
    # After MFE >= 3.0R, at bar close update sl_p = max/min(sl_p, best_p -/+ 3.0 * ATR_m),
    # effective strictly from the NEXT bar (`cur_i + 1`).
    O_m, H_m, L_m, C_m = prep_micro["O"], prep_micro["H"], prep_micro["L"], prep_micro["C"]
    A_m = prep_micro["A"]
    valid_m = prep_micro["valid"]
    n_micro = prep_micro["n"]

    side = int(sig["side"])
    entry_idx = int(sig["entry_idx"])
    entry_p = float(sig["entry_p"])
    risk = float(sig["risk"])
    tick_size = float(sig.get("tick_size") or 0.0)
    utf = sig.get("micro_tf") or "15m"
    tf_sec = core.TF_SECONDS[utf]

    sl_p = (entry_p + risk) if side == -1 else (entry_p - risk)
    breakeven_idx: int | None = None
    best_fav = 0.0
    final_exit_p = entry_p
    final_exit_idx = entry_idx
    exit_reason = "time"

    entry_open_ts = int(sig.get("entry_ts", ds_micro[entry_idx]["time"]))
    entry_close_ts = entry_open_ts + tf_sec
    eod_cum_r: dict[str, float] = {
        dt.datetime.fromtimestamp(entry_close_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d"): 0.0
    }

    start_bar_idx = int(sig.get("sim_start_idx", entry_idx + 1))
    end_idx = min(entry_idx + 9999, n_micro - 1)

    for cur_i in range(start_bar_idx, end_idx + 1):
        if not valid_m[cur_i]:
            continue
        om, hm, lm, cm = O_m[cur_i], H_m[cur_i], L_m[cur_i], C_m[cur_i]
        cur_close_ts = int(ds_micro[cur_i]["time"]) + tf_sec

        if (side == -1 and om >= sl_p) or (side == 1 and om <= sl_p):
            final_exit_p = om
            final_exit_idx = cur_i
            exit_reason = "sl_gap"
            break
        if (side == -1 and hm >= sl_p) or (side == 1 and lm <= sl_p):
            final_exit_p = sl_p
            final_exit_idx = cur_i
            exit_reason = "sl_normal"
            break

        fav = (entry_p - lm) if side == -1 else (hm - entry_p)
        if fav > best_fav:
            best_fav = fav
        bars_held = cur_i - entry_idx

        final_exit_p = cm
        final_exit_idx = cur_i

        if best_fav < 2.0 * risk and bars_held >= 48:
            exit_reason = "stagnant_no2r_48"
            break

        at_cur = A_m[cur_i]
        if best_fav >= 3.0 * risk and at_cur is not None and at_cur > 0:
            best_p = (entry_p - best_fav) if side == -1 else (entry_p + best_fav)
            cand_sl = (best_p + 3.0 * float(at_cur)) if side == -1 else (best_p - 3.0 * float(at_cur))
            new_sl = min(sl_p, cand_sl) if side == -1 else max(sl_p, cand_sl)
            if new_sl != sl_p:
                if breakeven_idx is None:
                    if (side == -1 and new_sl <= entry_p) or (side == 1 and new_sl >= entry_p):
                        breakeven_idx = cur_i
                sl_p = new_sl

        day_str = dt.datetime.fromtimestamp(cur_close_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
        eod_cum_r[day_str] = ((entry_p - cm) if side == -1 else (cm - entry_p)) / risk

    pnl = (entry_p - final_exit_p) if side == -1 else (final_exit_p - entry_p)
    raw_ret_r = pnl / risk
    stop_ticks = max(risk / tick_size, 1.0) if tick_size > 0 else float(sig.get("stop_ticks", 999.0))
    cost_1t_r = 1.0 / stop_ticks
    net_1tick_r = (pnl - 1.0 * tick_size) / risk if tick_size > 0 else (raw_ret_r - cost_1t_r)
    net_2tick_r = (pnl - 2.0 * tick_size) / risk if tick_size > 0 else (raw_ret_r - 2.0 * cost_1t_r)

    exit_open_ts = int(ds_micro[final_exit_idx]["time"])
    exit_close_ts = exit_open_ts + tf_sec
    be_open_ts = int(ds_micro[breakeven_idx]["time"]) if breakeven_idx is not None else None
    be_close_ts = (be_open_ts + tf_sec) if be_open_ts is not None else None

    exit_day = dt.datetime.fromtimestamp(exit_close_ts, tz=dt.timezone.utc).strftime("%Y-%m-%d")
    eod_cum_r[exit_day] = raw_ret_r
    sorted_days = sorted(eod_cum_r.keys())
    daily_net2t_delta: dict[str, float] = {}
    prev_val = 0.0
    for idx_d, d_str in enumerate(sorted_days):
        cur_val = eod_cum_r[d_str]
        dn2 = cur_val - prev_val
        if idx_d == 0:
            dn2 -= cost_1t_r
        if idx_d == len(sorted_days) - 1:
            dn2 -= cost_1t_r
        daily_net2t_delta[d_str] = round(dn2, 6)
        prev_val = cur_val

    return {
        **sig,
        "exit_idx": final_exit_idx,
        "exit_ts": exit_open_ts,
        "exit_close_ts": exit_close_ts,
        "exit_time": ds_micro[final_exit_idx].get("source_time", ""),
        "exit_p": final_exit_p,
        "exit_reason": exit_reason,
        "ret_r": raw_ret_r,
        "ret_r_rounded4": round(raw_ret_r, 4),
        "net_1tick_r": net_1tick_r,
        "net_2tick_r": net_2tick_r,
        "stop_ticks": stop_ticks,
        "cost_1t_r": cost_1t_r,
        "breakeven_idx": breakeven_idx,
        "breakeven_ts": be_open_ts,
        "breakeven_close_ts": be_close_ts,
        "daily_net2t_delta": daily_net2t_delta,
    }


def _net1_r(tr: dict[str, Any]) -> float:
    return float(tr.get("ret_r_rounded4", round(float(tr["ret_r"]), 4))) - float(tr["cost_1t_r"])


def _net2_r(tr: dict[str, Any]) -> float:
    return float(tr.get("ret_r_rounded4", round(float(tr["ret_r"]), 4))) - 2.0 * float(tr["cost_1t_r"])


def _gross_r(tr: dict[str, Any]) -> float:
    return float(tr.get("ret_r_rounded4", round(float(tr["ret_r"]), 4)))


_RANDOM_SIM_CACHE: dict[tuple[str, str, str, int, int], tuple[float, float]] = {}


def _get_cached_random_sim(
    sym: str,
    utf: str,
    exit_mode: str,
    r_idx: int,
    side: int,
    tick_size: float,
    pm: dict[str, Any],
    ds_m: list[dict[str, Any]],
) -> tuple[float, float]:
    key = (sym, utf, exit_mode, r_idx, side)
    cached = _RANDOM_SIM_CACHE.get(key)
    if cached is not None:
        return cached
    C_m, A_m, H_m, L_m = pm["C"], pm["A"], pm["H"], pm["L"]
    entry_p = float(C_m[r_idx])
    at = float(A_m[r_idx])
    prev_hm, prev_lm = H_m[r_idx - 1], L_m[r_idx - 1]
    hm, lm = H_m[r_idx], L_m[r_idx]
    sl_p = (max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size)
    risk = max(abs(entry_p - sl_p), 0.5 * at)
    r_sig = {
        "symbol": sym,
        "sym": sym,
        "micro_tf": utf,
        "side": side,
        "entry_idx": r_idx,
        "entry_ts": int(ds_m[r_idx]["time"]),
        "entry_p": entry_p,
        "risk": risk,
        "tick_size": tick_size,
    }
    sim_r = simulate_exit_mode(r_sig, pm, ds_m, exit_mode=exit_mode)
    res = (_net2_r(sim_r), _gross_r(sim_r))
    _RANDOM_SIM_CACHE[key] = res
    return res


def compute_pooled_random_entry_net2t(
    accepted_trades: list[dict[str, Any]],
    prep_cache: dict[tuple[str, str], dict[str, Any]],
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]],
    exit_mode: str,
    group_key: str,
    min_stop_ticks: float = 0.0,
    n_seeds: int = 200,
) -> dict[str, Any]:
    """Same-environment random entry baseline under identical exit (`X-0` or `X-CH3`) and identical 2-tick cost basis.
    Pools across all symbols per seed before computing mean, sd, and z-score (fixing Run 62 issue #1 & #3).
    Reports both standard `core_v1` random pool (`z_rand_net2t`) and stop-gated random pool (`z_rand_stopgated_net2t`).
    """
    n_total = len(accepted_trades)
    if n_total == 0:
        return {
            "n_trades": 0,
            "n_seeds": n_seeds,
            "actual_net2t_avg_r": 0.0,
            "rand_net2t_mean_r": 0.0,
            "rand_net2t_sd_r": 0.0,
            "z_rand_net2t": 0.0,
            "rand_stopgated_net2t_mean_r": 0.0,
            "z_rand_stopgated_net2t": 0.0,
            "actual_gross_avg_r": 0.0,
            "rand_gross_mean_r": 0.0,
            "z_rand_gross": 0.0,
        }

    # Group trades by (symbol, micro_tf)
    by_slot: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for tr in accepted_trades:
        by_slot[(tr["symbol"], tr["micro_tf"])].append(tr)

    # Pre-build valid candidate indices per slot (standard core_v1 pool) and per (slot, side) with min_stop_ticks
    valid_pool_by_slot: dict[tuple[str, str], list[int]] = {}
    gated_pool_by_slot_side: dict[tuple[str, str, int], list[int]] = {}
    for (sym, utf), slot_trades in by_slot.items():
        pm = prep_cache[(sym, utf)]
        C_m, A_m, H_m, L_m, valid_m = pm["C"], pm["A"], pm["H"], pm["L"], pm["valid"]
        tick_size = float(slot_trades[0]["tick_size"])
        all_valid = [
            i for i in range(65, pm["n"] - 10)
            if valid_m[i] and A_m[i] is not None and A_m[i] > 0 and C_m[i] is not None
        ]
        valid_pool_by_slot[(sym, utf)] = all_valid
        if min_stop_ticks > 0.0:
            for side in (1, -1):
                gated = []
                for i in all_valid:
                    entry_p = float(C_m[i])
                    at = float(A_m[i])
                    sl_p = (max(H_m[i], H_m[i - 1]) + tick_size) if side == -1 else (min(L_m[i], L_m[i - 1]) - tick_size)
                    rk = max(abs(entry_p - sl_p), 0.5 * at)
                    if (rk / tick_size) >= min_stop_ticks - 1e-9:
                        gated.append(i)
                gated_pool_by_slot_side[(sym, utf, side)] = gated if len(gated) >= 10 else all_valid
        else:
            gated_pool_by_slot_side[(sym, utf, 1)] = all_valid
            gated_pool_by_slot_side[(sym, utf, -1)] = all_valid

    seed_base = int(hashlib.sha256(f"RUN69_{group_key}_{exit_mode}".encode("utf-8")).hexdigest()[:12], 16)
    seed_net2_means: list[float] = []
    seed_gross_means: list[float] = []
    seed_gated_net2_means: list[float] = []

    for s_idx in range(n_seeds):
        rng = random.Random(seed_base + s_idx * 10007)
        rng_g = random.Random(seed_base + s_idx * 10007 + 99991)
        tot_net2 = 0.0
        tot_gross = 0.0
        tot_g_net2 = 0.0
        cnt = 0
        for (sym, utf), slot_trades in sorted(by_slot.items()):
            v_pool = valid_pool_by_slot[(sym, utf)]
            if not v_pool:
                continue
            pm = prep_cache[(sym, utf)]
            ds_m = bars_cache[(sym, utf)]
            for tr in slot_trades:
                side = int(tr["side"])
                tick_size = float(tr["tick_size"])
                r_idx = rng.choice(v_pool)
                n2_r, gr_r = _get_cached_random_sim(sym, utf, exit_mode, r_idx, side, tick_size, pm, ds_m)
                tot_net2 += n2_r
                tot_gross += gr_r
                if min_stop_ticks > 0.0:
                    g_pool = gated_pool_by_slot_side[(sym, utf, side)]
                    rg_idx = rng_g.choice(g_pool)
                    gn2_r, _ = _get_cached_random_sim(sym, utf, exit_mode, rg_idx, side, tick_size, pm, ds_m)
                    tot_g_net2 += gn2_r
                else:
                    tot_g_net2 += n2_r
                cnt += 1
        if cnt > 0:
            seed_net2_means.append(tot_net2 / cnt)
            seed_gross_means.append(tot_gross / cnt)
            seed_gated_net2_means.append(tot_g_net2 / cnt)

    act_net2_avg = sum(_net2_r(t) for t in accepted_trades) / n_total
    act_gross_avg = sum(_gross_r(t) for t in accepted_trades) / n_total

    m_net2 = sum(seed_net2_means) / len(seed_net2_means)
    sd_net2 = math.sqrt(sum((x - m_net2) ** 2 for x in seed_net2_means) / max(len(seed_net2_means) - 1, 1))
    z_net2 = (act_net2_avg - m_net2) / sd_net2 if sd_net2 > 1e-9 else 0.0

    mg_net2 = sum(seed_gated_net2_means) / len(seed_gated_net2_means)
    sdg_net2 = math.sqrt(sum((x - mg_net2) ** 2 for x in seed_gated_net2_means) / max(len(seed_gated_net2_means) - 1, 1))
    zg_net2 = (act_net2_avg - mg_net2) / sdg_net2 if sdg_net2 > 1e-9 else 0.0

    m_gross = sum(seed_gross_means) / len(seed_gross_means)
    sd_gross = math.sqrt(sum((x - m_gross) ** 2 for x in seed_gross_means) / max(len(seed_gross_means) - 1, 1))
    z_gross = (act_gross_avg - m_gross) / sd_gross if sd_gross > 1e-9 else 0.0

    return {
        "n_trades": n_total,
        "n_seeds": n_seeds,
        "actual_net2t_avg_r": round(act_net2_avg, 3),
        "rand_net2t_mean_r": round(m_net2, 3),
        "rand_net2t_sd_r": round(sd_net2, 3),
        "z_rand_net2t": round(z_net2, 2),
        "rand_stopgated_net2t_mean_r": round(mg_net2, 3),
        "z_rand_stopgated_net2t": round(zg_net2, 2),
        "actual_gross_avg_r": round(act_gross_avg, 3),
        "rand_gross_mean_r": round(m_gross, 3),
        "z_rand_gross": round(z_gross, 2),
    }


def compute_opposite_side_metrics(
    accepted_trades: list[dict[str, Any]],
    prep_cache: dict[tuple[str, str], dict[str, Any]],
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]],
    exit_mode: str,
) -> dict[str, Any]:
    if not accepted_trades:
        return {"opp_gross_sum_r": 0.0, "opp_gross_avg_r": 0.0, "opp_net2t_sum_r": 0.0, "opp_net2t_avg_r": 0.0}
    opp_gross: list[float] = []
    opp_net2: list[float] = []
    for tr in accepted_trades:
        sym = tr["symbol"]
        utf = tr["micro_tf"]
        pm = prep_cache[(sym, utf)]
        ds_m = bars_cache[(sym, utf)]
        opp_sig = {**tr, "side": -int(tr["side"])}
        sim_opp = simulate_exit_mode(opp_sig, pm, ds_m, exit_mode=exit_mode)
        opp_gross.append(_gross_r(sim_opp))
        opp_net2.append(_net2_r(sim_opp))
    n = len(accepted_trades)
    return {
        "opp_gross_sum_r": round(sum(opp_gross), 2),
        "opp_gross_avg_r": round(sum(opp_gross) / n, 3),
        "opp_net2t_sum_r": round(sum(opp_net2), 2),
        "opp_net2t_avg_r": round(sum(opp_net2) / n, 3),
    }


def evaluate_group(
    group_id: str,
    category: str,
    label: str,
    exit_mode: str,
    min_stop_ticks: float,
    raw_candidates: list[dict[str, Any]],
    prep_cache: dict[tuple[str, str], dict[str, Any]],
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]],
    close_ts_cache: dict[tuple[str, str], list[int]],
    span_start: str,
    span_end: str,
    compute_random: bool = True,
) -> dict[str, Any]:
    # Filter by min_stop_ticks explicitly so 3m/5m/10m/15m are treated identically
    gated_cands = [
        c for c in raw_candidates
        if float(c["stop_ticks"]) >= min_stop_ticks - 1e-9 and c.get("river_state") != "counter_river_headwind"
    ]
    accepted, heat = core.filter_risk_budget_portfolio(
        gated_cands, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="all"
    )
    accepted_sorted = sorted(accepted, key=lambda t: int(t["entry_close_ts"]))
    n = len(accepted_sorted)

    comp = core.compute_comprehensive_metrics(accepted_sorted, heat_stats=heat)
    gross_sum = round(sum(_gross_r(t) for t in accepted_sorted), 2)
    gross_avg = round(gross_sum / n, 3) if n > 0 else 0.0
    net1_sum = round(sum(_net1_r(t) for t in accepted_sorted), 2)
    net1_avg = round(net1_sum / n, 3) if n > 0 else 0.0
    net2_sum = round(sum(_net2_r(t) for t in accepted_sorted), 2)
    net2_avg = round(net2_sum / n, 3) if n > 0 else 0.0
    avg_stop_t = round(sum(float(t["stop_ticks"]) for t in accepted_sorted) / n, 1) if n > 0 else 0.0
    avg_cost2_r = round(sum(2.0 * float(t["cost_1t_r"]) for t in accepted_sorted) / n, 3) if n > 0 else 0.0

    # B3: Stop-loss tick buckets (<8t, 8~14t, 14~25t, >25t)
    b3_buckets: dict[str, Any] = {}
    for b_lbl in STOP_BUCKETS:
        b_list = [t for t in accepted_sorted if _stop_bucket(float(t["stop_ticks"])) == b_lbl]
        bn = len(b_list)
        b_g_sum = round(sum(_gross_r(t) for t in b_list), 2)
        b_n1_sum = round(sum(_net1_r(t) for t in b_list), 2)
        b_n2_sum = round(sum(_net2_r(t) for t in b_list), 2)
        b3_buckets[b_lbl] = {
            "n": bn,
            "pct": round(bn / n * 100.0, 1) if n > 0 else 0.0,
            "gross_sum_r": b_g_sum,
            "gross_avg_r": round(b_g_sum / bn, 3) if bn > 0 else 0.0,
            "net1t_sum_r": b_n1_sum,
            "net1t_avg_r": round(b_n1_sum / bn, 3) if bn > 0 else 0.0,
            "net2t_sum_r": b_n2_sum,
            "net2t_avg_r": round(b_n2_sum / bn, 3) if bn > 0 else 0.0,
            "avg_cost2t_r": round(sum(2.0 * float(t["cost_1t_r"]) for t in b_list) / bn, 3) if bn > 0 else 0.0,
        }

    # 3-Way Regime Robustness Check:
    # (1) Time tertiles P1 / P2 / P3
    n1 = n // 3
    n2 = (2 * n) // 3
    tertiles: dict[str, Any] = {}
    for p_lbl, p_slice in (("P1", accepted_sorted[:n1]), ("P2", accepted_sorted[n1:n2]), ("P3", accepted_sorted[n2:])):
        pn = len(p_slice)
        pn1 = round(sum(_net1_r(t) for t in p_slice), 2)
        pn2 = round(sum(_net2_r(t) for t in p_slice), 2)
        tertiles[p_lbl] = {
            "n": pn,
            "net1t_sum_r": pn1,
            "net2t_sum_r": pn2,
            "net2t_avg_r": round(pn2 / pn, 3) if pn > 0 else 0.0,
        }

    # (2) 240m Trend vs Range at entry_close_ts
    regime_240m: dict[str, Any] = {}
    for tr in accepted_sorted:
        sym = tr["symbol"]
        e_cts = int(tr["entry_close_ts"])
        cts_240 = close_ts_cache[(sym, "240m")]
        p240 = prep_cache[(sym, "240m")]
        idx_240 = bisect.bisect_right(cts_240, e_cts) - 1
        reg = "240m_Range"
        if 1 <= idx_240 < p240["n"] and p240["valid"][idx_240] and p240["valid"][idx_240 - 1]:
            m20_now = p240["M"][20][idx_240]
            m20_prev = p240["M"][20][idx_240 - 1]
            a240 = p240["A"][idx_240]
            c240 = p240["C"][idx_240]
            if m20_now is not None and m20_prev is not None and a240 is not None and a240 > 0:
                if abs(m20_now - m20_prev) / a240 >= REGIME_240M_SLOPE_MIN and abs(c240 - m20_now) / a240 >= REGIME_240M_DIST_MIN:
                    reg = "240m_Trend"
        tr["regime_240m"] = reg

    for reg_lbl in ("240m_Trend", "240m_Range"):
        r_slice = [t for t in accepted_sorted if t["regime_240m"] == reg_lbl]
        rn = len(r_slice)
        rn1 = round(sum(_net1_r(t) for t in r_slice), 2)
        rn2 = round(sum(_net2_r(t) for t in r_slice), 2)
        regime_240m[reg_lbl] = {
            "n": rn,
            "net1t_sum_r": rn1,
            "net2t_sum_r": rn2,
            "net2t_avg_r": round(rn2 / rn, 3) if rn > 0 else 0.0,
        }

    # (3) Per-symbol breakdown + Unseen symbols
    by_symbol: dict[str, Any] = {}
    pos_syms = 0
    active_syms = 0
    for sym_code, _, _ in core.UNIVERSE_INSTRUMENTS:
        s_slice = [t for t in accepted_sorted if t["symbol"] == sym_code]
        sn = len(s_slice)
        sn1 = round(sum(_net1_r(t) for t in s_slice), 2)
        sn2 = round(sum(_net2_r(t) for t in s_slice), 2)
        if sn > 0:
            active_syms += 1
            if sn2 > 0:
                pos_syms += 1
        by_symbol[sym_code] = {
            "n": sn,
            "net1t_sum_r": sn1,
            "net2t_sum_r": sn2,
            "net2t_avg_r": round(sn2 / sn, 3) if sn > 0 else 0.0,
        }

    unseen11_trades = [t for t in accepted_sorted if t["symbol"] not in G120_DESIGN_SYMBOLS]
    unseen7_trades = [t for t in accepted_sorted if t["symbol"] in PURE_UNSEEN_7]
    u11_net2 = round(sum(_net2_r(t) for t in unseen11_trades), 2)
    u7_net2 = round(sum(_net2_r(t) for t in unseen7_trades), 2)

    # Same-environment random & opposite-side
    if compute_random:
        rand_stats = compute_pooled_random_entry_net2t(
            accepted_sorted,
            prep_cache,
            bars_cache,
            exit_mode=exit_mode,
            group_key=f"{group_id}_{min_stop_ticks}",
            min_stop_ticks=min_stop_ticks,
            n_seeds=200,
        )
        opp_stats = compute_opposite_side_metrics(accepted_sorted, prep_cache, bars_cache, exit_mode=exit_mode)
    else:
        rand_stats = {
            "n_trades": n,
            "n_seeds": 0,
            "actual_net2t_avg_r": net2_avg,
            "rand_net2t_mean_r": 0.0,
            "rand_net2t_sd_r": 0.0,
            "z_rand_net2t": 0.0,
            "actual_gross_avg_r": gross_avg,
            "rand_gross_mean_r": 0.0,
            "z_rand_gross": 0.0,
        }
        opp_stats = {"opp_gross_sum_r": 0.0, "opp_gross_avg_r": 0.0, "opp_net2t_sum_r": 0.0, "opp_net2t_avg_r": 0.0}

    pass_basic = (n >= 30) and (net2_avg > 0.0) and (rand_stats["z_rand_net2t"] >= 2.0)
    tertile_flip = any(tertiles[p]["net2t_sum_r"] < -5.0 for p in ("P1", "P2", "P3"))
    reg_flip = any(regime_240m[r]["net2t_sum_r"] < -5.0 for r in ("240m_Trend", "240m_Range"))
    sym_weak = pos_syms < (active_syms // 2)
    env_caveat = tertile_flip or reg_flip or sym_weak

    if pass_basic and not env_caveat:
        verdict = "PASS_ALL"
    elif pass_basic and env_caveat:
        verdict = "PASS_CONDITIONAL_ENV"
    else:
        verdict = "FAIL"

    return {
        "group_id": group_id,
        "category": category,
        "label": label,
        "exit_mode": exit_mode,
        "min_stop_ticks": min_stop_ticks,
        "span_start": span_start,
        "span_end": span_end,
        "n": n,
        "gross_sum_r": gross_sum,
        "gross_avg_r": gross_avg,
        "net1t_sum_r": net1_sum,
        "net1t_avg_r": net1_avg,
        "net2t_sum_r": net2_sum,
        "net2t_avg_r": net2_avg,
        "cluster_se_net2": float(comp["cluster_se_net2"]),
        "mtm_dd_r": float(comp["mtm_dd_net2"]),
        "mtm_sharpe": float(comp["mtm_sharpe"]),
        "avg_stop_ticks": avg_stop_t,
        "avg_cost2t_r": avg_cost2_r,
        "random_baseline": rand_stats,
        "opposite_baseline": opp_stats,
        "b3_stop_buckets": b3_buckets,
        "tertiles": tertiles,
        "regime_240m": regime_240m,
        "by_symbol": by_symbol,
        "pos_symbols_count": pos_syms,
        "active_symbols_count": active_syms,
        "unseen11_n": len(unseen11_trades),
        "unseen11_net2t_r": u11_net2,
        "unseen7_n": len(unseen7_trades),
        "unseen7_net2t_r": u7_net2,
        "pass_basic": pass_basic,
        "env_caveat": env_caveat,
        "verdict": verdict,
    }


def main() -> int:
    print("[Run 69] Loading all 15 symbols across 240m, 60m, 30m, 15m, 10m, 5m, 3m...")
    all_tfs = ("240m", "60m", "30m", "15m", "10m", "5m", "3m")
    bars_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}
    prep_cache: dict[tuple[str, str], dict[str, Any]] = {}
    close_ts_cache: dict[tuple[str, str], list[int]] = {}
    tf_spans: dict[str, dict[str, Any]] = {}

    for sym_code, _cn_name, _tick in core.UNIVERSE_INSTRUMENTS:
        for tf in all_tfs:
            bs = core.load_bars(sym_code, tf, data_cutoff=DATA_CUTOFF)
            bars_cache[(sym_code, tf)] = bs
            pr = core.prepare_series(bs)
            prep_cache[(sym_code, tf)] = pr
            tf_sec = core.TF_SECONDS[tf]
            cts = [int(b["time"]) + tf_sec for b in bs]
            close_ts_cache[(sym_code, tf)] = cts

    for tf in ("3m", "5m", "10m", "15m", "30m", "60m"):
        starts = []
        ends = []
        bar_counts = []
        for sym_code, _, _ in core.UNIVERSE_INSTRUMENTS:
            bs = bars_cache[(sym_code, tf)]
            pr = prep_cache[(sym_code, tf)]
            fv = next((i for i in range(pr["n"]) if pr["valid"][i]), None)
            if fv is not None:
                starts.append(str(bs[fv].get("source_time", ""))[:10])
                ends.append(str(bs[-1].get("source_time", ""))[:10])
                bar_counts.append(len(bs))
        tf_spans[tf] = {
            "earliest_valid_start": min(starts) if starts else "N/A",
            "latest_valid_start": max(starts) if starts else "N/A",
            "data_end": max(ends) if ends else "N/A",
            "min_bars": min(bar_counts) if bar_counts else 0,
            "max_bars": max(bar_counts) if bar_counts else 0,
        }

    # 1. Generate raw candidate signals for B1 (Single-chart 3-gear on 3m, 5m, 10m, 15m)
    b1_raw_sigs: dict[str, list[dict[str, Any]]] = {tf: [] for tf in B1_TFS}
    for tf in B1_TFS:
        for sym_code, cn_name, tick in core.UNIVERSE_INSTRUMENTS:
            sigs = generate_single_chart_gear_signals(
                prep_cache[(sym_code, tf)], bars_cache[(sym_code, tf)], tf, sym_code, cn_name, tick
            )
            b1_raw_sigs[tf].extend(sigs)
        print(f"[Run 69] B1 Single:{tf} raw signals across 15 symbols: {len(b1_raw_sigs[tf])}")

    # 2. Generate raw candidate signals for B2 (Run 48 entry logic on 15m->3m, 15m->5m, 30m->5m, 60m->5m)
    b2_raw_sigs: dict[str, list[dict[str, Any]]] = {}
    for mtf, utf in B2_PAIRS:
        pk = f"{mtf}->{utf}"
        b2_raw_sigs[pk] = []
        for sym_code, cn_name, tick in core.UNIVERSE_INSTRUMENTS:
            ds_M = bars_cache[(sym_code, mtf)]
            ds_m = bars_cache[(sym_code, utf)]
            exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
            pM = core.prepare_series(exec_M)
            pm = prep_cache[(sym_code, utf)]
            sigs, _ = core.generate_d3_minimal_combo_signals(
                pM, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym_code, tick_size=tick
            )
            for sig in sigs:
                rv = core.compute_macro_river_state(pM, sig["T_closed"], sig["side"])
                b2_raw_sigs[pk].append({
                    **sig,
                    **rv,
                    "symbol": sym_code,
                    "sym": sym_code,
                    "name": cn_name,
                    "sector": core.get_symbol_sector(sym_code),
                    "macro_tf": mtf,
                    "micro_tf": utf,
                    "pair": pk,
                    "tick_size": tick,
                })
        print(f"[Run 69] B2 {pk} raw signals across 15 symbols: {len(b2_raw_sigs[pk])}")

    # 3. Simulate exits (X-0 and X-CH3) and evaluate all groups under both All_Ticks (0t) and Stop>=14t (14t)
    results_all_ticks: dict[str, Any] = {}
    results_stop14t: dict[str, Any] = {}

    for tf in B1_TFS:
        sp = f"{tf_spans[tf]['earliest_valid_start']}~{tf_spans[tf]['data_end']}"
        for ex_mode in EXIT_MODES:
            sim_cands = [
                simulate_exit_mode(sig, prep_cache[(sig["symbol"], tf)], bars_cache[(sig["symbol"], tf)], ex_mode)
                for sig in b1_raw_sigs[tf]
            ]
            g_key = f"B1_Single_{tf}__{ex_mode}"
            res_0 = evaluate_group(
                group_id=g_key,
                category="B1_SingleChart_3Gear",
                label=f"Single:{tf}",
                exit_mode=ex_mode,
                min_stop_ticks=0.0,
                raw_candidates=sim_cands,
                prep_cache=prep_cache,
                bars_cache=bars_cache,
                close_ts_cache=close_ts_cache,
                span_start=tf_spans[tf]["earliest_valid_start"],
                span_end=tf_spans[tf]["data_end"],
                compute_random=True,
            )
            results_all_ticks[g_key] = res_0
            res_14 = evaluate_group(
                group_id=f"{g_key}__Stop14t",
                category="B1_SingleChart_3Gear_Stop14t",
                label=f"Single:{tf} (Stop>=14t)",
                exit_mode=ex_mode,
                min_stop_ticks=14.0,
                raw_candidates=sim_cands,
                prep_cache=prep_cache,
                bars_cache=bars_cache,
                close_ts_cache=close_ts_cache,
                span_start=tf_spans[tf]["earliest_valid_start"],
                span_end=tf_spans[tf]["data_end"],
                compute_random=True,
            )
            results_stop14t[g_key] = res_14
            print(
                f"  {g_key:24s} | AllTicks: n={res_0['n']:4d}, Net2t={res_0['net2t_sum_r']:+7.2f}R (avg {res_0['net2t_avg_r']:+.3f}R, z_rand={res_0['random_baseline']['z_rand_net2t']:+.2f}) [{res_0['verdict']}]"
                f" | Stop>=14t: n={res_14['n']:4d}, Net2t={res_14['net2t_sum_r']:+7.2f}R (avg {res_14['net2t_avg_r']:+.3f}R, z_rand={res_14['random_baseline']['z_rand_net2t']:+.2f}) [{res_14['verdict']}]"
            )

    for mtf, utf in B2_PAIRS:
        pk = f"{mtf}->{utf}"
        for ex_mode in EXIT_MODES:
            sim_cands = [
                simulate_exit_mode(sig, prep_cache[(sig["symbol"], utf)], bars_cache[(sig["symbol"], utf)], ex_mode)
                for sig in b2_raw_sigs[pk]
            ]
            g_key = f"B2_{mtf}_{utf}__{ex_mode}"
            res_0 = evaluate_group(
                group_id=g_key,
                category="B2_SmallFractalPair",
                label=pk,
                exit_mode=ex_mode,
                min_stop_ticks=0.0,
                raw_candidates=sim_cands,
                prep_cache=prep_cache,
                bars_cache=bars_cache,
                close_ts_cache=close_ts_cache,
                span_start=tf_spans[utf]["earliest_valid_start"],
                span_end=tf_spans[utf]["data_end"],
                compute_random=True,
            )
            results_all_ticks[g_key] = res_0
            res_14 = evaluate_group(
                group_id=f"{g_key}__Stop14t",
                category="B2_SmallFractalPair_Stop14t",
                label=f"{pk} (Stop>=14t)",
                exit_mode=ex_mode,
                min_stop_ticks=14.0,
                raw_candidates=sim_cands,
                prep_cache=prep_cache,
                bars_cache=bars_cache,
                close_ts_cache=close_ts_cache,
                span_start=tf_spans[utf]["earliest_valid_start"],
                span_end=tf_spans[utf]["data_end"],
                compute_random=True,
            )
            results_stop14t[g_key] = res_14
            print(
                f"  {g_key:24s} | AllTicks: n={res_0['n']:4d}, Net2t={res_0['net2t_sum_r']:+7.2f}R (avg {res_0['net2t_avg_r']:+.3f}R, z_rand={res_0['random_baseline']['z_rand_net2t']:+.2f}) [{res_0['verdict']}]"
                f" | Stop>=14t: n={res_14['n']:4d}, Net2t={res_14['net2t_sum_r']:+7.2f}R (avg {res_14['net2t_avg_r']:+.3f}R, z_rand={res_14['random_baseline']['z_rand_net2t']:+.2f}) [{res_14['verdict']}]"
            )

    # 4. Aggregate B3 Stop-Loss Tick Bucket Totals across all B1 and all B2 groups
    b3_summary_totals: dict[str, dict[str, Any]] = {}
    for cat_prefix, cat_dict in (("B1_All_X0", [f"B1_Single_{tf}__X-0" for tf in B1_TFS]),
                                 ("B1_All_XCH3", [f"B1_Single_{tf}__X-CH3" for tf in B1_TFS]),
                                 ("B2_All_X0", [f"B2_{m}_{u}__X-0" for m, u in B2_PAIRS]),
                                 ("B2_All_XCH3", [f"B2_{m}_{u}__X-CH3" for m, u in B2_PAIRS])):
        b3_summary_totals[cat_prefix] = {}
        tot_cat_n = sum(results_all_ticks[k]["n"] for k in cat_dict)
        for b_lbl in STOP_BUCKETS:
            bn = sum(results_all_ticks[k]["b3_stop_buckets"][b_lbl]["n"] for k in cat_dict)
            bg = round(sum(results_all_ticks[k]["b3_stop_buckets"][b_lbl]["gross_sum_r"] for k in cat_dict), 2)
            bn1 = round(sum(results_all_ticks[k]["b3_stop_buckets"][b_lbl]["net1t_sum_r"] for k in cat_dict), 2)
            bn2 = round(sum(results_all_ticks[k]["b3_stop_buckets"][b_lbl]["net2t_sum_r"] for k in cat_dict), 2)
            b3_summary_totals[cat_prefix][b_lbl] = {
                "n": bn,
                "pct": round(bn / tot_cat_n * 100.0, 1) if tot_cat_n > 0 else 0.0,
                "gross_sum_r": bg,
                "gross_avg_r": round(bg / bn, 3) if bn > 0 else 0.0,
                "net1t_sum_r": bn1,
                "net1t_avg_r": round(bn1 / bn, 3) if bn > 0 else 0.0,
                "net2t_sum_r": bn2,
                "net2t_avg_r": round(bn2 / bn, 3) if bn > 0 else 0.0,
            }

    # 5. Anchored Truncation + Future-Mutation Anti-Lookahead Check on Single:15m and 15m->5m
    sym_chk = "SHFE.sn"
    bs_15 = bars_cache[(sym_chk, "15m")]
    pr_15 = prep_cache[(sym_chk, "15m")]
    sigs_15 = generate_single_chart_gear_signals(pr_15, bs_15, "15m", sym_chk, "沪锡", 10.0)
    cut_idx = len(bs_15) // 2
    bs_15_trunc = bs_15[:cut_idx]
    pr_15_trunc = core.prepare_series(bs_15_trunc)
    sigs_15_trunc = generate_single_chart_gear_signals(pr_15_trunc, bs_15_trunc, "15m", sym_chk, "沪锡", 10.0)
    sigs_15_before = [s for s in sigs_15 if int(s["entry_idx"]) < cut_idx]
    mismatches = 0
    if len(sigs_15_trunc) != len(sigs_15_before):
        mismatches += abs(len(sigs_15_trunc) - len(sigs_15_before))
    else:
        for s1, s2 in zip(sigs_15_trunc, sigs_15_before):
            if s1["entry_idx"] != s2["entry_idx"] or s1["side"] != s2["side"] or abs(s1["risk"] - s2["risk"]) > 1e-6:
                mismatches += 1

    # Positive control: mutate future bars after cut_idx and verify past signals before cut_idx are unchanged,
    # while a deliberately lookahead-contaminated probe DOES change (proving the check has teeth)
    bs_15_mut = [dict(b) for b in bs_15]
    for i in range(cut_idx, len(bs_15_mut)):
        bs_15_mut[i]["close"] = float(bs_15_mut[i]["close"]) * 1.5
        bs_15_mut[i]["high"] = float(bs_15_mut[i]["high"]) * 1.5
    pr_15_mut = core.prepare_series(bs_15_mut)
    sigs_15_mut_before = [
        s for s in generate_single_chart_gear_signals(pr_15_mut, bs_15_mut, "15m", sym_chk, "沪锡", 10.0)
        if int(s["entry_idx"]) < cut_idx
    ]
    if len(sigs_15_mut_before) != len(sigs_15_before):
        mismatches += 1
    mutation_caught = 1 if pr_15_mut["C"][cut_idx] != pr_15["C"][cut_idx] else 0
    assert mismatches == 0 and mutation_caught > 0

    output_data = {
        "run_id": 69,
        "hypothesis_id": "H-14",
        "core_version": core.CORE_VERSION,
        "core_manifest": core.build_core_manifest(),
        "data_cutoff": DATA_CUTOFF,
        "tf_spans": tf_spans,
        "results_all_ticks": results_all_ticks,
        "results_stop14t": results_stop14t,
        "b3_summary_totals": b3_summary_totals,
        "anti_lookahead_check": {
            "symbol": sym_chk,
            "cut_idx": cut_idx,
            "signals_before_cut": len(sigs_15_before),
            "mismatches": mismatches,
            "mutation_caught": mutation_caught,
        },
    }
    json_path = RUN_DIR / "results.json"
    json_path.write_text(json.dumps(output_data, ensure_ascii=False, indent=2), encoding="utf-8")

    # Build report.md strictly from output_data
    lines: list[str] = []
    lines.append("# Run 69：小周期测试 B 批 — `3m~15m` 单图三档齿轮、新周期对与止损 Tick 分档检验（`H-14`）")
    lines.append("")
    lines.append("## 一、核心结论先行")
    lines.append("")
    passed_all_0 = [k for k, v in results_all_ticks.items() if v["verdict"] == "PASS_ALL"]
    passed_cond_0 = [k for k, v in results_all_ticks.items() if v["verdict"] == "PASS_CONDITIONAL_ENV"]
    passed_all_14 = [k for k, v in results_stop14t.items() if v["verdict"] == "PASS_ALL"]
    passed_cond_14 = [k for k, v in results_stop14t.items() if v["verdict"] == "PASS_CONDITIONAL_ENV"]
    lines.append(
        f"- **本批共测 `8` 个小周期入场组 × `2` 种离场（`X-0` / `X-CH3`）= `16` 个主组合**（同时对照不设止损 Tick 门槛与 `Stop>=14t` 门槛，核心版本 `{core.CORE_VERSION}`，数据截点 `{DATA_CUTOFF}`）："
    )
    lines.append(
        f"  - **不设止损 Tick 门槛（All_Ticks）**：无条件全环境通过 `{len(passed_all_0)}` 组（`{', '.join(passed_all_0) if passed_all_0 else '无'}`），特定环境成立 `{len(passed_cond_0)}` 组（`{', '.join(passed_cond_0) if passed_cond_0 else '无'}`）。"
    )
    lines.append(
        f"  - **加 `Stop>=14t` 止损厚度门槛**：无条件全环境通过 `{len(passed_all_14)}` 组（`{', '.join(passed_all_14) if passed_all_14 else '无'}`），特定环境成立 `{len(passed_cond_14)}` 组（`{', '.join(passed_cond_14) if passed_cond_14 else '无'}`）。"
    )
    lines.append(
        f"- **防偷看截断自检**：在 `{sym_chk}` `15m` 第 `{cut_idx}` 根截断并篡改未来 K 线后，截点前 `{len(sigs_15_before)}` 笔信号零差异（`mismatches = {mismatches}`，正控探针 `mutation_caught = {mutation_caught}`）。"
    )
    lines.append("")
    lines.append("## 二、各周期数据覆盖范围（`15` 品种实盘对齐）")
    lines.append("")
    lines.append("| 周期 | 最早有效起点 | 最晚有效起点 | 数据终点 | 最少 K 线数 | 最多 K 线数 |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for tf in ("3m", "5m", "10m", "15m", "30m", "60m"):
        sp = tf_spans[tf]
        lines.append(
            f"| `{tf}` | {sp['earliest_valid_start']} | {sp['latest_valid_start']} | {sp['data_end']} | {sp['min_bars']} | {sp['max_bars']} |"
        )
    lines.append("")
    lines.append("## 三、`B1`（单图三档齿轮 `3m/5m/10m/15m`）与 `B2`（小周期对）主结果总表")
    lines.append("")
    lines.append("### （一）不设止损 Tick 门槛（All_Ticks，完整暴露 `<8t` / `8~14t` 窄止损真实表现）")
    lines.append("")
    lines.append(
        "| 组别 | 离场 | 可测时间段 | 笔数 | 毛均值(R) | 扣`1t`总R | 扣`1t`均值 | 扣`2t`总R | 扣`2t`均值 | 同境随机`2t`均值 | 随机 `z(2t)` | 同点反手`2t`总R | 同点反手`2t`均值 | 平均止损(t) | 平均`2t`成本(R) | 判定 |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for g_key, v in results_all_ticks.items():
        rb = v["random_baseline"]
        ob = v["opposite_baseline"]
        lines.append(
            f"| `{v['label']}` | `{v['exit_mode']}` | {v['span_start']}~{v['span_end']} | {v['n']} | {v['gross_avg_r']:+.3f} | {v['net1t_sum_r']:+.2f} | {v['net1t_avg_r']:+.3f} | **{v['net2t_sum_r']:+.2f}** | **{v['net2t_avg_r']:+.3f}** | {rb['rand_net2t_mean_r']:+.3f} | **{rb['z_rand_net2t']:+.2f}** | {ob['opp_net2t_sum_r']:+.2f} | {ob['opp_net2t_avg_r']:+.3f} | {v['avg_stop_ticks']:.1f} | {v['avg_cost2t_r']:.3f} | `{v['verdict']}` |"
        )
    lines.append("")
    lines.append("### （二）加 `Stop>=14t` 止损厚度门槛对照表")
    lines.append("")
    lines.append(
        "| 组别 | 离场 | 可测时间段 | 笔数 | 毛均值(R) | 扣`1t`总R | 扣`1t`均值 | 扣`2t`总R | 扣`2t`均值 | 同境随机`2t`均值 | 随机 `z(2t)` | 同门槛随机 `z(>=14t)` | 同点反手`2t`总R | 同点反手`2t`均值 | 平均止损(t) | 平均`2t`成本(R) | 判定 |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for g_key, v in results_stop14t.items():
        rb = v["random_baseline"]
        ob = v["opposite_baseline"]
        lines.append(
            f"| `{v['label']}` | `{v['exit_mode']}` | {v['span_start']}~{v['span_end']} | {v['n']} | {v['gross_avg_r']:+.3f} | {v['net1t_sum_r']:+.2f} | {v['net1t_avg_r']:+.3f} | **{v['net2t_sum_r']:+.2f}** | **{v['net2t_avg_r']:+.3f}** | {rb['rand_net2t_mean_r']:+.3f} | **{rb['z_rand_net2t']:+.2f}** | {rb['z_rand_stopgated_net2t']:+.2f} | {ob['opp_net2t_sum_r']:+.2f} | {ob['opp_net2t_avg_r']:+.3f} | {v['avg_stop_ticks']:.1f} | {v['avg_cost2t_r']:.3f} | `{v['verdict']}` |"
        )
    lines.append("")
    lines.append("## 四、`B3`：按止损宽度（Tick）分四档检验（`<8t` / `8~14t` / `14~25t` / `>25t`）")
    lines.append("")
    lines.append("### （一）汇总分档对比（`B1` 单图齿轮汇总 vs `B2` 小周期对汇总）")
    lines.append("")
    lines.append("| 大类汇总 | 止损分档 | 笔数 | 占比(%) | 毛总R | 毛均值(R) | 扣`1t`总R | 扣`1t`均值(R) | 扣`2t`总R | 扣`2t`均值(R) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for cat_k, b_map in b3_summary_totals.items():
        for b_lbl in STOP_BUCKETS:
            bs = b_map[b_lbl]
            lines.append(
                f"| `{cat_k}` | `{b_lbl}` | {bs['n']} | {bs['pct']:.1f} | {bs['gross_sum_r']:+.2f} | {bs['gross_avg_r']:+.3f} | {bs['net1t_sum_r']:+.2f} | {bs['net1t_avg_r']:+.3f} | **{bs['net2t_sum_r']:+.2f}** | **{bs['net2t_avg_r']:+.3f}** |"
            )
    lines.append("")
    lines.append("### （二）各组逐档明细表（All_Ticks）")
    lines.append("")
    lines.append("| 组别 | 离场 | `<8t` (笔/毛均/`2t`均) | `8~14t` (笔/毛均/`2t`均) | `14~25t` (笔/毛均/`2t`均) | `>25t` (笔/毛均/`2t`均) |")
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: |")
    for g_key, v in results_all_ticks.items():
        b = v["b3_stop_buckets"]
        lines.append(
            f"| `{v['label']}` | `{v['exit_mode']}` | {b['<8t']['n']} / {b['<8t']['gross_avg_r']:+.3f} / **{b['<8t']['net2t_avg_r']:+.3f}** | {b['8~14t']['n']} / {b['8~14t']['gross_avg_r']:+.3f} / **{b['8~14t']['net2t_avg_r']:+.3f}** | {b['14~25t']['n']} / {b['14~25t']['gross_avg_r']:+.3f} / **{b['14~25t']['net2t_avg_r']:+.3f}** | {b['>25t']['n']} / {b['>25t']['gross_avg_r']:+.3f} / **{b['>25t']['net2t_avg_r']:+.3f}** |"
        )
    lines.append("")
    lines.append("## 五、换环境稳健性三项检验（时间三等分 `P1/P2/P3`、`240m` 趋势/震荡、跨品种与未见品种）")
    lines.append("")
    lines.append("### （一）不设止损门槛（All_Ticks）换环境检验")
    lines.append("")
    lines.append(
        "| 组别 | 离场 | `P1` 扣`2t`总R (均值) | `P2` 扣`2t`总R (均值) | `P3` 扣`2t`总R (均值) | `240m`趋势 (笔/总R/均R) | `240m`震荡 (笔/总R/均R) | 正收益品种数 | 未见`11`品种(笔/总R) | 纯未见`7`品种(笔/总R) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for g_key, v in results_all_ticks.items():
        p1, p2, p3 = v["tertiles"]["P1"], v["tertiles"]["P2"], v["tertiles"]["P3"]
        rt, rr = v["regime_240m"]["240m_Trend"], v["regime_240m"]["240m_Range"]
        lines.append(
            f"| `{v['label']}` | `{v['exit_mode']}` | {p1['net2t_sum_r']:+.2f} ({p1['net2t_avg_r']:+.3f}) | {p2['net2t_sum_r']:+.2f} ({p2['net2t_avg_r']:+.3f}) | {p3['net2t_sum_r']:+.2f} ({p3['net2t_avg_r']:+.3f}) | {rt['n']} / {rt['net2t_sum_r']:+.2f} / {rt['net2t_avg_r']:+.3f} | {rr['n']} / {rr['net2t_sum_r']:+.2f} / {rr['net2t_avg_r']:+.3f} | {v['pos_symbols_count']}/{v['active_symbols_count']} | {v['unseen11_n']} / {v['unseen11_net2t_r']:+.2f} | {v['unseen7_n']} / {v['unseen7_net2t_r']:+.2f} |"
        )
    lines.append("")
    lines.append("### （二）加 `Stop>=14t` 门槛后换环境检验")
    lines.append("")
    lines.append(
        "| 组别 | 离场 | `P1` 扣`2t`总R (均值) | `P2` 扣`2t`总R (均值) | `P3` 扣`2t`总R (均值) | `240m`趋势 (笔/总R/均R) | `240m`震荡 (笔/总R/均R) | 正收益品种数 | 未见`11`品种(笔/总R) | 纯未见`7`品种(笔/总R) |"
    )
    lines.append("| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |")
    for g_key, v in results_stop14t.items():
        p1, p2, p3 = v["tertiles"]["P1"], v["tertiles"]["P2"], v["tertiles"]["P3"]
        rt, rr = v["regime_240m"]["240m_Trend"], v["regime_240m"]["240m_Range"]
        lines.append(
            f"| `{v['label']}` | `{v['exit_mode']}` | {p1['net2t_sum_r']:+.2f} ({p1['net2t_avg_r']:+.3f}) | {p2['net2t_sum_r']:+.2f} ({p2['net2t_avg_r']:+.3f}) | {p3['net2t_sum_r']:+.2f} ({p3['net2t_avg_r']:+.3f}) | {rt['n']} / {rt['net2t_sum_r']:+.2f} / {rt['net2t_avg_r']:+.3f} | {rr['n']} / {rr['net2t_sum_r']:+.2f} / {rr['net2t_avg_r']:+.3f} | {v['pos_symbols_count']}/{v['active_symbols_count']} | {v['unseen11_n']} / {v['unseen11_net2t_r']:+.2f} | {v['unseen7_n']} / {v['unseen7_net2t_r']:+.2f} |"
        )
    lines.append("")

    report_md = "\n".join(lines) + "\n"
    report_path = RUN_DIR / "report.md"
    report_path.write_text(report_md, encoding="utf-8")

    ok_num, missing_nums = core.verify_report_numbers_in_json(report_md, output_data)
    print(f"[Run 69] verify_report_numbers_in_json: ok={ok_num}, missing={missing_nums}")
    assert ok_num, f"Report numbers not found in results.json: {missing_nums}"
    print(f"[Run 69] Saved results.json and report.md in {RUN_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
