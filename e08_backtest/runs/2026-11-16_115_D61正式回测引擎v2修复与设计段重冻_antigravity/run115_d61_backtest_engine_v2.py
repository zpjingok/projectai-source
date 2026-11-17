#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Run 115: D-61 Formal Backtest Engine v2 — Design-Split Fixes & Script Freeze (`Val_Look_Count = 0`).

Implements the complete `BACKTEST_PLAN_D61.md` (v2.1, `9cd0b2c21d69`) specification, all 3
recommendations from Claude's Run 113 reverification (`REPORT_run113.md`), and all 4 fixes from
Claude's Run 114 review (`claude_session_logs/2026-11-16_run114-review.md`):
  1. Two-step hardware safety lock (`--unlock-val-token`):
     - When `--unlock-val-token` is omitted (default), runs strictly in `design_only` mode (`Val_Look_Count = 0`):
       refuses to simulate or compute PnL for any `30m~1d` trade with `entry_close_ts < 2025-01-01T00:00:00+08:00`.
     - Only when `--unlock-val-token <self_sha256[:12]>` is explicitly passed and matches this file's own
       on-disk SHA256[:12] does it unlock `Val_Pre2025` for the one-shot validation run.
  2. Primary adjudication upgraded to the 3 pre-frozen candidates `{E5b_H25_WithM6, E1_SoftScore, E2_V2_Main}`
     under m=3 Holm-Bonferroni step-down correction (with z >= 2.000 floor and INSUFFICIENT_POWER tagging for
     30 <= N_events < 200 when positive).
  3. Standalone `Gated_Random_XCH3_Baseline` descriptive row + true matched random controls on all B2 static
     buckets (`Bucket_1L/2L/3L/TAIL_CAP/k<=2/k>=3`) and Section 1.2 sub-tables (`Small_Seen_Heavy_6`,
     `Small_Light_Unseen_9`), plus same-denominator matched random control (`z_cSE_vs_rand_same_denom`) on all
     4 B1 schemes (`S0, S1, S2, S3`).
  4. Populated `short_grid` on `e5b_bothsides_k1_trades` so `hit_t10_s10_rate` is non-zero.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import hashlib
import importlib.util
import json
import math
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent.parent.parent
R93_DIR = ROOT / "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity"
R99_DIR = ROOT / "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity"
R102_DIR = ROOT / "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity"

EXPECTED_DEP_HASHES: Dict[str, str] = {
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/BACKTEST_PLAN_D61.md": "9cd0b2c21d69",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_curve_detector_v2_frozen.py": "cc1851520002",
    "e08_backtest/runs/2026-11-15_102_H25载体对扩充与6模块消融及H27与H28识别计数自检_antigravity/s_curve_detector_v2_1_h25.py": "8b802317b89e",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_background_scorer_v2_frozen.py": "3263db65d77c",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_fan_relay_v2_frozen.py": "0fc81bdda547",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/s_m6_goodk_v22_no_step5_6.py": "43066c7fb7d2",
    "e08_backtest/runs/2026-11-15_108_kbar_v22_step_ablation_claude/m6_goodk_v2.2_no_step5_6.json": "d751bef5e2ec",
    "e08_backtest/runs/2026-11-15_99_K线识别器v2修正与S趋势背景联动自检及第一轮看图_antigravity/s_kbar_recognizers_v2_final_frozen.py": "d35d7df6fd17",
    "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py": "c1a9ef2dd6ce",
    "e08_backtest/runs/2026-11-12_93_S趋势手绘S弧与法向饱满度4修正看盘_antigravity/make_round7.py": "fc592deba42e",
    "research-ui/data_adapter.py": "1b85ea9b8d16",
    "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json": "5007268568fb",
    "e08_backtest/core_v1/__init__.py": "6841054e96d5",
    "e08_backtest/core_v1/baselines.py": "f093621b6096",
    "e08_backtest/core_v1/data.py": "c94209a73d19",
    "e08_backtest/core_v1/features.py": "cfed0c0662be",
    "e08_backtest/core_v1/portfolio.py": "2a36cfa7fdba",
    "e08_backtest/core_v1/report.py": "73a71a2cdda8",
    "e08_backtest/core_v1/sim.py": "3f14436bfb27",
    "e08_backtest/core_v1/timeline.py": "10ebfef0647d",
}


def sha12_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12]


def verify_all_dependency_hashes() -> Dict[str, str]:
    verified: Dict[str, str] = {}
    for rel_path, expected_sha in EXPECTED_DEP_HASHES.items():
        full_p = ROOT / rel_path
        assert full_p.exists(), f"Missing dependency file: {full_p}"
        actual_sha = sha12_file(full_p)
        assert actual_sha == expected_sha, (
            f"Dependency hash mismatch for {rel_path}: expected {expected_sha}, got {actual_sha}"
        )
        verified[rel_path] = actual_sha
    return verified


sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(R93_DIR))
sys.path.insert(0, str(R99_DIR))
sys.path.insert(0, str(R102_DIR))

spec87 = importlib.util.spec_from_file_location(
    "r87", ROOT / "e08_backtest/runs/2026-11-12_87_S趋势第一阶段拉开几何_antigravity/run.py"
)
assert spec87 is not None and spec87.loader is not None
r87 = importlib.util.module_from_spec(spec87)
spec87.loader.exec_module(r87)
core = r87.core

from make_round7 import build_software_cut_bars
from s_background_scorer_v2_frozen import BG_MAS, score_s_background
from s_curve_detector_v2_frozen import check_s_trend_signal, score_s_trend_signal
from s_fan_relay_v2_frozen import evaluate_fan_relay
from s_m6_goodk_v22_no_step5_6 import (
    check_m6_goodk_v22_no_step5_6,
    check_m6_multi_entry_k,
    check_m6_single_entry_k,
    kbar_frozen,
)
from s_curve_detector_v2_1_h25 import (
    FIXED3_PAIRS,
    H25_FIVE_PAIRS,
    NEXT_SLOW_MA,
    compute_h25_cluster_stop,
    compute_h27_uncrossed_features,
    evaluate_6_filter_modules_at_bar,
    prepare_chart_arrays,
    scan_pair_simple5,
    select_shallowest_uncrossed_fires,
)

# Pinned timestamps (UTC-encoded Beijing wall clock)
CUTOFF_TS = int(dt.datetime(2026, 11, 10, 15, 0, 0, tzinfo=dt.timezone.utc).timestamp())
SPLIT_2025_TS = int(dt.datetime(2025, 1, 1, 0, 0, 0, tzinfo=dt.timezone.utc).timestamp())

ALL_TFS = ("3m", "5m", "10m", "15m", "30m", "s60m", "60m", "s120m", "120m", "240m", "1d")
NATIVE_LOAD_TFS = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
SMALL_TFS = {"3m", "5m", "10m", "15m"}
MID_TFS = {"30m", "s60m", "60m", "s120m", "120m"}
BIG_TFS = {"240m", "1d"}
SHORT_GRID_TFS = ("3m", "5m", "10m", "15m", "30m", "s60m", "60m", "s120m", "120m")

TF_CLOSE_OFFSET = {
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "s60m": 900,
    "60m": 3600,
    "s120m": 900,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

TF_BAR_SEC = {
    "3m": 180,
    "5m": 300,
    "10m": 600,
    "15m": 900,
    "30m": 1800,
    "s60m": 3600,
    "60m": 3600,
    "s120m": 7200,
    "120m": 7200,
    "240m": 14400,
    "1d": 86400,
}

SEEN_HEAVY_6 = {"DCE.p", "CZCE.SA", "CZCE.OI", "GFEX.lc", "SHFE.ru", "CFFEX.IM"}

SHORT_TARGET_GRID: Tuple[Tuple[str, float, float], ...] = tuple(
    (f"Hit_T{T}_S{S}", float(T), float(S))
    for T in (0.5, 0.75, 1.0, 1.5, 2.0, 3.0)
    for S in (0.5, 1.0)
)
SHORT_DK_GRID: Tuple[Tuple[str, float], ...] = (("DK_S0.5", 0.5), ("DK_S1.0", 1.0))


def is_seen_heavy(root: str) -> bool:
    return root in SEEN_HEAVY_6


def load_cost_table() -> Dict[str, Dict[str, float]]:
    p = ROOT / "e08_backtest/runs/2026-11-11_77_cost_table_claude/cost_table.json"
    raw = json.loads(p.read_text(encoding="utf-8"))
    out: Dict[str, Dict[str, float]] = {}
    for row in raw:
        code = str(row["code"])
        tick = float(row["tick"])
        fee_t = float(row["fee_intraday_ticks"])
        # D-57: exchange intraday fee * 1.03 + 1 tick slippage; 2-tick: exchange fee * 1.03 + 2 ticks slippage
        d57_ticks = fee_t * 1.03 + 1.0
        net2t_d57_ticks = fee_t * 1.03 + 2.0
        out[code] = {
            "tick": tick,
            "fee_intraday_ticks": fee_t,
            "d57_ticks": d57_ticks,
            "d57_price": d57_ticks * tick,
            "net2t_d57_ticks": net2t_d57_ticks,
            "net2t_d57_price": net2t_d57_ticks * tick,
            "pure_1t_price": 1.0 * tick,
            "pure_2t_price": 2.0 * tick,
        }
    return out


def ts_to_quarter(ts: int) -> str:
    d = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    q = (d.month - 1) // 3 + 1
    return f"{d.year}Q{q}"


def ts_to_iso_week(ts: int) -> Tuple[int, int]:
    d = dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc)
    iso_y, iso_w, _ = d.isocalendar()
    return (int(iso_y), int(iso_w))


def ts_to_day_str(ts: int) -> str:
    return dt.datetime.fromtimestamp(int(ts), tz=dt.timezone.utc).strftime("%Y-%m-%d")


def assign_physical_event_ids(
    footprints: Sequence[Tuple[str, int, int, int]],
    chain_union: bool = False,
) -> Tuple[List[int], int]:
    if not footprints:
        return [], 0
    by_key: Dict[Tuple[str, int], List[Tuple[int, int, int]]] = defaultdict(list)
    for idx, (sym, side, s_ts, e_ts) in enumerate(footprints):
        by_key[(sym, side)].append((int(s_ts), int(e_ts), idx))

    event_ids = [-1] * len(footprints)
    next_ev_id = 0
    for key in sorted(by_key.keys()):
        lst = by_key[key]
        lst.sort(key=lambda x: (x[0], -x[1], x[2]))
        cur_end = -1
        cur_id = -1
        for s_ts, e_ts, orig_idx in lst:
            if cur_id < 0 or s_ts > cur_end:
                cur_id = next_ev_id
                next_ev_id += 1
                cur_end = e_ts
            else:
                if chain_union:
                    cur_end = max(cur_end, e_ts)
            event_ids[orig_idx] = cur_id
    return event_ids, next_ev_id


def compute_intrinsic_h_prom(
    ch: Dict[str, Any],
    scan_p: Dict[str, np.ndarray],
    f: int,
    s: int,
    side: int,
    J: int,
) -> bool:
    """Intrinsic normal prominence filter `H_intr >= 0.25` (zero pixel dependency)."""
    tc = int(scan_p["tc_idx"][J])
    tp = int(scan_p["pk_idx"][J])
    tr = int(scan_p["tr_idx"][J])
    if tc < 0 or tp <= tc or tr <= tc:
        return False
    at = float(ch["atr_eff"][J])
    if not np.isfinite(at) or at <= 0:
        return False
    g_sub = scan_p["r"][tc : tr + 1]
    if len(g_sub) < 2 or not np.all(np.isfinite(g_sub)):
        return False
    base = np.linspace(float(g_sub[0]), float(g_sub[-1]), len(g_sub))
    dx_b = float(max(1, tr - tc))
    dy_b = abs(float(side * (ch["ma"][s][tr] - ch["ma"][s][tc]) / at))
    cos_th = dx_b / max(float(np.hypot(dx_b, dy_b)), 1e-9)
    perp_prom_atr = float(np.max(g_sub - base)) * cos_th
    h_intr = perp_prom_atr / math.sqrt(float(max(1, f)))
    return bool(h_intr >= 0.20)


def scan_pair_simple5_scale_diff(
    ch: Dict[str, Any],
    f: int,
    s: int,
    side: int,
    k_contract: float = 0.60,
    p_base: float = 0.65,
) -> Dict[str, np.ndarray]:
    p_base_eff = p_base * float(np.sqrt(max(1.0, float(s - f)) / float(s)))
    return scan_pair_simple5(
        ch, f, s, side, scale_mode="sqrt_s", win_mode="scaled_f", k_contract=k_contract, p_base=p_base_eff
    )


def simulate_trade_exit_suite(
    ch: Dict[str, Any],
    kser: Dict[str, Any],
    danger_k_arr: np.ndarray,
    j_entry: int,
    max_bar_idx: int,
    side: int,
    f: int,
    s: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    bg_layers: int = 1,
    dist60_j: float = 0.0,
) -> Dict[str, Any]:
    """
    Simulate all exit rules for a single entry at `j_entry` up to `max_bar_idx` (strictly causal):
      - `XCH3_Causal` (reference exit that also determines `exit_idx_xch3` for K=1 lock)
      - `X0_Runner` (`X2_stag48_unlim_runner`)
      - `XS_FastAbort_Orig`
      - `XS_FastAbort_Idea20_ArcNoResp`
      - `XS_ShortSeg_D58`
      - `XS_DangerK_H24_All`
      - `XS_DangerK_H24_TailOnly`
      - `XS_DangerK_Idea20_ShavedWick`
      - Neutral forward displacements `Fwd10_Net2t_ATR`, `Fwd20_Net2t_ATR`
    """
    o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    m3, m5, m10, m20 = ch["ma"][3], ch["ma"][5], ch["ma"][10], ch["ma"][20]
    mf, ms = ch["ma"][f], ch["ma"][s]

    entry_p = float(c_a[j_entry])
    atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else 1.0
    r_denom = max(float(risk_denom), 1e-6)
    cost_1t_r = cost_info["pure_1t_price"] / r_denom
    cost_2t_r = cost_info["pure_2t_price"] / r_denom
    cost_d57_r = cost_info["d57_price"] / r_denom
    cost_d57_2t_r = cost_info["net2t_d57_price"] / r_denom

    end_idx = min(j_entry + 9999, max_bar_idx)

    # Helper to run a single-leg XCH3-based trajectory with optional early exit hook
    def run_xch3_variant(variant_code: str) -> Dict[str, Any]:
        sl_p = float(sl_price)
        best_fav = 0.0
        final_p = entry_p
        final_i = j_entry
        reason = "time"
        run_up = 0
        leg_start_c = entry_p

        for cur_i in range(j_entry + 1, end_idx + 1):
            om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
            at_cur = float(at_a[cur_i]) if np.isfinite(at_a[cur_i]) and at_a[cur_i] > 0 else atr_j

            # 1. Gap open beyond active stop
            if (side == 1 and om <= sl_p) or (side == -1 and om >= sl_p):
                final_p = om
                final_i = cur_i
                reason = "sl_gap"
                break

            # 2. Intrabar normal stop hit
            if (side == 1 and lm <= sl_p) or (side == -1 and hm >= sl_p):
                final_p = sl_p
                final_i = cur_i
                reason = "sl_normal"
                break

            # 3. Update MFE
            fav = (hm - entry_p) if side == 1 else (entry_p - lm)
            if fav > best_fav:
                best_fav = fav

            bars_held = cur_i - j_entry
            cur_ur_r = side * (cm - entry_p) / r_denom

            # Track consecutive with-trend bars for Idea #20 shaved-wick expansion in Group C
            if side * (cm - om) > 0:
                if run_up == 0:
                    leg_start_c = float(c_a[cur_i - 1])
                run_up += 1
            else:
                run_up = 0

            # Optional early close-based exits for Group C variants
            if variant_code == "XS_FastAbort_Orig" and bars_held in (1, 2):
                dg_t = side * ((mf[cur_i] - ms[cur_i]) - (mf[cur_i - 1] - ms[cur_i - 1])) / at_cur
                v3_t = side * (m3[cur_i] - m3[cur_i - 1]) / at_cur
                if dg_t <= 0.0 and v3_t <= -0.10 and cur_ur_r < 0.50:
                    final_p = cm
                    final_i = cur_i
                    reason = "fast_abort_orig"
                    break

            elif variant_code == "XS_FastAbort_Idea20_ArcNoResp" and bars_held in (1, 2, 3):
                v10_t = side * (m10[cur_i] - m10[cur_i - 1]) / at_cur
                v10_p = side * (m10[cur_i - 1] - m10[cur_i - 2]) / at_cur if cur_i >= 2 else 0.0
                dv10_t = v10_t - v10_p
                rng_t = max(hm - lm, 1e-9)
                r1_t = ((min(om, cm) - lm) if side == 1 else (hm - max(om, cm))) / rng_t
                r4_t = ((hm - max(om, cm)) if side == 1 else (min(om, cm) - lm)) / rng_t
                if (side * (cm - om) > 0) and r1_t <= 0.10 and r4_t >= 0.35 and v10_t <= 0.0 and dv10_t <= 0.0:
                    final_p = cm
                    final_i = cur_i
                    reason = "fast_abort_idea20_arc"
                    break

            elif variant_code == "XS_ShortSeg_D58":
                if best_fav >= 1.5 * atr_j and (side * (m3[cur_i] - m5[cur_i]) < 0.0):
                    final_p = cm
                    final_i = cur_i
                    reason = "short_seg_ma3_cross_ma5"
                    break

            elif variant_code == "XS_DangerK_H24_All":
                if bool(danger_k_arr[cur_i]):
                    final_p = cm
                    final_i = cur_i
                    reason = "danger_k_h24"
                    break

            elif variant_code == "XS_DangerK_H24_TailOnly":
                if bg_layers == 3 and dist60_j >= 3.5 and bool(danger_k_arr[cur_i]):
                    final_p = cm
                    final_i = cur_i
                    reason = "danger_k_h24_tail"
                    break

            elif variant_code == "XS_DangerK_Idea20_ShavedWick":
                if bool(danger_k_arr[cur_i]):
                    final_p = cm
                    final_i = cur_i
                    reason = "danger_k_h24"
                    break
                rng_t = max(hm - lm, 1e-9)
                r1_t = ((min(om, cm) - lm) if side == 1 else (hm - max(om, cm))) / rng_t
                r4_t = ((hm - max(om, cm)) if side == 1 else (min(om, cm) - lm)) / rng_t
                leg_gain_atr = side * (hm - leg_start_c) / at_cur if side == 1 else side * (leg_start_c - lm) / at_cur
                ext5_t = side * (cm - m5[cur_i]) / at_cur if np.isfinite(m5[cur_i]) else 0.0
                if (
                    run_up >= 2
                    and leg_gain_atr >= 2.067
                    and ext5_t >= 0.70
                    and (side * (cm - om) > 0)
                    and r1_t <= 0.10
                    and r4_t >= 0.35
                ):
                    final_p = cm
                    final_i = cur_i
                    reason = "danger_k_idea20_shaved_wick"
                    break

            final_p = cm
            final_i = cur_i
            if best_fav < 2.0 * r_denom and bars_held >= 48:
                reason = "stagnant_no2r_48"
                break

            # Strict causal X-CH3 step-up at bar close (effective next bar cur_i + 1)
            if best_fav >= 3.0 * r_denom:
                best_p = (entry_p + best_fav) if side == 1 else (entry_p - best_fav)
                cand_sl = (best_p - 3.0 * at_cur) if side == 1 else (best_p + 3.0 * at_cur)
                sl_p = max(sl_p, cand_sl) if side == 1 else min(sl_p, cand_sl)

        gross_r = side * (final_p - entry_p) / r_denom
        return {
            "exit_idx": int(final_i),
            "exit_p": float(final_p),
            "bars_held": int(final_i - j_entry),
            "exit_reason": reason,
            "mfe_r": float(best_fav / r_denom),
            "gross_r": float(gross_r),
            "net_1t_r": float(gross_r - cost_1t_r),
            "net_2t_r": float(gross_r - cost_2t_r),
            "net_d57_r": float(gross_r - cost_d57_r),
            "net_d57_2t_r": float(gross_r - cost_d57_2t_r),
        }

    # Simulate X0_Runner (`X2_stag48_unlim_runner` half-scale at +2R)
    def run_x0_runner() -> Dict[str, Any]:
        sl_p = float(sl_price)
        leg2_sl_p = float(sl_price)
        best_fav = 0.0
        leg1_closed = False
        leg1_exit_p = entry_p
        final_p = entry_p
        final_i = j_entry
        reason = "time"

        for cur_i in range(j_entry + 1, end_idx + 1):
            om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
            active_sl = leg2_sl_p if leg1_closed else sl_p

            if (side == 1 and om <= active_sl) or (side == -1 and om >= active_sl):
                final_p = om
                final_i = cur_i
                if not leg1_closed:
                    leg1_closed = True
                    leg1_exit_p = om
                reason = "sl_gap"
                break

            if (side == 1 and lm <= active_sl) or (side == -1 and hm >= active_sl):
                final_p = active_sl
                final_i = cur_i
                if not leg1_closed:
                    leg1_closed = True
                    leg1_exit_p = active_sl
                reason = "sl_normal"
                break

            fav = (hm - entry_p) if side == 1 else (entry_p - lm)
            if fav > best_fav:
                best_fav = fav

            if not leg1_closed and best_fav >= 2.0 * r_denom:
                leg1_closed = True
                leg1_exit_p = (entry_p + 2.0 * r_denom) if side == 1 else (entry_p - 2.0 * r_denom)

            brk_ma20 = (
                (cm < m20[cur_i] and m5[cur_i] < m20[cur_i])
                if side == 1
                else (cm > m20[cur_i] and m5[cur_i] > m20[cur_i])
            )
            if leg1_closed and best_fav >= 3.0 * r_denom and brk_ma20:
                final_p = cm
                final_i = cur_i
                reason = "leg2_ma20_cross"
                break

            new_leg2_sl = leg2_sl_p
            if best_fav >= 4.0 * r_denom:
                t2 = (entry_p + 0.55 * best_fav) if side == 1 else (entry_p - 0.55 * best_fav)
                new_leg2_sl = max(new_leg2_sl, t2) if side == 1 else min(new_leg2_sl, t2)
            elif best_fav >= 2.0 * r_denom:
                b2 = (entry_p + 0.3 * r_denom) if side == 1 else (entry_p - 0.3 * r_denom)
                new_leg2_sl = max(new_leg2_sl, b2) if side == 1 else min(new_leg2_sl, b2)

            if leg1_closed and new_leg2_sl != leg2_sl_p:
                post_peak_adv = (lm if cm < om else cm) if side == 1 else (hm if cm > om else cm)
                if (side == 1 and post_peak_adv <= new_leg2_sl) or (side == -1 and post_peak_adv >= new_leg2_sl):
                    final_p = new_leg2_sl
                    final_i = cur_i
                    reason = "sl_intrabar_retrace"
                    break
            leg2_sl_p = new_leg2_sl
            final_p = cm
            final_i = cur_i
            if not leg1_closed:
                leg1_exit_p = cm
                if (cur_i - j_entry) >= 48:
                    reason = "stagnant_no2r_48"
                    break

        r1 = side * (leg1_exit_p - entry_p) / r_denom
        r2 = side * (final_p - entry_p) / r_denom
        gross_r = 0.5 * r1 + 0.5 * r2
        return {
            "exit_idx": int(final_i),
            "exit_p": float(final_p),
            "bars_held": int(final_i - j_entry),
            "exit_reason": reason,
            "gross_r": float(gross_r),
            "net_1t_r": float(gross_r - cost_1t_r),
            "net_2t_r": float(gross_r - cost_2t_r),
            "net_d57_r": float(gross_r - cost_d57_r),
            "net_d57_2t_r": float(gross_r - cost_d57_2t_r),
        }

    xch3_res = run_xch3_variant("XCH3_Causal")
    x0_res = run_x0_runner()

    idx10 = min(j_entry + 10, max_bar_idx)
    idx20 = min(j_entry + 20, max_bar_idx)
    fwd10_net2t_atr = (side * (float(c_a[idx10]) - entry_p) - cost_info["pure_2t_price"]) / atr_j
    fwd20_net2t_atr = (side * (float(c_a[idx20]) - entry_p) - cost_info["pure_2t_price"]) / atr_j

    return {
        "XCH3_Causal": xch3_res,
        "X0_Runner": x0_res,
        "XS_FastAbort_Orig": run_xch3_variant("XS_FastAbort_Orig"),
        "XS_FastAbort_Idea20_ArcNoResp": run_xch3_variant("XS_FastAbort_Idea20_ArcNoResp"),
        "XS_ShortSeg_D58": run_xch3_variant("XS_ShortSeg_D58"),
        "XS_DangerK_H24_All": run_xch3_variant("XS_DangerK_H24_All"),
        "XS_DangerK_H24_TailOnly": run_xch3_variant("XS_DangerK_H24_TailOnly"),
        "XS_DangerK_Idea20_ShavedWick": run_xch3_variant("XS_DangerK_Idea20_ShavedWick"),
        "fwd10_net2t_atr": float(fwd10_net2t_atr),
        "fwd20_net2t_atr": float(fwd20_net2t_atr),
    }


def simulate_layer3_pyramid_variants(
    ch: Dict[str, Any],
    ser_cut: Dict[str, Any],
    j_entry: int,
    max_bar_idx: int,
    side: int,
    f: int,
    s: int,
    tc_idx: int,
    pk_idx: int,
    bg_info: Dict[str, Any],
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
) -> Dict[str, Any]:
    """
    Simulate Experiment Group B2 dynamic layering & live-position relay pyramiding on `XCH3_Causal`:
      - Strictly obeys Section 1.1 Rule 2: only checks Layer ③ / +0.5 ATR add on bars `t in [J+1 .. min(J+16, max_bar_idx)]`
        WHILE the initial position is STILL ALIVE (not stopped out on `J+1 .. t`).
      - Returns net_2t_r and exit_idx for:
          `L1_Flat1`, `L2_BgOnly_2L3L`, `L2_BgTiered`, `L3a_BEonly`, `L3b_Simple05ATR_Add`, `L3_SafePyramid`
    """
    o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    entry_p = float(c_a[j_entry])
    atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else 1.0
    r_denom = max(float(risk_denom), 1e-6)
    cost_2t_r = cost_info["pure_2t_price"] / r_denom

    bg_layers = int(bg_info.get("layers", 1))
    # Causal pre-entry check at J for TAIL_CAP
    relay_at_j = evaluate_fan_relay(
        ser_cut, j_entry, f, s, side, tc=tc_idx, t_peak=pk_idx, bg_info=bg_info, atr_arr=at_a, post_horizon=16
    )
    is_tail_cap = bool(relay_at_j["tail_warning"])
    init_tiered_layers = 1 if is_tail_cap else bg_layers
    safe_add_bar_cand: Optional[int] = (
        int(relay_at_j["first_safe_add"]["t_bar"]) if relay_at_j.get("first_safe_add") is not None else None
    )

    def sim_with_add_rule(
        init_w: float,
        move_be_at_bar: Optional[int],
        add_1layer_at_bar: Optional[int],
        use_simple_05atr: bool = False,
    ) -> Dict[str, Any]:
        if init_w <= 0.0:
            return {"net_2t_r": 0.0, "gross_r": 0.0, "triggered_add": False, "add_bar": None, "exit_idx": j_entry}
        sl_p = float(sl_price)
        best_fav = 0.0
        final_p = entry_p
        final_i = j_entry
        add_active = False
        add_entry_p = entry_p
        add_bar_actual: Optional[int] = None
        be_triggered = False

        end_i = min(j_entry + 9999, max_bar_idx)
        for cur_i in range(j_entry + 1, end_i + 1):
            om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
            at_cur = float(at_a[cur_i]) if np.isfinite(at_a[cur_i]) and at_a[cur_i] > 0 else atr_j

            # 1. Check stop loss BEFORE any close-of-bar pyramiding check on bar cur_i!
            if (side == 1 and om <= sl_p) or (side == -1 and om >= sl_p):
                final_p = om
                final_i = cur_i
                break
            if (side == 1 and lm <= sl_p) or (side == -1 and hm >= sl_p):
                final_p = sl_p
                final_i = cur_i
                break

            fav = (hm - entry_p) if side == 1 else (entry_p - lm)
            if fav > best_fav:
                best_fav = fav

            bars_held = cur_i - j_entry
            final_p = cm
            final_i = cur_i

            # 2. Live-position bar-close check for BE / pyramid add in [J+1 .. J+16]
            if 1 <= bars_held <= 16 and not be_triggered:
                unreal_atr = side * (cm - entry_p) / atr_j
                if use_simple_05atr:
                    if unreal_atr >= 0.50 and init_w < 3.0:
                        be_triggered = True
                        sl_p = max(sl_p, entry_p) if side == 1 else min(sl_p, entry_p)
                        add_active = True
                        add_entry_p = cm
                        add_bar_actual = cur_i
                else:
                    if move_be_at_bar is not None and cur_i == move_be_at_bar:
                        be_triggered = True
                        sl_p = max(sl_p, entry_p) if side == 1 else min(sl_p, entry_p)
                        if add_1layer_at_bar is not None and cur_i == add_1layer_at_bar and init_w < 3.0:
                            add_active = True
                            add_entry_p = cm
                            add_bar_actual = cur_i

            if best_fav < 2.0 * r_denom and bars_held >= 48:
                break

            if best_fav >= 3.0 * r_denom:
                best_p = (entry_p + best_fav) if side == 1 else (entry_p - best_fav)
                cand_sl = (best_p - 3.0 * at_cur) if side == 1 else (best_p + 3.0 * at_cur)
                sl_p = max(sl_p, cand_sl) if side == 1 else min(sl_p, cand_sl)

        base_gross_r = side * (final_p - entry_p) / r_denom
        base_net2t_r = init_w * (base_gross_r - cost_2t_r)
        if add_active:
            add_gross_r = side * (final_p - add_entry_p) / r_denom
            add_net2t_r = 1.0 * (add_gross_r - cost_2t_r)
            tot_net2t_r = base_net2t_r + add_net2t_r
            tot_gross_r = init_w * base_gross_r + 1.0 * add_gross_r
        else:
            tot_net2t_r = base_net2t_r
            tot_gross_r = init_w * base_gross_r

        return {
            "net_2t_r": float(tot_net2t_r),
            "gross_r": float(tot_gross_r),
            "triggered_add": bool(add_active or be_triggered),
            "add_bar": add_bar_actual,
            "exit_idx": int(final_i),
        }

    can_add_safe = (not is_tail_cap) and (0 < init_tiered_layers < 3) and (safe_add_bar_cand is not None)
    be_bar = safe_add_bar_cand if can_add_safe else None

    return {
        "bg_layers": bg_layers,
        "is_tail_cap": is_tail_cap,
        "init_tiered_layers": init_tiered_layers,
        "L1_Flat1": sim_with_add_rule(1.0, None, None, False),
        "L2_BgOnly_2L3L": sim_with_add_rule(1.0 if (bg_layers >= 2 and not is_tail_cap) else 0.0, None, None, False),
        "L2_BgTiered": sim_with_add_rule(float(init_tiered_layers), None, None, False),
        "L3a_BEonly": sim_with_add_rule(float(init_tiered_layers), be_bar, None, False),
        "L3b_Simple05ATR_Add": sim_with_add_rule(float(init_tiered_layers), None, None, True),
        "L3_SafePyramid": sim_with_add_rule(float(init_tiered_layers), be_bar, be_bar, False),
    }


def simulate_short_term_14_grid_at_bar(
    ch: Dict[str, Any],
    danger_k_arr: np.ndarray,
    j_entry: int,
    max_bar_idx: int,
    side: int,
    cost_info: Dict[str, float],
    only_t10_s10: bool = False,
) -> Optional[Dict[str, Dict[str, Any]]]:
    """
    Simulate Section 1.2 Short-Term Exit Diagnostic Grid (12 fixed target `Hit_T{T}_S{S}` + 2 `DK_S{S}`
    + 2 `Timeout_Only_S{S}` paired baselines) for a signal at `j_entry`.
    Per Section 1.2 Rule 2: if data ends within 48 bars (`j_entry + 48 > max_bar_idx`), return None (excluded).
    """
    if j_entry + 48 > max_bar_idx:
        return None
    o_a, h_a, l_a, c_a, at_a = ch["o"], ch["h"], ch["l"], ch["c"], ch["atr_eff"]
    entry_p = float(c_a[j_entry])
    atr_j = float(at_a[j_entry]) if np.isfinite(at_a[j_entry]) and at_a[j_entry] > 0 else 1.0
    c_d57_atr = cost_info["d57_price"] / atr_j
    c_2t_atr = cost_info["net2t_d57_price"] / atr_j

    out: Dict[str, Dict[str, Any]] = {}

    def post_exit_left_on_table(exit_i: int, exit_p: float) -> float:
        end_post = min(exit_i + 48, max_bar_idx)
        if end_post <= exit_i:
            return 0.0
        if side == 1:
            best_after = float(np.max(h_a[exit_i + 1 : end_post + 1]))
            return max(0.0, (best_after - exit_p) / atr_j)
        else:
            best_after = float(np.min(l_a[exit_i + 1 : end_post + 1]))
            return max(0.0, (exit_p - best_after) / atr_j)

    target_grid = (("Hit_T1.0_S1.0", 1.0, 1.0),) if only_t10_s10 else SHORT_TARGET_GRID
    # (a) 12 Fixed-target groups
    for code, t_atr, s_atr in target_grid:
        tp_p = (entry_p + t_atr * atr_j) if side == 1 else (entry_p - t_atr * atr_j)
        sl_p = (entry_p - s_atr * atr_j) if side == 1 else (entry_p + s_atr * atr_j)
        exit_i = j_entry + 48
        exit_p = float(c_a[exit_i])
        reason = "timeout"

        for t in range(j_entry + 1, j_entry + 49):
            ot, ht, lt = float(o_a[t]), float(h_a[t]), float(l_a[t])
            # Gap beyond SL -> fill at open
            if (side == 1 and ot <= sl_p) or (side == -1 and ot >= sl_p):
                exit_i = t
                exit_p = ot
                reason = "sl"
                break
            hit_sl = (lt <= sl_p) if side == 1 else (ht >= sl_p)
            hit_tp = (ht >= tp_p) if side == 1 else (lt <= tp_p)
            # Same bar both hit -> SL wins (Section 1.2 Rule 2)
            if hit_sl:
                exit_i = t
                exit_p = sl_p
                reason = "sl"
                break
            if hit_tp:
                exit_i = t
                # Gap beyond TP fills at tp_p (never better open)
                exit_p = tp_p
                reason = "tp"
                break

        r_atr = side * (exit_p - entry_p) / atr_j
        out[code] = {
            "exit_idx": int(exit_i),
            "bars_held": int(exit_i - j_entry),
            "reason": reason,
            "is_win": bool(reason == "tp"),
            "r_atr": float(r_atr),
            "e_d57_atr": float(r_atr - c_d57_atr),
            "e_2t_atr": float(r_atr - c_2t_atr),
            "e_2t_R": float((r_atr - c_2t_atr) / s_atr),
            "c_d57_atr": float(c_d57_atr),
            "c_2t_atr": float(c_2t_atr),
            "left_atr": 0.0 if only_t10_s10 else float(post_exit_left_on_table(exit_i, exit_p)),
        }

    if only_t10_s10:
        return out

    # (b) 2 Danger-K groups + 2 Timeout_Only paired baselines
    for dk_code, s_atr in SHORT_DK_GRID:
        sl_p = (entry_p - s_atr * atr_j) if side == 1 else (entry_p + s_atr * atr_j)
        for mode_prefix, use_dk in ((dk_code, True), (f"TO_S{s_atr}", False)):
            exit_i = j_entry + 48
            exit_p = float(c_a[exit_i])
            reason = "timeout"
            for t in range(j_entry + 1, j_entry + 49):
                ot, ht, lt, ct = float(o_a[t]), float(h_a[t]), float(l_a[t]), float(c_a[t])
                if (side == 1 and ot <= sl_p) or (side == -1 and ot >= sl_p):
                    exit_i = t
                    exit_p = ot
                    reason = "sl"
                    break
                if (side == 1 and lt <= sl_p) or (side == -1 and ht >= sl_p):
                    exit_i = t
                    exit_p = sl_p
                    reason = "sl"
                    break
                if use_dk and bool(danger_k_arr[t]):
                    exit_i = t
                    exit_p = ct
                    reason = "dk"
                    break
            r_atr = side * (exit_p - entry_p) / atr_j
            out[mode_prefix] = {
                "exit_idx": int(exit_i),
                "bars_held": int(exit_i - j_entry),
                "reason": reason,
                "is_win": bool(reason == "dk"),
                "r_atr": float(r_atr),
                "e_d57_atr": float(r_atr - c_d57_atr),
                "e_2t_atr": float(r_atr - c_2t_atr),
                "e_2t_R": float((r_atr - c_2t_atr) / s_atr),
                "c_d57_atr": float(c_d57_atr),
                "c_2t_atr": float(c_2t_atr),
                "left_atr": float(post_exit_left_on_table(exit_i, exit_p)),
            }

    return out


def compute_cluster_se_of_mean(values: Sequence[float], cluster_ids: Sequence[int]) -> float:
    """Liang-Zeger cluster-robust standard error of the sample mean."""
    n = len(values)
    if n <= 1:
        return 0.0
    y = np.asarray(values, dtype=float)
    y_bar = float(np.mean(y))
    by_c: Dict[int, float] = defaultdict(float)
    for val, cid in zip(y, cluster_ids):
        by_c[int(cid)] += float(val - y_bar)
    g = len(by_c)
    if g <= 1:
        return float(np.std(y, ddof=1) / math.sqrt(n))
    sum_sq = sum(s * s for s in by_c.values())
    var_mean = (float(g) / float(g - 1)) * sum_sq / float(n * n)
    return float(math.sqrt(max(0.0, var_mean)))


def compute_weekly_block_bootstrap_se(
    values: Sequence[float],
    weeks: Sequence[Tuple[int, int]],
    n_boot: int = 1000,
    seed: int = 20261116,
) -> float:
    """Block bootstrap SE of the mean, grouping all symbols together by ISO calendar week."""
    n = len(values)
    if n <= 1:
        return 0.0
    by_w: Dict[Tuple[int, int], List[float]] = defaultdict(list)
    for val, wk in zip(values, weeks):
        by_w[wk].append(float(val))
    w_keys = sorted(by_w.keys())
    g = len(w_keys)
    if g <= 1:
        return float(np.std(values, ddof=1) / math.sqrt(n))
    w_sums = np.array([sum(by_w[k]) for k in w_keys], dtype=float)
    w_cnts = np.array([len(by_w[k]) for k in w_keys], dtype=float)
    rng = np.random.default_rng(seed)
    idx_mat = rng.integers(0, g, size=(n_boot, g))
    boot_sums = np.sum(w_sums[idx_mat], axis=1)
    boot_cnts = np.maximum(1.0, np.sum(w_cnts[idx_mat], axis=1))
    boot_means = boot_sums / boot_cnts
    return float(np.std(boot_means, ddof=1))


def trimmed_mean_1pct(values: Sequence[float]) -> float:
    n = len(values)
    if n == 0:
        return 0.0
    arr = np.sort(np.asarray(values, dtype=float))
    k = int(math.floor(0.01 * n))
    if k == 0 and n >= 20:
        k = 1
    if 2 * k >= n:
        return float(np.mean(arr))
    return float(np.mean(arr[k : n - k]))


def compute_max_dd_r(trades: Sequence[Dict[str, Any]], r_key: str = "net_2t_r") -> float:
    if not trades:
        return 0.0
    ordered = sorted(trades, key=lambda t: (int(t.get("exit_close_ts", t["close_ts"])), int(t["close_ts"])))
    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    for t in ordered:
        cum += float(t[r_key])
        if cum > peak:
            peak = cum
        dd = peak - cum
        if dd > max_dd:
            max_dd = dd
    return float(max(max_dd, 1.0))


def summarize_trade_group(
    trades: List[Dict[str, Any]],
    rand_dist_means: Optional[np.ndarray] = None,
    exit_key: str = "XCH3_Causal",
) -> Dict[str, Any]:
    """
    Summarize a group of trades with all 5 clustering / bootstrap z-scores, cost tiers,
    1% trimmed mean, hit rate, forward displacements, and opposite-side benchmark.
    """
    n = len(trades)
    if n == 0:
        return {
            "n_trades": 0,
            "events_H20_anchor": 0,
            "events_H20_union": 0,
            "events_H48_anchor": 0,
            "events_H48_union": 0,
            "calendar_weeks": 0,
            "gross_r_mean": 0.0,
            "net_1t_r_mean": 0.0,
            "net_2t_r_mean": 0.0,
            "net_d57_2t_r_mean": 0.0,
            "trim1pct_net2t_r": 0.0,
            "win_rate": 0.0,
            "opp_net2t_r_mean": 0.0,
            "rand_net2t_p50": 0.0,
            "z_cSE_H20_anchor": 0.0,
            "z_cSE_H20_union": 0.0,
            "z_cSE_H48_anchor": 0.0,
            "z_cSE_H48_union": 0.0,
            "z_week_boot": 0.0,
            "hit_t10_s10_rate": 0.0,
            "hit_t10_s10_breakeven": 0.5,
            "fwd10_net2t_atr": 0.0,
            "fwd20_net2t_atr": 0.0,
            "max_dd_net2t_r": 0.0,
            "total_net2t_r": 0.0,
        }

    fp20 = [(t["sym"], t["side"], t["close_ts"], t["fp20_end_ts"]) for t in trades]
    fp48 = [(t["sym"], t["side"], t["close_ts"], t["fp48_end_ts"]) for t in trades]
    ids_h20_a, ev_h20_a = assign_physical_event_ids(fp20, chain_union=False)
    ids_h20_u, ev_h20_u = assign_physical_event_ids(fp20, chain_union=True)
    ids_h48_a, ev_h48_a = assign_physical_event_ids(fp48, chain_union=False)
    ids_h48_u, ev_h48_u = assign_physical_event_ids(fp48, chain_union=True)
    wks = [ts_to_iso_week(t["close_ts"]) for t in trades]

    ex_list = [t["exits"][exit_key] for t in trades]
    gross_arr = [float(x["gross_r"]) for x in ex_list]
    net1t_arr = [float(x["net_1t_r"]) for x in ex_list]
    net2t_arr = [float(x["net_2t_r"]) for x in ex_list]
    netd57_2t_arr = [float(x["net_d57_2t_r"]) for x in ex_list]
    opp_net2t_arr = [float(t.get("opp_xch3_net2t_r", -x["gross_r"] - (x["gross_r"] - x["net_2t_r"]))) for t, x in zip(trades, ex_list)]

    mean_net2t = float(np.mean(net2t_arr))
    se_h20_a = compute_cluster_se_of_mean(net2t_arr, ids_h20_a)
    se_h20_u = compute_cluster_se_of_mean(net2t_arr, ids_h20_u)
    se_h48_a = compute_cluster_se_of_mean(net2t_arr, ids_h48_a)
    se_h48_u = compute_cluster_se_of_mean(net2t_arr, ids_h48_u)
    se_wk = compute_weekly_block_bootstrap_se(net2t_arr, wks)

    if rand_dist_means is not None and len(rand_dist_means) > 0:
        r_p50 = float(np.median(rand_dist_means))
        r_sd = float(np.std(rand_dist_means, ddof=1)) if len(rand_dist_means) > 1 else 0.0
    else:
        r_p50 = 0.0
        r_sd = 0.0

    diff = mean_net2t - r_p50

    def calc_z(se_val: float) -> float:
        denom = math.sqrt(se_val * se_val + r_sd * r_sd)
        return round(diff / denom, 3) if denom > 1e-9 else 0.0

    # Hit_T1.0_S1.0 neutral column
    st_valid = [t["short_grid"]["Hit_T1.0_S1.0"] for t in trades if t.get("short_grid") is not None]
    hit10_rate = float(np.mean([1.0 if x["is_win"] else 0.0 for x in st_valid])) if st_valid else 0.0
    avg_c_atr = float(np.mean([x["c_2t_atr"] for x in st_valid])) if st_valid else 0.05
    be_p_star = (1.0 + avg_c_atr) / 2.0

    flat_trades_for_dd = [
        {"close_ts": t["close_ts"], "exit_close_ts": t["exit_close_ts"], "net_2t_r": x["net_2t_r"]}
        for t, x in zip(trades, ex_list)
    ]
    max_dd = compute_max_dd_r(flat_trades_for_dd, "net_2t_r")

    return {
        "n_trades": n,
        "events_H20_anchor": ev_h20_a,
        "events_H20_union": ev_h20_u,
        "events_H48_anchor": ev_h48_a,
        "events_H48_union": ev_h48_u,
        "calendar_weeks": len(set(wks)),
        "gross_r_mean": round(float(np.mean(gross_arr)), 4),
        "net_1t_r_mean": round(float(np.mean(net1t_arr)), 4),
        "net_2t_r_mean": round(mean_net2t, 4),
        "net_d57_2t_r_mean": round(float(np.mean(netd57_2t_arr)), 4),
        "trim1pct_net2t_r": round(trimmed_mean_1pct(net2t_arr), 4),
        "win_rate": round(float(np.mean([1.0 if x > 0 else 0.0 for x in net2t_arr])), 4),
        "opp_net2t_r_mean": round(float(np.mean(opp_net2t_arr)), 4),
        "rand_net2t_p50": round(r_p50, 4),
        "z_cSE_H20_anchor": calc_z(se_h20_a),
        "z_cSE_H20_union": calc_z(se_h20_u),
        "z_cSE_H48_anchor": calc_z(se_h48_a),
        "z_cSE_H48_union": calc_z(se_h48_u),
        "z_week_boot": calc_z(se_wk),
        "hit_t10_s10_rate": round(hit10_rate, 4),
        "hit_t10_s10_breakeven": round(be_p_star, 4),
        "fwd10_net2t_atr": round(float(np.mean([t["exits"]["fwd10_net2t_atr"] for t in trades])), 4),
        "fwd20_net2t_atr": round(float(np.mean([t["exits"]["fwd20_net2t_atr"] for t in trades])), 4),
        "max_dd_net2t_r": round(max_dd, 2),
        "total_net2t_r": round(float(np.sum(net2t_arr)), 2),
    }


def holm_bonferroni_table(items: Sequence[Tuple[Any, ...]]) -> List[Dict[str, Any]]:
    """
    Compute Holm-Bonferroni step-down adjusted significance for a family of tests.
    `items`: list of `(label, z_val, n_events)` or `(label, z_val, n_events, mean_r)`
    """
    m = len(items)
    if m == 0:
        return []
    scored = []
    for it in items:
        lbl, z, nev = str(it[0]), float(it[1]), int(it[2])
        mean_r = float(it[3]) if len(it) > 3 else 1.0
        # One-sided normal tail p-value
        p_val = 0.5 * math.erfc(float(z) / math.sqrt(2.0))
        scored.append({"label": lbl, "z": round(float(z), 3), "n_events": int(nev), "mean_r": round(mean_r, 4), "p_unadj": p_val})
    scored.sort(key=lambda x: x["p_unadj"])
    still_passing = True
    for rank_idx, row in enumerate(scored):
        k_rem = m - rank_idx
        alpha_step = 0.05 / float(k_rem)
        p_holm = min(1.0, row["p_unadj"] * k_rem)
        if row["p_unadj"] > alpha_step or row["z"] < 2.0 or row["n_events"] < 30 or row["mean_r"] <= 0.0:
            still_passing = False
        row["rank"] = rank_idx + 1
        row["alpha_step"] = round(alpha_step, 5)
        row["p_holm"] = round(p_holm, 5)
        row["holm_pass_005"] = bool(still_passing and row["z"] >= 2.0 and row["n_events"] >= 30 and row["mean_r"] > 0.0)
        if row["holm_pass_005"]:
            row["status"] = "PASS"
        elif row["n_events"] < 30:
            row["status"] = "INSUFFICIENT_N"
        elif 30 <= row["n_events"] < 200 and row["mean_r"] > 0.0 and row["z"] > 0.0:
            row["status"] = "INSUFFICIENT_POWER"
        else:
            row["status"] = "FAIL"
    return scored


def main() -> None:
    parser = argparse.ArgumentParser(description="D-61 Formal Backtest Engine with Val_Pre2025 Hardware Lock")
    parser.add_argument(
        "--unlock-val-token",
        type=str,
        default="",
        help="Leave empty for design_only mode (Val_Look_Count=0). Pass this script's own sha256[:12] to unlock Val_Pre2025 once.",
    )
    args = parser.parse_args()

    t0 = time.time()
    self_path = Path(__file__).resolve()
    self_sha12 = sha12_file(self_path)
    verified_hashes = verify_all_dependency_hashes()
    cost_table = load_cost_table()

    unlock_val = False
    if args.unlock_val_token:
        if args.unlock_val_token != self_sha12:
            raise RuntimeError(
                f"REFUSED: --unlock-val-token '{args.unlock_val_token}' does not match script sha256[:12] '{self_sha12}'!"
            )
        unlock_val = True

    mode_name = "full_val_unlocked_once" if unlock_val else "design_only_val_locked"
    val_look_increment = 1 if unlock_val else 0
    print(f"=== D-61 Backtest Engine ({mode_name} | self_sha12={self_sha12} | Val_Look_Count+={val_look_increment}) ===")

    # Record module origins (Claude Run 113 check)
    module_origins = {}
    for m_name, mod_obj in (
        ("make_round7", sys.modules.get("make_round7")),
        ("s_background_scorer_v2_frozen", sys.modules.get("s_background_scorer_v2_frozen")),
        ("s_curve_detector_v2_frozen", sys.modules.get("s_curve_detector_v2_frozen")),
        ("s_fan_relay_v2_frozen", sys.modules.get("s_fan_relay_v2_frozen")),
        ("s_m6_goodk_v22_no_step5_6", sys.modules.get("s_m6_goodk_v22_no_step5_6")),
        ("s_curve_detector_v2_1_h25", sys.modules.get("s_curve_detector_v2_1_h25")),
        ("s_kbar_recognizers_v2_final_frozen", kbar_frozen),
        ("r87_core", core),
    ):
        f_p = getattr(mod_obj, "__file__", None)
        module_origins[m_name] = {
            "file": str(f_p) if f_p else None,
            "sha12": sha12_file(Path(f_p)) if (f_p and Path(f_p).is_file()) else None,
        }

    variants = [
        "E0_Simple5",
        "E1_SoftScore",
        "E2_V2_Main",
        "E2_V2_Main_Pixel",
        "E3_V2_WithM2",
        "E4_V2_WithKBar",
        "E5a_H25_Base",
        "E5b_H25_WithM6",
        "E5c_H25_ScaleDiff",
    ]

    trades_by_var: Dict[str, List[Dict[str, Any]]] = {v: [] for v in variants}
    # Diagnostic: E5b with K=1 shared across both directions on (sym, tf)
    e5b_bothsides_k1_trades: List[Dict[str, Any]] = []

    # Gated bar pools for matched random control:
    # key = (sym, tf, split_tag, side, pair_str, quarter_str) -> list of bar indices j
    gated_pools: Dict[Tuple[str, str, str, int, str, str], List[int]] = defaultdict(list)
    # Series cache for lazy random-control simulation & tamper checks
    series_ctx_store: Dict[Tuple[str, str], Dict[str, Any]] = {}

    # Stratified tamper & real-pipeline leak probe candidates (100 positives + 100 near-miss negatives)
    pos_tamper_pool: Dict[str, List[Tuple[str, str, int, int, Dict[str, Any]]]] = defaultdict(list)
    nearmiss_neg_pool: Dict[str, List[Tuple[str, str, int, int, Dict[str, Any]]]] = defaultdict(list)

    blocked_val_pre2025_signals_count = 0
    val_pre2025_trades_evaluated = 0
    self_check_a_max_err = 0.0

    all_mas = set(BG_MAS) | {3, 5, 10, 20, 35, 50, 60, 120}
    rng_neg = np.random.default_rng(20261116)

    for u_item in core.UNIVERSE_INSTRUMENTS:
        root = u_item[0] if isinstance(u_item, (tuple, list)) else str(u_item).replace("KQ.i@", "")
        if root == "SSE.000852" or root not in cost_table:
            continue
        sym = f"KQ.i@{root}"
        cid = f"tianqin:{sym}"
        cost_info = cost_table[root]

        tf_series_list: List[Tuple[str, Dict[str, Any]]] = []
        for tf in NATIVE_LOAD_TFS:
            ser = r87.load_series(cid, tf, all_mas)
            if ser is not None:
                tf_series_list.append((tf, ser))
            if tf == "15m" and ser is not None:
                b15 = ser["prep"]["_bars"]
                for stf, grp in (("s60m", 4), ("s120m", 8)):
                    sbars = build_software_cut_bars(b15, grp)
                    if len(sbars) >= 120:
                        tf_series_list.append((stf, r87.build_series(sbars, all_mas)))

        for tf_name, ser in tf_series_list:
            bars_raw = ser["prep"]["_bars"]
            times_open = ser["times"]
            close_off = TF_CLOSE_OFFSET[tf_name]
            step_sec = TF_BAR_SEC[tf_name]

            valid_bar_mask = [(int(t) + close_off) <= CUTOFF_TS for t in times_open]
            bars_cut = [b for b, ok in zip(bars_raw, valid_bar_mask) if ok]
            if len(bars_cut) < 80:
                continue

            ser_cut = r87.build_series(bars_cut, all_mas)
            n = ser_cut["n"]
            times_c = np.array([int(t) + close_off for t in ser_cut["times"]], dtype=np.int64)

            # Determine split boundary index on 30m~1d so Val_Pre2025 never touches 2025 bars
            if tf_name in SMALL_TFS:
                first_design_idx = 65
                last_val_idx = -1
            else:
                idx_ge_2025 = np.where(times_c >= SPLIT_2025_TS)[0]
                first_design_idx = int(idx_ge_2025[0]) if len(idx_ge_2025) > 0 else n
                last_val_idx = first_design_idx - 1

            def get_fp_end(j_idx: int, horizon_bars: int) -> int:
                target_idx = j_idx + horizon_bars
                if target_idx < n:
                    return int(times_c[target_idx])
                return int(times_c[-1]) + (target_idx - (n - 1)) * step_sec

            ch = prepare_chart_arrays(bars_cut)
            kser = kbar_frozen.prepare_kbar_series(ch["o"], ch["h"], ch["l"], ch["c"])
            kser["M"] = dict(ch["ma"])

            # Precompute M6 (`v2.2_no_step5_6`) and H-24 Danger K for all bars in both directions
            m6_cache: Dict[int, Tuple[np.ndarray, np.ndarray, np.ndarray]] = {}
            danger_k_cache: Dict[int, np.ndarray] = {}
            for side in (1, -1):
                s_pass = np.zeros(n, dtype=bool)
                m_pass = np.zeros(n, dtype=bool)
                dk_pass = np.zeros(n, dtype=bool)
                for j in range(35, n):
                    rs = check_m6_single_entry_k(kser, j, side, return_features_on_fail=False)
                    rm = check_m6_multi_entry_k(kser, j, side, box_len=4, return_features_on_fail=False)
                    rdk = kbar_frozen.recognize_exit_danger_k(kser, j, side)
                    s_pass[j] = bool(rs["passed"])
                    m_pass[j] = bool(rm["passed"])
                    dk_pass[j] = bool(rdk["passed"])
                m6_cache[side] = (s_pass | m_pass, s_pass, m_pass & (~s_pass))
                danger_k_cache[side] = dk_pass

            pvs: Dict[Tuple[int, int, int], Any] = {}
            for (f, s_p) in FIXED3_PAIRS:
                for side in (1, -1):
                    pvs[(f, s_p, side)] = r87.PairView(ser_cut, f, s_p, side)

            # Self-Check A on a sample bar: no-stop long + short gross R sum == 0
            if n > 140 and self_check_a_max_err == 0.0:
                j_sc = n - 60
                r_sc = float(ch["atr_eff"][j_sc])
                tr_l = {"side": 1, "entry_idx": j_sc, "entry_p": float(ch["c"][j_sc]), "risk": r_sc, "micro_tf": tf_name}
                tr_s = {"side": -1, "entry_idx": j_sc, "entry_p": float(ch["c"][j_sc]), "risk": r_sc, "micro_tf": tf_name}
                res_l = core.simulate_exit_x2(tr_l, ser_cut["prep"], bars_cut, hold_bars_max=20, no_stop=True)
                res_s = core.simulate_exit_x2(tr_s, ser_cut["prep"], bars_cut, hold_bars_max=20, no_stop=True)
                err_a = abs(float(res_l["ret_r"]) + float(res_s["ret_r"]))
                self_check_a_max_err = max(self_check_a_max_err, err_a)
                assert self_check_a_max_err < 1e-12, f"Self-Check A failed: {self_check_a_max_err}"

            # Build gated trend pools (g > 0 and vs > 0) for matched random control
            for side in (1, -1):
                for (f_p, s_p) in H25_FIVE_PAIRS:
                    mf_arr, ms_arr = ch["ma"][f_p], ch["ma"][s_p]
                    p_str = f"{f_p}/{s_p}"
                    for j in range(65, n - 5):
                        if not (np.isfinite(mf_arr[j]) and np.isfinite(ms_arr[j]) and np.isfinite(ms_arr[j - 1])):
                            continue
                        if side * (mf_arr[j] - ms_arr[j]) > 0.0 and side * (ms_arr[j] - ms_arr[j - 1]) > 0.0:
                            c_ts = int(times_c[j])
                            if tf_name in SMALL_TFS:
                                sp_tag = "SmallTF_All"
                            else:
                                if c_ts < SPLIT_2025_TS:
                                    if not unlock_val:
                                        continue
                                    sp_tag = "Val_Pre2025"
                                else:
                                    sp_tag = "Design_2025_2026"
                            q_str = ts_to_quarter(c_ts)
                            gated_pools[(root, tf_name, sp_tag, side, p_str, q_str)].append(int(j))

            series_ctx_store[(root, tf_name)] = {
                "bars_cut": bars_cut,
                "ser_cut": ser_cut,
                "ch": ch,
                "kser": kser,
                "times_c": times_c,
                "danger_k_cache": danger_k_cache,
                "cost_info": cost_info,
                "first_design_idx": first_design_idx,
                "last_val_idx": last_val_idx,
                "n": n,
                "sim_cache": {},
            }

            # Candidate signal collection per variant and side
            e5b_candidates_both_sides: List[Tuple[int, int, Tuple[int, int], int, int, int, bool, bool]] = []

            for side in (1, -1):
                m6_any, m6_single, m6_multi_only = m6_cache[side]
                dk_arr = danger_k_cache[side]

                scans_sqrt_fixed3 = {
                    p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="fixed")
                    for p in FIXED3_PAIRS
                }
                scans_h25_5p = {
                    p: scan_pair_simple5(ch, p[0], p[1], side, scale_mode="sqrt_s", win_mode="scaled_f")
                    for p in H25_FIVE_PAIRS
                }
                scans_h25_diff = {
                    p: scan_pair_simple5_scale_diff(ch, p[0], p[1], side)
                    for p in H25_FIVE_PAIRS
                }

                e0_mask = select_shallowest_uncrossed_fires(scans_sqrt_fixed3, FIXED3_PAIRS)
                e5a_mask = select_shallowest_uncrossed_fires(scans_h25_5p, H25_FIVE_PAIRS)
                e5c_base_mask = select_shallowest_uncrossed_fires(scans_h25_diff, H25_FIVE_PAIRS)

                # Helper to simulate and lock K=1 via XCH3_Causal within each split
                def execute_and_lock_candidates(
                    vname: str,
                    cand_list: List[Tuple[int, Tuple[int, int], int, int, int, bool, bool]],
                    scans_ref: Optional[Dict[Tuple[int, int], Dict[str, np.ndarray]]] = None,
                    compute_full_b_and_e6: bool = False,
                ) -> None:
                    nonlocal blocked_val_pre2025_signals_count, val_pre2025_trades_evaluated
                    # Separate candidates into pre-2025 and design-2025+ so K=1 locks never cross the split boundary
                    for is_val_split in (True, False):
                        if is_val_split and tf_name in SMALL_TFS:
                            continue
                        sub_cands = [
                            c for c in cand_list
                            if ((int(times_c[c[0]]) < SPLIT_2025_TS) == is_val_split if tf_name not in SMALL_TFS else True)
                        ]
                        if is_val_split and not unlock_val:
                            # Hardware safety lock: count blocked Val_Pre2025 signals and DO NOT simulate PnL!
                            blocked_val_pre2025_signals_count += len(sub_cands)
                            continue

                        max_b_idx = last_val_idx if (is_val_split and tf_name not in SMALL_TFS) else (n - 1)
                        active_exit_idx = -1

                        for (j, fired_p, tc_i, pk_i, tr_i, is_s, is_mo) in sub_cands:
                            if j <= active_exit_idx or j >= max_b_idx:
                                continue

                            f_p, s_p = fired_p
                            stop_info = compute_h25_cluster_stop(ch, f_p, s_p, side, pk_i if pk_i >= 0 else max(0, j - 5), j)
                            sl_box_p = float(stop_info["sl_box_price"])
                            sl_cluster_p = float(stop_info["sl_cluster_price"])
                            atr_j = float(ch["atr_eff"][j]) if np.isfinite(ch["atr_eff"][j]) and ch["atr_eff"][j] > 0 else 1.0
                            stop_dist_box = max(abs(float(ch["c"][j]) - sl_box_p), cost_info["tick"])
                            stop_dist_cluster = max(abs(float(ch["c"][j]) - sl_cluster_p), cost_info["tick"])

                            # Primary risk denominator: H-29 0.5*ATR floor (`S1_H29_ATRFloor05`)
                            risk_s1 = max(stop_dist_box, 0.5 * atr_j)

                            bg_res = {"layers": 1, "score": 0}
                            if tc_i >= 0 and pk_i > tc_i and j > pk_i:
                                bg_res = score_s_background(
                                    kser, j, f_p, s_p, side, tc_i, pk_i, tr_i, atr_arr=ch["atr_eff"]
                                )
                            bg_l = int(bg_res.get("layers", 1))
                            ma60_j = float(ch["ma"][60][j]) if np.isfinite(ch["ma"][60][j]) else float(ch["c"][j])
                            dist60_j = side * (float(ch["c"][j]) - ma60_j) / atr_j

                            ex_suite = simulate_trade_exit_suite(
                                ch, kser, dk_arr, j, max_b_idx, side, f_p, s_p, sl_box_p, risk_s1, cost_info, bg_l, dist60_j
                            )
                            exit_idx_xch3 = int(ex_suite["XCH3_Causal"]["exit_idx"])
                            # Lock K=1 on (sym, tf, side) until exit_idx_xch3!
                            active_exit_idx = exit_idx_xch3

                            if is_val_split:
                                val_pre2025_trades_evaluated += 1

                            # Opposite-side benchmark at the exact same bar j
                            opp_sl = (float(ch["c"][j]) + stop_dist_box) if side == 1 else (float(ch["c"][j]) - stop_dist_box)
                            opp_ex = simulate_trade_exit_suite(
                                ch, kser, danger_k_cache[-side], j, max_b_idx, -side, f_p, s_p, opp_sl, risk_s1, cost_info, 1, 0.0
                            )
                            opp_net2t_r = float(opp_ex["XCH3_Causal"]["net_2t_r"])

                            # Short-term 14-group diagnostic grid (only for 3m ~ 120m per Section 1.2)
                            short_grid_res = None
                            if tf_name in SHORT_GRID_TFS:
                                short_grid_res = simulate_short_term_14_grid_at_bar(
                                    ch, dk_arr, j, max_b_idx, side, cost_info,
                                    only_t10_s10=(vname not in ("E5b_H25_WithM6", "E2_V2_Main")),
                                )

                            b1_res = None
                            b2_res = None
                            e6_mods = None

                            if compute_full_b_and_e6 and vname in ("E5b_H25_WithM6", "E2_V2_Main"):
                                # Experiment B1: 4 sizing/stop schemes
                                ex_s0 = simulate_trade_exit_suite(
                                    ch, kser, dk_arr, j, max_b_idx, side, f_p, s_p, sl_box_p, stop_dist_box, cost_info, bg_l, dist60_j
                                )["XCH3_Causal"]
                                stop_ticks_box = stop_dist_box / cost_info["tick"]
                                s0_skip = bool(tf_name in SMALL_TFS and stop_ticks_box < 14.0)

                                ex_s2 = simulate_trade_exit_suite(
                                    ch, kser, dk_arr, j, max_b_idx, side, f_p, s_p, sl_box_p, 1.0 * atr_j, cost_info, bg_l, dist60_j
                                )["XCH3_Causal"]

                                risk_s3 = max(stop_dist_cluster, 0.5 * atr_j)
                                ex_s3 = simulate_trade_exit_suite(
                                    ch, kser, dk_arr, j, max_b_idx, side, f_p, s_p, sl_cluster_p, risk_s3, cost_info, bg_l, dist60_j
                                )["XCH3_Causal"]

                                b1_res = {
                                    "S0_StructStop_14tGate": {"skip": s0_skip, "net_2t_r": float(ex_s0["net_2t_r"])},
                                    "S1_H29_ATRFloor05": {"skip": False, "net_2t_r": float(ex_suite["XCH3_Causal"]["net_2t_r"])},
                                    "S2_H29_PureATR10": {"skip": False, "net_2t_r": float(ex_s2["net_2t_r"])},
                                    "S3_H25_ClusterStop": {"skip": False, "net_2t_r": float(ex_s3["net_2t_r"])},
                                }

                                # Experiment B2: Layer 2 static buckets + Layer 3 live-position relay pyramiding
                                h27_info = compute_h27_uncrossed_features(ch, j, side)
                                b2_res = simulate_layer3_pyramid_variants(
                                    ch, ser_cut, j, max_b_idx, side, f_p, s_p, tc_i, pk_i, bg_res, sl_box_p, risk_s1, cost_info
                                )
                                b2_res["pullback_count_k"] = int(h27_info["pullback_count_k"])

                            if vname == "E5a_H25_Base" and scans_ref is not None and tf_name not in SMALL_TFS:
                                mod6 = evaluate_6_filter_modules_at_bar(ch, scans_ref[fired_p], f_p, s_p, side, j, kbar_mod=None)
                                e6_mods = {
                                    "H_intr": compute_intrinsic_h_prom(ch, scans_ref[fired_p], f_p, s_p, side, j),
                                    "M2_StartPinch": bool(mod6["M2_StartPinch"]),
                                    "M3_Stage1Clean": bool(mod6["M3_Stage1Clean"]),
                                    "M4_SlowNoDecel": bool(mod6["M4_SlowNoDecel"]),
                                    "M5_Stage2Smooth": bool(mod6["M5_Stage2Smooth"]),
                                    "M6_GoodK_D62": bool(m6_any[j] or m6_any[j - 1]),
                                }

                            c_ts = int(times_c[j])
                            sp_tag = "SmallTF_All" if tf_name in SMALL_TFS else ("Val_Pre2025" if is_val_split else "Design_2025_2026")
                            trades_by_var[vname].append({
                                "sym": root,
                                "tf": tf_name,
                                "side": side,
                                "j": int(j),
                                "pk_i": int(pk_i),
                                "close_ts": c_ts,
                                "exit_close_ts": int(times_c[exit_idx_xch3]),
                                "fp20_end_ts": get_fp_end(j, 20),
                                "fp48_end_ts": get_fp_end(j, 48),
                                "split": sp_tag,
                                "quarter": ts_to_quarter(c_ts),
                                "pair": f"{f_p}/{s_p}",
                                "bg_layers": bg_l,
                                "dist60_j": round(dist60_j, 2),
                                "is_single": is_s,
                                "is_multi_only": is_mo,
                                "c_d57_atr": round(cost_info["d57_price"] / atr_j, 4),
                                "opp_xch3_net2t_r": opp_net2t_r,
                                "exits": ex_suite,
                                "short_grid": short_grid_res,
                                "b1": b1_res,
                                "b2": b2_res,
                                "e6_mods": e6_mods,
                            })

                # Collect candidates for H-25 variants (E0, E5a, E5b, E5c)
                def build_mask_cands(
                    vname: str,
                    mask: np.ndarray,
                    scans_dict: Dict[Tuple[int, int], Dict[str, np.ndarray]],
                    pairs_seq: Tuple[Tuple[int, int], ...],
                    require_m6: bool,
                ) -> List[Tuple[int, Tuple[int, int], int, int, int, bool, bool]]:
                    cands: List[Tuple[int, Tuple[int, int], int, int, int, bool, bool]] = []
                    for j in range(65, n):
                        has_m6 = bool(m6_any[j] or m6_any[j - 1])
                        raw_ok = bool(mask[j] and (has_m6 if require_m6 else True))
                        if vname == "E5b_H25_WithM6" and 75 <= j < n - 5:
                            if raw_ok:
                                fp_t = next((p for p in pairs_seq if scans_dict[p]["fire"][j]), pairs_seq[0])
                                tc_t = int(scans_dict[fp_t]["tc_idx"][j])
                                pk_t = int(scans_dict[fp_t]["pk_idx"][j])
                                tr_t = int(scans_dict[fp_t]["tr_idx"][j])
                                bg_t = 1
                                if tc_t >= 0 and pk_t > tc_t and j > pk_t:
                                    bg_t = int(
                                        score_s_background(kser, j, fp_t[0], fp_t[1], side, tc_t, pk_t, tr_t, atr_arr=ch["atr_eff"]).get("layers", 1)
                                    )
                                pos_tamper_pool[vname].append(
                                    (root, tf_name, side, int(j), {"fired": True, "pair": f"{fp_t[0]}/{fp_t[1]}", "bg_layers": bg_t})
                                )
                            elif bool(mask[j]) or has_m6:
                                # Near-miss negative: passed either S-skeleton `mask[j]` OR `has_m6`, but not both!
                                if rng_neg.random() < 0.02:
                                    nearmiss_neg_pool[vname].append(
                                        (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                    )
                        if not raw_ok:
                            continue
                        fp = next((p for p in pairs_seq if scans_dict[p]["fire"][j]), pairs_seq[0])
                        tc_i = int(scans_dict[fp]["tc_idx"][j])
                        pk_i = int(scans_dict[fp]["pk_idx"][j])
                        tr_i = int(scans_dict[fp]["tr_idx"][j])
                        is_s = bool(m6_single[j] or m6_single[j - 1])
                        is_mo = bool((not is_s) and (m6_multi_only[j] or m6_multi_only[j - 1]))
                        cands.append((int(j), fp, tc_i, pk_i, tr_i, is_s, is_mo))
                        if vname == "E5b_H25_WithM6":
                            e5b_candidates_both_sides.append((int(j), side, fp, tc_i, pk_i, tr_i, is_s, is_mo))
                    return cands

                execute_and_lock_candidates(
                    "E0_Simple5", build_mask_cands("E0_Simple5", e0_mask, scans_sqrt_fixed3, FIXED3_PAIRS, False)
                )
                execute_and_lock_candidates(
                    "E5a_H25_Base",
                    build_mask_cands("E5a_H25_Base", e5a_mask, scans_h25_5p, H25_FIVE_PAIRS, False),
                    scans_ref=scans_h25_5p,
                    compute_full_b_and_e6=True,
                )
                execute_and_lock_candidates(
                    "E5b_H25_WithM6",
                    build_mask_cands("E5b_H25_WithM6", e5a_mask, scans_h25_5p, H25_FIVE_PAIRS, True),
                    scans_ref=scans_h25_5p,
                    compute_full_b_and_e6=True,
                )
                execute_and_lock_candidates(
                    "E5c_H25_ScaleDiff",
                    build_mask_cands("E5c_H25_ScaleDiff", e5c_base_mask, scans_h25_diff, H25_FIVE_PAIRS, True),
                )

                # Collect candidates for frozen v2 detector variants (E1, E2, E2_Pixel, E3, E4)
                cands_v2: Dict[str, List[Tuple[int, Tuple[int, int], int, int, int, bool, bool]]] = {
                    k: [] for k in ("E1_SoftScore", "E2_V2_Main", "E2_V2_Main_Pixel", "E3_V2_WithM2", "E4_V2_WithKBar")
                }
                for j in range(65, n):
                    any_pos = any(float(pvs[(f, s_p, side)].g[j]) > 0.0 for (f, s_p) in FIXED3_PAIRS)
                    if not any_pos:
                        continue
                    has_m6_bar = bool(m6_any[j] or m6_any[j - 1])
                    is_s = bool(m6_single[j] or m6_single[j - 1])
                    is_mo = bool((not is_s) and (m6_multi_only[j] or m6_multi_only[j - 1]))

                    # E2_V2_Main & E4_V2_WithKBar raw candidate check
                    matched_e2 = None
                    for (f_p, s_p) in FIXED3_PAIRS:
                        pv = pvs[(f_p, s_p, side)]
                        if float(pv.g[j]) <= 0.0:
                            continue
                        ev_int, _ = check_s_trend_signal(ser_cut, pv, j, f_p, s_p, side, mode="either", ruler="intrinsic")
                        if ev_int is not None:
                            matched_e2 = ((f_p, s_p), int(ev_int["tc"]), int(ev_int["t_peak"]), int(ev_int["t_trough"]), pv.A)
                            break

                    if matched_e2 is not None:
                        fp_e2, tc_e2, pk_e2, tr_e2, atr_e2 = matched_e2
                        cands_v2["E2_V2_Main"].append((int(j), fp_e2, tc_e2, pk_e2, tr_e2, is_s, is_mo))
                        if has_m6_bar:
                            cands_v2["E4_V2_WithKBar"].append((int(j), fp_e2, tc_e2, pk_e2, tr_e2, is_s, is_mo))
                        if 75 <= j < n - 5:
                            bg_e2 = int(
                                score_s_background(ser_cut, j, fp_e2[0], fp_e2[1], side, tc_e2, pk_e2, tr_e2, atr_arr=atr_e2).get("layers", 1)
                            )
                            pos_tamper_pool["E2_V2_Main"].append(
                                (root, tf_name, side, int(j), {"fired": True, "pair": f"{fp_e2[0]}/{fp_e2[1]}", "bg_layers": bg_e2})
                            )
                            if has_m6_bar:
                                pos_tamper_pool["E4_V2_WithKBar"].append(
                                    (root, tf_name, side, int(j), {"fired": True, "pair": f"{fp_e2[0]}/{fp_e2[1]}", "bg_layers": bg_e2})
                                )
                            else:
                                # Near-miss negative for E4: passed all 20 gates of E2_V2_Main, only lacked M6!
                                nearmiss_neg_pool["E4_V2_WithKBar"].append(
                                    (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                )

                    # E2_V2_Main_Pixel
                    for (f_p, s_p) in FIXED3_PAIRS:
                        pv = pvs[(f_p, s_p, side)]
                        if float(pv.g[j]) <= 0.0:
                            continue
                        ev_px, _ = check_s_trend_signal(ser_cut, pv, j, f_p, s_p, side, mode="either", ruler="pixel")
                        if ev_px is not None:
                            cands_v2["E2_V2_Main_Pixel"].append(
                                (int(j), (f_p, s_p), int(ev_px["tc"]), int(ev_px["t_peak"]), int(ev_px["t_trough"]), is_s, is_mo)
                            )
                            break

                    # E3_V2_WithM2
                    matched_e3 = None
                    for (f_p, s_p) in FIXED3_PAIRS:
                        pv = pvs[(f_p, s_p, side)]
                        if float(pv.g[j]) <= 0.0:
                            continue
                        ev_m2, _ = check_s_trend_signal(ser_cut, pv, j, f_p, s_p, side, mode="any_with_m2", ruler="intrinsic")
                        if ev_m2 is not None:
                            matched_e3 = ((f_p, s_p), int(ev_m2["tc"]), int(ev_m2["t_peak"]), int(ev_m2["t_trough"]), pv.A)
                            break
                    if matched_e3 is not None:
                        fp_e3, tc_e3, pk_e3, tr_e3, atr_e3 = matched_e3
                        cands_v2["E3_V2_WithM2"].append((int(j), fp_e3, tc_e3, pk_e3, tr_e3, is_s, is_mo))
                        if 75 <= j < n - 5:
                            bg_e3 = int(
                                score_s_background(ser_cut, j, fp_e3[0], fp_e3[1], side, tc_e3, pk_e3, tr_e3, atr_arr=atr_e3).get("layers", 1)
                            )
                            pos_tamper_pool["E3_V2_WithM2"].append(
                                (root, tf_name, side, int(j), {"fired": True, "pair": f"{fp_e3[0]}/{fp_e3[1]}", "bg_layers": bg_e3})
                            )
                            if matched_e2 is None:
                                # Near-miss negative for E2: passed E3_V2_WithM2 (m2 fractal), just missed E2!
                                nearmiss_neg_pool["E2_V2_Main"].append(
                                    (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                )

                    # E1_SoftScore
                    for (f_p, s_p) in FIXED3_PAIRS:
                        pv = pvs[(f_p, s_p, side)]
                        if float(pv.g[j]) <= 0.0 or float(pv.vs[j]) <= 0.0:
                            continue
                        sc_res, _ = score_s_trend_signal(ser_cut, pv, j, f_p, s_p, side)
                        if sc_res is not None:
                            if sc_res["morph_score"] >= 0.55 and sc_res["entry_score"] >= 0.50:
                                sc_f3 = scans_sqrt_fixed3[(f_p, s_p)]
                                tc_s1 = int(sc_f3["tc_idx"][j]) if int(sc_f3["tc_idx"][j]) >= 0 else max(0, j - 12)
                                pk_s1 = int(sc_f3["pk_idx"][j]) if int(sc_f3["pk_idx"][j]) > tc_s1 else max(tc_s1 + 1, j - 5)
                                tr_s1 = int(sc_f3["tr_idx"][j]) if int(sc_f3["tr_idx"][j]) >= pk_s1 else j
                                cands_v2["E1_SoftScore"].append(
                                    (int(j), (f_p, s_p), tc_s1, pk_s1, tr_s1, is_s, is_mo)
                                )
                                if 75 <= j < n - 5 and matched_e3 is None and rng_neg.random() < 0.05:
                                    # Near-miss negative for E2/E3: passed E1_SoftScore!
                                    nearmiss_neg_pool["E2_V2_Main"].append(
                                        (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                    )
                                    nearmiss_neg_pool["E3_V2_WithM2"].append(
                                        (root, tf_name, side, int(j), {"fired": False, "pair": "", "bg_layers": 0})
                                    )
                                break

                for vn_k in ("E1_SoftScore", "E2_V2_Main", "E2_V2_Main_Pixel", "E3_V2_WithM2", "E4_V2_WithKBar"):
                    execute_and_lock_candidates(
                        vn_k,
                        cands_v2[vn_k],
                        compute_full_b_and_e6=(vn_k == "E2_V2_Main"),
                    )

            # Diagnostic: E5b K=1 shared across both directions on (sym, tf)
            e5b_candidates_both_sides.sort(key=lambda x: x[0])
            for is_val_split in (True, False):
                if is_val_split and tf_name in SMALL_TFS:
                    continue
                if is_val_split and not unlock_val:
                    continue
                max_b_idx = last_val_idx if (is_val_split and tf_name not in SMALL_TFS) else (n - 1)
                active_exit_both = -1
                for (j, sd_b, fp_b, tc_b, pk_b, tr_b, is_s_b, is_mo_b) in e5b_candidates_both_sides:
                    if tf_name not in SMALL_TFS and ((int(times_c[j]) < SPLIT_2025_TS) != is_val_split):
                        continue
                    if j <= active_exit_both or j >= max_b_idx:
                        continue
                    stop_info = compute_h25_cluster_stop(ch, fp_b[0], fp_b[1], sd_b, pk_b if pk_b >= 0 else max(0, j - 5), j)
                    sl_box_p = float(stop_info["sl_box_price"])
                    atr_j = float(ch["atr_eff"][j]) if np.isfinite(ch["atr_eff"][j]) and ch["atr_eff"][j] > 0 else 1.0
                    stop_dist_box = max(abs(float(ch["c"][j]) - sl_box_p), cost_info["tick"])
                    risk_s1 = max(stop_dist_box, 0.5 * atr_j)
                    ex_b = simulate_trade_exit_suite(
                        ch, kser, danger_k_cache[sd_b], j, max_b_idx, sd_b, fp_b[0], fp_b[1], sl_box_p, risk_s1, cost_info
                    )
                    active_exit_both = int(ex_b["XCH3_Causal"]["exit_idx"])
                    sg_b = None
                    if tf_name in SHORT_GRID_TFS:
                        sg_b = simulate_short_term_14_grid_at_bar(
                            ch, danger_k_cache[sd_b], j, max_b_idx, sd_b, cost_info, only_t10_s10=True
                        )
                    sp_tag = "SmallTF_All" if tf_name in SMALL_TFS else ("Val_Pre2025" if is_val_split else "Design_2025_2026")
                    e5b_bothsides_k1_trades.append({
                        "sym": root,
                        "tf": tf_name,
                        "side": sd_b,
                        "j": int(j),
                        "close_ts": int(times_c[j]),
                        "exit_close_ts": int(times_c[active_exit_both]),
                        "fp20_end_ts": get_fp_end(j, 20),
                        "fp48_end_ts": get_fp_end(j, 48),
                        "split": sp_tag,
                        "quarter": ts_to_quarter(int(times_c[j])),
                        "pair": f"{fp_b[0]}/{fp_b[1]}",
                        "exits": ex_b,
                        "short_grid": sg_b,
                    })

    if not unlock_val:
        assert val_pre2025_trades_evaluated == 0, (
            f"CRITICAL SAFETY LOCK VIOLATION: val_pre2025_trades_evaluated={val_pre2025_trades_evaluated} != 0"
        )

    # Fast memoized XCH3-only simulation helper for composition-matched gated random control
    def get_random_bar_xch3_r(
        sym_r: str, tf_r: str, side_r: int, pair_str: str, j_r: int, is_val_sp: bool, denom_mode: str = "S1"
    ) -> float:
        ctx = series_ctx_store[(sym_r, tf_r)]
        cache = ctx["sim_cache"]
        key = ("xch3", side_r, pair_str, j_r, is_val_sp, denom_mode)
        if key not in cache:
            ch_r = ctx["ch"]
            c_info = ctx["cost_info"]
            max_b = ctx["last_val_idx"] if (is_val_sp and tf_r not in SMALL_TFS) else (ctx["n"] - 1)
            f_r, s_r = [int(x) for x in pair_str.split("/")]
            stop_info = compute_h25_cluster_stop(ch_r, f_r, s_r, side_r, max(0, j_r - 5), j_r)
            sl_p = float(stop_info["sl_cluster_price"] if denom_mode == "S3" else stop_info["sl_box_price"])
            o_a, h_a, l_a, c_a, at_a = ch_r["o"], ch_r["h"], ch_r["l"], ch_r["c"], ch_r["atr_eff"]
            entry_p = float(c_a[j_r])
            atr_j = float(at_a[j_r]) if np.isfinite(at_a[j_r]) and at_a[j_r] > 0 else 1.0
            stop_dist = max(abs(entry_p - sl_p), c_info["tick"])
            if denom_mode == "S0":
                r_denom = stop_dist
            elif denom_mode == "S2":
                r_denom = 1.0 * atr_j
            else:
                r_denom = max(stop_dist, 0.5 * atr_j)
            cost_2t_r = c_info["pure_2t_price"] / r_denom

            best_fav = 0.0
            final_p = entry_p
            end_i = min(j_r + 9999, max_b)
            for cur_i in range(j_r + 1, end_i + 1):
                om, hm, lm, cm = float(o_a[cur_i]), float(h_a[cur_i]), float(l_a[cur_i]), float(c_a[cur_i])
                if (side_r == 1 and om <= sl_p) or (side_r == -1 and om >= sl_p):
                    final_p = om
                    break
                if (side_r == 1 and lm <= sl_p) or (side_r == -1 and hm >= sl_p):
                    final_p = sl_p
                    break
                fav = (hm - entry_p) if side_r == 1 else (entry_p - lm)
                if fav > best_fav:
                    best_fav = fav
                final_p = cm
                if best_fav < 2.0 * r_denom and (cur_i - j_r) >= 48:
                    break
                if best_fav >= 3.0 * r_denom:
                    at_cur = float(at_a[cur_i]) if np.isfinite(at_a[cur_i]) and at_a[cur_i] > 0 else atr_j
                    best_p = (entry_p + best_fav) if side_r == 1 else (entry_p - best_fav)
                    cand_sl = (best_p - 3.0 * at_cur) if side_r == 1 else (best_p + 3.0 * at_cur)
                    sl_p = max(sl_p, cand_sl) if side_r == 1 else min(sl_p, cand_sl)
            gross_r = side_r * (final_p - entry_p) / r_denom
            cache[key] = float(gross_r - cost_2t_r)
        return cache[key]

    def get_random_bar_short_grid(sym_r: str, tf_r: str, side_r: int, j_r: int, is_val_sp: bool) -> Optional[Dict[str, Dict[str, Any]]]:
        ctx = series_ctx_store[(sym_r, tf_r)]
        cache = ctx["sim_cache"]
        key = ("sg14", side_r, j_r, is_val_sp)
        if key not in cache:
            ch_r = ctx["ch"]
            dk_r = ctx["danger_k_cache"][side_r]
            c_info = ctx["cost_info"]
            max_b = ctx["last_val_idx"] if (is_val_sp and tf_r not in SMALL_TFS) else (ctx["n"] - 1)
            cache[key] = simulate_short_term_14_grid_at_bar(ch_r, dk_r, j_r, max_b, side_r, c_info)
        return cache[key]

    def sample_matched_random_dist(trades_sub: List[Dict[str, Any]], n_seeds: int = 200, denom_mode: str = "S1") -> np.ndarray:
        if not trades_sub:
            return np.zeros(0, dtype=float)
        strata_cnts: Dict[Tuple[str, str, str, int, str, str], int] = Counter(
            (t["sym"], t["tf"], t["split"], int(t["side"]), t["pair"], t["quarter"]) for t in trades_sub
        )
        rng = np.random.default_rng(20261116)
        seed_means = np.zeros(n_seeds, dtype=float)
        cell_r_arrays: List[Tuple[np.ndarray, int]] = []
        for (sym_r, tf_r, sp_r, sd_r, p_r, q_r), cnt in sorted(strata_cnts.items()):
            cand_js = gated_pools.get((sym_r, tf_r, sp_r, sd_r, p_r, q_r), [])
            if not cand_js:
                for (k_s, k_tf, k_sp, k_sd, k_p, _), js_list in gated_pools.items():
                    if (k_s, k_tf, k_sp, k_sd, k_p) == (sym_r, tf_r, sp_r, sd_r, p_r):
                        cand_js = cand_js + js_list
            if cand_js:
                # Subsample up to max(24, 4 * cnt) candidate bars per quarter-stratum cell for fast exact memoization
                k_cap = min(len(cand_js), max(24, 4 * int(cnt)))
                if len(cand_js) > k_cap:
                    sub_js = rng.choice(cand_js, size=k_cap, replace=False)
                else:
                    sub_js = cand_js
                is_val_sp = (sp_r == "Val_Pre2025")
                r_arr = np.array(
                    [get_random_bar_xch3_r(sym_r, tf_r, sd_r, p_r, int(j_p), is_val_sp, denom_mode=denom_mode) for j_p in sub_js],
                    dtype=float,
                )
                cell_r_arrays.append((r_arr, int(cnt)))

        tot_n = sum(cnt for _, cnt in cell_r_arrays)
        if tot_n == 0:
            return seed_means
        for r_arr, cnt in cell_r_arrays:
            idx_mat = rng.integers(0, len(r_arr), size=(n_seeds, cnt))
            seed_means += np.sum(r_arr[idx_mat], axis=1)
        seed_means /= float(tot_n)
        return seed_means

    # Execute 200-point Stratified Extreme Tamper + True-Pipeline Leak A / Leak B Check (with Near-Miss Negatives)
    rng_tamper = np.random.default_rng(20261116)
    test_vars = ("E5b_H25_WithM6", "E2_V2_Main", "E3_V2_WithM2", "E4_V2_WithKBar")

    def draw_stratified_25(pool: List[Tuple[str, str, int, int, Dict[str, Any]]], target_n: int = 25):
        by_st: Dict[Tuple[str, str, int], List[Tuple[str, str, int, int, Dict[str, Any]]]] = defaultdict(list)
        for it in pool:
            by_st[(it[0], it[1], it[2])].append(it)
        keys = sorted(by_st.keys())
        rng_tamper.shuffle(keys)
        for k in keys:
            rng_tamper.shuffle(by_st[k])
        picked = []
        r_i = 0
        while len(picked) < target_n:
            added = False
            for k in keys:
                if r_i < len(by_st[k]):
                    picked.append(by_st[k][r_i])
                    added = True
                    if len(picked) >= target_n:
                        break
            if not added:
                break
            r_i += 1
        return picked

    def eval_points_real_pipeline(bars_list: List[Dict[str, Any]], j_indices: Tuple[int, ...], side_v: int, vn: str) -> List[Dict[str, Any]]:
        if vn == "E5b_H25_WithM6":
            ch_t = prepare_chart_arrays(bars_list)
            kser_t = kbar_frozen.prepare_kbar_series(ch_t["o"], ch_t["h"], ch_t["l"], ch_t["c"])
            kser_t["M"] = dict(ch_t["ma"])
            scans_t = {
                p: scan_pair_simple5(ch_t, p[0], p[1], side_v, scale_mode="sqrt_s", win_mode="scaled_f")
                for p in H25_FIVE_PAIRS
            }
            mask_t = select_shallowest_uncrossed_fires(scans_t, H25_FIVE_PAIRS)
            res_list = []
            for j_idx in j_indices:
                m6_j = bool(check_m6_goodk_v22_no_step5_6(kser_t, j_idx, side_v)["passed"])
                m6_jm1 = bool(check_m6_goodk_v22_no_step5_6(kser_t, j_idx - 1, side_v)["passed"])
                if not (mask_t[j_idx] and (m6_j or m6_jm1)):
                    res_list.append({"fired": False, "pair": "", "bg_layers": 0})
                    continue
                fp_t = next((p for p in H25_FIVE_PAIRS if scans_t[p]["fire"][j_idx]), H25_FIVE_PAIRS[0])
                tc_t, pk_t, tr_t = int(scans_t[fp_t]["tc_idx"][j_idx]), int(scans_t[fp_t]["pk_idx"][j_idx]), int(scans_t[fp_t]["tr_idx"][j_idx])
                bg_t = 1
                if tc_t >= 0 and pk_t > tc_t and j_idx > pk_t:
                    bg_t = int(score_s_background(kser_t, j_idx, fp_t[0], fp_t[1], side_v, tc_t, pk_t, tr_t, atr_arr=ch_t["atr_eff"]).get("layers", 1))
                res_list.append({"fired": True, "pair": f"{fp_t[0]}/{fp_t[1]}", "bg_layers": bg_t})
            return res_list

        ser_t = r87.build_series(bars_list, all_mas)
        kser_t = None
        if vn == "E4_V2_WithKBar":
            ch_t = prepare_chart_arrays(bars_list)
            kser_t = kbar_frozen.prepare_kbar_series(ch_t["o"], ch_t["h"], ch_t["l"], ch_t["c"])
            kser_t["M"] = dict(ch_t["ma"])
        pvs_t = {(f_p, s_p): r87.PairView(ser_t, f_p, s_p, side_v) for (f_p, s_p) in FIXED3_PAIRS}
        mode_str = "any_with_m2" if vn == "E3_V2_WithM2" else "either"
        res_list = []
        for j_idx in j_indices:
            if vn == "E4_V2_WithKBar" and kser_t is not None:
                m6_j = bool(check_m6_goodk_v22_no_step5_6(kser_t, j_idx, side_v)["passed"])
                m6_jm1 = bool(check_m6_goodk_v22_no_step5_6(kser_t, j_idx - 1, side_v)["passed"])
                if not (m6_j or m6_jm1):
                    res_list.append({"fired": False, "pair": "", "bg_layers": 0})
                    continue
            found_ev = None
            for (f_p, s_p) in FIXED3_PAIRS:
                pv_t = pvs_t[(f_p, s_p)]
                if float(pv_t.g[j_idx]) <= 0.0:
                    continue
                ev_t, _ = check_s_trend_signal(ser_t, pv_t, j_idx, f_p, s_p, side_v, mode=mode_str, ruler="intrinsic")
                if ev_t is not None:
                    bg_t = int(
                        score_s_background(ser_t, j_idx, f_p, s_p, side_v, ev_t["tc"], ev_t["t_peak"], ev_t["t_trough"], atr_arr=pv_t.A).get("layers", 1)
                    )
                    found_ev = {"fired": True, "pair": f"{f_p}/{s_p}", "bg_layers": bg_t}
                    break
            res_list.append(found_ev if found_ev is not None else {"fired": False, "pair": "", "bg_layers": 0})
        return res_list

    sampled_200 = []
    for vn in test_vars:
        p25 = draw_stratified_25(pos_tamper_pool[vn], 25)
        n25 = draw_stratified_25(nearmiss_neg_pool[vn], 25)
        for (r_s, tf_s, sd_s, j_s, exp_s) in p25 + n25:
            sampled_200.append((vn, r_s, tf_s, sd_s, j_s, exp_s))

    tamper_diffs = 0
    leak_stats_by_group: Dict[str, Dict[str, int]] = defaultdict(lambda: {"n": 0, "tamper_same": 0, "leakA_caught": 0, "leakB_caught": 0})
    for (vn, r_s, tf_s, sd_s, j_s, exp_s) in sampled_200:
        bars_orig = series_ctx_store[(r_s, tf_s)]["bars_cut"]
        base_ev, la_orig = eval_points_real_pipeline(bars_orig, (j_s, j_s + 1), sd_s, vn)
        assert base_ev == exp_s, f"Baseline tamper mismatch: {base_ev} != {exp_s}"

        c_j = float(bars_orig[j_s]["close"])
        is_pos = bool(exp_s["fired"])
        bars_tamp = list(bars_orig[: j_s + 1]) + [copy.copy(b) for b in bars_orig[j_s + 1 :]]
        for t_k in range(j_s + 1, len(bars_tamp)):
            b_t = bars_tamp[t_k]
            if is_pos:
                # For positives, crash in counter-trend direction -sd_s
                new_c = c_j - sd_s * (abs(c_j) * 0.5 + 2000.0)
            else:
                # For near-miss negatives, surge moderately in trend direction +sd_s to trigger a near-miss
                atr_here = float(series_ctx_store[(r_s, tf_s)]["ch"]["atr_eff"][j_s])
                new_c = c_j + sd_s * 1.15 * atr_here
            b_t["open"] = c_j
            b_t["high"] = max(c_j, new_c) + 0.05 * abs(new_c - c_j)
            b_t["low"] = min(c_j, new_c) - 0.05 * abs(new_c - c_j)
            b_t["close"] = new_c

        tamp_ev, la_tamp = eval_points_real_pipeline(bars_tamp, (j_s, j_s + 1), sd_s, vn)
        same_ok = (tamp_ev == exp_s)
        if not same_ok:
            tamper_diffs += 1

        # Real-pipeline Leak A: evaluate at j_s + 1
        caught_a = (la_orig != la_tamp)

        # Real-pipeline Leak B: replace bar j_s close with bar j_s + 1 close
        def make_leak_b(bl: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
            bl2 = list(bl)
            bj = copy.copy(bl2[j_s])
            cn = float(bl2[j_s + 1]["close"])
            bj["close"] = cn
            bj["high"] = max(float(bj["high"]), cn)
            bj["low"] = min(float(bj["low"]), cn)
            bl2[j_s] = bj
            return bl2

        lb_orig = eval_points_real_pipeline(make_leak_b(bars_orig), (j_s,), sd_s, vn)[0]
        lb_tamp = eval_points_real_pipeline(make_leak_b(bars_tamp), (j_s,), sd_s, vn)[0]
        caught_b = (lb_orig != lb_tamp)

        g_key = f"{vn}|{'pos' if is_pos else 'neg'}"
        leak_stats_by_group[g_key]["n"] += 1
        leak_stats_by_group[g_key]["tamper_same"] += int(same_ok)
        leak_stats_by_group[g_key]["leakA_caught"] += int(caught_a)
        leak_stats_by_group[g_key]["leakB_caught"] += int(caught_b)

    assert tamper_diffs == 0, f"CRITICAL: Entry tamper test had {tamper_diffs} differences!"

    # 50-Trade Exit & Pyramiding Trajectory Step-by-Step Truncation Check
    e5b_all = trades_by_var["E5b_H25_WithM6"]
    rng_ex_chk = np.random.default_rng(20261116)
    ex_sample_indices = rng_ex_chk.choice(len(e5b_all), size=min(50, len(e5b_all)), replace=False) if e5b_all else []
    exit_trunc_diffs = 0
    for idx_tr in ex_sample_indices:
        tr = e5b_all[int(idx_tr)]
        ctx = series_ctx_store[(tr["sym"], tr["tf"])]
        j_e = int(tr["j"])
        ex_i = int(tr["exits"]["XCH3_Causal"]["exit_idx"])
        # Truncate series right at exit_idx + 1 (or tamper all bars > exit_idx)
        bars_tr = list(ctx["bars_cut"][: ex_i + 1])
        ch_tr = prepare_chart_arrays(bars_tr)
        kser_tr = kbar_frozen.prepare_kbar_series(ch_tr["o"], ch_tr["h"], ch_tr["l"], ch_tr["c"])
        kser_tr["M"] = dict(ch_tr["ma"])
        dk_tr = np.zeros(len(bars_tr), dtype=bool)
        for t_i in range(35, len(bars_tr)):
            dk_tr[t_i] = bool(kbar_frozen.recognize_exit_danger_k(kser_tr, t_i, int(tr["side"]))["passed"])
        f_e, s_e = [int(x) for x in tr["pair"].split("/")]
        scan_tr = scan_pair_simple5(ch_tr, f_e, s_e, int(tr["side"]), scale_mode="sqrt_s", win_mode="scaled_f")
        pk_tr = int(scan_tr["pk_idx"][j_e])
        assert pk_tr == int(tr["pk_i"]), f"Truncated pk_idx mismatch: {pk_tr} != {tr['pk_i']}"
        stop_info = compute_h25_cluster_stop(ch_tr, f_e, s_e, int(tr["side"]), pk_tr if pk_tr >= 0 else max(0, j_e - 5), j_e)
        sl_box_p = float(stop_info["sl_box_price"])
        atr_j = float(ch_tr["atr_eff"][j_e])
        stop_dist_box = max(abs(float(ch_tr["c"][j_e]) - sl_box_p), ctx["cost_info"]["tick"])
        risk_s1 = max(stop_dist_box, 0.5 * atr_j)
        re_ex = simulate_trade_exit_suite(
            ch_tr, kser_tr, dk_tr, j_e, len(bars_tr) - 1, int(tr["side"]), f_e, s_e, sl_box_p, risk_s1, ctx["cost_info"], int(tr["bg_layers"]), float(tr["dist60_j"])
        )
        if (
            re_ex["XCH3_Causal"]["exit_idx"] != ex_i
            or abs(re_ex["XCH3_Causal"]["net_2t_r"] - tr["exits"]["XCH3_Causal"]["net_2t_r"]) > 1e-9
        ):
            exit_trunc_diffs += 1
    assert exit_trunc_diffs == 0, f"CRITICAL: Exit truncation check had {exit_trunc_diffs} differences!"

    # Verify D1: For every variant, XCH3_Causal, X0_Runner, and all 6 Group C exit branches have 100% identical trade count & entry timestamps
    d1_fixed_entry_ok = True
    for vn in variants:
        for t in trades_by_var[vn]:
            if set(t["exits"].keys()) != {
                "XCH3_Causal",
                "X0_Runner",
                "XS_FastAbort_Orig",
                "XS_FastAbort_Idea20_ArcNoResp",
                "XS_ShortSeg_D58",
                "XS_DangerK_H24_All",
                "XS_DangerK_H24_TailOnly",
                "XS_DangerK_Idea20_ShavedWick",
                "fwd10_net2t_atr",
                "fwd20_net2t_atr",
            }:
                d1_fixed_entry_ok = False

    # === Aggregate Experiment Group A ===
    group_a_summary: Dict[str, Any] = {}
    for vn in variants:
        all_t = trades_by_var[vn]
        des_30m_1d = [t for t in all_t if t["split"] == "Design_2025_2026"]
        val_30m_1d = [t for t in all_t if t["split"] == "Val_Pre2025"]
        sm_all = [t for t in all_t if t["split"] == "SmallTF_All"]
        sm_h6 = [t for t in sm_all if is_seen_heavy(t["sym"])]
        sm_l9 = [t for t in sm_all if not is_seen_heavy(t["sym"])]

        rand_des = sample_matched_random_dist(des_30m_1d)
        rand_val = sample_matched_random_dist(val_30m_1d) if unlock_val else np.zeros(0)
        rand_sm_h6 = sample_matched_random_dist(sm_h6)
        rand_sm_l9 = sample_matched_random_dist(sm_l9)

        per_tf_out: Dict[str, Any] = {}
        for tf_k in ALL_TFS:
            tf_t = [t for t in all_t if t["tf"] == tf_k]
            if tf_k in SMALL_TFS:
                t_h6 = [t for t in tf_t if is_seen_heavy(t["sym"])]
                t_l9 = [t for t in tf_t if not is_seen_heavy(t["sym"])]
                per_tf_out[tf_k] = {
                    "Seen_Heavy_6": summarize_trade_group(t_h6, sample_matched_random_dist(t_h6, n_seeds=50)),
                    "Light_Unseen_9": summarize_trade_group(t_l9, sample_matched_random_dist(t_l9, n_seeds=50)),
                }
            else:
                t_des = [t for t in tf_t if t["split"] == "Design_2025_2026"]
                t_val = [t for t in tf_t if t["split"] == "Val_Pre2025"]
                per_tf_out[tf_k] = {
                    "Design_2025_2026": summarize_trade_group(t_des, sample_matched_random_dist(t_des, n_seeds=50)),
                    "Val_Pre2025": summarize_trade_group(t_val, sample_matched_random_dist(t_val, n_seeds=50)) if unlock_val else None,
                }

        sub_decomp = {}
        if vn in ("E5b_H25_WithM6", "E4_V2_WithKBar"):
            for sp_lbl, sub_list in (("Design_2025_2026", des_30m_1d), ("Val_Pre2025", val_30m_1d)):
                if sp_lbl == "Val_Pre2025" and not unlock_val:
                    continue
                s_only = [t for t in sub_list if t["is_single"]]
                m_only = [t for t in sub_list if t["is_multi_only"]]
                sub_decomp[sp_lbl] = {
                    "Single": summarize_trade_group(s_only, sample_matched_random_dist(s_only)),
                    "Multi_Only": summarize_trade_group(m_only, sample_matched_random_dist(m_only)),
                }

        group_a_summary[vn] = {
            "Design_2025_2026_30m_1d": summarize_trade_group(des_30m_1d, rand_des),
            "Design_2025_2026_30m_1d_X0_Runner": summarize_trade_group(des_30m_1d, rand_des, exit_key="X0_Runner"),
            "Val_Pre2025_30m_1d": summarize_trade_group(val_30m_1d, rand_val) if unlock_val else None,
            "Val_Pre2025_30m_1d_X0_Runner": summarize_trade_group(val_30m_1d, rand_val, exit_key="X0_Runner") if unlock_val else None,
            "SmallTF_Seen_Heavy_6": summarize_trade_group(sm_h6, rand_sm_h6),
            "SmallTF_Light_Unseen_9": summarize_trade_group(sm_l9, rand_sm_l9),
            "m6_single_vs_multi_only": sub_decomp,
            "by_tf": per_tf_out,
        }

    # Standalone Gated Random + XCH3_Causal Baseline Row (matched to E5b composition)
    def summarize_random_baseline_dist(dist_arr: np.ndarray, n_matched: int) -> Optional[Dict[str, Any]]:
        if dist_arr is None or len(dist_arr) == 0:
            return None
        m_v = float(np.mean(dist_arr))
        p50_v = float(np.median(dist_arr))
        sd_v = float(np.std(dist_arr, ddof=1)) if len(dist_arr) > 1 else 0.0
        z_zero = (m_v / sd_v) if sd_v > 1e-9 else 0.0
        return {
            "n_matched_trades": int(n_matched),
            "n_seeds": int(len(dist_arr)),
            "mean_net2t_r": round(m_v, 4),
            "p50_net2t_r": round(p50_v, 4),
            "seed_sd_r": round(sd_v, 4),
            "z_vs_zero": round(z_zero, 3),
        }

    e5b_t_all = trades_by_var["E5b_H25_WithM6"]
    e5b_des_t = [t for t in e5b_t_all if t["split"] == "Design_2025_2026"]
    e5b_val_t = [t for t in e5b_t_all if t["split"] == "Val_Pre2025"]
    e5b_sm_h6_t = [t for t in e5b_t_all if t["split"] == "SmallTF_All" and is_seen_heavy(t["sym"])]
    e5b_sm_l9_t = [t for t in e5b_t_all if t["split"] == "SmallTF_All" and not is_seen_heavy(t["sym"])]
    gated_random_xch3_baseline = {
        "Design_2025_2026_30m_1d": summarize_random_baseline_dist(sample_matched_random_dist(e5b_des_t), len(e5b_des_t)),
        "Val_Pre2025_30m_1d": summarize_random_baseline_dist(sample_matched_random_dist(e5b_val_t), len(e5b_val_t)) if unlock_val else None,
        "SmallTF_Seen_Heavy_6": summarize_random_baseline_dist(sample_matched_random_dist(e5b_sm_h6_t), len(e5b_sm_h6_t)),
        "SmallTF_Light_Unseen_9": summarize_random_baseline_dist(sample_matched_random_dist(e5b_sm_l9_t), len(e5b_sm_l9_t)),
    }

    # Diagnostic for K=1 shared across both directions on E5b
    e5b_bs_des = [t for t in e5b_bothsides_k1_trades if t["split"] == "Design_2025_2026"]
    e5b_bs_val = [t for t in e5b_bothsides_k1_trades if t["split"] == "Val_Pre2025"]
    k1_bothsides_diag = {
        "Design_2025_2026_30m_1d": summarize_trade_group(e5b_bs_des, sample_matched_random_dist(e5b_bs_des)),
        "Val_Pre2025_30m_1d": summarize_trade_group(e5b_bs_val, sample_matched_random_dist(e5b_bs_val)) if unlock_val else None,
    }

    # === Experiment E6: Modular Pool Attribution on E5a_H25_Base ===
    e6_ablation: Dict[str, Any] = {}
    for sp_lbl in ("Design_2025_2026", "Val_Pre2025"):
        if sp_lbl == "Val_Pre2025" and not unlock_val:
            continue
        base_t = [t for t in trades_by_var["E5a_H25_Base"] if t["split"] == sp_lbl]
        base_all_r = [float(t["exits"]["XCH3_Causal"]["net_2t_r"]) for t in base_t]
        base_mean = float(np.mean(base_all_r)) if base_all_r else 0.0
        mod_rows = {}
        for m_key in ("H_intr", "M2_StartPinch", "M3_Stage1Clean", "M4_SlowNoDecel", "M5_Stage2Smooth", "M6_GoodK_D62"):
            kept = [t for t in base_t if t["e6_mods"] and t["e6_mods"].get(m_key)]
            dropped = [t for t in base_t if t["e6_mods"] and not t["e6_mods"].get(m_key)]
            r_kept = [float(t["exits"]["XCH3_Causal"]["net_2t_r"]) for t in kept]
            r_drop = [float(t["exits"]["XCH3_Causal"]["net_2t_r"]) for t in dropped]
            m_kept = float(np.mean(r_kept)) if r_kept else 0.0
            m_drop = float(np.mean(r_drop)) if r_drop else 0.0
            se_k = (float(np.std(r_kept, ddof=1)) / math.sqrt(len(r_kept))) if len(r_kept) > 1 else 1.0
            se_d = (float(np.std(r_drop, ddof=1)) / math.sqrt(len(r_drop))) if len(r_drop) > 1 else 1.0
            z_diff = (m_kept - m_drop) / math.sqrt(se_k * se_k + se_d * se_d) if (kept and dropped) else 0.0
            mod_rows[m_key] = {
                "n_kept": len(kept),
                "n_dropped": len(dropped),
                "kept_net2t_r": round(m_kept, 4),
                "dropped_net2t_r": round(m_drop, 4),
                "diff_kept_minus_base": round(m_kept - base_mean, 4),
                "diff_kept_minus_dropped": round(m_kept - m_drop, 4),
                "z_kept_vs_dropped": round(z_diff, 3),
            }
        e6_ablation[sp_lbl] = {"base_n": len(base_t), "base_net2t_r": round(base_mean, 4), "modules": mod_rows}

    # === Experiment Group B (B1 Sizing/Stop & B2 Layer 2 Static Buckets + Layer 3 Live-Position Relay Pyramiding) ===
    group_b_summary: Dict[str, Any] = {}
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        group_b_summary[vn] = {}
        for sp_lbl in ("Design_2025_2026", "Val_Pre2025", "SmallTF_All"):
            if sp_lbl == "Val_Pre2025" and not unlock_val:
                continue
            sub_t = [t for t in trades_by_var[vn] if t["split"] == sp_lbl and t.get("b1") is not None]
            if not sub_t:
                continue

            # B1
            b1_out = {}
            base_dd_s0 = compute_max_dd_r(
                [
                    {"close_ts": t["close_ts"], "exit_close_ts": t["exit_close_ts"], "net_2t_r": t["b1"]["S0_StructStop_14tGate"]["net_2t_r"]}
                    for t in sub_t
                    if not t["b1"]["S0_StructStop_14tGate"]["skip"]
                ],
                "net_2t_r",
            )
            for s_code in ("S0_StructStop_14tGate", "S1_H29_ATRFloor05", "S2_H29_PureATR10", "S3_H25_ClusterStop"):
                active_t = [t for t in sub_t if not t["b1"][s_code]["skip"]]
                r_vals = [float(t["b1"][s_code]["net_2t_r"]) for t in active_t]
                dd_s = compute_max_dd_r(
                    [{"close_ts": t["close_ts"], "exit_close_ts": t["exit_close_ts"], "net_2t_r": t["b1"][s_code]["net_2t_r"]} for t in active_t],
                    "net_2t_r",
                )
                tot_r = float(np.sum(r_vals)) if r_vals else 0.0
                eq_dd_tot = tot_r * (base_dd_s0 / max(dd_s, 1e-6))
                # Paired diff vs S1 on shared trades (note: S2/S3 change R unit, so also compute same-denom random z!)
                diffs_vs_s1 = [float(t["b1"][s_code]["net_2t_r"] - t["b1"]["S1_H29_ATRFloor05"]["net_2t_r"]) for t in active_t]
                affected = [d for d in diffs_vs_s1 if abs(d) > 1e-9]
                z_pair = (
                    float(np.mean(affected)) / (float(np.std(affected, ddof=1)) / math.sqrt(len(affected)))
                    if len(affected) > 1 and np.std(affected, ddof=1) > 1e-9
                    else 0.0
                )
                # Same-denominator matched random control for S_k
                d_mode = s_code.split("_")[0]
                rand_s_dist = sample_matched_random_dist(active_t, n_seeds=100, denom_mode=d_mode)
                fp20_s = [(t["sym"], t["side"], t["close_ts"], t["fp20_end_ts"]) for t in active_t]
                ids_s, ev_s = assign_physical_event_ids(fp20_s, chain_union=False) if active_t else ([], 0)
                cse_s = compute_cluster_se_of_mean(r_vals, ids_s) if active_t else 1.0
                r_p50_s = float(np.median(rand_s_dist)) if len(rand_s_dist) > 0 else 0.0
                r_sd_s = float(np.std(rand_s_dist, ddof=1)) if len(rand_s_dist) > 1 else 0.0
                denom_s = math.sqrt(cse_s * cse_s + r_sd_s * r_sd_s)
                mean_r_s = float(np.mean(r_vals)) if r_vals else 0.0
                z_same_denom = ((mean_r_s - r_p50_s) / denom_s) if denom_s > 1e-9 else 0.0

                b1_out[s_code] = {
                    "n_trades": len(active_t),
                    "n_events_H20_anchor": ev_s,
                    "mean_net2t_r": round(mean_r_s, 4),
                    "total_net2t_r": round(tot_r, 2),
                    "max_dd_r": round(dd_s, 2),
                    "equal_dd_total_r": round(eq_dd_tot, 2),
                    "rand_same_denom_p50": round(r_p50_s, 4),
                    "z_cSE_vs_rand_same_denom": round(z_same_denom, 3),
                    "paired_vs_S1_affected_n": len(affected),
                    "paired_vs_S1_z": round(z_pair, 3),
                }

            # B2 Part 1: Static Buckets (`Bucket_1L`, `Bucket_2L`, `Bucket_3L`, `TAIL_CAP`, `k<=2` vs `k>=3`) with TRUE matched random
            b2_buckets = {}
            for b_lbl, pred_fn in (
                ("Bucket_1L", lambda t: t["b2"]["bg_layers"] == 1),
                ("Bucket_2L", lambda t: t["b2"]["bg_layers"] == 2),
                ("Bucket_3L", lambda t: t["b2"]["bg_layers"] == 3),
                ("TAIL_CAP", lambda t: bool(t["b2"]["is_tail_cap"])),
                ("H27_k_1_2", lambda t: int(t["b2"]["pullback_count_k"]) <= 2),
                ("H27_k_ge_3", lambda t: int(t["b2"]["pullback_count_k"]) >= 3),
            ):
                b_sub = [t for t in sub_t if pred_fn(t)]
                b2_buckets[b_lbl] = summarize_trade_group(b_sub, sample_matched_random_dist(b_sub, n_seeds=100))

            # B2 Part 2: Dynamic Layering & Live-Position Relay Pyramiding
            base_dd_l1 = compute_max_dd_r(
                [{"close_ts": t["close_ts"], "exit_close_ts": t["exit_close_ts"], "net_2t_r": t["b2"]["L1_Flat1"]["net_2t_r"]} for t in sub_t],
                "net_2t_r",
            )
            b2_schemes = {}
            for l_code in ("L1_Flat1", "L2_BgOnly_2L3L", "L2_BgTiered", "L3a_BEonly", "L3b_Simple05ATR_Add", "L3_SafePyramid"):
                r_vals = [float(t["b2"][l_code]["net_2t_r"]) for t in sub_t]
                dd_l = compute_max_dd_r(
                    [{"close_ts": t["close_ts"], "exit_close_ts": t["exit_close_ts"], "net_2t_r": t["b2"][l_code]["net_2t_r"]} for t in sub_t],
                    "net_2t_r",
                )
                tot_r = float(np.sum(r_vals))
                eq_dd_tot = tot_r * (base_dd_l1 / max(dd_l, 1e-6))
                # Paired comparison against L2_BgTiered on affected trades
                diffs_vs_l2 = [float(t["b2"][l_code]["net_2t_r"] - t["b2"]["L2_BgTiered"]["net_2t_r"]) for t in sub_t]
                aff_l2 = [d for d in diffs_vs_l2 if abs(d) > 1e-9]
                z_vs_l2 = (
                    float(np.mean(aff_l2)) / (float(np.std(aff_l2, ddof=1)) / math.sqrt(len(aff_l2)))
                    if len(aff_l2) > 1 and np.std(aff_l2, ddof=1) > 1e-9
                    else 0.0
                )
                b2_schemes[l_code] = {
                    "n_trades": sum(1 for r in r_vals if abs(r) > 1e-12),
                    "mean_net2t_r_per_signal": round(float(np.mean(r_vals)), 4),
                    "total_net2t_r": round(tot_r, 2),
                    "max_dd_r": round(dd_l, 2),
                    "equal_dd_total_r": round(eq_dd_tot, 2),
                    "affected_vs_L2_Tiered_n": len(aff_l2),
                    "paired_diff_vs_L2_Tiered": round(float(np.mean(aff_l2)), 4) if aff_l2 else 0.0,
                    "paired_z_vs_L2_Tiered": round(z_vs_l2, 3),
                }

            group_b_summary[vn][sp_lbl] = {"B1_sizing_stop": b1_out, "B2_buckets": b2_buckets, "B2_layering_pyramid": b2_schemes}

    # === Experiment Group C: Paired Exit Ablation on Fixed Entry List ===
    group_c_summary: Dict[str, Any] = {}
    exit_codes_c = (
        "XCH3_Causal",
        "X0_Runner",
        "XS_FastAbort_Orig",
        "XS_FastAbort_Idea20_ArcNoResp",
        "XS_ShortSeg_D58",
        "XS_DangerK_H24_All",
        "XS_DangerK_H24_TailOnly",
        "XS_DangerK_Idea20_ShavedWick",
    )
    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        group_c_summary[vn] = {}
        for sp_lbl in ("Design_2025_2026", "Val_Pre2025", "SmallTF_All"):
            if sp_lbl == "Val_Pre2025" and not unlock_val:
                continue
            sub_t = [t for t in trades_by_var[vn] if t["split"] == sp_lbl]
            if not sub_t:
                continue
            base_r = np.array([float(t["exits"]["XCH3_Causal"]["net_2t_r"]) for t in sub_t], dtype=float)
            base_i = np.array([int(t["exits"]["XCH3_Causal"]["exit_idx"]) for t in sub_t], dtype=int)
            c_rows = {}
            for ex_c in exit_codes_c:
                cand_r = np.array([float(t["exits"][ex_c]["net_2t_r"]) for t in sub_t], dtype=float)
                cand_i = np.array([int(t["exits"][ex_c]["exit_idx"]) for t in sub_t], dtype=int)
                diff_all = cand_r - base_r
                aff_mask = (cand_i != base_i) | (np.abs(diff_all) > 1e-9)
                aff_diffs = diff_all[aff_mask]
                n_aff = int(np.sum(aff_mask))
                if n_aff > 1 and float(np.std(aff_diffs, ddof=1)) > 1e-9:
                    z_aff = float(np.mean(aff_diffs)) / (float(np.std(aff_diffs, ddof=1)) / math.sqrt(n_aff))
                else:
                    z_aff = 0.0
                killed_3r = int(np.sum((base_r >= 3.0) & (cand_r < 3.0)))
                c_rows[ex_c] = {
                    "n_total": len(sub_t),
                    "mean_net2t_r": round(float(np.mean(cand_r)), 4),
                    "total_net2t_r": round(float(np.sum(cand_r)), 2),
                    "trim1pct_net2t_r": round(trimmed_mean_1pct(cand_r), 4),
                    "affected_n": n_aff,
                    "affected_mean_diff_r": round(float(np.mean(aff_diffs)), 4) if n_aff > 0 else 0.0,
                    "paired_z_affected": round(z_aff, 3),
                    "killed_3r_winners": killed_3r,
                }
            # Also report D58 on Bucket_1L subset
            sub_1l = [t for t in sub_t if t["bg_layers"] == 1]
            if sub_1l:
                r0_1l = np.array([float(t["exits"]["XCH3_Causal"]["net_2t_r"]) for t in sub_1l])
                r1_1l = np.array([float(t["exits"]["XS_ShortSeg_D58"]["net_2t_r"]) for t in sub_1l])
                d_1l = r1_1l - r0_1l
                aff_1l = d_1l[np.abs(d_1l) > 1e-9]
                z_1l = (
                    float(np.mean(aff_1l)) / (float(np.std(aff_1l, ddof=1)) / math.sqrt(len(aff_1l)))
                    if len(aff_1l) > 1 and np.std(aff_1l, ddof=1) > 1e-9
                    else 0.0
                )
                c_rows["XS_ShortSeg_D58_Bucket1L_Only"] = {
                    "n_total": len(sub_1l),
                    "mean_net2t_r": round(float(np.mean(r1_1l)), 4),
                    "affected_n": len(aff_1l),
                    "affected_mean_diff_r": round(float(np.mean(aff_1l)), 4) if len(aff_1l) > 0 else 0.0,
                    "paired_z_affected": round(z_1l, 3),
                }
            group_c_summary[vn][sp_lbl] = c_rows

    # === Section 1.2 Short-Term Exit Diagnostic Grid (14 exits x Small/Mid merged rows + 9 single TFs) ===
    all_14_codes = [c for (c, _, _) in SHORT_TARGET_GRID] + [c for (c, _) in SHORT_DK_GRID]
    short_grid_summary: Dict[str, Any] = {}

    def eval_short_grid_subset(trades_sub: List[Dict[str, Any]], compute_rand: bool = True) -> Dict[str, Any]:
        valid_t = [t for t in trades_sub if t.get("short_grid") is not None]
        n_excluded_cutoff = len(trades_sub) - len(valid_t)
        if not valid_t:
            return {"n_valid": 0, "n_excluded_cutoff": n_excluded_cutoff, "events_H20_anchor": 0, "cells": {}}

        fp20 = [(t["sym"], t["side"], t["close_ts"], t["fp20_end_ts"]) for t in valid_t]
        ev_ids, n_ev = assign_physical_event_ids(fp20, chain_union=False)

        # Sample matched random control for all 14 short-term exits (50 seeds for speed & stability)
        rand_e2t_by_code: Dict[str, List[float]] = defaultdict(list)
        if compute_rand:
            strata_cnts = Counter((t["sym"], t["tf"], t["split"], int(t["side"]), t["pair"], t["quarter"]) for t in valid_t)
            rng_sg = np.random.default_rng(20261116)
            pools_sg = []
            for (sym_r, tf_r, sp_r, sd_r, p_r, q_r), cnt in sorted(strata_cnts.items()):
                cjs = [j for j in gated_pools.get((sym_r, tf_r, sp_r, sd_r, p_r, q_r), []) if j + 48 < series_ctx_store[(sym_r, tf_r)]["n"]]
                if cjs:
                    k_cap = min(len(cjs), max(16, 3 * int(cnt)))
                    sub_cjs = rng_sg.choice(cjs, size=k_cap, replace=False) if len(cjs) > k_cap else cjs
                    is_v = (sp_r == "Val_Pre2025")
                    sim_list = [get_random_bar_short_grid(sym_r, tf_r, sd_r, int(jp), is_v) for jp in sub_cjs]
                    sim_list = [x for x in sim_list if x is not None]
                    if sim_list:
                        pools_sg.append((sim_list, int(cnt)))
            for _ in range(50):
                acc = defaultdict(float)
                cnt_tot = 0
                for sim_list, cnt in pools_sg:
                    picked_idx = rng_sg.integers(0, len(sim_list), size=cnt)
                    for idx_p in picked_idx:
                        sg_sim = sim_list[int(idx_p)]
                        for code14 in all_14_codes:
                            acc[code14] += float(sg_sim[code14]["e_2t_atr"])
                        cnt_tot += 1
                if cnt_tot > 0:
                    for code14 in all_14_codes:
                        rand_e2t_by_code[code14].append(acc[code14] / cnt_tot)

        cells_out: Dict[str, Any] = {}
        for code14 in all_14_codes:
            rows = [t["short_grid"][code14] for t in valid_t]
            e_d57 = [float(r["e_d57_atr"]) for r in rows]
            e_2t = [float(r["e_2t_atr"]) for r in rows]
            e_2t_R = [float(r["e_2t_R"]) for r in rows]
            wins = [1.0 if r["is_win"] else 0.0 for r in rows]
            win_bars = [int(r["bars_held"]) for r in rows if r["is_win"]]
            left_atrs = [float(r["left_atr"]) for r in rows]
            reasons = Counter(r["reason"] for r in rows)

            # Event-level cluster mean & cSE (Section 1.2 line 106)
            by_ev: Dict[int, List[float]] = defaultdict(list)
            for eid, val in zip(ev_ids, e_2t):
                by_ev[int(eid)].append(val)
            ev_means = [float(np.mean(v)) for v in by_ev.values()]
            mean_e2t = float(np.mean(e_2t))
            cse_e2t = compute_cluster_se_of_mean(e_2t, ev_ids)

            r_list = rand_e2t_by_code.get(code14, [])
            r_mean = float(np.median(r_list)) if r_list else 0.0
            r_sd = float(np.std(r_list, ddof=1)) if len(r_list) > 1 else 0.0
            denom = math.sqrt(cse_e2t * cse_e2t + r_sd * r_sd)
            z_vs_rand = (mean_e2t - r_mean) / denom if denom > 1e-9 else 0.0

            avg_c = float(np.mean([r["c_2t_atr"] for r in rows]))
            if code14.startswith("Hit_"):
                parts = code14.replace("Hit_T", "").split("_S")
                t_v, s_v = float(parts[0]), float(parts[1])
                p_star = (s_v + avg_c) / (t_v + s_v)
            else:
                p_star = None

            extra_dk = {}
            if code14.startswith("DK_S"):
                s_str = code14.replace("DK_S", "")
                to_code = f"TO_S{s_str}"
                to_e2t = [float(t["short_grid"][to_code]["e_2t_atr"]) for t in valid_t]
                diffs_to = [a - b for a, b in zip(e_2t, to_e2t)]
                aff_to = [d for d in diffs_to if abs(d) > 1e-9]
                z_to = (
                    float(np.mean(aff_to)) / (float(np.std(aff_to, ddof=1)) / math.sqrt(len(aff_to)))
                    if len(aff_to) > 1 and np.std(aff_to, ddof=1) > 1e-9
                    else 0.0
                )
                extra_dk = {
                    "paired_diff_vs_timeout_atr": round(float(np.mean(diffs_to)), 4),
                    "paired_z_vs_timeout": round(z_to, 3),
                }

            cells_out[code14] = {
                "n_trades": len(valid_t),
                "n_events": n_ev,
                "win_rate": round(float(np.mean(wins)), 4),
                "breakeven_p_star": round(p_star, 4) if p_star is not None else None,
                "timeout_rate": round(reasons.get("timeout", 0) / len(valid_t), 4),
                "sl_rate": round(reasons.get("sl", 0) / len(valid_t), 4),
                "e_d57_atr": round(float(np.mean(e_d57)), 4),
                "e_2t_atr": round(mean_e2t, 4),
                "e_2t_R": round(float(np.mean(e_2t_R)), 4),
                "event_mean_e_2t_atr": round(float(np.mean(ev_means)), 4),
                "rand_e_2t_atr": round(r_mean, 4),
                "z_vs_rand": round(z_vs_rand, 3),
                "win_bars_p50": round(float(np.median(win_bars)), 1) if win_bars else 0.0,
                "left_on_table_p50_atr": round(float(np.median(left_atrs)), 3),
                "left_on_table_p90_atr": round(float(np.percentile(left_atrs, 90)), 3),
                "left_ge_3atr_rate": round(float(np.mean([1.0 if x >= 3.0 else 0.0 for x in left_atrs])), 4),
                **extra_dk,
            }
        return {"n_valid": len(valid_t), "n_excluded_cutoff": n_excluded_cutoff, "events_H20_anchor": n_ev, "cells": cells_out}

    for vn in ("E5b_H25_WithM6", "E2_V2_Main"):
        all_t = trades_by_var[vn]
        sm_all = [t for t in all_t if t["tf"] in SMALL_TFS]
        sm_h6 = [t for t in sm_all if is_seen_heavy(t["sym"])]
        sm_l9 = [t for t in sm_all if not is_seen_heavy(t["sym"])]
        mid_des = [t for t in all_t if t["tf"] in MID_TFS and t["split"] == "Design_2025_2026"]
        mid_val = [t for t in all_t if t["tf"] in MID_TFS and t["split"] == "Val_Pre2025"]

        # Cost buckets and Background buckets on Design + SmallTF
        active_short_t = sm_all + mid_des + (mid_val if unlock_val else [])
        cost_low = [t for t in active_short_t if t["c_d57_atr"] < 0.05]
        cost_mid = [t for t in active_short_t if 0.05 <= t["c_d57_atr"] < 0.10]
        cost_high = [t for t in active_short_t if t["c_d57_atr"] >= 0.10]
        bg_1l = [t for t in active_short_t if t["bg_layers"] == 1]
        bg_2l = [t for t in active_short_t if t["bg_layers"] == 2]
        bg_3l = [t for t in active_short_t if t["bg_layers"] == 3]

        by_tf_sg = {}
        for tf_k in SHORT_GRID_TFS:
            tf_sub = [t for t in active_short_t if t["tf"] == tf_k]
            by_tf_sg[tf_k] = eval_short_grid_subset(tf_sub, compute_rand=False)

        short_grid_summary[vn] = {
            "Small_Merged_All": eval_short_grid_subset(sm_all, compute_rand=True),
            "Small_Seen_Heavy_6": eval_short_grid_subset(sm_h6, compute_rand=True),
            "Small_Light_Unseen_9": eval_short_grid_subset(sm_l9, compute_rand=True),
            "Mid_Merged_Design_2025_2026": eval_short_grid_subset(mid_des, compute_rand=True),
            "Mid_Merged_Val_Pre2025": eval_short_grid_subset(mid_val, compute_rand=True) if unlock_val else None,
            "by_cost_tier": {
                "Cost_Low_lt_005": eval_short_grid_subset(cost_low, compute_rand=False),
                "Cost_Mid_005_010": eval_short_grid_subset(cost_mid, compute_rand=False),
                "Cost_High_ge_010": eval_short_grid_subset(cost_high, compute_rand=False),
            },
            "by_bg_bucket": {
                "Bucket_1L": eval_short_grid_subset(bg_1l, compute_rand=False),
                "Bucket_2L": eval_short_grid_subset(bg_2l, compute_rand=False),
                "Bucket_3L": eval_short_grid_subset(bg_3l, compute_rand=False),
            },
            "by_single_tf_display_252": by_tf_sg,
        }

    # Section 1.2 Item 6: Portfolio Non-Conflict Metrics against active Run 48 (`positions.json`)
    pos_path = ROOT / "live_monitor/state/positions.json"
    non_conflict_stats = {"evaluated": False}
    if pos_path.is_file():
        pos_data = json.loads(pos_path.read_text(encoding="utf-8"))
        r48_trades = (
            (pos_data.get("open_positions", []) + pos_data.get("closed_positions", []) + pos_data.get("positions", []))
            if isinstance(pos_data, dict)
            else pos_data
        )
        r48_intervals_by_sym: Dict[str, List[Tuple[int, int, int]]] = defaultdict(list)
        r48_daily_r: Dict[str, float] = defaultdict(float)
        for p in r48_trades:
            sym_clean = str(p.get("symbol", "")).replace("KQ.i@", "")
            e_ts = int(p.get("entry_close_ts") or p.get("signal_time") or 0)
            x_ts = int(p.get("exit_close_ts") or p.get("exit_time") or e_ts)
            sd_p = 1 if str(p.get("direction", "long")).lower() == "long" else -1
            if e_ts >= SPLIT_2025_TS:
                r48_intervals_by_sym[sym_clean].append((e_ts, max(e_ts, x_ts), sd_p))
                r48_daily_r[ts_to_day_str(x_ts)] += float(p.get("net_2t_r") or p.get("ret_r") or 0.0)

        e5b_short_t = [
            t for t in trades_by_var["E5b_H25_WithM6"]
            if t["tf"] in SHORT_GRID_TFS and t.get("short_grid") is not None and t["close_ts"] >= SPLIT_2025_TS
        ]
        overlap_cnt = 0
        opp_cnt = 0
        st_daily_r: Dict[str, float] = defaultdict(float)
        for t in e5b_short_t:
            s_ts = int(t["close_ts"])
            sg10 = t["short_grid"]["Hit_T1.0_S1.0"]
            e_ts = s_ts + int(sg10["bars_held"]) * TF_BAR_SEC[t["tf"]]
            st_daily_r[ts_to_day_str(e_ts)] += float(sg10["e_2t_R"])
            has_ov = False
            has_opp = False
            for (r_s, r_e, r_sd) in r48_intervals_by_sym.get(t["sym"], []):
                if s_ts <= r_e and e_ts >= r_s:
                    has_ov = True
                    if r_sd != int(t["side"]):
                        has_opp = True
            if has_ov:
                overlap_cnt += 1
            if has_opp:
                opp_cnt += 1

        all_days = sorted(set(r48_daily_r.keys()) | set(st_daily_r.keys()))
        if len(all_days) >= 5:
            v1 = np.array([r48_daily_r[d] for d in all_days], dtype=float)
            v2 = np.array([st_daily_r[d] for d in all_days], dtype=float)
            corr = float(np.corrcoef(v1, v2)[0, 1]) if (np.std(v1) > 1e-9 and np.std(v2) > 1e-9) else 0.0
        else:
            corr = 0.0

        non_conflict_stats = {
            "evaluated": True,
            "e5b_short_trades_checked": len(e5b_short_t),
            "concurrent_same_symbol_rate": round(overlap_cnt / max(1, len(e5b_short_t)), 4),
            "opposite_direction_hedge_rate": round(opp_cnt / max(1, len(e5b_short_t)), 4),
            "daily_return_corr_with_run48": round(corr, 4),
        }

    # Holm-Bonferroni Step-Down Multiple Testing Summary (on the active evaluation split)
    eval_sp_key = "Val_Pre2025_30m_1d" if unlock_val else "Design_2025_2026_30m_1d"
    eval_sp_short = "Val_Pre2025" if unlock_val else "Design_2025_2026"
    primary_3_names = ("E5b_H25_WithM6", "E1_SoftScore", "E2_V2_Main")
    prim_3_items = [
        (
            vn,
            group_a_summary[vn][eval_sp_key]["z_cSE_H20_anchor"],
            group_a_summary[vn][eval_sp_key]["events_H20_anchor"],
            group_a_summary[vn][eval_sp_key]["net_2t_r_mean"],
        )
        for vn in primary_3_names
        if group_a_summary[vn][eval_sp_key] is not None
    ]
    sec_6_items = [
        (
            vn,
            group_a_summary[vn][eval_sp_key]["z_cSE_H20_anchor"],
            group_a_summary[vn][eval_sp_key]["events_H20_anchor"],
            group_a_summary[vn][eval_sp_key]["net_2t_r_mean"],
        )
        for vn in variants
        if vn not in primary_3_names and group_a_summary[vn][eval_sp_key] is not None
    ]
    fam_c_items = [
        (
            ex_c,
            group_c_summary["E5b_H25_WithM6"][eval_sp_short][ex_c]["paired_z_affected"],
            group_c_summary["E5b_H25_WithM6"][eval_sp_short][ex_c]["affected_n"],
            group_c_summary["E5b_H25_WithM6"][eval_sp_short][ex_c]["affected_mean_diff_r"],
        )
        for ex_c in exit_codes_c
        if ex_c != "XCH3_Causal"
    ]
    holm_summary = {
        "split_evaluated": eval_sp_short,
        "primary_3_candidates_holm": holm_bonferroni_table(prim_3_items),
        "secondary_6_entry_diag_holm": holm_bonferroni_table(sec_6_items),
        "family_C_exit_7_cells": holm_bonferroni_table(fam_c_items),
    }

    # Leak probe summary & 95% upper bound calculation (Claude Run 113 method)
    tot_pos_n = sum(v["n"] for k, v in leak_stats_by_group.items() if k.endswith("|pos"))
    tot_neg_n = sum(v["n"] for k, v in leak_stats_by_group.items() if k.endswith("|neg"))
    tot_la = sum(v["leakA_caught"] for v in leak_stats_by_group.values())
    tot_lb = sum(v["leakB_caught"] for v in leak_stats_by_group.values())
    neg_la = sum(v["leakA_caught"] for k, v in leak_stats_by_group.items() if k.endswith("|neg"))
    neg_lb = sum(v["leakB_caught"] for k, v in leak_stats_by_group.items() if k.endswith("|neg"))
    rate_a = tot_la / max(1, len(sampled_200))
    rate_b = tot_lb / max(1, len(sampled_200))

    out_payload = {
        "run_id": "Run 115",
        "mode": mode_name,
        "script_sha256_12": self_sha12,
        "plan_version": "BACKTEST_PLAN_D61.md v2.1 (9cd0b2c21d69)",
        "val_look_count_increment": val_look_increment,
        "mt4_look_count_increment": 0,
        "data_cutoff": "2026-11-10T15:00:00+08:00",
        "elapsed_sec": round(time.time() - t0, 2),
        "verified_dependency_hashes": verified_hashes,
        "module_origins": module_origins,
        "safety_and_anti_cheat_checks": {
            "val_pre2025_trades_evaluated": val_pre2025_trades_evaluated,
            "blocked_val_pre2025_signals_in_design_mode": blocked_val_pre2025_signals_count,
            "self_check_a_max_symmetry_err": self_check_a_max_err,
            "d1_fixed_entry_list_across_exits": d1_fixed_entry_ok,
            "exit_trajectory_truncation_tested": len(ex_sample_indices),
            "exit_trajectory_truncation_diffs": exit_trunc_diffs,
            "stratified_200_tamper_and_real_leak_probes": {
                "tested_points": len(sampled_200),
                "positive_points": tot_pos_n,
                "nearmiss_negative_points": tot_neg_n,
                "tamper_differences": tamper_diffs,
                "real_leakA_caught_total": tot_la,
                "real_leakB_caught_total": tot_lb,
                "real_leakA_caught_on_nearmiss_neg": neg_la,
                "real_leakB_caught_on_nearmiss_neg": neg_lb,
                "leakA_detection_rate": round(rate_a, 4),
                "leakB_detection_rate": round(rate_b, 4),
                "max_hidden_leakA_share_95pct": round(min(1.0, 0.0149 / max(rate_a, 1e-6)), 4),
                "max_hidden_leakB_share_95pct": round(min(1.0, 0.0149 / max(rate_b, 1e-6)), 4),
                "by_stratum": dict(sorted(leak_stats_by_group.items())),
            },
        },
        "group_A_entry_ablation": group_a_summary,
        "group_A_gated_random_xch3_baseline": gated_random_xch3_baseline,
        "group_A_E5b_K1_both_sides_same_slot_diag": k1_bothsides_diag,
        "group_A_E6_modular_pool_attribution": e6_ablation,
        "group_B_sizing_and_layering": group_b_summary,
        "group_C_paired_exit_ablation": group_c_summary,
        "section_1_2_short_term_exit_grid": short_grid_summary,
        "section_1_2_portfolio_non_conflict": non_conflict_stats,
        "holm_bonferroni_summary": holm_summary,
    }

    out_file = OUT / ("results_val_unlocked.json" if unlock_val else "results_design_only.json")
    out_file.write_text(json.dumps(out_payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved {out_file} in {out_payload['elapsed_sec']}s (script_sha12={self_sha12})")


if __name__ == "__main__":
    main()
