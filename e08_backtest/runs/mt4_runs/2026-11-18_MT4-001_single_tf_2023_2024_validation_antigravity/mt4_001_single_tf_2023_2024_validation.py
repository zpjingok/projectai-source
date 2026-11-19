#!/usr/bin/env python3
"""
MT4-001 (migrated from Run 147): MT4 Cross-Market Validation (`XAUUSD / OILUSD / USDCNH`, `2023-01-01 ~ 2024-12-31`, Native Single-TFs)

Strict Hardware Vault Locks:
  - ONLY opens Cartridge H3 (`2023-01-01 ~ 2024-06-30`) + C1 (`2024-07-01 ~ 2024-12-31`).
  - Hardware blocks `>= 2025-01-01` at SQLite query layer (`C2 ~ C5` Look_Count stays 0).
  - Keeps up to 600 bars immediately preceding `2023-01-01` strictly for MA300/600 warmup;
    forbids any signal before `2023-01-01 00:00:00` (`H1 ~ H2` Look_Count stays 0).
  - Removes `round(..., 2)` quantization inside `compute_h25_cluster_stop` via in-memory binding
    without editing any frozen historical script file.
  - Uses canonical `StepBE` protection floor `max(0.15 * r_denom, 2.0 * tick)`.
  - Evaluates 15 frozen single-TF strategy formulas + X-0 & Gated Random controls across
    6 native timeframes (`5m, 15m, 30m, 60m, 240m, 1d`, excluding `1m`).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import sqlite3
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
PROJECT_ROOT = RUN_DIR.parent.parent.parent.parent
LIVE_DIR = PROJECT_ROOT / "live_monitor"
RUN102_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"
RUN115_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-16_115_D61正式回测引擎v2修复与设计段重冻_antigravity"
RUN116_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-16_116_S趋势动态关系入场离场与好K加权单品种探索_antigravity_explore"
RUN118_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-16_118_S趋势Run117审查修复与单管线同分母验证_antigravity_explore"
RUN121_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-16_121_S趋势反色K与快线压制Bug修复及零自由度河道同载体随机验证_antigravity_explore"
RUN123_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_123_S趋势三阶段多定义按配对周期分布与多均线展开确定性入场及独立账户年化验证_antigravity"
RUN124_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_124_MA20顺势直线与MA35圆弧加速及快线回调重穿3m至60m全品种回测_antigravity_explore"
RUN125_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_125_S趋势普适三线脊梁直线律与MA30至MA120一至四手分层验证_antigravity_explore"
RUN128_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-17_128_四槽位积木矩阵正交回测与周期对下钻S趋势阶梯保本立档_antigravity_explore"
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN132_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"
RUN133_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore"
RUN134_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
RUN135_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore"
RUN138_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_138_趋势末端快线退窗失稳与单K摇摆及慢线S等待11样本精剖与P-G120消融_antigravity_explore"
RUN139_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_139_末端退窗失稳离场后等慢线S二次接回状态机回测_antigravity_explore"
RUN141_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_141_末端待退窗队列耗尽与当根缩口假拐头Char1v2补丁及P-G10m消融_antigravity_explore"

for p in (
    PROJECT_ROOT, LIVE_DIR, RUN102_DIR, RUN115_DIR, RUN116_DIR, RUN118_DIR, RUN121_DIR,
    RUN123_DIR, RUN124_DIR, RUN125_DIR, RUN128_DIR, RUN131_DIR, RUN132_DIR,
    RUN133_DIR, RUN134_DIR, RUN135_DIR, RUN138_DIR, RUN139_DIR, RUN141_DIR,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from e08_backtest import core_v1 as core  # noqa: E402
import s_curve_detector_v2_1_h25 as h25  # noqa: E402
import run115_d61_backtest_engine_v2 as r115  # noqa: E402
import run116_dynamic_strend_explore as r116_p1  # noqa: E402
import run118_unified_same_denom as r118  # noqa: E402
import run121_bugfix_zeroparam_ablation as r121  # noqa: E402
import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run133_subvalley_reset_and_shadow_d65_benchmark_explore as r133  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
import run135_pool1_v2_and_pool123_stack_relay_explore as r135  # noqa: E402
import run138_terminal_ma_wobble_and_pg120_ablation_explore as r138  # noqa: E402
import run139_terminal_wobble_slow_s_reentry_explore as r139  # noqa: E402
import run141_char1_v2_queue_pinch_patch_explore as r141  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402

# ---------------------------------------------------------------------
# Hardware Locks, MT4 Specs, and Cost Definitions
# ---------------------------------------------------------------------
MT4_DB_PATH = PROJECT_ROOT / "market-data" / "curated" / "mt4" / "live-bars" / "closed_bars.sqlite3"
LOCK_START_STR = "2023-01-01 00:00:00"
LOCK_END_STR = "2024-12-31 23:59:59"
TS_2023_START = int(dt.datetime(2023, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
TS_2024H2_START = int(dt.datetime(2024, 7, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())
TS_2024_END = int(dt.datetime(2024, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc).timestamp())

INIT_EQUITY = 1_000_000.0
RISK_PCT = 0.005
ONE_R_AMOUNT = INIT_EQUITY * RISK_PCT

MT4_SPECS: Dict[str, Dict[str, Any]] = {
    "XAUUSD": {"name": "黄金", "sector": "MT4_Metal", "tick": 0.10, "cost_2t": 0.20, "cost_harsh": 0.35},
    "OILUSD": {"name": "原油", "sector": "MT4_Energy", "tick": 0.015, "cost_2t": 0.030, "cost_harsh": 0.050},
    "USDCNH": {"name": "离岸人民币", "sector": "MT4_FX", "tick": 0.00015, "cost_2t": 0.00030, "cost_harsh": 0.00050},
}

TF_SQL_MAP: Dict[str, str] = {
    "5m": "M5",
    "15m": "M15",
    "30m": "M30",
    "60m": "H1",
    "240m": "H4",
    "1d": "D1",
}
TFS_ORDER: Tuple[str, ...] = ("5m", "15m", "30m", "60m", "240m", "1d")
SMALL_TFS_SET = {"5m", "15m", "30m"}
TIER_WEIGHTS: Dict[int, float] = {1: 0.5, 2: 0.8, 3: 1.1, 4: 1.4}

STRAT_ORDER: Tuple[str, ...] = (
    "PG_Orig_XCH3",
    "PG_Tiered_W25",
    "PG_A2_StepBE_W25",
    "PG_A2_Char1v1_R2",
    "PG_A2_Char1v2_R2",
    "NR_P1_B3B_StepBE",
    "NR_P1_B3B_X1d",
    "NR_P3_Big_StepBE",
    "ZP_SubV_StepBE",
    "ZP_SubV_Skip510",
    "U3_Wave_Tiered",
    "S_B1_StepBE_W25",
    "S_E2_2L3L",
    "M_Fan_Onset",
    "M_Chan_Turn",
)

CTRL_ORDER: Tuple[str, ...] = (
    "Ctrl_PG_Orig_X0",
    "Ctrl_PG_A2_X0",
    "Ctrl_NR_P1_X0",
    "Ctrl_ZP_SubV_X0",
)

# Register TF priorities cleanly
for _idx, _tf in enumerate(("1d", "240m", "60m", "30m", "15m", "5m")):
    for _pref in ("Single", "G120_Tiered", "G10m_W25", "G10m_C1v1R2", "G10m_C1v2R2", "P1B3B", "P1B3BX1d", "P3Big", "SubV", "SubVSkip510", "U3", "S-B1_W25", "E2", "M1_Fan", "M2_Chan"):
        core.QUALITY_PRIO[f"{_pref}:{_tf}"] = _idx


def _compute_h25_cluster_stop_exact(
    ch: Dict[str, Any],
    f: int,
    s: int,
    side: int,
    tp: int,
    J: int,
    buffer_atr: float = 0.15,
) -> Dict[str, float]:
    """
    Exact floating-point equivalent of `s_curve_detector_v2_1_h25.compute_h25_cluster_stop`
    without `round(..., 2)` truncation (preserves 3~5 decimal FX/commodity precision).
    """
    at = float(ch["atr_eff"][J])
    if not np.isfinite(at) or at <= 0:
        at = 1e-9
    lo_idx = max(0, min(tp, J - 2))
    s_next = h25.NEXT_SLOW_MA.get(s, s)
    c_J = float(ch["c"][J])
    ms_J = float(ch["ma"][s][J]) if np.isfinite(ch["ma"][s][J]) else c_J
    msn_J = float(ch["ma"][s_next][J]) if (s_next in ch["ma"] and np.isfinite(ch["ma"][s_next][J])) else ms_J

    if side == 1:
        box_ext = float(np.min(ch["l"][lo_idx : J + 1]))
        sl_box = box_ext - 0.10 * at
        sl_cluster = min(box_ext, ms_J, msn_J) - buffer_atr * at
        dist_box = (c_J - sl_box) / at
        dist_cluster = (c_J - sl_cluster) / at
    else:
        box_ext = float(np.max(ch["h"][lo_idx : J + 1]))
        sl_box = box_ext + 0.10 * at
        sl_cluster = max(box_ext, ms_J, msn_J) + buffer_atr * at
        dist_box = (sl_box - c_J) / at
        dist_cluster = (sl_cluster - c_J) / at

    return {
        "sl_box_price": float(sl_box),
        "sl_cluster_price": float(sl_cluster),
        "dist_box_atr": round(float(dist_box), 4),
        "dist_cluster_atr": round(float(dist_cluster), 4),
        "extra_buffer_atr": round(float(dist_cluster - dist_box), 4),
    }


def _patch_h25_exact() -> None:
    """Bind exact unrounded stop function in memory across imported frozen modules."""
    h25.compute_h25_cluster_stop = _compute_h25_cluster_stop_exact
    r118.compute_h25_cluster_stop = _compute_h25_cluster_stop_exact
    r121.compute_h25_cluster_stop = _compute_h25_cluster_stop_exact
    deps = ssl._get_frozen_scan_deps()
    deps["compute_h25_cluster_stop"] = _compute_h25_cluster_stop_exact


def load_mt4_bars_locked(sym: str, tf: str) -> Tuple[List[Dict[str, Any]], int, Dict[str, Any]]:
    """
    Read-only SQLite loader with strict 2023-01-01 ~ 2024-12-31 hardware lock:
      - NEVER loads any bar with server open time > 2024-12-31 23:59:59 (`C2~C5` sealed).
      - Retains up to 600 bars < 2023-01-01 00:00:00 strictly for MA300/600 warmup.
    Returns `(bars, idx_2023, meta)`.
    """
    sql_tf = TF_SQL_MAP[tf]
    db = sqlite3.connect(f"{MT4_DB_PATH.resolve().as_uri()}?mode=ro", uri=True)
    try:
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        tbl = "canonical_bars" if "canonical_bars" in tables else "completed_bars"
        cur = db.execute(
            f"""
            SELECT replace(bar_time_server_text, '.', '-') AS t_norm, open, high, low, close
            FROM {tbl}
            WHERE symbol = ?
              AND timeframe = ?
              AND is_closed = 1
              AND replace(bar_time_server_text, '.', '-') <= ?
            ORDER BY t_norm ASC
            """,
            (sym, sql_tf, LOCK_END_STR),
        )
        raw_rows = cur.fetchall()
    finally:
        db.close()

    dedup: Dict[int, Dict[str, Any]] = {}
    for t_norm, o_v, h_v, l_v, c_v in raw_rows:
        t_str = str(t_norm).strip()
        ts = int(dt.datetime.strptime(t_str[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp())
        if ts > TS_2024_END:
            raise RuntimeError(f"VAULT BREACH: loaded bar {sym} {tf} {t_str} > {LOCK_END_STR}")
        o_f, h_f, l_f, c_f = float(o_v), float(h_v), float(l_v), float(c_v)
        if not (math.isfinite(o_f) and math.isfinite(h_f) and math.isfinite(l_f) and math.isfinite(c_f)):
            continue
        if h_f < max(o_f, c_f) or l_f > min(o_f, c_f) or l_f > h_f:
            continue
        dedup[ts] = {
            "time": ts,
            "source_time": t_str[:19],
            "open": o_f,
            "high": h_f,
            "low": l_f,
            "close": c_f,
            "volume": 0.0,
            "open_interest": 0.0,
            "is_complete": True,
        }

    all_sorted = [dedup[k] for k in sorted(dedup.keys())]
    warm = [b for b in all_sorted if int(b["time"]) < TS_2023_START]
    in_win = [b for b in all_sorted if int(b["time"]) >= TS_2023_START]
    warm_slice = warm[-600:] if len(warm) > 600 else warm
    bars = warm_slice + in_win
    idx_2023 = len(warm_slice)

    if in_win:
        assert int(in_win[-1]["time"]) <= TS_2024_END
    meta = {
        "n_warm_used": len(warm_slice),
        "n_in_win": len(in_win),
        "n_total_loaded": len(bars),
        "first_in_win": in_win[0]["source_time"] if in_win else None,
        "last_in_win": in_win[-1]["source_time"] if in_win else None,
        "first_in_win_ts": int(in_win[0]["time"]) if in_win else None,
        "last_in_win_ts": int(in_win[-1]["time"]) if in_win else None,
    }
    return bars, idx_2023, meta


def make_mt4_cost_info(sym: str) -> Dict[str, float]:
    sp = MT4_SPECS[sym]
    return {
        "tick": float(sp["tick"]),
        "multiplier": 1.0,
        "pure_2t_price": float(sp["cost_2t"]),
        "d57_price": float(sp["cost_harsh"]),
        "d57_on_price": float(sp["cost_harsh"]),
    }


def _sim_mt4_exit(
    ch: Dict[str, Any],
    prep: Dict[str, Any],
    bars: Sequence[Dict[str, Any]],
    j_entry: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    exit_mode: str,
    *,
    wob_mask: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    """
    Unified causal simulator supporting:
      - `X0`: canonical `r124.simulate_x0_record`
      - `XCH3`: canonical `r123.sim_xch3_causal(..., no_clock=False)`
      - `StepBE`: causal X-CH3 + roster-canonical `be_offset = max(0.15 * r_denom, 2.0 * tick)`
      - `X1d`: canonical `r138.sim_xch3_with_terminal_exit(..., X1d_Band15_to_30R_Tight2Bar, step_be=True)`
    Computes `gross_r`, `net_2t_r` (2 eff ticks), `net_harsh_r` (harsh spread).
    """
    n_m = len(bars)
    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)

    if exit_mode == "X0":
        res = r124.simulate_x0_record(prep, bars, j_entry, side, r_denom, cost_info, times_c, abs(float(ch["c"][j_entry]) - sl_price) / tick)
    elif exit_mode == "XCH3":
        res = r123.sim_xch3_causal(ch, j_entry, n_m - 1, side, sl_price, r_denom, cost_info, times_c, no_clock=False)
    elif exit_mode == "X1d":
        assert wob_mask is not None
        res = r138.sim_xch3_with_terminal_exit(
            ch, wob_mask, j_entry, n_m - 1, side, sl_price, r_denom, cost_info, times_c,
            exit_variant="X1d_Band15_to_30R_Tight2Bar", step_be=True,
        )
    elif exit_mode == "StepBE":
        o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
        entry_p = float(c_a[j_entry])
        atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else tick
        sl_p = float(sl_price)
        best_fav = 0.0
        final_p = entry_p
        final_i = j_entry
        be_i: Optional[int] = None
        reason = "end_horizon"
        end_lim = min(j_entry + 9999, n_m - 1)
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
            if best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
                reason = "stagnant_no2r_48"
                break
            if best_fav >= 2.0 * r_denom:
                be_off = max(0.15 * r_denom, 2.0 * tick)
                cand_be = (entry_p + be_off) if side == 1 else (entry_p - be_off)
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
        gross_r = (side * (final_p - entry_p)) / r_denom
        res = {
            "exit_idx": int(final_i),
            "exit_close_ts": int(times_c[final_i]),
            "breakeven_idx": int(be_i) if be_i is not None else None,
            "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
            "bars_held": int(final_i - j_entry),
            "exit_reason": reason,
            "mfe_r": float(best_fav / r_denom),
            "gross_r": float(gross_r),
            "net_2t_r": float(gross_r - cost_info["pure_2t_price"] / r_denom),
            "net_d57_r": float(gross_r - cost_info["d57_price"] / r_denom),
            "stop_ticks": float(abs(entry_p - sl_price) / tick),
            "risk_pts": float(r_denom),
            "entry_p": float(entry_p),
            "stop_pct": float(r_denom / max(entry_p, 1e-9)),
            "one_lot_risk_rmb": float(r_denom),
        }
    else:
        raise ValueError(f"Unknown exit_mode: {exit_mode}")

    res["net_harsh_r"] = float(res["net_d57_r"])
    return res


def _apply_tier_weight_mt4(rec: Dict[str, Any], weight: float) -> Dict[str, Any]:
    out = dict(rec)
    out["tier_weight"] = float(weight)
    if abs(weight - 1.0) > 1e-12:
        for k in ("gross_r", "net_2t_r", "net_d57_r", "net_harsh_r"):
            if k in out and out[k] is not None:
                out[k] = float(out[k]) * float(weight)
    return out


def _prepare_ch(bars: Sequence[Dict[str, Any]], prep: Dict[str, Any]) -> Dict[str, Any]:
    ch = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch)
    r134._ensure_ma50(ch)
    for p_l in (120, 168, 300):
        ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
    return ch


def run_self_checks() -> Dict[str, Any]:
    """
    Verify:
      1) Vault hardware lock (no loaded bar > 2024-12-31 23:59:59);
      2) 30-point causal truncation (0 diff) & long/short mirror symmetry (0 diff) on XAUUSD 15m;
      3) Exact parity between StepBE (`>=14t`) & `r128.sim_xch3_stepbe_causal`;
      4) Exact precision fix check on `USDCNH 15m` (`_compute_h25_cluster_stop_exact` preserves 5-decimal stop side & distance).
    """
    _patch_h25_exact()
    bars, idx_2023, _ = load_mt4_bars_locked("XAUUSD", "15m")
    assert len(bars) >= 1000, f"Unexpected XAUUSD M15 count: {len(bars)}"
    sub_bars = bars[:1200]
    tick_xau = MT4_SPECS["XAUUSD"]["tick"]
    cinfo_xau = make_mt4_cost_info("XAUUSD")
    off_15 = r123.TF_CLOSE_OFFSET["15m"]
    tc_sub = np.array([int(b["time"]) + off_15 for b in sub_bars], dtype=np.int64)

    def _build(bs: Sequence[Dict[str, Any]]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        pr = core.prepare_series(bs, include_long_mas=True)
        core.ensure_long_mas(pr, (50, 120, 168, 300, 600))
        return pr, _prepare_ch(bs, pr)

    pr_full, ch_full = _build(sub_bars)
    gear_full = {(s["entry_idx"], s["side"]) for s in ssl._scan_single_chart_gear(pr_full, sub_bars, "15m", "XAUUSD", "XAUUSD", "MT4_Metal", tick_xau, min_sig_idx=65)}
    nr_full = {(s["j"], s["branch"]) for s in r135.scan_pool_v2(ch_full, tick_xau, -1, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125)}
    zp_full = {s["j"] for s in r133.scan_zero_param_subvalley_resume(ch_full, tick_xau, 1, min_j=125)}
    pa_full = r141.compute_patched_terminal_arrays(ch_full, 5, 10, -1)["patch_a"]

    rng = np.random.default_rng(147)
    ks = sorted(int(k) for k in rng.choice(np.arange(320, len(sub_bars) - 10), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sb = sub_bars[: k + 1]
        pr_t, ch_t = _build(sb)
        gt = {(s["entry_idx"], s["side"]) for s in ssl._scan_single_chart_gear(pr_t, sb, "15m", "XAUUSD", "XAUUSD", "MT4_Metal", tick_xau, min_sig_idx=65)}
        if gt != {x for x in gear_full if x[0] <= k}:
            trunc_diffs += 1
        nt = {(s["j"], s["branch"]) for s in r135.scan_pool_v2(ch_t, tick_xau, -1, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125)}
        if nt != {x for x in nr_full if x[0] <= k}:
            trunc_diffs += 1
        zt = {s["j"] for s in r133.scan_zero_param_subvalley_resume(ch_t, tick_xau, 1, min_j=125)}
        if zt != {x for x in zp_full if x <= k}:
            trunc_diffs += 1
        if not np.array_equal(pa_full[: k + 1], r141.compute_patched_terminal_arrays(ch_t, 5, 10, -1)["patch_a"]):
            trunc_diffs += 1

    # Mirror symmetry
    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]), "low": -float(b["high"]), "close": -float(b["close"])} for b in sub_bars]
    pr_m, ch_m = _build(mir)
    gear_mir = {(s["entry_idx"], -s["side"]) for s in ssl._scan_single_chart_gear(pr_m, mir, "15m", "XAUUSD", "XAUUSD", "MT4_Metal", tick_xau, min_sig_idx=65)}
    nr_mir = {(s["j"], s["branch"]) for s in r135.scan_pool_v2(ch_m, tick_xau, 1, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=125)}
    zp_mir = {s["j"] for s in r133.scan_zero_param_subvalley_resume(ch_m, tick_xau, -1, min_j=125)}
    pa_mir = r141.compute_patched_terminal_arrays(ch_m, 5, 10, 1)["patch_a"]
    sym_diffs = int(gear_full != gear_mir) + int(nr_full != nr_mir) + int(zp_full != zp_mir) + int(not np.array_equal(pa_full, pa_mir))

    # StepBE >=14t parity vs r128
    parity_max_diff = 0.0
    for k in ks[:15]:
        sl_p, r_den, st_t = r124.causal_swing_stop(ch_full, k, 1, tick_xau, atr_floor=0.5)
        r_den_14 = max(r_den, 14.0 * tick_xau)
        sl_14 = float(ch_full["c"][k]) - r_den_14
        a = r128.sim_xch3_stepbe_causal(ch_full, k, len(sub_bars) - 1, 1, sl_14, r_den_14, cinfo_xau, tc_sub, step_be=True)
        b = _sim_mt4_exit(ch_full, pr_full, sub_bars, k, 1, sl_14, r_den_14, cinfo_xau, tc_sub, "StepBE")
        parity_max_diff = max(parity_max_diff, abs(a["net_2t_r"] - b["net_2t_r"]))

    # Precision check on USDCNH 15m
    bars_cnh, _, _ = load_mt4_bars_locked("USDCNH", "15m")
    pr_cnh, ch_cnh = _build(bars_cnh[:600])
    st_exact = _compute_h25_cluster_stop_exact(ch_cnh, 10, 20, 1, 300, 310)
    assert abs(float(ch_cnh["c"][310]) - st_exact["sl_box_price"]) > 1e-5
    assert st_exact["sl_box_price"] < float(ch_cnh["c"][310])

    if trunc_diffs != 0 or sym_diffs != 0 or parity_max_diff > 1e-12:
        raise AssertionError(f"Self-check failed: trunc={trunc_diffs}, sym={sym_diffs}, parity={parity_max_diff}")
    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "stepbe_14t_parity_diff": parity_max_diff,
        "usdcnh_exact_sl_verified": True,
        "passed": True,
    }


def process_sym_tf_worker(args: Tuple[str, str]) -> Dict[str, Any]:
    """Scan all 15 frozen strategies + X-0 & Gated Random controls on one `(sym, tf)`."""
    _patch_h25_exact()
    sym, tf = args
    spec = MT4_SPECS[sym]
    tick = float(spec["tick"])
    sec = spec["sector"]
    name = spec["name"]
    cost_info = make_mt4_cost_info(sym)
    is_small = tf in SMALL_TFS_SET

    bars, idx_2023, bar_meta = load_mt4_bars_locked(sym, tf)
    n = len(bars)
    if n < 140 or bar_meta["n_in_win"] == 0:
        return {"sym": sym, "tf": tf, "bar_meta": bar_meta, "trades": {}, "rand_seeds": []}

    off = r123.TF_CLOSE_OFFSET[tf]
    tc = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
    prep = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = _prepare_ch(bars, prep)

    start_65 = max(idx_2023, 65)
    start_125 = max(idx_2023, 125)

    trades: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    sim_cache: Dict[Tuple[Any, ...], Dict[str, Any]] = {}

    def _get_sim(j_e: int, sd: int, sl_p: float, rk: float, mode: str, wob_key: str = "") -> Dict[str, Any]:
        ck = (j_e, sd, round(sl_p, 8), round(rk, 8), mode, wob_key)
        res = sim_cache.get(ck)
        if res is None:
            wm = wob_masks.get((sd, wob_key)) if wob_key else None
            res = _sim_mt4_exit(ch, prep, bars, j_e, sd, sl_p, rk, cost_info, tc, mode, wob_mask=wm)
            sim_cache[ck] = res
        return res

    # Precompute H-31 terminal wobble arrays
    pa_v2: Dict[Tuple[int, int, int], Dict[str, np.ndarray]] = {}
    for pf, ps in ((5, 10), (10, 20), (20, 35)):
        for sd in (1, -1):
            pa_v2[(pf, ps, sd)] = r141.compute_patched_terminal_arrays(ch, pf, ps, sd)
    wob_masks: Dict[Tuple[int, str], np.ndarray] = {
        (sd, "nr_5_10_20"): pa_v2[(5, 10, sd)]["char1_v1"] | pa_v2[(10, 20, sd)]["char1_v1"]
        for sd in (1, -1)
    }

    def _emit(s_key: str, j_e: int, sd: int, sl_p: float, rk: float, pair_lbl: str, exit_mode: str,
              tier: int = 1, weight: float = 1.0, wob_key: str = "") -> None:
        if j_e < idx_2023 or j_e >= n - 1:
            return
        e_open_ts = int(bars[j_e]["time"])
        if e_open_ts < TS_2023_START or e_open_ts > TS_2024_END:
            raise RuntimeError(f"LOCK VIOLATION {s_key} {sym} {tf} open_ts={e_open_ts}")
        ex = _get_sim(j_e, sd, sl_p, rk, exit_mode, wob_key=wob_key)
        rec = {
            "sym": sym,
            "symbol": sym,
            "tf": tf,
            "micro_tf": tf,
            "pair": pair_lbl,
            "side": sd,
            "j": int(j_e),
            "entry_open_ts": e_open_ts,
            "entry_close_ts": int(tc[j_e]),
            "tier": int(tier),
            "tier_weight": 1.0,
            **ex,
        }
        if weight != 1.0:
            rec = _apply_tier_weight_mt4(rec, weight)
        trades[s_key].append(rec)

    # -----------------------------------------------------------------
    # 1. Single-Chart 3-Gear Family (5 strategies + 2 X-0 controls)
    # -----------------------------------------------------------------
    gear_all = ssl._scan_single_chart_gear(prep, bars, tf, sym, name, sec, tick, min_sig_idx=65)
    gear_to_pair = {1: (5, 10), 2: (10, 20), 3: (20, 35)}
    skipped_v1: List[Tuple[int, int, int]] = []
    skipped_v2: List[Tuple[int, int, int]] = []

    for sg in gear_all:
        rv = str(sg.get("river_state") or "")
        if rv == "counter_river_headwind":
            continue
        j_e = int(sg["entry_idx"])
        if j_e >= n - 1:
            continue
        rk = float(sg["risk"])
        if is_small and (rk / tick + 1e-9 < 14.0):
            continue
        sd = int(sg["side"])
        sl_p = float(sg["sl_p"])
        stop_dist = abs(float(sg["entry_p"]) - sl_p)
        atr_j = float(ch["atr_eff"][j_e])
        w25_ok = (atr_j > 0.0 and stop_dist <= 2.5 * atr_j)

        if j_e >= start_65:
            _emit("PG_Orig_XCH3", j_e, sd, sl_p, rk, f"Single:{tf}", "XCH3")
            _emit("Ctrl_PG_Orig_X0", j_e, sd, sl_p, rk, f"Single:{tf}", "X0")
            if w25_ok:
                tier_pg = int(r125.classify_tier_1to4(ch, j_e, sd)[0])
                _emit("PG_Tiered_W25", j_e, sd, sl_p, rk, f"G120_Tiered:{tf}", "XCH3", tier=tier_pg, weight=TIER_WEIGHTS[tier_pg])

        gear = int(sg.get("gear", 0))
        if rv == "inside_river_tangle" and gear in (1, 2) and w25_ok:
            if j_e >= start_65:
                _emit("PG_A2_StepBE_W25", j_e, sd, sl_p, rk, f"G10m_W25:{tf}", "StepBE")
                _emit("Ctrl_PG_A2_X0", j_e, sd, sl_p, rk, f"G10m_W25:{tf}", "X0")
            pf, ps = gear_to_pair[gear]
            pa = pa_v2[(pf, ps, sd)]
            f_v1 = bool(pa["char1_v1"][j_e] or pa["char1_v1"][j_e - 1])
            f_v2 = bool(pa["patch_a"][j_e] or pa["patch_a"][j_e - 1])
            if not f_v1:
                if j_e >= start_65:
                    _emit("PG_A2_Char1v1_R2", j_e, sd, sl_p, rk, f"G10m_C1v1R2:{tf}", "StepBE")
            else:
                skipped_v1.append((j_e, sd, gear))
            if not f_v2:
                if j_e >= start_65:
                    _emit("PG_A2_Char1v2_R2", j_e, sd, sl_p, rk, f"G10m_C1v2R2:{tf}", "StepBE")
            else:
                skipped_v2.append((j_e, sd, gear))

    for s_key, sk_ev, p_pref in (
        ("PG_A2_Char1v1_R2", skipped_v1, "G10m_C1v1R2"),
        ("PG_A2_Char1v2_R2", skipped_v2, "G10m_C1v2R2"),
    ):
        re_sigs = r139.scan_slow_s_reentry_candidates(
            prep, ch, bars, pa_v2, tf, sym, name, sec, tick, sk_ev, mode="R2_BufferResetBreak"
        )
        for rsg in re_sigs:
            jr = int(rsg["entry_idx"])
            if jr < start_65 or jr >= n - 1:
                continue
            rk_r = float(rsg["risk"])
            if is_small and (rk_r / tick + 1e-9 < 14.0):
                continue
            atr_r = float(ch["atr_eff"][jr])
            sl_r = float(rsg["sl_p"])
            if not (atr_r > 0.0 and abs(float(rsg["entry_p"]) - sl_r) <= 2.5 * atr_r):
                continue
            _emit(s_key, jr, int(rsg["side"]), sl_r, rk_r, f"{p_pref}:{tf}", "StepBE")

    # -----------------------------------------------------------------
    # 2. H-30 Pool 1 & Pool 3 Family (3 strategies + X-0 control)
    # -----------------------------------------------------------------
    for sd in (1, -1):
        for sg in r135.scan_pool_v2(ch, tick, sd, p_sub=5, p_in=10, p_anchor=20, p_spine=35, p_slow=50, p_outer=60, min_j=start_125):
            if str(sg.get("branch")) != "B3B" or not bool(sg.get("youth_strict")):
                continue
            rk = float(sg["risk"])
            cr_2t = float(cost_info["pure_2t_price"]) / max(rk, 1e-12)
            if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_2t > 0.18 + 1e-9:
                continue
            j_e = int(sg["j"])
            sl_p = float(sg["sl_p"])
            _emit("NR_P1_B3B_StepBE", j_e, sd, sl_p, rk, f"P1B3B:{tf}", "StepBE")
            _emit("Ctrl_NR_P1_X0", j_e, sd, sl_p, rk, f"P1B3B:{tf}", "X0")
            _emit("NR_P1_B3B_X1d", j_e, sd, sl_p, rk, f"P1B3BX1d:{tf}", "X1d", wob_key="nr_5_10_20")

        for sg in r135.scan_pool_v2(ch, tick, sd, p_sub=3, p_in=5, p_anchor=5, p_spine=10, p_slow=20, p_outer=35, min_j=start_125):
            rk = float(sg["risk"])
            cr_2t = float(cost_info["pure_2t_price"]) / max(rk, 1e-12)
            if float(sg["stop_ticks"]) + 1e-9 < 8.0:
                continue
            if is_small and cr_2t > 0.18 + 1e-9:
                continue
            _emit("NR_P3_Big_StepBE", int(sg["j"]), sd, float(sg["sl_p"]), rk, f"P3Big:{tf}", "StepBE")

    # -----------------------------------------------------------------
    # 3. D-68 Zero-Constant SubValley Family (2 strategies + X-0 control)
    # -----------------------------------------------------------------
    for sd in (1, -1):
        c1_510 = pa_v2[(5, 10, sd)]["char1_v1"]
        for sg in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=start_125):
            rk = float(sg["risk"])
            cr_2t = float(cost_info["pure_2t_price"]) / max(rk, 1e-12)
            if float(sg["stop_ticks"]) + 1e-9 < 8.0 or cr_2t > 0.18 + 1e-9:
                continue
            j_e = int(sg["j"])
            sl_p = float(sg["sl_p"])
            _emit("ZP_SubV_StepBE", j_e, sd, sl_p, rk, f"SubV:{tf}", "StepBE")
            _emit("Ctrl_ZP_SubV_X0", j_e, sd, sl_p, rk, f"SubV:{tf}", "X0")
            if j_e > 0 and not (bool(c1_510[j_e]) or bool(c1_510[j_e - 1])):
                _emit("ZP_SubV_Skip510", j_e, sd, sl_p, rk, f"SubVSkip510:{tf}", "StepBE")

    # -----------------------------------------------------------------
    # 4. U3_Wave_Tiered, S_B1_StepBE_W25, S_E2_2L3L, M_Fan_Onset, M_Chan_Turn
    # -----------------------------------------------------------------
    er15 = r116_p1.compute_er15(ch["c"])
    kser = r123.r118.kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
    kser["M"] = dict(ch["ma"])
    m6_memo: Dict[Tuple[int, int], bool] = {}

    def _get_m6(sd_v: int, jj: int) -> bool:
        if jj < 35 or jj >= n:
            return False
        mk = (sd_v, int(jj))
        val = m6_memo.get(mk)
        if val is None:
            val = bool(r123.r118.check_m6_d62(kser, jj, sd_v))
            m6_memo[mk] = val
        return val

    rand_pool: List[Tuple[int, int, float, float]] = []
    for sd in (1, -1):
        # U3_Wave_Tiered
        um = r125.compute_universal_masks(ch, sd)
        for j_u in (int(x) for x in (np.where(um["u3"][start_125 : n - 1])[0] + start_125)):
            sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_u, sd, tick, atr_floor=0.5)
            if is_small and st_ticks + 1e-9 < 14.0:
                continue
            tier_u, rv_u = r125.classify_tier_1to4(ch, j_u, sd)
            if rv_u == "counter_river_headwind":
                continue
            _emit("U3_Wave_Tiered", j_u, sd, sl_p, r_den, f"U3:{tf}", "XCH3", tier=tier_u, weight=TIER_WEIGHTS[tier_u])

        # S_B1_StepBE_W25 (with exact unrounded compute_h25_cluster_stop)
        scans_b1, masks_b1 = r118.build_unified_masks(ch, er15, sd, min_j=max(idx_2023, 38))
        u2_mask = masks_b1["e2_all"] | masks_b1["shallow"]
        for j_b in (int(x) for x in (np.where(u2_mask[start_125 : n - 1])[0] + start_125)):
            g = r121.gate_b0_b3("B1_FixOppK_MA35", j_b, sd, ch, scans_b1, masks_b1, _get_m6(sd, j_b), tick, is_small=is_small)
            if g is None:
                continue
            _fp, _w, sl_box, risk_b, stop_dist_b = g
            if is_small and (stop_dist_b / tick + 1e-9 < 14.0):
                continue
            atr_j = float(ch["atr_eff"][j_b])
            if not (atr_j > 0.0 and stop_dist_b <= 2.5 * atr_j):
                continue
            tier_b, rv_b = r125.classify_tier_1to4(ch, j_b, sd)
            if rv_b == "counter_river_headwind":
                continue
            _emit("S_B1_StepBE_W25", j_b, sd, sl_box, risk_b, f"S-B1_W25:{tf}", "StepBE")

        # Gated Random Pool (MA20>MA35, MA35 trending, with-trend candle, non-counter-river)
        m20_a, m35_a = ch["ma"][20], ch["ma"][35]
        m35_prev = r124._shift(m35_a, 1)
        g_pool_mask = (
            np.isfinite(ch["atr_eff"]) & (ch["atr_eff"] > 0.0)
            & np.isfinite(m20_a) & np.isfinite(m35_a) & np.isfinite(m35_prev)
            & ((sd * (m20_a - m35_a)) > 0.0)
            & ((sd * (m35_a - m35_prev)) > 0.0)
            & ((sd * (ch["c"] - ch["o"])) > 0.0)
        )
        for j_r in (int(x) for x in (np.where(g_pool_mask[start_65 : n - 1])[0] + start_65)):
            if r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                continue
            sl_r, rk_r, st_r = r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
            if is_small and st_r + 1e-9 < 14.0:
                continue
            rand_pool.append((j_r, sd, sl_r, rk_r))

    # M1_Fan_Onset & M2_Chan_Turn
    for sg_f in ssl._scan_m1_fan_onset_live(prep, bars, tf, sym, name, sec, tick, min_sig_idx=start_65):
        _emit("M_Fan_Onset", int(sg_f["entry_idx"]), int(sg_f["side"]), float(sg_f["sl_p"]), float(sg_f["risk"]), f"M1_Fan:{tf}", "XCH3")
    for sg_c in ssl._scan_m2_chan_turn_live(prep, bars, tf, sym, name, sec, tick, min_sig_idx=start_65):
        _emit("M_Chan_Turn", int(sg_c["entry_idx"]), int(sg_c["side"]), float(sg_c["sl_p"]), float(sg_c["risk"]), f"M2_Chan:{tf}", "XCH3")

    # S_E2_2L3L (15m ~ 1d as planned)
    if tf in ("15m", "30m", "60m", "240m", "1d"):
        for sg_e2 in ssl._scan_se2_2l3l_live(bars, tf, sym, name, sec, tick, min_sig_idx=start_65, prep=prep):
            rk_e2 = float(sg_e2["risk"])
            if is_small and (rk_e2 / tick + 1e-9 < 14.0):
                continue
            _emit("S_E2_2L3L", int(sg_e2["entry_idx"]), int(sg_e2["side"]), float(sg_e2["sl_p"]), rk_e2, f"E2:{tf}", "XCH3")

    # 20 seeded Gated Random simulations (~8% draw rate, causal K=1 sequential)
    rand_pool.sort(key=lambda x: (x[0], x[1]))
    rand_seeds: List[List[Dict[str, Any]]] = []
    seed_base = sum(ord(c) for c in f"{sym}_{tf}")
    for s_idx in range(20):
        rng = np.random.default_rng(147000 + seed_base * 100 + s_idx)
        cur_trades: List[Dict[str, Any]] = []
        busy_until = -1
        for j_r, sd, sl_r, rk_r in rand_pool:
            if j_r < busy_until:
                continue
            if rng.random() > 0.08:
                continue
            ex = _get_sim(j_r, sd, sl_r, rk_r, "XCH3")
            busy_until = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
            cur_trades.append({
                "sym": sym,
                "symbol": sym,
                "tf": tf,
                "micro_tf": tf,
                "pair": f"Rand:{tf}",
                "side": sd,
                "j": int(j_r),
                "entry_open_ts": int(bars[j_r]["time"]),
                "entry_close_ts": int(tc[j_r]),
                "tier_weight": 1.0,
                **ex,
            })
        rand_seeds.append(cur_trades)

    return {
        "sym": sym,
        "tf": tf,
        "bar_meta": bar_meta,
        "trades": dict(trades),
        "rand_seeds": rand_seeds,
    }


def evaluate_mt4_account(
    raw_trades: Sequence[Dict[str, Any]],
    t_start: int,
    t_end: int,
    data_start_ts: int,
    data_end_ts: int,
) -> Dict[str, Any]:
    """
    Evaluate D-65 standalone account with within-strategy K=1 per symbol,
    reporting Gross, Net_2t, Net_Harsh, peak notional leverage, and 1%/5% margin occupancy.
    """
    sub = sorted(
        [t for t in raw_trades if t_start <= int(t["entry_open_ts"]) <= t_end],
        key=lambda t: (
            int(t["entry_close_ts"]),
            -r123.TF_CLOSE_OFFSET.get(str(t.get("micro_tf") or ""), 0),
            str(t.get("sym") or ""),
            str(t.get("pair") or ""),
            int(t.get("side") or 0),
        ),
    )
    eff_start = max(t_start, data_start_ts)
    eff_end = min(t_end, data_end_ts)
    span_yrs = max(0.05, float(eff_end - eff_start) / (365.25 * 86400.0))
    if not sub:
        return {"n_trades": 0, "span_years": round(span_yrs, 2)}

    acc, _ = core.filter_risk_budget_portfolio(sub, scheme="A0_K1_1R", small_min_stop_ticks=0.0, skip_counter_river="none")
    n_t = len(acc)
    if n_t == 0:
        return {"n_trades": 0, "span_years": round(span_yrs, 2)}

    acc_sorted = sorted(acc, key=lambda x: (int(x["exit_close_ts"]), int(x["entry_close_ts"])))

    def _curve(r_key: str) -> Dict[str, Any]:
        cum_r = 0.0
        peak_r = 0.0
        max_dd_r = 0.0
        wins: List[float] = []
        losses: List[float] = []
        for t in acc_sorted:
            rv = float(t[r_key])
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
        ret_pct = cum_r * RISK_PCT * 100.0
        dd_pct = max_dd_r * RISK_PCT * 100.0
        ann_pct = ret_pct / span_yrs
        eq15_pct = ann_pct * (15.0 / dd_pct) if dd_pct > 0.1 else ann_pct
        avg_r = cum_r / n_t
        wr = len(wins) / n_t * 100.0
        avg_w = float(np.mean(wins)) if wins else 0.0
        avg_l = float(np.mean(losses)) if losses else 1.0
        payoff = avg_w / max(avg_l, 1e-6)
        pf = sum(wins) / max(sum(losses), 1e-6)
        return {
            "sum_r": round(cum_r, 2),
            "avg_r": round(avg_r, 4),
            "net_ret_pct": round(ret_pct, 2),
            "ann_ret_pct": round(ann_pct, 2),
            "max_dd_pct": round(dd_pct, 2),
            "eq15_ann_pct": round(eq15_pct, 2),
            "win_rate_pct": round(wr, 1),
            "payoff_ratio": round(payoff, 2),
            "profit_factor": round(pf, 2),
        }

    # Concurrency & notional leverage over open intervals (and un-breakeven count)
    ev_notional: List[Tuple[int, float, int]] = []
    ev_unbe: List[Tuple[int, int]] = []
    for t in acc_sorted:
        w = float(t.get("tier_weight", 1.0))
        sp = max(float(t["stop_pct"]), 1e-6)
        notional = (w * ONE_R_AMOUNT) / sp
        e_ts = int(t["entry_close_ts"])
        x_ts = int(t["exit_close_ts"])
        be_ts = int(t["breakeven_close_ts"]) if t.get("breakeven_close_ts") is not None else x_ts
        ev_notional.append((e_ts, notional, 1))
        ev_notional.append((x_ts, -notional, -1))
        ev_unbe.append((e_ts, 1))
        ev_unbe.append((be_ts, -1))

    ev_notional.sort(key=lambda z: (z[0], z[2]))
    cur_not = 0.0
    cur_pos = 0
    peak_not = 0.0
    peak_pos = 0
    for _ts, dn, dp in ev_notional:
        cur_not = max(0.0, cur_not + dn)
        cur_pos = max(0, cur_pos + dp)
        peak_not = max(peak_not, cur_not)
        peak_pos = max(peak_pos, cur_pos)

    ev_unbe.sort(key=lambda z: (z[0], z[1]))
    cur_ub = 0
    peak_ub = 0
    for _ts, du in ev_unbe:
        cur_ub = max(0, cur_ub + du)
        peak_ub = max(peak_ub, cur_ub)

    peak_lev = peak_not / INIT_EQUITY
    med_stop_ticks = float(np.median([float(t["stop_ticks"]) for t in acc_sorted]))
    med_cost_ratio = float(np.median([
        MT4_SPECS[str(t["sym"])]["cost_2t"] / max(float(t["risk_pts"]), 1e-12)
        for t in acc_sorted
    ]))

    return {
        "n_trades": n_t,
        "span_years": round(span_yrs, 2),
        "gross": _curve("gross_r"),
        "net2t": _curve("net_2t_r"),
        "net_harsh": _curve("net_harsh_r"),
        "med_stop_ticks": round(med_stop_ticks, 1),
        "med_cost_2t_pct": round(med_cost_ratio * 100.0, 1),
        "peak_open_pos": int(peak_pos),
        "peak_unbe_pos": int(peak_ub),
        "peak_notional_lev": round(peak_lev, 2),
        "margin_1pct_occ_pct": round(peak_lev * 1.0, 1),
        "margin_5pct_occ_pct": round(peak_lev * 5.0, 1),
    }


def _eval_pack(
    raw: Sequence[Dict[str, Any]],
    tf: str,
    univ_syms: Tuple[str, ...],
    bar_metas: Dict[Tuple[str, str], Dict[str, Any]],
) -> Dict[str, Any]:
    """Evaluate Full (2023~2024), H3 (2023~24H1), and C1 (2024H2) for a `(universe, tf)` slice."""
    starts = [bar_metas[(s, tf)]["first_in_win_ts"] for s in univ_syms if bar_metas[(s, tf)]["first_in_win_ts"] is not None]
    ends = [bar_metas[(s, tf)]["last_in_win_ts"] for s in univ_syms if bar_metas[(s, tf)]["last_in_win_ts"] is not None]
    d0 = min(starts) if starts else TS_2023_START
    d1 = max(ends) if ends else TS_2024_END

    full = evaluate_mt4_account(raw, TS_2023_START, TS_2024_END, d0, d1)
    h3 = evaluate_mt4_account(raw, TS_2023_START, TS_2024H2_START - 1, d0, min(d1, TS_2024H2_START - 1)) if d0 < TS_2024H2_START else {"n_trades": 0}
    c1 = evaluate_mt4_account(raw, TS_2024H2_START, TS_2024_END, max(d0, TS_2024H2_START), d1) if d1 >= TS_2024H2_START else {"n_trades": 0}
    return {"Full": full, "H3": h3, "C1": c1}


def _fmt_cell(blk: Dict[str, Any], *, short: bool = False) -> str:
    if not blk or blk.get("n_trades", 0) == 0:
        return "`0`"
    n2 = blk["net2t"]
    nh = blk["net_harsh"]
    if short:
        return f"`{blk['n_trades']}t · 2t {n2['sum_r']:+.1f}R ({n2['ann_ret_pct']:+.1f}%/y, PF {n2['profit_factor']:.2f}, DD {n2['max_dd_pct']:.1f}%)`"
    return (
        f"`{blk['n_trades']}t` / `{blk['span_years']:.2f}y` | "
        f"`{blk['gross']['sum_r']:+.1f}R` | "
        f"**`{n2['sum_r']:+.1f}R`** (`{n2['ann_ret_pct']:+.1f}%/y`) | "
        f"`{nh['sum_r']:+.1f}R` | "
        f"`{n2['max_dd_pct']:.1f}%` | "
        f"**`{n2['eq15_ann_pct']:+.1f}%`** | "
        f"`{n2['win_rate_pct']:.1f}% / {n2['payoff_ratio']:.2f}` | "
        f"`{n2['profit_factor']:.2f}` | "
        f"`{blk['med_stop_ticks']:.1f}t ({blk['med_cost_2t_pct']:.1f}%)` | "
        f"`{blk['peak_notional_lev']:.2f}x ({blk['margin_1pct_occ_pct']:.1f}% / {blk['margin_5pct_occ_pct']:.1f}%)`"
    )


def render_report(out_doc: Dict[str, Any]) -> str:
    sc = out_doc["self_checks"]
    bm = out_doc["bar_metas"]
    res = out_doc["eval_table"]
    rand = out_doc["rand_table"]

    lines: List[str] = [
        "# MT4-001 报告：MT4 外盘三品种（`XAUUSD / OILUSD / USDCNH`）`2023~2024` 原生单周期冻结策略跨市场首测",
        "",
        f"- **数据范围与硬件锁**：`{LOCK_START_STR} ~ {LOCK_END_STR}`（弹匣 `H3 + C1` · `MT4_H3_C1_Look_Count = 1` · `H1/H2/C2~C5` 硬锁封存 `Look_Count = 0` · 零 2025/2026 数据载入）",
        f"- **脚本 SHA256**：`{out_doc['script_sha256']}` ｜ **耗时**：`{out_doc['elapsed_sec']:.1f}s`",
        f"- **自检全过 (`PASS`)**：30 点因果截断差 `= {sc['truncation_diffs']}` / 多空镜像对称差 `= {sc['symmetry_diffs']}` / `StepBE >=14t` 奇偶误差 `= {sc['stepbe_14t_parity_diff']:.2e}` / `USDCNH` 5 位小数精确止损校验 `= {sc['usdcnh_exact_sl_verified']}`",
        "- **工程精度说明（不改历史原文件）**：历史文件 `s_curve_detector_v2_1_h25.py` 内 `compute_h25_cluster_stop` 硬编码了 `round(..., 2)`；本脚本在进程内将其绑定为不经 2 位截断的精确浮点版（公式 `box_ext - side * 0.10 * atr_eff` 不变），使 `S_B1_StepBE_W25` 与 `S_E2_2L3L` 正常适配 3~5 位小数外盘。",
        "- **`StepBE` 口径**：采用现行账本标准 `be_offset = max(0.15 * r_denom, 2.0 * tick)`。",
        "- **模拟账户口径（D-65）**：`1,000,000` 初始资金 · 单笔 `1R = 0.5% = 5,000` · 同策略同品种单周期并发 `K=1` · 三档成本（`Gross` / `Net_2t` 2有效Tick / `Net_Harsh` 严苛点差）。",
        "",
        "## 一、数据覆盖与有效 Tick 基准",
        "",
        "| 品种 | 有效 `1 Tick` | `2 Tick` / `Harsh` 成本 | `5m` 区间 (根数) | `15m` 区间 (根数) | `30m~1d` 区间 (`23~24`根数+暖机) |",
        "| :--- | ---: | :---: | :---: | :---: | :--- |",
    ]
    for sym in ("XAUUSD", "OILUSD", "USDCNH"):
        sp = MT4_SPECS[sym]
        m5 = bm[f"{sym}|5m"]
        m15 = bm[f"{sym}|15m"]
        m30 = bm[f"{sym}|30m"]
        m60 = bm[f"{sym}|60m"]
        m240 = bm[f"{sym}|240m"]
        m1d = bm[f"{sym}|1d"]
        lines.append(
            f"| `{sym}` ({sp['name']}) | `{sp['tick']}` | `{sp['cost_2t']} / {sp['cost_harsh']}` | "
            f"`{m5['first_in_win'][:10]}~{m5['last_in_win'][:10]}` (`{m5['n_in_win']}`) | "
            f"`{m15['first_in_win'][:10]}~{m15['last_in_win'][:10]}` (`{m15['n_in_win']}`) | "
            f"`2023-01~2024-12` (`30m:{m30['n_in_win']}, 60m:{m60['n_in_win']}, 240m:{m240['n_in_win']}, 1d:{m1d['n_in_win']}`) |"
        )

    # Section 2: XAUUSD + OILUSD Commodity Basket across every single timeframe
    lines.extend([
        "",
        "## 二、核心榜单：`XAUUSD + OILUSD` 商品外盘 · 分单周期逐一独立拆解（`Full 2023~2024`）",
        "",
        "> 每一周期表内所有策略共享完全相同的数据跨度与 `span_years`；`杠杆 / 1%~5%保证金` 为峰值名义杠杆倍数及按 `1:100` / `1:20` 折算的峰值保证金占用率。",
    ])

    for tf in TFS_ORDER:
        rc = rand.get(f"XAU_OIL|{tf}", {})
        lines.extend([
            "",
            f"### 2.{TFS_ORDER.index(tf) + 1} 单周期 `{tf}`（`XAUUSD + OILUSD`）",
            "",
            f"- **同门控随机基准（`Ctrl_Gated_Random_XCH3` · 20 seeds 中位数）**：`{rc.get('n_trades_med', 0)}t` · `2t SumR {rc.get('net2t_sum_med', 0.0):+.1f}R` (`AvgR {rc.get('net2t_avg_med', 0.0):+.4f}R`, `Ann {rc.get('net2t_ann_med', 0.0):+.1f}%/y`, `PF {rc.get('net2t_pf_med', 0.0):.2f}`)",
            "",
            "| 策略 | 笔数 / 跨度 | `Gross R` | **`Net_2t R (年化)`** | `Harsh R` | `DD%` | **`等15%DD`** | 胜率 / 盈亏比 | `PF` | 止损中位 (成本占比) | 峰值杠杆 (`1% / 5%` 保证金) | `H3 (23~24H1)` | `C1 (24H2)` |",
            "| :--- | :---: | ---: | :---: | ---: | ---: | ---: | :---: | ---: | :---: | :---: | :--- | :--- |",
        ])
        rows_tf = []
        for sname in STRAT_ORDER + CTRL_ORDER:
            blk = res.get(f"{sname}|XAU_OIL|{tf}")
            if not blk:
                continue
            f_blk = blk["Full"]
            sort_v = f_blk["net2t"]["sum_r"] if f_blk.get("n_trades", 0) > 0 else -9999.0
            rows_tf.append((sort_v, sname, blk))
        rows_tf.sort(key=lambda x: x[0], reverse=True)
        for _sv, sname, blk in rows_tf:
            f_blk = blk["Full"]
            if f_blk.get("n_trades", 0) == 0:
                lines.append(f"| `{sname}` | `0` | — | — | — | — | — | — | — | — | — | — | — |")
            else:
                lines.append(f"| `{sname}` | {_fmt_cell(f_blk)} | {_fmt_cell(blk['H3'], short=True)} | {_fmt_cell(blk['C1'], short=True)} |")

    # Section 3: Cross-Symbol Breakdown (XAUUSD vs OILUSD vs USDCNH) on primary TFs
    lines.extend([
        "",
        "## 三、分品种拆解对比：`XAUUSD` vs `OILUSD` vs `USDCNH`（`2023~2024`，扣 `2 有效 Tick`）",
    ])
    for tf in TFS_ORDER:
        lines.extend([
            "",
            f"### 3.{TFS_ORDER.index(tf) + 1} `{tf}` 分品种对比",
            "",
            "| 策略 | `All3` 三品种合并 | `XAUUSD` (黄金) | `OILUSD` (原油) | `USDCNH` (离岸人民币) |",
            "| :--- | :--- | :--- | :--- | :--- |",
        ])
        for sname in STRAT_ORDER:
            cells = []
            has_any = False
            for uk in ("All3", "XAUUSD", "OILUSD", "USDCNH"):
                b = (res.get(f"{sname}|{uk}|{tf}") or {}).get("Full", {"n_trades": 0})
                if b.get("n_trades", 0) > 0:
                    has_any = True
                cells.append(_fmt_cell(b, short=True))
            if has_any:
                lines.append(f"| `{sname}` | {' | '.join(cells)} |")

    # Section 4: Paired P4 H-31 & StepBE vs X-0 Summary
    lines.extend([
        "",
        "## 四、P1 ~ P4 预登记假设与关键对照核验",
        "",
        "### 4.1 离场对照组 (`StepBE / X-CH3` vs `X-0`) 与 `H-31` (`Char1 / R2 / X1d / Skip510`) 跨市场迁移 (`XAU_OIL`)",
        "",
        "| 周期 | 对照组对比 | 基线 (`2t SumR / DD / PF`) | 进化/对照版 (`2t SumR / DD / PF`) | 净 R 差 |",
        "| :---: | :--- | :--- | :--- | ---: |",
    ])
    pairs_p4 = [
        ("PG_A2: Char1v1_R2 vs Base", "PG_A2_StepBE_W25", "PG_A2_Char1v1_R2"),
        ("PG_A2: Char1v2_R2 vs Base", "PG_A2_StepBE_W25", "PG_A2_Char1v2_R2"),
        ("NR_P1: X1d vs StepBE", "NR_P1_B3B_StepBE", "NR_P1_B3B_X1d"),
        ("ZP_SubV: Skip510 vs StepBE", "ZP_SubV_StepBE", "ZP_SubV_Skip510"),
        ("PG_Orig: XCH3 vs X0", "Ctrl_PG_Orig_X0", "PG_Orig_XCH3"),
        ("PG_A2: StepBE vs X0", "Ctrl_PG_A2_X0", "PG_A2_StepBE_W25"),
        ("NR_P1: StepBE vs X0", "Ctrl_NR_P1_X0", "NR_P1_B3B_StepBE"),
        ("ZP_SubV: StepBE vs X0", "Ctrl_ZP_SubV_X0", "ZP_SubV_StepBE"),
    ]
    for tf in TFS_ORDER:
        for lbl, k_a, k_b in pairs_p4:
            ba = (res.get(f"{k_a}|XAU_OIL|{tf}") or {}).get("Full", {"n_trades": 0})
            bb = (res.get(f"{k_b}|XAU_OIL|{tf}") or {}).get("Full", {"n_trades": 0})
            if ba.get("n_trades", 0) == 0 or bb.get("n_trades", 0) == 0:
                continue
            da = ba["net2t"]
            db = bb["net2t"]
            diff_r = db["sum_r"] - da["sum_r"]
            lines.append(
                f"| `{tf}` | {lbl} | `{ba['n_trades']}t / {da['sum_r']:+.1f}R / {da['max_dd_pct']:.1f}% / PF {da['profit_factor']:.2f}` | "
                f"`{bb['n_trades']}t / {db['sum_r']:+.1f}R / {db['max_dd_pct']:.1f}% / PF {db['profit_factor']:.2f}` | **`{diff_r:+.1f}R`** |"
            )

    # Top leaderboard summary across all (Strategy, TF) on XAU_OIL & All3
    lines.extend([
        "",
        "### 4.2 全局汇总：`XAU_OIL` 全周期（`>=30 笔`）扣 `2 有效 Tick` Top 15 表现",
        "",
        "| 排名 | 策略 | 单周期 | 笔数 | `2t SumR` | `2t 年化` | `Harsh SumR` | `DD%` | **`等15%DD`** | `PF` | 同门控随机 `2t SumR` |",
        "| ---: | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ])
    top_rows = []
    for sname in STRAT_ORDER:
        for tf in TFS_ORDER:
            b = (res.get(f"{sname}|XAU_OIL|{tf}") or {}).get("Full", {"n_trades": 0})
            if b.get("n_trades", 0) >= 30:
                top_rows.append((b["net2t"]["eq15_ann_pct"], b["net2t"]["sum_r"], sname, tf, b))
    top_rows.sort(key=lambda x: (x[0], x[1]), reverse=True)
    for idx_r, (_eq, _sr, sname, tf, b) in enumerate(top_rows[:15], 1):
        n2 = b["net2t"]
        nh = b["net_harsh"]
        rc = rand.get(f"XAU_OIL|{tf}", {})
        lines.append(
            f"| `{idx_r}` | `{sname}` | `{tf}` | `{b['n_trades']}` | **`{n2['sum_r']:+.1f}R`** | `{n2['ann_ret_pct']:+.1f}%` | "
            f"`{nh['sum_r']:+.1f}R` | `{n2['max_dd_pct']:.1f}%` | **`{n2['eq15_ann_pct']:+.1f}%`** | `{n2['profit_factor']:.2f}` | "
            f"`{rc.get('net2t_sum_med', 0.0):+.1f}R` |"
        )
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    t0 = time.time()
    _patch_h25_exact()
    script_sha = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]

    sc = run_self_checks()
    print(f"[MT4-001] Self-checks PASS: {json.dumps(sc, ensure_ascii=False)}")

    tasks = [(sym, tf) for sym in ("XAUUSD", "OILUSD", "USDCNH") for tf in TFS_ORDER]
    with Pool(processes=min(8, os.cpu_count() or 4, len(tasks))) as pool:
        outs = pool.map(process_sym_tf_worker, tasks)

    bar_metas: Dict[Tuple[str, str], Dict[str, Any]] = {}
    raw_by_sym_tf: Dict[Tuple[str, str, str], List[Dict[str, Any]]] = defaultdict(list)
    rand_by_sym_tf: Dict[Tuple[str, str], List[List[Dict[str, Any]]]] = {}

    for o in outs:
        sym, tf = o["sym"], o["tf"]
        bar_metas[(sym, tf)] = o["bar_meta"]
        rand_by_sym_tf[(sym, tf)] = o["rand_seeds"]
        for s_key, lst in o["trades"].items():
            raw_by_sym_tf[(s_key, sym, tf)].extend(lst)

    universes: Dict[str, Tuple[str, ...]] = {
        "All3": ("XAUUSD", "OILUSD", "USDCNH"),
        "XAU_OIL": ("XAUUSD", "OILUSD"),
        "XAUUSD": ("XAUUSD",),
        "OILUSD": ("OILUSD",),
        "USDCNH": ("USDCNH",),
    }

    eval_table: Dict[str, Any] = {}
    for sname in STRAT_ORDER + CTRL_ORDER:
        for tf in TFS_ORDER:
            for uk, usyms in universes.items():
                combined: List[Dict[str, Any]] = []
                for sm in usyms:
                    combined.extend(raw_by_sym_tf.get((sname, sm, tf), []))
                eval_table[f"{sname}|{uk}|{tf}"] = _eval_pack(combined, tf, usyms, bar_metas)

    rand_table: Dict[str, Any] = {}
    for tf in TFS_ORDER:
        for uk, usyms in universes.items():
            starts = [bar_metas[(s, tf)]["first_in_win_ts"] for s in usyms if bar_metas[(s, tf)]["first_in_win_ts"] is not None]
            ends = [bar_metas[(s, tf)]["last_in_win_ts"] for s in usyms if bar_metas[(s, tf)]["last_in_win_ts"] is not None]
            d0 = min(starts) if starts else TS_2023_START
            d1 = max(ends) if ends else TS_2024_END
            ns, sums, avgs, anns, pfs = [], [], [], [], []
            for seed_i in range(20):
                comb_r: List[Dict[str, Any]] = []
                for sm in usyms:
                    r_list = rand_by_sym_tf.get((sm, tf), [])
                    if seed_i < len(r_list):
                        comb_r.extend(r_list[seed_i])
                ev = evaluate_mt4_account(comb_r, TS_2023_START, TS_2024_END, d0, d1)
                if ev.get("n_trades", 0) > 0:
                    ns.append(ev["n_trades"])
                    sums.append(ev["net2t"]["sum_r"])
                    avgs.append(ev["net2t"]["avg_r"])
                    anns.append(ev["net2t"]["ann_ret_pct"])
                    pfs.append(ev["net2t"]["profit_factor"])
            rand_table[f"{uk}|{tf}"] = {
                "n_trades_med": int(round(float(np.median(ns)))) if ns else 0,
                "net2t_sum_med": round(float(np.median(sums)), 2) if sums else 0.0,
                "net2t_avg_med": round(float(np.median(avgs)), 4) if avgs else 0.0,
                "net2t_ann_med": round(float(np.median(anns)), 2) if anns else 0.0,
                "net2t_pf_med": round(float(np.median(pfs)), 2) if pfs else 0.0,
            }

    elapsed = round(time.time() - t0, 1)
    out_doc = {
        "run": "MT4-001",
        "lock_start": LOCK_START_STR,
        "lock_end": LOCK_END_STR,
        "vaults_opened": ["H3", "C1"],
        "vaults_locked": ["H1", "H2", "C2", "C3", "C4", "C5"],
        "mt4_h3_c1_look_count": 1,
        "mt4_locked_look_count": 0,
        "script_sha256": script_sha,
        "elapsed_sec": elapsed,
        "self_checks": sc,
        "bar_metas": {f"{k[0]}|{k[1]}": v for k, v in bar_metas.items()},
        "eval_table": eval_table,
        "rand_table": rand_table,
    }
    (RUN_DIR / "results_mt4_001.json").write_text(json.dumps(out_doc, ensure_ascii=False, indent=2), encoding="utf-8")
    (RUN_DIR / "report.md").write_text(render_report(out_doc), encoding="utf-8")
    print(f"[MT4-001] Completed in {elapsed}s -> {RUN_DIR / 'report.md'}")


if __name__ == "__main__":
    main()
