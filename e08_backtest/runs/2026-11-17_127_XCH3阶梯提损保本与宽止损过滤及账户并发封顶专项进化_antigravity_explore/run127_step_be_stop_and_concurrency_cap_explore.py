#!/usr/bin/env python3
"""
Run 127 (Explore): 三合一止损与风控进化专项
  - Axis 1: 止损阶梯进化 SL0_Wait3R vs SL1_EarlyBE_03R vs SL2_StepBE_14R_20R vs SL3_StepBE_14R_20R_DX
  - Axis 2: 过宽初始止损过滤 W0_NoMaxCap vs W1_SkipOver25ATR vs W2_SkipOver20ATR
  - Axis 3: 账户总并发封顶 K_Unlim vs K_Total8 / K_Total6 / K_FreeBE8 / K_FreeBE6
覆盖全天勤 15 品种 × 3m..60m，聚焦 U3_River (+Tiered)、C1b_River_Fixed14t、Ctrl_SB1_River。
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

CUTOFF_STR = r124.CUTOFF_STR
CUTOFF_TS = r124.CUTOFF_TS
SPLIT_2025_TS = r124.SPLIT_2025_TS
RUN_TFS = r124.RUN_TFS
FOCUSED_TFS = r126.FOCUSED_TFS
NO5M_TFS: Tuple[str, ...] = ("3m", "10m", "15m", "30m", "60m")
SMALL_TFS_SET = r126.SMALL_TFS_SET

SL_MODES: Tuple[str, ...] = (
    "SL0_Wait3R",
    "SL1_EarlyBE_03R",
    "SL2_StepBE_14R_20R",
    "SL3_StepBE_14R_20R_DX",
)


def sim_step_be_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    sl_mode: str,
) -> Dict[str, Any]:
    """
    Strictly causal stop/chandelier simulator matching r123.sim_xch3_causal for SL0_Wait3R,
    and testing SL1 (+0.3R early BE), SL2 (+1.4R -> -0.35R, +2.0R -> +0.15R BE, +3.0R Chandelier),
    and SL3 (SL2 without 48-bar stagnant timeout).
    """
    no_clock = sl_mode == "SL3_StepBE_14R_20R_DX"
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

        # Stop progression ratchets (never loosen stop)
        if sl_mode == "SL1_EarlyBE_03R" and best_fav >= 0.3 * r_denom:
            be_sl = entry_p + side * (0.05 * r_denom)
            new_sl = max(sl_p, be_sl) if side == 1 else min(sl_p, be_sl)
            if new_sl != sl_p:
                if be_i is None and ((side == 1 and new_sl >= entry_p) or (side == -1 and new_sl <= entry_p)):
                    be_i = cur_i
                sl_p = new_sl
        elif sl_mode in ("SL2_StepBE_14R_20R", "SL3_StepBE_14R_20R_DX"):
            if best_fav >= 2.0 * r_denom:
                be_sl = entry_p + side * (0.15 * r_denom)
                new_sl = max(sl_p, be_sl) if side == 1 else min(sl_p, be_sl)
                if new_sl != sl_p:
                    if be_i is None:
                        be_i = cur_i
                    sl_p = new_sl
            elif best_fav >= 1.4 * r_denom:
                half_sl = entry_p - side * (0.35 * r_denom)
                sl_p = max(sl_p, half_sl) if side == 1 else min(sl_p, half_sl)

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


def run_self_checks(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """Verify causal truncation (0 diff), SL0 exact parity with r123, and mirror symmetry (<1e-12)."""
    cinfo = cost_table["CZCE.OI"]
    tick = float(cinfo["tick"])
    bars = sorted(r123.core.load_bars("KQ.i@CZCE.OI", "60m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-900:]
    ch = r123.r118.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
    times_c = np.array([int(b["time"]) + 3600 for b in bars], dtype=np.int64)
    um = r125.compute_universal_masks(ch, 1)
    js = [int(x) for x in np.where(um["u3"][125:600])[0] + 125][:40]

    # 1. SL0 parity with r123.sim_xch3_causal + Causal truncation at exit_idx
    parity_diff = 0.0
    trunc_diffs = 0
    for jc in js:
        sl_p, rd, _ = r124.causal_swing_stop(ch, jc, 1, tick, atr_floor=0.5)
        e0_ref = r123.sim_xch3_causal(ch, jc, len(bars) - 1, 1, sl_p, rd, cinfo, times_c, no_clock=False)
        e0_new = sim_step_be_causal(ch, jc, len(bars) - 1, 1, sl_p, rd, cinfo, times_c, sl_mode="SL0_Wait3R")
        parity_diff = max(parity_diff, abs(e0_ref["net_d57_r"] - e0_new["net_d57_r"]))
        for sm in SL_MODES:
            ef = sim_step_be_causal(ch, jc, len(bars) - 1, 1, sl_p, rd, cinfo, times_c, sl_mode=sm)
            ex_i = int(ef["exit_idx"])
            et = sim_step_be_causal(ch, jc, ex_i, 1, sl_p, rd, cinfo, times_c, sl_mode=sm)
            if abs(ef["net_d57_r"] - et["net_d57_r"]) > 1e-12 or ef["exit_idx"] != et["exit_idx"]:
                trunc_diffs += 1

    # 2. Mirror symmetry check
    bars_mir = [
        {"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])}
        for b in bars
    ]
    ch_m = r123.r118.prepare_chart_arrays(bars_mir)
    r124.ensure_extra_mas(ch_m, periods=r125.EXTRA_SPINE_MAS)
    sym_max = 0.0
    for jc in js[:20]:
        sl1, rd1, _ = r124.causal_swing_stop(ch, jc, 1, tick, atr_floor=0.5)
        sl2, rd2, _ = r124.causal_swing_stop(ch_m, jc, -1, tick, atr_floor=0.5)
        for sm in SL_MODES:
            a = sim_step_be_causal(ch, jc, len(bars) - 1, 1, sl1, rd1, cinfo, times_c, sl_mode=sm)
            b = sim_step_be_causal(ch_m, jc, len(bars) - 1, -1, sl2, rd2, cinfo, times_c, sl_mode=sm)
            sym_max = max(sym_max, abs(a["net_d57_r"] - b["net_d57_r"]))

    if parity_diff > 1e-12 or trunc_diffs != 0 or sym_max > 1e-12:
        raise AssertionError(f"Self-check failed: parity={parity_diff}, trunc={trunc_diffs}, sym={sym_max}")
    return {"tested_entries": len(js), "sl0_parity_diff": parity_diff, "trunc_diffs": trunc_diffs, "sym_max_diff": sym_max, "passed": True}


def _collect_stream_trades(
    bars: Sequence[Dict[str, Any]],
    ch: Dict[str, Any],
    cand_js: Sequence[int],
    sym: str,
    tf: str,
    side: int,
    tick: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    atr_floor: float,
    small_14t: bool,
    sl_mode: str,
    stop_resolver: Optional[Any] = None,
    require_no_counter_river: bool = True,
    max_stop_atr: Optional[float] = None,
    pair_label: str = "U3",
) -> List[Dict[str, Any]]:
    """Run causal K=1 walk with specified SL mode & optional max_stop_atr filter."""
    n = len(bars)
    trades: List[Dict[str, Any]] = []
    act_exit = -1
    for j_c in cand_js:
        if j_c <= act_exit or j_c >= n - 1:
            continue
        tier, rv = r125.classify_tier_1to4(ch, j_c, side)
        if require_no_counter_river and rv == "counter_river_headwind":
            continue
        if stop_resolver is not None:
            res_g = stop_resolver(j_c)
            if res_g is None:
                continue
            pair_tag, sl_p, r_denom, st_dist = res_g
        else:
            sl_p, r_denom, st_ticks = r124.causal_swing_stop(ch, j_c, side, tick, atr_floor=atr_floor)
            st_dist = abs(float(ch["c"][j_c]) - sl_p)
            pair_tag = pair_label
        st_ticks = st_dist / tick
        if small_14t and tf in SMALL_TFS_SET and st_ticks + 1e-9 < 14.0:
            continue
        atr_j = max(float(ch["atr_eff"][j_c]), tick)
        if max_stop_atr is not None and (st_dist / atr_j) > max_stop_atr:
            continue
        ex = sim_step_be_causal(ch, j_c, n - 1, side, sl_p, r_denom, cost_info, times_c, sl_mode=sl_mode)
        act_exit = int(ex["exit_idx"])
        trades.append({
            "sym": sym,
            "symbol": sym,
            "tf": tf,
            "micro_tf": tf,
            "pair": pair_tag,
            "side": side,
            "j": int(j_c),
            "entry_close_ts": int(times_c[j_c]),
            "tier": int(tier),
            "river_state": rv,
            "stop_atr": float(st_dist / atr_j),
            **ex,
        })
    return trades


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    """Worker computing Axis 1 (SL0..SL3), Axis 2 (W0/W1/W2) & paired fixed-entry baselines across 3m..60m."""
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    streams: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    paired_entries: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_spans: Dict[str, Tuple[int, int]] = {}

    for tf in RUN_TFS:
        bars_raw = r123.core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        if not bars_raw or len(bars_raw) < 140:
            continue
        tf_off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in bars_raw if int(b["time"]) + tf_off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        n = len(bars)
        if n < 140:
            continue
        times_c = np.array([int(b["time"]) + tf_off for b in bars], dtype=np.int64)
        tf_spans[tf] = (int(times_c[0]), int(times_c[-1]))

        ch = r123.r118.prepare_chart_arrays(bars)
        r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
        er15 = r123.r116_p1.compute_er15(ch["c"])
        kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
        m6_cache: Dict[Tuple[int, int], bool] = {}

        for side in (1, -1):
            um = r125.compute_universal_masks(ch, side)
            cm = r124.compute_candidate_masks(ch, side)
            u3_js = [int(x) for x in (np.where(um["u3"][125 : n - 1])[0] + 125)]
            c1b_js = [int(x) for x in (np.where(cm["c1_m10turn"][125 : n - 1])[0] + 125)]

            # Paired exact-entry comparison on U3_River (fixed SL0 entries simulated under all 4 SL modes)
            act_u3 = -1
            for jc in u3_js:
                if jc <= act_u3 or jc >= n - 1:
                    continue
                _, rv = r125.classify_tier_1to4(ch, jc, side)
                if rv == "counter_river_headwind":
                    continue
                sl_p, rd, st_t = r124.causal_swing_stop(ch, jc, side, tick, atr_floor=0.5)
                if tf in SMALL_TFS_SET and st_t + 1e-9 < 14.0:
                    continue
                row_p = {"sym": sym, "tf": tf, "side": side, "j": jc}
                for sm in SL_MODES:
                    ex = sim_step_be_causal(ch, jc, n - 1, side, sl_p, rd, cost_info, times_c, sl_mode=sm)
                    row_p[sm] = ex
                act_u3 = int(row_p["SL0_Wait3R"]["exit_idx"])
                paired_entries["U3_River"].append(row_p)

            # Axis 1: Independent stream walkthroughs per SL mode for U3_River, C1b_River, SB1_River
            for sm in SL_MODES:
                streams[f"U3_River|{sm}"].extend(
                    _collect_stream_trades(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, small_14t=True, sl_mode=sm, pair_label="U3")
                )
                streams[f"C1b_River|{sm}"].extend(
                    _collect_stream_trades(bars, ch, c1b_js, sym, tf, side, tick, cost_info, times_c, atr_floor=1.0, small_14t=True, sl_mode=sm, pair_label="C1b")
                )

            # Axis 2: Wide-Stop Skip Filter on U3_River + SL2_StepBE_14R_20R & SB1_River + SL2
            streams["U3_River|SL2|W1_25ATR"].extend(
                _collect_stream_trades(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, small_14t=True, sl_mode="SL2_StepBE_14R_20R", max_stop_atr=2.5, pair_label="U3_W25")
            )
            streams["U3_River|SL2|W2_20ATR"].extend(
                _collect_stream_trades(bars, ch, u3_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, small_14t=True, sl_mode="SL2_StepBE_14R_20R", max_stop_atr=2.0, pair_label="U3_W20")
            )

            # SB1_River across SL modes & W1_25ATR
            scans, masks_b1 = r123.r118.build_unified_masks(ch, er15, side, min_j=38)
            u2_cand = masks_b1["e2_all"] | masks_b1["shallow"]
            u2_js = [int(x) for x in (np.where(u2_cand[125 : n - 1])[0] + 125)]
            is_small_tf = tf in SMALL_TFS_SET

            def _sb1_res(j_b1: int, _sc: Any = scans, _mb: Any = masks_b1, _ism: bool = is_small_tf) -> Optional[Tuple[str, float, float, float]]:
                mk = (side, j_b1)
                if mk not in m6_cache:
                    m6_cache[mk] = r123.r118.check_m6_d62(kser, j_b1, side)
                g = r123.r121.gate_b0_b3("B1_FixOppK_MA35", j_b1, side, ch, _sc, _mb, m6_cache[mk], tick, is_small=_ism)
                if g is None:
                    return None
                fp, _w, sl_box, risk_b1, st_dist_b1 = g
                return f"{fp[0]}/{fp[1]}", sl_box, risk_b1, st_dist_b1

            for sm in SL_MODES:
                streams[f"SB1_River|{sm}"].extend(
                    _collect_stream_trades(bars, ch, u2_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, small_14t=is_small_tf, sl_mode=sm, stop_resolver=_sb1_res)
                )
            streams["SB1_River|SL2|W1_25ATR"].extend(
                _collect_stream_trades(bars, ch, u2_js, sym, tf, side, tick, cost_info, times_c, atr_floor=0.5, small_14t=is_small_tf, sl_mode="SL2_StepBE_14R_20R", stop_resolver=_sb1_res, max_stop_atr=2.5)
            )

    return {"root": root, "streams": dict(streams), "paired_entries": dict(paired_entries), "tf_spans": tf_spans}


def apply_physical_concurrency_cap(trades: Sequence[Dict[str, Any]], cap: int, *, free_at_be: bool) -> List[Dict[str, Any]]:
    """
    Filter trades with per-symbol K=1 (`core.filter_risk_budget_portfolio A0_K1_1R`) AND global concurrency cap:
      - If free_at_be=True: uses `core.filter_risk_budget_portfolio(scheme='A0_K1_1R', max_total_r=cap)` (breakeven_close_ts frees risk slot).
      - If free_at_be=False: additionally enforces physical open count < cap using exit_close_ts.
    """
    if free_at_be:
        acc, _ = r123.core.filter_risk_budget_portfolio(list(trades), scheme="A0_K1_1R", max_total_r=float(cap))
        return acc

    ordered = sorted(
        list(trades),
        key=lambda t: (
            int(t["entry_close_ts"]),
            -r123.TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
            str(t.get("sym") or ""),
            str(t.get("pair") or ""),
            int(t.get("side") or 0),
        ),
    )
    accepted: List[Dict[str, Any]] = []
    active: List[Dict[str, Any]] = []
    for t in ordered:
        e_ts = int(t["entry_close_ts"])
        active = [o for o in active if int(o["exit_close_ts"]) >= e_ts]
        sym = t.get("sym")
        if any(o.get("sym") == sym and not (o.get("breakeven_close_ts") is not None and int(o["breakeven_close_ts"]) < e_ts) for o in active):
            continue
        if len(active) >= cap:
            continue
        accepted.append(t)
        active.append(t)
    return accepted


def eval_scope_cap(trades: Sequence[Dict[str, Any]], w_a: int, w_b: int, cap_mode: str) -> Dict[str, Any]:
    sub = [t for t in trades if w_a <= int(t["entry_close_ts"]) <= w_b]
    if not sub:
        return {"n_trades": 0}
    if cap_mode == "K_Unlim":
        return r123.evaluate_standalone_account(sub, w_a, w_b)
    if cap_mode == "K_Total8":
        filtered = apply_physical_concurrency_cap(sub, 8, free_at_be=False)
    elif cap_mode == "K_Total6":
        filtered = apply_physical_concurrency_cap(sub, 6, free_at_be=False)
    elif cap_mode == "K_FreeBE8":
        filtered = apply_physical_concurrency_cap(sub, 8, free_at_be=True)
    elif cap_mode == "K_FreeBE6":
        filtered = apply_physical_concurrency_cap(sub, 6, free_at_be=True)
    else:
        raise ValueError(cap_mode)
    return r123.evaluate_standalone_account(filtered, w_a, w_b)


def analyze_paired_and_roundtrips(paired_rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Compare SL0 vs SL1 vs SL2 vs SL3 on identical fixed U3_River entries & count roundtrips eliminated."""
    if not paired_rows:
        return {}
    out: Dict[str, Any] = {"n_entries": len(paired_rows)}
    for sm in SL_MODES:
        arr57 = np.array([float(r[sm]["net_d57_r"]) for r in paired_rows], dtype=float)
        arr2t = np.array([float(r[sm]["net_2t_r"]) for r in paired_rows], dtype=float)
        bars = sum(int(r[sm]["bars_held"]) for r in paired_rows)
        n_full_sl = int(np.sum(arr57 <= -0.8))
        n_rt14 = int(sum(1 for r in paired_rows if r[sm]["net_d57_r"] <= -0.8 and r[sm]["mfe_r"] >= 1.4))
        n_rt20 = int(sum(1 for r in paired_rows if r[sm]["net_d57_r"] <= -0.8 and r[sm]["mfe_r"] >= 2.0))
        out[sm] = {
            "sum_d57_r": round(float(np.sum(arr57)), 2),
            "avg_d57_r": round(float(np.mean(arr57)), 4),
            "sum_2t_r": round(float(np.sum(arr2t)), 2),
            "avg_2t_r": round(float(np.mean(arr2t)), 4),
            "win_rate_pct": round(float(np.mean(arr57 > 0.0) * 100.0), 1),
            "r_per_100_bars": round(float(np.sum(arr57)) / max(1, bars) * 100.0, 4),
            "full_sl_losers": n_full_sl,
            "roundtrip_ge14_to_full_sl": n_rt14,
            "roundtrip_ge20_to_full_sl": n_rt20,
        }
    for a, b, lbl in (
        ("SL2_StepBE_14R_20R", "SL0_Wait3R", "SL2_minus_SL0"),
        ("SL2_StepBE_14R_20R", "SL1_EarlyBE_03R", "SL2_minus_SL1"),
        ("SL3_StepBE_14R_20R_DX", "SL2_StepBE_14R_20R", "SL3_minus_SL2"),
    ):
        d = np.array([float(r[a]["net_d57_r"]) - float(r[b]["net_d57_r"]) for r in paired_rows], dtype=float)
        se = float(np.std(d, ddof=1)) / math.sqrt(len(d)) if len(d) > 1 else 0.0
        out[lbl] = {
            "mean_diff_r": round(float(np.mean(d)), 4),
            "sum_diff_r": round(float(np.sum(d)), 1),
            "paired_z": round(float(np.mean(d) / max(se, 1e-12)), 2),
        }
    return out


def render_report_md(res: Dict[str, Any]) -> str:
    sc = res["self_checks"]
    pr = res["paired_u3"]
    lines: List[str] = [
        "# Run 127（探索轮）：`X-CH3_StepBE` 阶梯提损保本 · 宽止损过滤 · 账户总并发封顶专项进化",
        "",
        f"- **数据截点**：`{res['cutoff_str']}`（`{res['elapsed_sec']:.1f}s`）· 奇偶校验 `SL0_Wait3R` 与 Run 123 差异=`{sc['sl0_parity_diff']:.2e}` · `{sc['tested_entries']}` 笔截断差异=`{sc['trunc_diffs']}` · 对称差异=`{sc['sym_max_diff']:.2e}` → **PASS**",
        f"- **账户口径**：`1,000,000` RMB · 基准 `1R = 5,000` RMB · 全天勤 `15` 主连品种 × `3m, 5m, 10m, 15m, 30m, 60m`",
        "",
        "## 1. Axis 1 固定同批入场逐笔配对检验（`U3_River` 共 `" + str(pr.get("n_entries", 0)) + "` 笔一致入场）",
        "| 止损模式 | `D-57` 总 R | `D-57` 均 R | `2t` 均 R | 胜率 | `R/100 bars` | 满额 `-0.8R` 止损数 | 其中曾浮盈 `>=1.4R` 倒亏数 | 其中曾浮盈 `>=2.0R` 倒亏数 |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for sm in SL_MODES:
        d = pr[sm]
        lines.append(
            f"| `{sm}` | `{d['sum_d57_r']:+.1f}R` | `{d['avg_d57_r']:+.4f}R` | `{d['avg_2t_r']:+.4f}R` | `{d['win_rate_pct']:.1f}%` | `{d['r_per_100_bars']:+.4f}` | `{d['full_sl_losers']}` | `{d['roundtrip_ge14_to_full_sl']}` | `{d['roundtrip_ge20_to_full_sl']}` |"
        )
    lines.append(
        f"- **配对显著性（同入场单）**：`SL2_StepBE - SL0_Wait3R` = **`{pr['SL2_minus_SL0']['mean_diff_r']:+.4f}R`（总 `{pr['SL2_minus_SL0']['sum_diff_r']:+.1f}R`, paired `z={pr['SL2_minus_SL0']['paired_z']:+.2f}`）**；`SL2_StepBE - SL1_EarlyBE_03R` = **`{pr['SL2_minus_SL1']['mean_diff_r']:+.4f}R`（总 `{pr['SL2_minus_SL1']['sum_diff_r']:+.1f}R`, paired `z={pr['SL2_minus_SL1']['paired_z']:+.2f}`）**；`SL3_DX - SL2` = `{pr['SL3_minus_SL2']['mean_diff_r']:+.4f}R`（`z={pr['SL3_minus_SL2']['paired_z']:+.2f}`）。"
    )

    # Section 2: Axis 1 & Axis 2 Independent Streams (`All_3m_60m`, `No5m`, `Focus_10m_30m_60m`)
    lines.extend([
        "",
        "## 2. Axis 1 + Axis 2 独立流全库验证（止损阶梯 × 宽止损过滤）",
        "| 周期范围 | 模型 · 变体 | 笔数 | `D-57` 年化 | `2t` 年化 | `D-57` 总 R | 最大回撤 (`D57`) | 等 15% DD 年化 | 胜率 / 盈亏比 | PF | 峰值并发 / 峰值保证金% |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    ac = res["accounts"]
    stream_keys = (
        "U3_River|SL0_Wait3R", "U3_River|SL1_EarlyBE_03R", "U3_River|SL2_StepBE_14R_20R", "U3_River|SL3_StepBE_14R_20R_DX",
        "U3_River|SL2|W1_25ATR", "U3_River|SL2|W2_20ATR",
        "U3_River_Tiered|SL0", "U3_River_Tiered|SL2", "U3_River_Tiered|SL2|W1_25ATR",
        "C1b_River|SL0_Wait3R", "C1b_River|SL1_EarlyBE_03R", "C1b_River|SL2_StepBE_14R_20R", "C1b_River|SL3_StepBE_14R_20R_DX",
        "SB1_River|SL0_Wait3R", "SB1_River|SL1_EarlyBE_03R", "SB1_River|SL2_StepBE_14R_20R", "SB1_River|SL3_StepBE_14R_20R_DX",
        "SB1_River|SL2|W1_25ATR",
    )
    for sc_n in ("All_3m_60m", "No5m_3m10m15m30m60m", "Focus_10m_30m_60m"):
        for sk in stream_keys:
            st = ac[sc_n]["Full"].get(sk, {})
            if not st or st.get("n_trades", 0) == 0:
                continue
            d57, n2t = st["net_d57"], st["net2t"]
            lines.append(
                f"| `{sc_n}` | `{sk}` | `{st['n_trades']}` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['sum_r']:+.1f}R` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['payoff_ratio']:.2f}` | `{d57['profit_factor']:.2f}` | `{st['peak_pos']} / {st['peak_margin_pct']:.1f}%` |"
            )

    # Section 3: Axis 3 Concurrency Cap
    lines.extend([
        "",
        "## 3. Axis 3 账户级并发上限对比（`K_Unlim` vs `K_Total8` / `K_Total6` / `K_FreeBE8` / `K_FreeBE6` · Full）",
        "| 周期范围 | 基底 · 并发策略 | 笔数 | `D-57` 年化 | `2t` 年化 | 最大回撤 | 等 15% DD 年化 | 胜率 / PF | 峰值并发 / 峰值保证金% |",
        "| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | :--- |",
    ])
    cc = res["cap_accounts"]
    for sc_n in ("All_3m_60m", "No5m_3m10m15m30m60m", "Focus_10m_30m_60m"):
        for base_k in ("U3_River|SL2_StepBE_14R_20R", "U3_River|SL2|W1_25ATR", "U3_River_Tiered|SL2", "U3_River_Tiered|SL2|W1_25ATR", "SB1_River|SL2_StepBE_14R_20R"):
            for cmode in ("K_Unlim", "K_Total8", "K_Total6", "K_FreeBE8", "K_FreeBE6"):
                st = cc.get(sc_n, {}).get("Full", {}).get(base_k, {}).get(cmode, {})
                if not st or st.get("n_trades", 0) == 0:
                    continue
                d57, n2t = st["net_d57"], st["net2t"]
                lines.append(
                    f"| `{sc_n}` | `{base_k} · {cmode}` | `{st['n_trades']}` | `{d57['cagr_pct']:+.2f}%/y` | `{n2t['cagr_pct']:+.2f}%/y` | `{d57['max_dd_pct']:.1f}%` | `{d57['eq15_ann_pct']:+.2f}%/y` | `{d57['win_rate_pct']:.1f}% / {d57['profit_factor']:.2f}` | `{st['peak_pos']} / {st['peak_margin_pct']:.1f}%` |"
                )

    # Section 4: Pre2025 vs Design_2025_2026 Stability
    lines.extend([
        "",
        "## 4. 样本内外时间分段对照（`Pre2025` vs `Design_2025_2026` · `All_3m_60m` & `Focus_10m_30m_60m`）",
        "| 范围 · 方案 | `Pre2025` 笔数 | `Pre2025 D-57` 年化 | `Pre2025 2t` 均 R | `Design25-26` 笔数 | `Design D-57` 年化 | `Design 2t` 均 R |",
        "| :--- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    for sc_n in ("All_3m_60m", "Focus_10m_30m_60m"):
        for base_k, cmode in (
            ("U3_River|SL0_Wait3R", "K_Unlim"),
            ("U3_River|SL1_EarlyBE_03R", "K_Unlim"),
            ("U3_River|SL2_StepBE_14R_20R", "K_Unlim"),
            ("U3_River|SL2|W1_25ATR", "K_Unlim"),
            ("U3_River|SL2_StepBE_14R_20R", "K_FreeBE6"),
            ("U3_River|SL2|W1_25ATR", "K_Total6"),
            ("U3_River_Tiered|SL2|W1_25ATR", "K_FreeBE6"),
            ("SB1_River|SL0_Wait3R", "K_Unlim"),
            ("SB1_River|SL2_StepBE_14R_20R", "K_FreeBE6"),
        ):
            sp_p = cc[sc_n].get("Pre2025", {}).get(base_k, {}).get(cmode, {})
            sp_d = cc[sc_n].get("Design_2025_2026", {}).get(base_k, {}).get(cmode, {})
            ps = f"`{sp_p['n_trades']}` | `{sp_p['net_d57']['cagr_pct']:+.2f}%/y` | `{sp_p['net2t']['avg_r']:+.4f}R`" if sp_p.get("n_trades") else "`0` | `-` | `-`"
            ds = f"`{sp_d['n_trades']}` | `{sp_d['net_d57']['cagr_pct']:+.2f}%/y` | `{sp_d['net2t']['avg_r']:+.4f}R`" if sp_d.get("n_trades") else "`0` | `-` | `-`"
            lines.append(f"| `{sc_n}` · `{base_k} · {cmode}` | {ps} | {ds} |")

    lines.extend(["", f"- 脚本 SHA256: `{res['script_sha256']}`", ""])
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    print("[Run 127] 1. Running SL0 parity, causal truncation & mirror symmetry self-checks...")
    sc = run_self_checks(cost_table)
    print(f"[Run 127] Self-checks PASSED: {sc}")

    print("[Run 127] 2. Running 15 symbols x 6 TFs (3m..60m) in Pool...")
    sym_args = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    with Pool(processes=min(8, max(1, len(sym_args)))) as pool:
        worker_outs = pool.map(process_symbol_worker, sym_args)

    all_streams: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    paired_all: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    tf_start_min: Dict[str, int] = {}
    tf_end_max: Dict[str, int] = {}
    for w in worker_outs:
        for k, lst in w["streams"].items():
            all_streams[k].extend(lst)
        for k, lst in w["paired_entries"].items():
            paired_all[k].extend(lst)
        for tf, (ta, tb) in w["tf_spans"].items():
            tf_start_min[tf] = min(tf_start_min.get(tf, ta), ta)
            tf_end_max[tf] = max(tf_end_max.get(tf, tb), tb)

    # Tiered derivatives on U3_River
    tier_w = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}
    all_streams["U3_River_Tiered|SL0"] = r125.scale_trades_by_tier(all_streams["U3_River|SL0_Wait3R"], tier_w)
    all_streams["U3_River_Tiered|SL2"] = r125.scale_trades_by_tier(all_streams["U3_River|SL2_StepBE_14R_20R"], tier_w)
    all_streams["U3_River_Tiered|SL2|W1_25ATR"] = r125.scale_trades_by_tier(all_streams["U3_River|SL2|W1_25ATR"], tier_w)

    global_start = min(tf_start_min.values()) if tf_start_min else SPLIT_2025_TS
    global_end = max(tf_end_max.values()) if tf_end_max else CUTOFF_TS
    scope_defs: Dict[str, Tuple[int, int]] = {
        "All_3m_60m": (global_start, global_end),
        "No5m_3m10m15m30m60m": (
            min(tf_start_min.get(tf, global_start) for tf in NO5M_TFS),
            max(tf_end_max.get(tf, global_end) for tf in NO5M_TFS),
        ),
        "Focus_10m_30m_60m": (
            min(tf_start_min.get(tf, global_start) for tf in FOCUSED_TFS),
            max(tf_end_max.get(tf, global_end) for tf in FOCUSED_TFS),
        ),
    }

    def _scope_filter(tr: Sequence[Dict[str, Any]], sc_n: str) -> List[Dict[str, Any]]:
        if sc_n == "All_3m_60m":
            return list(tr)
        if sc_n == "No5m_3m10m15m30m60m":
            return [t for t in tr if t.get("tf") in NO5M_TFS]
        if sc_n == "Focus_10m_30m_60m":
            return [t for t in tr if t.get("tf") in FOCUSED_TFS]
        return list(tr)

    accounts: Dict[str, Dict[str, Dict[str, Any]]] = {}
    cap_accounts: Dict[str, Dict[str, Dict[str, Dict[str, Any]]]] = {}
    cap_bases = (
        "U3_River|SL0_Wait3R",
        "U3_River|SL1_EarlyBE_03R",
        "U3_River|SL2_StepBE_14R_20R",
        "U3_River|SL2|W1_25ATR",
        "U3_River_Tiered|SL2",
        "U3_River_Tiered|SL2|W1_25ATR",
        "SB1_River|SL0_Wait3R",
        "SB1_River|SL2_StepBE_14R_20R",
    )

    for sc_n, (sc_a, sc_b) in scope_defs.items():
        accounts[sc_n] = {}
        cap_accounts[sc_n] = {}
        splits = {
            "Full": (sc_a, sc_b),
            "Design_2025_2026": (max(sc_a, SPLIT_2025_TS), sc_b),
            "Pre2025": (sc_a, min(sc_b, SPLIT_2025_TS - 1)),
        }
        for sp_n, (wa, wb) in splits.items():
            accounts[sc_n][sp_n] = {}
            cap_accounts[sc_n][sp_n] = {}
            if wb <= wa:
                continue
            for sk, tr_lst in all_streams.items():
                sub = _scope_filter(tr_lst, sc_n)
                accounts[sc_n][sp_n][sk] = r123.evaluate_standalone_account(sub, wa, wb)
            for bk in cap_bases:
                cap_accounts[sc_n][sp_n][bk] = {}
                sub_b = _scope_filter(all_streams[bk], sc_n)
                for cmode in ("K_Unlim", "K_Total8", "K_Total6", "K_FreeBE8", "K_FreeBE6"):
                    cap_accounts[sc_n][sp_n][bk][cmode] = eval_scope_cap(sub_b, wa, wb, cmode)

    paired_u3 = analyze_paired_and_roundtrips(paired_all["U3_River"])
    res = {
        "run_id": 127,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "elapsed_sec": round(time.time() - t0, 2),
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12],
        "self_checks": sc,
        "paired_u3": paired_u3,
        "accounts": accounts,
        "cap_accounts": cap_accounts,
    }
    (RUN_DIR / "results_run127.json").write_text(json.dumps(res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    out_md = RUN_DIR / "report.md"
    out_md.write_text(render_report_md(res), encoding="utf-8")
    print(f"[Run 127] Done in {res['elapsed_sec']:.1f}s -> {out_md}")


if __name__ == "__main__":
    main()
