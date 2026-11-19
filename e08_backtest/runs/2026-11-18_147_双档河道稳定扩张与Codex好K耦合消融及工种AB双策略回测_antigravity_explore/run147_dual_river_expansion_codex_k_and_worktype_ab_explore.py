#!/usr/bin/env python3
"""
Run 147 Explore (`2026-11-18`):
  1) Module 0: Causal truncation + mirror symmetry checks, 18 STR-V2-0012 samples & fair enrichment,
     and full STR-V2-0012 entry sample recall (Pool V0 vs Fix1+Fix2).
  2) Module 1: ZP_SubV single-variable ablation (+RiverExpand, +CodexF2, +AllowM10DipM20) + marginal blocked sets.
  3) Module 2: NR-Pool 1 deadlock fixes (B1 reset, broke_spine realign unlock, strict_expand5b, CodexF2) + marginal sets.
  4) Module 3: Base 3 (U3/PG120/Run48) river-expansion ablation vs matched 20-seed random,
     AND WorkType A (BigTrend Wait3R) vs WorkType B (non-BigTrend MA20-35 expand + Codex F2/F4)
     with Exit comparison: Wait3R vs StepBE vs FastClose2R vs DynamicPromote (Way A) vs ContFail (Way B),
     plus D-70 BigTrend/PureSWave/Chop entry-location attribution vs matched random.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import time
import warnings
import zlib
from collections import defaultdict
from multiprocessing import Pool
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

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
RUN131_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_131_暴利大单与打脸单推进力对决及分仓滚动与超短分型回测_antigravity_explore"
RUN132_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_132_无参数回调谷状态机与几何位置比及延续失败离场对决_antigravity_explore"
RUN133_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_133_回调谷状态机次高谷底切分修复与零常数超短及Run48_D6立档_antigravity_explore"
RUN134_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_134_MA35至60趋势池三分支回调与青少年旺盛期序数窗及跨周期接力回测_antigravity_explore"
RUN135_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_135_Pool1状态机修复与Pool1至3三池同构扩展及跨池叠加接力回测_antigravity_explore"
RUN137_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "2026-11-18_137_Pool1v3跳空穿透与B3A次谷解锁修复及S0526至S0528消融回测_antigravity_explore"
SAMPLE_INTAKE_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"
MT4_002_DIR = PROJECT_ROOT / "e08_backtest" / "runs" / "mt4_runs" / "2026-11-18_MT4-002_trend_decomposition_and_multitf_portfolio_antigravity"

for p in (
    PROJECT_ROOT, LIVE_DIR, UI_DIR, RUN123_DIR, RUN124_DIR, RUN125_DIR,
    RUN128_DIR, RUN131_DIR, RUN132_DIR, RUN133_DIR, RUN134_DIR, RUN135_DIR,
    RUN137_DIR, SAMPLE_INTAKE_DIR, MT4_002_DIR,
):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import run123_strend_3stage_and_standalone_accounts as r123  # noqa: E402
import run124_ma20_straight_ma35_arc_small_tf_explore as r124  # noqa: E402
import run125_universal_spine_and_1to4_lots_explore as r125  # noqa: E402
import run128_lego_matrix_and_fractal_strend_explore as r128  # noqa: E402
import run131_fat_tail_push_split_roll_and_3m5m_sniper_explore as r131  # noqa: E402
import run132_zero_param_valley_geometry_and_cont_fail_explore as r132  # noqa: E402
import run133_subvalley_reset_and_shadow_d65_benchmark_explore as r133  # noqa: E402
import run134_ma35_60_pool1_three_branches_and_youth_window_explore as r134  # noqa: E402
import run135_pool1_v2_and_pool123_stack_relay_explore as r135  # noqa: E402
import run137_pool1_v3_gap_pierce_and_b3a_subvalley_explore as r137  # noqa: E402
import sample_intake as si  # noqa: E402
import shadow_strategy_ledger as ssl  # noqa: E402
import mt4_002_trend_decomposition_and_multitf_portfolio as m2  # noqa: E402

core = r123.core
CUTOFF_STR = r131.CUTOFF_STR
CUTOFF_TS = r131.CUTOFF_TS
SPLIT_2025_TS = r131.SPLIT_2025_TS
FORWARD_FREEZE_TS = ssl.FORWARD_FREEZE_TS
SMALL_TFS_SET = r131.SMALL_TFS_SET
LOWCOST6_ROOTS = set(r131.LOWCOST6_ROOTS)
TIER_WEIGHTS = r131.TIER_WEIGHTS

LOAD_TFS: Tuple[str, ...] = ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m")

SAMPLES_18: Tuple[Tuple[str, str], ...] = (
    ("MA35-50/60", "S-0175"), ("MA35-50/60", "S-0498"), ("MA35-50/60", "S-0499"),
    ("MA35-50/60", "S-0500"), ("MA35-50/60", "S-0521"), ("MA35-50/60", "S-0522"),
    ("MA35-50/60", "S-0526"), ("MA35-50/60", "S-0527"), ("MA35-50/60", "S-0528"),
    ("MA35-50/60", "S-0557"), ("MA35-50/60", "S-0558"), ("MA35-50/60", "S-0559"),
    ("MA35-50/60", "S-0560"), ("MA35-50/60", "S-0566"), ("MA35-50/60", "S-0569"),
    ("MA20-35", "S-0532"), ("MA20-35", "S-0571"), ("MA20-35", "S-0573"),
)


def _prepare_full_ch(bars: Sequence[Dict[str, Any]], prep: Optional[Dict[str, Any]] = None) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    if prep is None:
        prep = core.prepare_series(bars, include_long_mas=True)
    core.ensure_long_mas(prep, (50, 120, 168, 300, 600))
    ch = r123.prepare_chart_arrays(bars)
    r124.ensure_extra_mas(ch, periods=r125.EXTRA_SPINE_MAS)
    r131._ensure_ma3(ch)
    r134._ensure_ma50(ch)
    for p_l in (120, 168, 300):
        ch["ma"][p_l] = np.array([float(v) if v is not None else np.nan for v in prep["M"][p_l]], dtype=float)
    return ch, prep


def compute_regime_and_k_masks(ch: Dict[str, Any], tick: float, side: int) -> Dict[str, np.ndarray]:
    """
    Strictly causal, exact mirror-symmetric per-bar boolean masks in mirrored long coordinates:
      - macro_big_trend: MA35 > MA60 > MA120, v35>0, v60>0, v120>0, d5_g35_60 > 0
      - local_m20_35_expand: MA20 > MA35, v20>0, v35>0, d5_g20_35 > 0
      - dual_river_expand: local_m20_35_expand OR (MA35>MA60, v35>0, v60>0, d5_g35_60 > 0)
      - codex_f2_any: c[j] > o[j] and exists counter k in [j-6..j-1] (c[k] < o[k]) with c[j] > o[k]
      - w_close_25: pro-trend bar with (h[j] - c[j]) / (h[j] - l[j]) <= 0.25
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    n = len(c)
    at_safe = np.maximum(np.where(np.isfinite(atr) & (atr > 0.0), atr, 2.0 * tick), 2.0 * tick)
    m20, m35, m60, m120 = ma[20], ma[35], ma[60], ma[120]

    g20_35 = (m20 - m35) / at_safe
    g35_60 = (m35 - m60) / at_safe

    macro_big = np.zeros(n, dtype=bool)
    local_20_35 = np.zeros(n, dtype=bool)
    dual_expand = np.zeros(n, dtype=bool)
    codex_f2 = np.zeros(n, dtype=bool)
    w_close_25 = np.zeros(n, dtype=bool)

    for j in range(6, n):
        m20j, m35j, m60j = float(m20[j]), float(m35[j]), float(m60[j])
        if np.isfinite(g20_35[j]) and np.isfinite(g20_35[j - 5]):
            if (m20j > m35j) and (m20j > float(m20[j - 1])) and (m35j > float(m35[j - 1])) and (g20_35[j] > g20_35[j - 5]):
                local_20_35[j] = True
        river_35_60 = False
        if np.isfinite(g35_60[j]) and np.isfinite(g35_60[j - 5]):
            if (m35j > m60j) and (m35j > float(m35[j - 1])) and (m60j > float(m60[j - 1])) and (g35_60[j] > g35_60[j - 5]):
                river_35_60 = True
        dual_expand[j] = local_20_35[j] or river_35_60

        m120j = float(m120[j])
        if river_35_60 and np.isfinite(m120j) and np.isfinite(m120[j - 1]):
            if (m60j > m120j) and (m120j > float(m120[j - 1])):
                macro_big[j] = True

        cj, oj, hj, lj = float(c[j]), float(o[j]), float(h[j]), float(l[j])
        if cj > oj:
            rng = hj - lj
            if rng > 0.0 and (hj - cj) / rng <= 0.25 + 1e-12:
                w_close_25[j] = True
            for k in range(max(0, j - 6), j):
                if float(c[k]) < float(o[k]) and cj > float(o[k]):
                    codex_f2[j] = True
                    break

    return {
        "macro_big": macro_big,
        "local_20_35": local_20_35,
        "dual_expand": dual_expand,
        "codex_f2": codex_f2,
        "w_close_25": w_close_25,
    }


def scan_zp_relaxed_m10dip(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    min_j: int = 125,
) -> List[Dict[str, Any]]:
    """
    Zero-param SubValley state machine permitting temporary MA10 <= MA20 pullbacks
    ONLY when slow river MA35 > MA50 > MA60 is firm & 5-bar expanding (d5_g35_60 > 0) and C > MA35, MA5 > MA35.
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m5, m10, m20, m35, m50, m60 = ma[5], ma[10], ma[20], ma[35], ma[50], ma[60]
    n = len(c)
    out: List[Dict[str, Any]] = []
    if n <= min_j + 5:
        return out
    at_safe = np.maximum(np.where(np.isfinite(atr) & (atr > 0.0), atr, 2.0 * tick), 2.0 * tick)
    g35_60 = (m35 - m60) / at_safe

    wave_B = float("nan")
    in_pb = False
    pb_C = float("inf")
    sub_C = float("inf")
    sub_had_close_below_ma5 = False
    recovered_above_ma5 = False
    trend_active = False

    for j in range(65, n):
        atr_j = float(atr[j])
        m5_j, m10_j, m20_j, m35_j, m50_j, m60_j = float(m5[j]), float(m10[j]), float(m20[j]), float(m35[j]), float(m50[j]), float(m60[j])
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(g35_60[j - 5])):
            trend_active = False
            in_pb = False
            continue
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        slow_river_ok = (
            (m35_j > m50_j > m60_j)
            and (m35_j > float(m35[j - 1]))
            and (m50_j > float(m50[j - 1]))
            and (m60_j > float(m60[j - 1]))
            and (g35_60[j] > g35_60[j - 5])
            and (m5_j > m35_j)
            and (cj > m35_j)
        )
        rainbow_struct = (m10_j > m20_j > m35_j) and (cj > m35_j) and (m20_j > float(m20[j - 1])) and (m35_j > float(m35[j - 1]))
        if not (rainbow_struct or slow_river_ok):
            trend_active = False
            in_pb = False
            continue

        if not trend_active:
            trend_active = True
            wave_B = hj
            in_pb = False
            continue

        if not in_pb:
            if hj >= wave_B:
                wave_B = hj
            if (cj <= m5_j) or (cj < oj and lj <= m5_j):
                in_pb = True
                pb_C = lj
                sub_C = lj
                sub_had_close_below_ma5 = (cj <= m5_j)
                recovered_above_ma5 = False
        else:
            if recovered_above_ma5 and ((cj <= m5_j) or (cj < oj and lj <= m5_j)):
                sub_C = lj
                sub_had_close_below_ma5 = (cj <= m5_j)
                recovered_above_ma5 = False
            else:
                if lj < sub_C:
                    sub_C = lj
                if (cj <= m5_j) or (cj <= float(c[j - 1])):
                    sub_had_close_below_ma5 = True
            if lj < pb_C:
                pb_C = lj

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
                if sub_had_close_below_ma5 and pierce_ma5 and candle_pure and accel_both and (cj > m10_j):
                    rv = r123.compute_river_state_ch(ch, j, side)
                    if rv != "counter_river_headwind":
                        valley_low = min(sub_C, lj)
                        stop_dist = max(cj - (valley_low - tick), 2.0 * tick)
                        sl_p_long = cj - stop_dist
                        sl_p_real = sl_p_long if side == 1 else -sl_p_long
                        stop_atr = stop_dist / atr_j
                        if stop_atr <= 2.5 + 1e-9:
                            out.append({
                                "j": int(j),
                                "side": int(side),
                                "sl_p": float(sl_p_real),
                                "stop_dist": float(stop_dist),
                                "stop_ticks": float(stop_dist / tick),
                                "stop_atr": float(stop_atr),
                                "risk": float(max(stop_dist, 0.5 * atr_j, tick)),
                                "rv": rv,
                            })
            if cj > wave_B:
                wave_B = hj
                in_pb = False
            elif cj > m5_j:
                recovered_above_ma5 = True
    return out


def scan_pool_ablation(
    ch: Dict[str, Any],
    tick: float,
    side: int,
    *,
    p_sub: int = 5,
    p_in: int = 10,
    p_anchor: int = 20,
    p_spine: int = 35,
    p_slow: int = 50,
    p_outer: int = 60,
    min_j: int = 125,
    fix_b1_b3a_reset: bool = False,
    fix_brokespine_realign: bool = False,
    strict_expand5b: bool = False,
) -> List[Dict[str, Any]]:
    """
    Pool scanner starting from Run 135 `scan_pool_v2` (all flags False -> bit-identical to V0),
    with 3 single-variable architectural fixes:
      - fix_b1_b3a_reset: resets deep_fired_b1 & sh_fired when pullback reaches deeper extreme lj < low
      - fix_brokespine_realign: unlocks deep_broke_spine when aligned_ok & expand_5b & slopes firm
      - strict_expand5b: youth_spine requires true 5-bar expansion expand_5b (no OR accel_dsp)
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3 = ma[3]
    m_sub, m_in, m_anc, m_sp, m_sl, m_out = ma[p_sub], ma[p_in], ma[p_anchor], ma[p_spine], ma[p_slow], ma[p_outer]
    n = len(c)
    out: List[Dict[str, Any]] = []
    start_idx = max(p_outer + 5, 40)
    if n <= max(start_idx, min_j):
        return out

    age_sp = 0
    dip_anc_ord = 0
    dip_in_ord = 0
    in_dip_anc_ord = False
    in_dip_in_ord = False
    ever_established_above_sp = False
    wave_peak_c = float("-inf")

    deep_active = False
    deep_broke_spine = False
    deep_dsp_bent = False
    deep_anc_bent = False
    deep_low = float("inf")
    deep_fired_b1 = False
    deep_fired_b2a = False
    b2_reclaimed_waiting_b2b = False
    b2b_sub_low = float("inf")
    b2b_dipped_sub = False

    sh_active = False
    sh_low = float("inf")
    sh_danc_bent = False
    sh_dsp_bent = False
    sh_fired = False

    rb_sub_active = False
    rb_sub_C = float("inf")
    rb_had_below_sub = False

    def _reset_all() -> None:
        nonlocal ever_established_above_sp, wave_peak_c, deep_active, deep_broke_spine
        nonlocal deep_dsp_bent, deep_anc_bent, deep_low, deep_fired_b1, deep_fired_b2a
        nonlocal b2_reclaimed_waiting_b2b, b2b_sub_low, b2b_dipped_sub
        nonlocal sh_active, sh_low, sh_danc_bent, sh_dsp_bent, sh_fired
        nonlocal rb_sub_active, rb_sub_C, rb_had_below_sub
        ever_established_above_sp = False
        wave_peak_c = float("-inf")
        deep_active = False
        deep_broke_spine = False
        deep_dsp_bent = False
        deep_anc_bent = False
        deep_low = float("inf")
        deep_fired_b1 = False
        deep_fired_b2a = False
        b2_reclaimed_waiting_b2b = False
        b2b_sub_low = float("inf")
        b2b_dipped_sub = False
        sh_active = False
        sh_low = float("inf")
        sh_danc_bent = False
        sh_dsp_bent = False
        sh_fired = False
        rb_sub_active = False
        rb_sub_C = float("inf")
        rb_had_below_sub = False

    has_sh_corridor = (p_in < p_anchor)
    has_sub_distinct = (p_sub > 3)

    for j in range(start_idx, n):
        atr_j = float(atr[j])
        m3j, msubj, minj, mancj, mspj, mslj, moutj = (
            float(m3[j]), float(m_sub[j]), float(m_in[j]), float(m_anc[j]), float(m_sp[j]), float(m_sl[j]), float(m_out[j])
        )
        if not (np.isfinite(atr_j) and atr_j > 0.0 and np.isfinite(moutj) and np.isfinite(m_out[j - 5])) or mspj <= mslj:
            age_sp = 0
            dip_anc_ord = 0
            dip_in_ord = 0
            in_dip_anc_ord = False
            in_dip_in_ord = False
            _reset_all()
            continue

        age_sp += 1
        oj, hj, lj, cj = float(o[j]), float(h[j]), float(l[j]), float(c[j])
        if m3j > mspj and msubj > mspj:
            ever_established_above_sp = True
        if not ever_established_above_sp:
            continue

        if msubj < mancj or (not has_sub_distinct and m3j < mancj):
            if not in_dip_anc_ord:
                dip_anc_ord += 1
                in_dip_anc_ord = True
        else:
            in_dip_anc_ord = False

        if m3j < minj:
            if not in_dip_in_ord:
                dip_in_ord += 1
                in_dip_in_ord = True
        else:
            in_dip_in_ord = False

        dm3 = m3j - float(m3[j - 1])
        dmsub = msubj - float(m_sub[j - 1])
        dmsub_prev = float(m_sub[j - 1]) - float(m_sub[j - 2])
        dmin = minj - float(m_in[j - 1])
        dmin_prev = float(m_in[j - 1]) - float(m_in[j - 2])
        dmanc = mancj - float(m_anc[j - 1])
        dmsp = mspj - float(m_sp[j - 1])
        dmsl = mslj - float(m_sl[j - 1])
        dmout = moutj - float(m_out[j - 1])

        pro_bar = cj > oj
        body = abs(cj - oj)
        lower_wick = max(0.0, min(oj, cj) - lj)
        sweep_low = lj
        pierce_list_anc = (m3j, msubj, minj, mancj) if has_sh_corridor else (m3j, msubj, mancj)
        pierced_anc = sum(1 for val in pierce_list_anc if sweep_low <= val <= hj and cj > val)
        pierced_in = sum(1 for val in (m3j, msubj, minj) if sweep_low <= val <= hj and cj > val)

        pool_firm_now = (dmsp > 0.0) and (dmsl > 0.0) and (dmout > 0.0) and (cj > mspj)
        expand_5b = (mspj - moutj) > (float(m_sp[j - 5]) - float(m_out[j - 5]))
        accel_dsp = dmsp > (float(m_sp[j - 5]) - float(m_sp[j - 6]))
        youth_spine = expand_5b if strict_expand5b else (expand_5b or accel_dsp)

        def _emit(branch: str, sl_raw: float) -> None:
            if j < min_j:
                return
            sl_p = (sl_raw - tick) if side == 1 else -(sl_raw - tick)
            entry_p = cj if side == 1 else -cj
            risk = abs(entry_p - sl_p)
            if risk <= tick:
                return
            y_strict = (dip_anc_ord <= 1 and (dip_in_ord <= 2 if branch == "B3B" else True) and youth_spine)
            out.append({
                "j": j,
                "side": side,
                "branch": branch,
                "entry_p": entry_p,
                "sl_p": sl_p,
                "risk": risk,
                "stop_ticks": risk / tick,
                "stop_atr": risk / atr_j,
                "age_sp": age_sp,
                "dip_anc_ord": dip_anc_ord,
                "dip_in_ord": dip_in_ord,
                "youth_spine": youth_spine,
                "youth_strict": y_strict,
                "rv": r123.compute_river_state_ch(ch, j, side),
            })

        aligned_ok = (msubj > minj > mancj > mspj) if has_sh_corridor else (msubj > mancj > mspj)
        if deep_broke_spine and (not deep_active) and aligned_ok and (dmin > 0.0) and (dmanc > 0.0):
            if (cj > wave_peak_c) or (fix_brokespine_realign and dmsp > 0.0 and expand_5b):
                deep_broke_spine = False
        if not deep_active and m3j > mancj and msubj > mancj:
            wave_peak_c = max(wave_peak_c, cj)

        if not deep_active:
            if (m3j < mancj or msubj < mancj) and dmsp > 0.0:
                deep_active = True
                if m3j <= mspj or msubj <= mspj:
                    deep_broke_spine = True
                deep_dsp_bent = False
                deep_anc_bent = (dmanc <= 0.0)
                deep_low = min(lj, float(l[j - 1]))
                deep_fired_b1 = False
                deep_fired_b2a = False
                b2_reclaimed_waiting_b2b = False
        else:
            if fix_b1_b3a_reset and lj < deep_low:
                if deep_fired_b1:
                    deep_fired_b1 = False
                if deep_fired_b2a:
                    deep_fired_b2a = False
            deep_low = min(deep_low, lj)
            if m3j <= mspj or msubj <= mspj:
                deep_broke_spine = True
            if dmsp <= 0.0:
                deep_dsp_bent = True
            if dmanc <= 0.0:
                deep_anc_bent = True

            if pool_firm_now and (not deep_broke_spine) and (not deep_dsp_bent):
                if not deep_anc_bent and (not deep_fired_b1) and pro_bar and cj > mancj:
                    need_pierce = 4 if has_sh_corridor else 3
                    reclaim_b1 = (m3j > mancj and float(m3[j - 1]) <= float(m_anc[j - 1])) or (pierced_anc >= need_pierce)
                    if reclaim_b1:
                        _emit("B1", deep_low)
                        deep_fired_b1 = True
                if deep_anc_bent and (not deep_fired_b2a) and cj > mancj:
                    need_pierce = 4 if has_sh_corridor else 3
                    cross_sub_anc = (msubj > mancj and float(m_sub[j - 1]) <= float(m_anc[j - 1]))
                    pierce_reclaim = pro_bar and (pierced_anc >= need_pierce)
                    if cross_sub_anc or pierce_reclaim:
                        _emit("B2A", deep_low)
                        deep_fired_b2a = True
                        b2_reclaimed_waiting_b2b = True
                        b2b_sub_low = lj
                        b2b_dipped_sub = False

            if m3j > mancj and msubj > mancj and float(m3[j - 1]) > float(m_anc[j - 1]) and float(m_sub[j - 1]) > float(m_anc[j - 1]):
                if deep_broke_spine:
                    b2_reclaimed_waiting_b2b = False
                deep_active = False

        if b2_reclaimed_waiting_b2b:
            if msubj <= mspj or m3j <= mspj or deep_broke_spine:
                b2_reclaimed_waiting_b2b = False
            else:
                if lj < msubj or cj < msubj or m3j < msubj:
                    b2b_dipped_sub = True
                    b2b_sub_low = min(b2b_sub_low, lj)
                elif b2b_dipped_sub and dmanc > 0.0 and pool_firm_now and pro_bar and cj > msubj and cj > mancj:
                    if (m3j > msubj) and (dm3 > 0.0 and dmsub > 0.0):
                        _emit("B2B", b2b_sub_low)
                        b2_reclaimed_waiting_b2b = False

        if has_sh_corridor:
            both_above_anc = (m3j > mancj) and (msubj > mancj) and (not deep_broke_spine)
            if not both_above_anc or deep_active:
                sh_active = False
            else:
                if not sh_active:
                    if (m3j < minj or msubj < minj) and dmanc > 0.0 and dmsp > 0.0:
                        sh_active = True
                        sh_low = min(lj, float(l[j - 1]))
                        sh_danc_bent = (dmanc <= 0.0)
                        sh_dsp_bent = (dmsp <= 0.0)
                        sh_fired = False
                else:
                    if fix_b1_b3a_reset and sh_fired and lj < sh_low:
                        sh_fired = False
                    sh_low = min(sh_low, lj)
                    if dmanc <= 0.0:
                        sh_danc_bent = True
                    if dmsp <= 0.0:
                        sh_dsp_bent = True
                    if pool_firm_now and (not sh_danc_bent) and (not sh_dsp_bent) and (not sh_fired) and pro_bar and cj > minj and cj > msubj:
                        reclaim_3a = (m3j > minj and float(m3[j - 1]) <= float(m_in[j - 1])) or (pierced_in >= 3)
                        if reclaim_3a:
                            _emit("B3A", sh_low)
                            sh_fired = True
                    if m3j > minj and msubj > minj and float(m3[j - 1]) > float(m_in[j - 1]):
                        sh_active = False

        chain_rb = (
            (msubj > minj) and (minj > mancj) and (mancj > mspj) and (mspj > mslj)
            if has_sh_corridor
            else (msubj > mancj) and (mancj > mspj) and (mspj > mslj)
        )
        grand_rainbow = (
            pool_firm_now and (not deep_broke_spine) and dmanc > 0.0 and dmin > 0.0 and chain_rb and (m3j >= minj)
        )
        if not grand_rainbow:
            rb_sub_active = False
            rb_had_below_sub = False
        else:
            if lj <= msubj or m3j < msubj:
                if not rb_sub_active:
                    rb_sub_active = True
                    rb_sub_C = lj
                    rb_had_below_sub = (cj <= msubj or lj < msubj)
                else:
                    rb_sub_C = min(rb_sub_C, lj)
                    if cj <= msubj or lj < msubj:
                        rb_had_below_sub = True
            if rb_sub_active and rb_had_below_sub and pro_bar and body > lower_wick and cj > msubj:
                pierce_sub = (lj <= msubj < cj) or (m3j > msubj and float(m3[j - 1]) <= float(m_sub[j - 1]))
                if pierce_sub and (dmsub > max(0.0, dmsub_prev)) and (dmin > max(0.0, dmin_prev)):
                    _emit("B3B", min(rb_sub_C, lj))
                    rb_sub_active = False
                    rb_had_below_sub = False

    return out


def sim_worktype_b_causal(
    ch: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    exit_mode: str,
    danger_mask_side: np.ndarray,
    macro_big_mask_side: np.ndarray,
) -> Dict[str, Any]:
    """
    Strictly causal single-leg exit simulator supporting:
      - Wait3R: X-CH3 (no StepBE, 3-ATR chandelier >= 3R, 48-bar clock)
      - StepBE: +1.4R->-0.35R, +2.0R->+max(0.15R, 2t), >=3R 3-ATR chandelier, 48-bar clock
      - FastClose2R: StepBE + once best_fav>=2.0R, close at open[cur_i+1] on (MA3<MA5 or H-24 Danger K)
      - DynamicPromote: Way A — same as FastClose2R, EXCEPT if at trigger bar cur_i `macro_big_mask[cur_i]` is True,
                        exempt the fast close and keep riding with Wait3R/Chandelier!
      - ContFail_Pure / ContFail_Promo: Way B — once best_fav>=2.0R, 1st MA3<MA5 records H1 without exiting;
                        only on 2nd attempt failing to close > H1 and re-triggering (MA3<MA5 or Danger K),
                        close at open[cur_i+1] (ContFail_Promo also skips exit if macro_big_mask[cur_i]).
    """
    o, h, l, c, atr, ma = r132._mirror_chart_arrays(ch, side)
    m3, m5 = ma[3], ma[5]
    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c[j_entry])
    atr_j = float(atr[j_entry]) if np.isfinite(atr[j_entry]) and atr[j_entry] > 0.0 else 1.0
    sl_p = float(sl_price) if side == 1 else -float(sl_price)
    sl_init_mir = sl_p

    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: Optional[int] = None
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    pending_exit = False
    pending_reason = ""
    reached_2r = False
    promoted_cnt = 0

    cf_phase = 0
    H1 = entry_p

    for cur_i in range(j_entry + 1, end_lim + 1):
        om, hm, lm, cm = float(o[cur_i]), float(h[cur_i]), float(l[cur_i]), float(c[cur_i])
        at_cur = float(atr[cur_i]) if np.isfinite(atr[cur_i]) and atr[cur_i] > 0.0 else atr_j

        if pending_exit:
            final_p, final_i, reason = om, cur_i, pending_reason
            break

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm - entry_p
        if fav > best_fav:
            best_fav = fav
        if best_fav >= 2.0 * r_denom:
            reached_2r = True
        final_p, final_i = cm, cur_i

        if best_fav < 2.0 * r_denom and (cur_i - j_entry) >= 48:
            reason = "stagnant_no2r_48"
            break

        # Stop ratcheting (effective cur_i + 1)
        if exit_mode != "Wait3R":
            if best_fav >= 2.0 * r_denom:
                cand_be = entry_p + max(0.15 * r_denom, 2.0 * tick)
                if cand_be > sl_p:
                    sl_p = cand_be
                    if be_i is None:
                        be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p:
                    sl_p = cand_half

        if best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        # Fast close / DynamicPromote / ContFail checks at close[cur_i] -> pending open[cur_i+1]
        if reached_2r and exit_mode in ("FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo"):
            m3_c, m5_c = float(m3[cur_i]), float(m5[cur_i])
            cross_m3_m5 = np.isfinite(m3_c) and np.isfinite(m5_c) and (m3_c < m5_c)
            danger_k = bool(danger_mask_side[cur_i])
            trig_fast = cross_m3_m5 or danger_k
            is_macro = bool(macro_big_mask_side[cur_i])

            if exit_mode == "FastClose2R":
                if trig_fast:
                    pending_exit, pending_reason = True, "fast2r_m3m5_or_danger"
            elif exit_mode == "DynamicPromote":
                if trig_fast:
                    if not is_macro:
                        pending_exit, pending_reason = True, "fast2r_not_promoted"
                    else:
                        promoted_cnt += 1
            else:  # ContFail_Pure / ContFail_Promo
                if hm > H1:
                    if cf_phase > 0 and cm > H1:
                        cf_phase = 0
                    H1 = hm
                if cf_phase == 0:
                    if cross_m3_m5 or (np.isfinite(m5_c) and cm < m5_c):
                        cf_phase = 1
                elif cf_phase == 1:
                    if np.isfinite(m5_c) and (cm > m5_c or hm > m5_c):
                        cf_phase = 2
                elif cf_phase == 2:
                    if trig_fast:
                        if exit_mode == "ContFail_Promo" and is_macro:
                            promoted_cnt += 1
                        else:
                            pending_exit, pending_reason = True, f"contfail_{exit_mode.lower()}"

    gross_pts = final_p - entry_p
    gross_r = gross_pts / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    d57_p = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"])
    c_d57_r = d57_p / r_denom
    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "promoted_hits": int(promoted_cnt),
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
        "stop_ticks": float(abs(entry_p - sl_init_mir) / tick),
        "risk_pts": float(r_denom),
        "entry_p": float(entry_p if side == 1 else -entry_p),
        "stop_pct": float(r_denom / max(abs(entry_p), 1e-9)),
        "one_lot_risk_rmb": float(r_denom * float(cost_info["multiplier"])),
    }


def _window_any(mask: np.ndarray, back: int, fwd: int) -> np.ndarray:
    n = len(mask)
    cs = np.concatenate([[0], np.cumsum(mask.astype(np.int32))])
    idx = np.arange(n)
    lo = np.clip(idx - back, 0, n)
    hi = np.clip(idx + fwd + 1, 0, n)
    return (cs[hi] - cs[lo]) > 0


def run_module0_selfcheck_and_samples(cost_table: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    """
    1) 30-point causal truncation & mirror symmetry checks across all new operators + sim_worktype_b_causal.
    2) 18 STR-V2-0012 samples hit & fair enrichment (5-bar window baseline).
    3) Full STR-V2-0012 entry sample recall (Pool V0 vs Fix12 vs ZP V4/V5 vs WTA|WTB).
    """
    cinfo = cost_table["SHFE.br"]
    tick = float(cinfo["tick"])
    bars = sorted(core.load_bars("KQ.i@SHFE.br", "10m", data_cutoff=CUTOFF_STR, limit=1000000), key=lambda b: int(b["time"]))[-700:]
    ch_full, prep_full = _prepare_full_ch(bars)
    tc_full = np.array([int(b["time"]) + 600 for b in bars], dtype=np.int64)
    danger_full = r131.precompute_h24_danger_mask(bars)

    def _collect_all(ch_x, bars_x):
        out_m = {}
        for sd in (1, -1):
            rk = compute_regime_and_k_masks(ch_x, tick, sd)
            zp_rel = {(int(s["j"]), round(float(s["sl_p"]), 6)) for s in scan_zp_relaxed_m10dip(ch_x, tick, sd, min_j=125)}
            p1_f12 = {(int(s["j"]), s["branch"], round(float(s["sl_p"]), 6))
                      for s in scan_pool_ablation(ch_x, tick, sd, min_j=125, fix_b1_b3a_reset=True, fix_brokespine_realign=True)}
            out_m[sd] = {"rk": rk, "zp_rel": zp_rel, "p1_f12": p1_f12}
        return out_m

    full_res = _collect_all(ch_full, bars)
    rng = np.random.default_rng(147)
    ks = sorted(int(k) for k in rng.choice(np.arange(260, len(bars) - 20), size=30, replace=False))
    trunc_diffs = 0
    for k in ks:
        sub = bars[: k + 1]
        ch_t, _ = _prepare_full_ch(sub)
        sub_res = _collect_all(ch_t, sub)
        for sd in (1, -1):
            for key in ("macro_big", "local_20_35", "dual_expand", "codex_f2", "w_close_25"):
                if not np.array_equal(full_res[sd]["rk"][key][: k + 1], sub_res[sd]["rk"][key]):
                    trunc_diffs += 1
            if {x for x in full_res[sd]["zp_rel"] if x[0] <= k} != sub_res[sd]["zp_rel"]:
                trunc_diffs += 1
            if {x for x in full_res[sd]["p1_f12"] if x[0] <= k} != sub_res[sd]["p1_f12"]:
                trunc_diffs += 1

    # Mirror symmetry check across signals and exit simulator
    mir = [{"time": b["time"], "open": -float(b["open"]), "high": -float(b["low"]),
            "low": -float(b["high"]), "close": -float(b["close"])} for b in bars]
    ch_mir, _ = _prepare_full_ch(mir)
    danger_mir = r131.precompute_h24_danger_mask(mir)
    mir_res = _collect_all(ch_mir, mir)
    sym_diffs = 0
    for sd in (1, -1):
        for key in ("macro_big", "local_20_35", "dual_expand", "codex_f2", "w_close_25"):
            if not np.array_equal(full_res[sd]["rk"][key], mir_res[-sd]["rk"][key]):
                sym_diffs += 1
        if {(j, -sl) for j, sl in full_res[sd]["zp_rel"]} != mir_res[-sd]["zp_rel"]:
            sym_diffs += 1
        if {(j, br, -sl) for j, br, sl in full_res[sd]["p1_f12"]} != mir_res[-sd]["p1_f12"]:
            sym_diffs += 1

    # Simulator mirror symmetry check across all 5 exit modes
    sim_sym_diff = 0.0
    test_sigs = r133.scan_zero_param_subvalley_resume(ch_full, tick, 1, min_j=125)[:5]
    for s in test_sigs:
        je = int(s["j"])
        if je >= len(bars) - 2:
            continue
        sl_l, rk_l = float(s["sl_p"]), float(s["risk"])
        for exm in ("Wait3R", "StepBE", "FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo"):
            a = sim_worktype_b_causal(ch_full, je, len(bars) - 1, 1, sl_l, rk_l, cinfo, tc_full,
                                      exit_mode=exm, danger_mask_side=danger_full[1],
                                      macro_big_mask_side=full_res[1]["rk"]["macro_big"])
            b = sim_worktype_b_causal(ch_mir, je, len(bars) - 1, -1, -sl_l, rk_l, cinfo, tc_full,
                                      exit_mode=exm, danger_mask_side=danger_mir[-1],
                                      macro_big_mask_side=mir_res[-1]["rk"]["macro_big"])
            sim_sym_diff = max(sim_sym_diff, abs(a["net_2t_r"] - b["net_2t_r"]), abs(a["bars_held"] - b["bars_held"]))

    # 18 samples + full STR-V2-0012 recall
    s0012_dir = next((PROJECT_ROOT / "strategy-research-v2").glob("STR-V2-0012*"))
    samples_dir = s0012_dir / "系统记录/samples"

    def _scan_chart_methods(ch_s: Dict[str, Any], tick_s: float, side_s: int, min_j_s: int) -> Dict[str, np.ndarray]:
        n_s = len(ch_s["c"])
        rk_s = compute_regime_and_k_masks(ch_s, tick_s, side_s)
        zp_v0 = np.zeros(n_s, dtype=bool)
        for x in r133.scan_zero_param_subvalley_resume(ch_s, tick_s, side_s, min_j=min_j_s):
            zp_v0[int(x["j"])] = True
        zp_v5 = zp_v0.copy()
        for x in scan_zp_relaxed_m10dip(ch_s, tick_s, side_s, min_j=min_j_s):
            zp_v5[int(x["j"])] = True
        zp_v5 &= (rk_s["dual_expand"] & rk_s["codex_f2"])

        p1_v0 = np.zeros(n_s, dtype=bool)
        for x in scan_pool_ablation(ch_s, tick_s, side_s, min_j=min_j_s):
            p1_v0[int(x["j"])] = True

        p1_f12 = np.zeros(n_s, dtype=bool)
        for pid, ps, pi, pa, psp, psl, po in r135.POOL_SPECS[:1]:  # P1
            for x in scan_pool_ablation(ch_s, tick_s, side_s, p_sub=ps, p_in=pi, p_anchor=pa,
                                        p_spine=psp, p_slow=psl, p_outer=po, min_j=min_j_s,
                                        fix_b1_b3a_reset=True, fix_brokespine_realign=True):
                p1_f12[int(x["j"])] = True

        p12_f12 = p1_f12.copy()
        for pid, ps, pi, pa, psp, psl, po in r135.POOL_SPECS[1:2]:  # P2
            for x in scan_pool_ablation(ch_s, tick_s, side_s, p_sub=ps, p_in=pi, p_anchor=pa,
                                        p_spine=psp, p_slow=psl, p_outer=po, min_j=min_j_s,
                                        fix_b1_b3a_reset=True, fix_brokespine_realign=True):
                p12_f12[int(x["j"])] = True

        wta = rk_s["macro_big"] & (zp_v5 | p1_f12)
        wtb = (~rk_s["macro_big"]) & rk_s["local_20_35"] & zp_v0 & rk_s["codex_f2"]
        return {
            "ZP_V0": zp_v0,
            "ZP_V5": zp_v5,
            "P1_V0": p1_v0,
            "P1_Fix12": p1_f12,
            "P12_Fix12": p12_f12,
            "WorkType_AB": wta | wtb,
        }

    s18_keys = ("ZP_V0", "ZP_V5", "P1_V0", "P1_Fix12", "P12_Fix12", "WorkType_AB")
    s18_hits = {k: 0 for k in s18_keys}
    s18_bg5 = {k: [] for k in s18_keys}
    s18_rows = []
    for grp_lbl, sid in SAMPLES_18:
        smp = json.loads((samples_dir / f"{sid}.json").read_text())
        s_bars = si.load_sample_bars(smp, s0012_dir)
        times = [int(b["time"]) for b in s_bars]
        j_ts = int(smp["main_judgment_time"])
        j_idx = times.index(j_ts) if j_ts in times else int(np.argmin([abs(t - j_ts) for t in times]))
        side_s = 1 if smp["direction"] == "long" else -1
        cid = str(smp["contract_id"])
        root_s = cid.split("@", 1)[-1]
        tick_s = float((cost_table.get(root_s) or {}).get("tick") or max(1e-4, float(s_bars[j_idx]["close"]) * 1e-4))
        ch_s, _ = _prepare_full_ch(s_bars)
        m_dict = _scan_chart_methods(ch_s, tick_s, side_s, max(65, j_idx - 10))
        # Use min_j=65 across the full chart for fair background rate
        m_full = _scan_chart_methods(ch_s, tick_s, side_s, 65)
        elig = np.zeros(len(s_bars), dtype=bool)
        elig[65:] = True
        row_h = {"sample_id": f"STR-V2-0012/{sid}", "cluster": grp_lbl, "symbol": root_s, "tf": smp["timeframe"], "side": side_s}
        for k in s18_keys:
            w5 = _window_any(m_full[k], 2, 2)
            hit = bool(np.any(m_dict[k][max(0, j_idx - 2) : j_idx + 3]))
            s18_hits[k] += int(hit)
            s18_bg5[k].append(float(np.sum(w5 & elig)) / max(1, int(elig.sum())))
            row_h[k] = hit
        s18_rows.append(row_h)

    s18_summary = {}
    for k in s18_keys:
        hr = s18_hits[k] / len(SAMPLES_18)
        bg = float(np.mean(s18_bg5[k]))
        s18_summary[k] = {
            "hits": s18_hits[k],
            "n": len(SAMPLES_18),
            "hit_rate_pct": round(hr * 100.0, 1),
            "bg5_cov_pct": round(bg * 100.0, 1),
            "fair_lift": round(hr / max(bg, 1e-9), 2),
        }

    # Full STR-V2-0012 entry sample recall (Pool1 V0 vs Fix12 vs P12_Fix12 vs WorkType_AB)
    ledger = json.loads((SAMPLE_INTAKE_DIR / "sample_intake_ledger.json").read_text())
    entries = [
        v for v in (ledger.get("samples") or {}).values()
        if v.get("strategy_id") == "STR-V2-0012" and not v.get("deleted") and v.get("purpose", "entry") == "entry"
    ]
    rec_cnt = {k: 0 for k in s18_keys}
    rec_bg = {k: [] for k in s18_keys}
    valid_n = 0
    for v in entries:
        sid_raw = str(v["sample_id"]).split("/", 1)[-1]
        sp = samples_dir / f"{sid_raw}.json"
        if not sp.is_file():
            continue
        smp = json.loads(sp.read_text())
        meta = smp.get("research_meta", {})
        cid = smp.get("contract_id") or meta.get("contract_id") or ""
        side_str = smp.get("direction") or meta.get("direction") or meta.get("manual_direction") or "long"
        if side_str not in ("long", "short"):
            continue
        side_s = 1 if side_str == "long" else -1
        j_ts = smp.get("main_judgment_time") or meta.get("main_judgment_time")
        if not j_ts:
            continue
        j_ts = int(j_ts)
        try:
            s_bars = si.load_sample_bars(smp, s0012_dir)
        except Exception:
            continue
        if len(s_bars) < 75:
            continue
        times = [int(b["time"]) for b in s_bars]
        j_idx = times.index(j_ts) if j_ts in times else int(np.argmin([abs(t - j_ts) for t in times]))
        if j_idx < 65:
            continue
        root_s = cid.split("@", 1)[-1]
        tick_s = float((cost_table.get(root_s) or {}).get("tick") or max(1e-4, float(s_bars[j_idx]["close"]) * 1e-4))
        ch_s, _ = _prepare_full_ch(s_bars)
        m_full = _scan_chart_methods(ch_s, tick_s, side_s, 65)
        elig = np.zeros(len(s_bars), dtype=bool)
        elig[65:] = True
        valid_n += 1
        for k in s18_keys:
            w5 = _window_any(m_full[k], 2, 2)
            rec_bg[k].append(float(np.sum(w5 & elig)) / max(1, int(elig.sum())))
            if bool(np.any(m_full[k][max(0, j_idx - 2) : j_idx + 3])):
                rec_cnt[k] += 1

    full_recall = {}
    for k in s18_keys:
        rr = rec_cnt[k] / max(1, valid_n)
        bg = float(np.mean(rec_bg[k])) if rec_bg[k] else 1e-9
        full_recall[k] = {
            "hits": rec_cnt[k],
            "valid_n": valid_n,
            "recall_pct": round(rr * 100.0, 1),
            "bg5_cov_pct": round(bg * 100.0, 1),
            "fair_lift": round(rr / max(bg, 1e-9), 2),
        }

    if trunc_diffs != 0 or sym_diffs != 0 or sim_sym_diff > 1e-9:
        raise AssertionError(f"Self-check FAILED: trunc={trunc_diffs}, sym={sym_diffs}, sim_sym={sim_sym_diff}")

    return {
        "truncation_points": len(ks),
        "truncation_diffs": trunc_diffs,
        "symmetry_diffs": sym_diffs,
        "sim_symmetry_max_diff": round(sim_sym_diff, 10),
        "samples_18_summary": s18_summary,
        "samples_18_rows": s18_rows,
        "full_s0012_recall": full_recall,
        "passed": True,
    }


def _strip_vals(stat: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(stat)
    for rk in ("net2t", "net_d57"):
        if isinstance(out.get(rk), dict) and "vals" in out[rk]:
            sub = dict(out[rk])
            sub.pop("vals", None)
            out[rk] = sub
    return out


def _k1_select(raw_trades: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not raw_trades:
        return []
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


def _eval_pack(raw: Sequence[Dict[str, Any]], *, t0_override: Optional[int] = None, do_k1: bool = True) -> Dict[str, Any]:
    if not raw:
        return {"Full": {"n_trades": 0}, "Pre2025": {"n_trades": 0}, "Design_2025_2026": {"n_trades": 0}, "Forward": {"n": 0, "sum_2t_r": 0.0}}
    acc = _k1_select(raw) if do_k1 else list(raw)
    if not acc:
        return {"Full": {"n_trades": 0}, "Pre2025": {"n_trades": 0}, "Design_2025_2026": {"n_trades": 0}, "Forward": {"n": 0, "sum_2t_r": 0.0}}
    t_min = min(int(t["entry_close_ts"]) for t in acc) if t0_override is None else int(t0_override)
    full_s = _strip_vals(r123.evaluate_standalone_account(acc, t_min, CUTOFF_TS))
    pre_s = _strip_vals(r123.evaluate_standalone_account(acc, t_min, SPLIT_2025_TS - 1)) if t_min < SPLIT_2025_TS else {"n_trades": 0}
    des_s = _strip_vals(r123.evaluate_standalone_account(acc, max(t_min, SPLIT_2025_TS), CUTOFF_TS))
    fwd_acc = _k1_select([t for t in raw if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]) if do_k1 else [t for t in raw if int(t["entry_close_ts"]) >= FORWARD_FREEZE_TS]
    fwd_n = len(fwd_acc)
    fwd_sum = round(sum(float(t["net_2t_r"]) for t in fwd_acc), 2)
    fwd_wr = round(sum(1 for t in fwd_acc if float(t["net_2t_r"]) > 0) / fwd_n * 100.0, 1) if fwd_n > 0 else 0.0
    return {
        "Full": full_s,
        "Pre2025": pre_s,
        "Design_2025_2026": des_s,
        "Forward": {"n": fwd_n, "wr_pct": fwd_wr, "sum_2t_r": fwd_sum},
    }


def _fat_tail_retain_pct(base_acc: Sequence[Dict[str, Any]], test_acc: Sequence[Dict[str, Any]]) -> float:
    if not base_acc:
        return 100.0
    p95 = float(np.percentile([float(t["net_d57_r"]) for t in base_acc], 95))
    top5 = [t for t in base_acc if float(t["net_d57_r"]) >= p95]
    denom = sum(float(t["net_d57_r"]) for t in top5)
    if denom <= 1e-9:
        return 100.0
    test_keys = {(str(t["sym"]), str(t["tf"]), int(t["side"]), int(t["entry_close_ts"])): float(t["net_d57_r"]) for t in test_acc}
    retained = sum(test_keys.get((str(t["sym"]), str(t["tf"]), int(t["side"]), int(t["entry_close_ts"])), 0.0) for t in top5)
    return round(retained / denom * 100.0, 1)


def _marginal_summary(rows: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(rows)
    if n == 0:
        return {"n": 0, "sum_d57_r": 0.0, "avg_d57_r": 0.0, "sum_2t_r": 0.0, "avg_2t_r": 0.0, "wr_pct": 0.0, "fwd_n": 0, "fwd_2t_r": 0.0}
    sd57 = sum(float(r["net_d57_r"]) for r in rows)
    s2t = sum(float(r["net_2t_r"]) for r in rows)
    wr = sum(1 for r in rows if float(r["net_2t_r"]) > 0) / n * 100.0
    fw = [r for r in rows if int(r["entry_close_ts"]) >= FORWARD_FREEZE_TS]
    return {
        "n": n,
        "sum_d57_r": round(sd57, 2),
        "avg_d57_r": round(sd57 / n, 4),
        "sum_2t_r": round(s2t, 2),
        "avg_2t_r": round(s2t / n, 4),
        "wr_pct": round(wr, 1),
        "fwd_n": len(fw),
        "fwd_2t_r": round(sum(float(r["net_2t_r"]) for r in fw), 2),
    }


def _build_entry_loc_tags(ch: Dict[str, Any], n: int) -> Dict[str, Any]:
    """Label L1_BigTrend (k=10, len>=15, pace>=0.12) and L2_SWave (k=4, len>=5, pace>=0.20) post-hoc segments."""
    l1_segs = m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], 65, k=10.0, min_len=15, min_pace=0.12)
    l2_segs = m2.label_swing_atr(ch["h"], ch["l"], ch["c"], ch["atr_eff"], 65, k=4.0, min_len=5, min_pace=0.20)
    return {
        "l1_segs": l1_segs, "l1_map": m2.build_bar_to_seg_map(n, l1_segs),
        "l2_segs": l2_segs, "l2_map": m2.build_bar_to_seg_map(n, l2_segs),
    }


def _zone_tag(tags: Dict[str, Any], j: int, sd: int) -> str:
    l1_m, l1_s = tags["l1_map"], tags["l1_segs"]
    l2_m, l2_s = tags["l2_map"], tags["l2_segs"]
    in_l1 = (0 <= j < len(l1_m) and l1_m[j] is not None and l1_s[l1_m[j]]["side"] == sd)
    in_l2 = (0 <= j < len(l2_m) and l2_m[j] is not None and l2_s[l2_m[j]]["side"] == sd)
    return "BigTrend_Entry" if in_l1 else ("PureSWave_Entry" if in_l2 else "Chop_Entry")


def process_symbol_worker(args: Tuple[str, Dict[str, float]]) -> Dict[str, Any]:
    root, cost_info = args
    sym = f"KQ.i@{root}"
    tick = float(cost_info["tick"])
    is_lc6 = root in LOWCOST6_ROOTS

    tf_bars: Dict[str, List[Dict[str, Any]]] = {}
    tf_ch: Dict[str, Dict[str, Any]] = {}
    tf_prep: Dict[str, Dict[str, Any]] = {}
    tf_tc: Dict[str, np.ndarray] = {}
    tf_danger: Dict[str, Dict[int, np.ndarray]] = {}
    tf_rk: Dict[Tuple[str, int], Dict[str, np.ndarray]] = {}
    tf_loc: Dict[str, Dict[str, Any]] = {}

    for tf in LOAD_TFS:
        raw = core.load_bars(sym, tf, data_cutoff=CUTOFF_STR, limit=1000000)
        off = r123.TF_CLOSE_OFFSET[tf]
        bars = sorted([b for b in raw if int(b["time"]) + off <= CUTOFF_TS], key=lambda b: int(b["time"]))
        if len(bars) < 140:
            continue
        tf_bars[tf] = bars
        tf_tc[tf] = np.array([int(b["time"]) + off for b in bars], dtype=np.int64)
        ch, prep = _prepare_full_ch(bars)
        tf_ch[tf] = ch
        tf_prep[tf] = prep
        tf_danger[tf] = r131.precompute_h24_danger_mask(bars)
        for sd in (1, -1):
            tf_rk[(tf, sd)] = compute_regime_and_k_masks(ch, tick, sd)
        if tf in ("10m", "15m", "30m", "60m", "120m"):
            tf_loc[tf] = _build_entry_loc_tags(ch, len(bars))

    pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rand_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)

    def _pass_gate(st_t: float, rk: float, gate_mode: str) -> bool:
        cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
        if gate_mode == "LC6":
            return is_lc6 and (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)
        if gate_mode == "All15_CR18":
            return (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)
        if gate_mode == "All15_14t":
            return st_t + 1e-9 >= 14.0
        raise ValueError(gate_mode)

    # ------------------------------------------------------------------
    # Module 1: ZP_SubV Single-Variable Ablation (3m, 5m, 10m, 15m, 30m, 60m)
    # ------------------------------------------------------------------
    for tf in ("3m", "5m", "10m", "15m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        ch, tc, n = tf_ch[tf], tf_tc[tf], len(tf_bars[tf])
        stepbe_cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

        def _get_stepbe(sd: int, j_e: int, sl_p: float, rk: float) -> Dict[str, Any]:
            k = (sd, j_e, round(sl_p, 8))
            if k not in stepbe_cache:
                stepbe_cache[k] = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
            return stepbe_cache[k]

        for sd in (1, -1):
            rk_m = tf_rk[(tf, sd)]
            v0_sigs = r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125)
            v0_js = {int(s["j"]) for s in v0_sigs}
            rel_sigs = scan_zp_relaxed_m10dip(ch, tick, sd, min_j=125)

            for sig in v0_sigs:
                j_e = int(sig["j"])
                if j_e >= n - 1:
                    continue
                st_t, rk = float(sig["stop_ticks"]), float(sig["risk"])
                sl_p = float(sig["sl_p"])
                ex = _get_stepbe(sd, j_e, sl_p, rk)
                zone = _zone_tag(tf_loc[tf], j_e, sd) if tf in tf_loc else "NA"
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"ZP:{tf}",
                       "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex}

                f_exp = bool(rk_m["dual_expand"][j_e])
                f_cf2 = bool(rk_m["codex_f2"][j_e])
                for gm in ("LC6", "All15_14t"):
                    if gm == "LC6" and tf not in ("3m", "5m", "10m", "15m", "30m"):
                        continue
                    if not _pass_gate(st_t, rk, gm):
                        continue
                    buckets = []
                    if tf in ("5m", "10m") and gm == "LC6":
                        buckets.append("ZP_5m10m_LC6")
                    if tf in ("15m", "30m") and gm == "All15_14t":
                        buckets.append("ZP_15m30m_All15")
                    if tf == "10m" and gm == "All15_14t":
                        buckets.append("ZP_10m_All15")
                    if tf == "30m" and gm == "All15_14t":
                        buckets.append("ZP_30m_All15")
                    if tf in ("3m", "5m", "10m") and gm == "LC6":
                        buckets.append("ZP_Small3_10_LC6")
                    for bk in buckets:
                        pools[f"{bk}|V0_Base"].append(rec)
                        if f_exp:
                            pools[f"{bk}|V1_RiverExpand"].append(rec)
                        else:
                            pools[f"{bk}|Blocked_RiverExpand"].append(rec)
                        if f_cf2:
                            pools[f"{bk}|V2_CodexF2"].append(rec)
                        else:
                            pools[f"{bk}|Blocked_CodexF2"].append(rec)
                        if f_exp and f_cf2:
                            pools[f"{bk}|V4_Expand_CodexF2"].append(rec)
                        pools[f"{bk}|V3_AllowM10Dip"].append(rec)
                        if f_exp and f_cf2:
                            pools[f"{bk}|V5_All3"].append(rec)

            for sig in rel_sigs:
                j_e = int(sig["j"])
                if j_e >= n - 1 or j_e in v0_js:
                    continue
                st_t, rk = float(sig["stop_ticks"]), float(sig["risk"])
                sl_p = float(sig["sl_p"])
                ex = _get_stepbe(sd, j_e, sl_p, rk)
                zone = _zone_tag(tf_loc[tf], j_e, sd) if tf in tf_loc else "NA"
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"ZP:{tf}",
                       "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex}
                f_exp = bool(rk_m["dual_expand"][j_e])
                f_cf2 = bool(rk_m["codex_f2"][j_e])
                for gm in ("LC6", "All15_14t"):
                    if gm == "LC6" and tf not in ("3m", "5m", "10m", "15m", "30m"):
                        continue
                    if not _pass_gate(st_t, rk, gm):
                        continue
                    buckets = []
                    if tf in ("5m", "10m") and gm == "LC6":
                        buckets.append("ZP_5m10m_LC6")
                    if tf in ("15m", "30m") and gm == "All15_14t":
                        buckets.append("ZP_15m30m_All15")
                    if tf == "10m" and gm == "All15_14t":
                        buckets.append("ZP_10m_All15")
                    if tf == "30m" and gm == "All15_14t":
                        buckets.append("ZP_30m_All15")
                    if tf in ("3m", "5m", "10m") and gm == "LC6":
                        buckets.append("ZP_Small3_10_LC6")
                    for bk in buckets:
                        pools[f"{bk}|V3_AllowM10Dip"].append(rec)
                        pools[f"{bk}|Added_V3"].append(rec)
                        if f_exp and f_cf2:
                            pools[f"{bk}|V5_All3"].append(rec)

    # ------------------------------------------------------------------
    # Module 2: NR-Pool 1 Single-Variable Fixes (all 8 TFs)
    # ------------------------------------------------------------------
    p1_variants: Tuple[Tuple[str, bool, bool, bool, bool], ...] = (
        ("V0_Base", False, False, False, False),
        ("Fix1_B1Reset", True, False, False, False),
        ("Fix2_SpineRealign", False, True, False, False),
        ("Fix3_StrictExpand5b", False, False, True, False),
        ("Fix4_CodexF2", False, False, False, True),
        ("Fix12_ResetAndRealign", True, True, False, False),
    )
    for tf in LOAD_TFS:
        if tf not in tf_bars:
            continue
        ch, tc, n = tf_ch[tf], tf_tc[tf], len(tf_bars[tf])
        is_small = tf in SMALL_TFS_SET
        p1_cache: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

        def _get_p1_ex(sd: int, j_e: int, sl_p: float, rk: float) -> Dict[str, Any]:
            k = (sd, j_e, round(sl_p, 8))
            if k not in p1_cache:
                p1_cache[k] = r128.sim_xch3_stepbe_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc, step_be=True)
            return p1_cache[k]

        for sd in (1, -1):
            rk_m = tf_rk[(tf, sd)]
            v_sigs_by_name: Dict[str, List[Dict[str, Any]]] = {}
            for vname, fb1, fbr, fse, fcf2 in p1_variants:
                sigs = scan_pool_ablation(ch, tick, sd, min_j=125,
                                          fix_b1_b3a_reset=fb1, fix_brokespine_realign=fbr, strict_expand5b=fse)
                kept = []
                for sig in sigs:
                    j_e = int(sig["j"])
                    if j_e >= n - 1:
                        continue
                    if fcf2 and not bool(rk_m["codex_f2"][j_e]):
                        continue
                    st_t, rk = float(sig["stop_ticks"]), float(sig["risk"])
                    cr = float(cost_info["d57_price"]) / max(rk, 1e-9)
                    pass_14t = (not is_small) or (st_t + 1e-9 >= 14.0)
                    pass_lc6 = is_lc6 and (tf in ("3m", "5m", "10m")) and (st_t + 1e-9 >= 8.0) and (cr <= 0.18 + 1e-9)
                    if not (pass_14t or pass_lc6):
                        continue
                    ex = _get_p1_ex(sd, j_e, float(sig["sl_p"]), rk)
                    rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"P1:{tf}",
                           "side": sd, "j": j_e, "branch": sig["branch"], "youth_strict": bool(sig["youth_strict"]),
                           "entry_close_ts": int(tc[j_e]), "tier": 1, "pass_14t": pass_14t, "pass_lc6": pass_lc6, **ex}
                    kept.append(rec)
                v_sigs_by_name[vname] = kept

            # Populate account pools and exact marginal diffs vs V0_Base
            v0_b3b_lc6 = {(r["j"], r["branch"]) for r in v_sigs_by_name["V0_Base"] if r["pass_lc6"] and r["branch"] == "B3B" and r["youth_strict"]}
            v0_all_14t = {(r["j"], r["branch"]) for r in v_sigs_by_name["V0_Base"] if r["pass_14t"]}
            v0_youth_14t = {(r["j"], r["branch"]) for r in v_sigs_by_name["V0_Base"] if r["pass_14t"] and r["youth_strict"]}

            for vname, _, _, _, _ in p1_variants:
                for r in v_sigs_by_name[vname]:
                    if r["pass_lc6"] and r["branch"] == "B3B" and r["youth_strict"]:
                        pools[f"P1_B3B_LC6_3_10m|{vname}"].append(r)
                    if r["pass_14t"]:
                        pools[f"P1_All_AllTFs|{vname}"].append(r)
                        if tf in ("15m", "30m", "60m"):
                            pools[f"P1_All_Mid15_60m|{vname}"].append(r)
                        if tf in ("120m", "240m"):
                            pools[f"P1_All_Big120_240m|{vname}"].append(r)
                        if r["youth_strict"]:
                            pools[f"P1_Youth_AllTFs|{vname}"].append(r)

            for fn in ("Fix1_B1Reset", "Fix2_SpineRealign", "Fix12_ResetAndRealign"):
                for r in v_sigs_by_name[fn]:
                    if r["pass_14t"] and (r["j"], r["branch"]) not in v0_all_14t:
                        pools[f"P1_Marginal_Added|{fn}"].append(r)
            for fn in ("Fix3_StrictExpand5b", "Fix4_CodexF2"):
                cur_set = {(r["j"], r["branch"]) for r in v_sigs_by_name[fn] if r["pass_14t"]}
                cur_yset = {(r["j"], r["branch"]) for r in v_sigs_by_name[fn] if r["pass_14t"] and r["youth_strict"]}
                for r in v_sigs_by_name["V0_Base"]:
                    if fn == "Fix3_StrictExpand5b":
                        if r["pass_14t"] and r["youth_strict"] and (r["j"], r["branch"]) not in cur_yset:
                            pools[f"P1_Marginal_Blocked|{fn}"].append(r)
                    else:
                        if r["pass_14t"] and (r["j"], r["branch"]) not in cur_set:
                            pools[f"P1_Marginal_Blocked|{fn}"].append(r)

    # ------------------------------------------------------------------
    # Module 3A: Base 3 Environment Ablation (U3 10/30/60m, P-G120 120m, Run48) + Matched Random
    # ------------------------------------------------------------------
    for tf in ("10m", "30m", "60m"):
        if tf not in tf_bars:
            continue
        ch, tc, n = tf_ch[tf], tf_tc[tf], len(tf_bars[tf])
        is_small = tf in SMALL_TFS_SET
        for sd in (1, -1):
            rk_m = tf_rk[(tf, sd)]
            um = r125.compute_universal_masks(ch, sd)
            for j_u in [int(x) for x in (np.where(um["u3"][125 : n - 1])[0] + 125)]:
                sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_u, sd, tick, atr_floor=0.5)
                if is_small and st_ticks + 1e-9 < 14.0:
                    continue
                tier, rv = r125.classify_tier_1to4(ch, j_u, sd)
                if rv == "counter_river_headwind":
                    continue
                ex = r128.sim_xch3_stepbe_causal(ch, j_u, n - 1, sd, float(sl_p), float(r_den), cost_info, tc, step_be=False)
                rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"U3:{tf}",
                       "side": sd, "j": j_u, "entry_close_ts": int(tc[j_u]),
                       "tier": int(tier), "tier_weight": float(TIER_WEIGHTS[tier]),
                       "zone": _zone_tag(tf_loc[tf], j_u, sd), **ex}
                rec = r131._apply_tier_weight(rec, float(TIER_WEIGHTS[tier]))
                pools["U3_Wave_Tiered|Base"].append(rec)
                if bool(rk_m["dual_expand"][j_u]):
                    pools["U3_Wave_Tiered|Plus_RiverExpand"].append(rec)
                else:
                    pools["U3_Wave_Tiered|Blocked_RiverExpand"].append(rec)

            # Gated random pool for U3 (MA20>35 & v35>0 & pro-trend bar)
            o_m, _, _, c_m, _, ma_m = r132._mirror_chart_arrays(ch, sd)
            m20_m, m35_m = ma_m[20], ma_m[35]
            for j_r in range(125, n - 1):
                if not (np.isfinite(m35_m[j_r - 1]) and m20_m[j_r] > m35_m[j_r] and m35_m[j_r] > m35_m[j_r - 1] and c_m[j_r] > o_m[j_r]):
                    continue
                sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
                if is_small and st_ticks + 1e-9 < 14.0:
                    continue
                if r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                    continue
                ex = r128.sim_xch3_stepbe_causal(ch, j_r, n - 1, sd, float(sl_p), float(r_den), cost_info, tc, step_be=False)
                busy = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
                r_rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"Rand:{tf}",
                         "side": sd, "j": j_r, "busy_idx": busy, "entry_close_ts": int(tc[j_r]),
                         "tier_weight": 1.0, "zone": _zone_tag(tf_loc[tf], j_r, sd),
                         "dual_expand": bool(rk_m["dual_expand"][j_r]), **ex}
                rand_pools[f"Rand_Wait3R|{tf}"].append(r_rec)

    if "120m" in tf_bars:
        ch120, tc120, n120 = tf_ch["120m"], tf_tc["120m"], len(tf_bars["120m"])
        for sg in ssl._scan_single_chart_gear(tf_prep["120m"], tf_bars["120m"], "120m", sym, sym, "sec", tick, min_sig_idx=65):
            if str(sg.get("river_state") or "") == "counter_river_headwind":
                continue
            j_e = int(sg["entry_idx"])
            if j_e >= n120 - 1:
                continue
            sd = int(sg["side"])
            sl_p, rk = float(sg["sl_p"]), float(sg["risk"])
            if float(ch120["atr_eff"][j_e]) <= 0 or abs(float(sg["entry_p"]) - sl_p) > 2.5 * float(ch120["atr_eff"][j_e]):
                continue
            tier, _ = r125.classify_tier_1to4(ch120, j_e, sd)
            ex = r128.sim_xch3_stepbe_causal(ch120, j_e, n120 - 1, sd, sl_p, rk, cost_info, tc120, step_be=False)
            rec = {"sym": sym, "symbol": sym, "tf": "120m", "micro_tf": "120m", "pair": "Single:120m",
                   "side": sd, "j": j_e, "entry_close_ts": int(tc120[j_e]),
                   "tier": int(tier), "tier_weight": float(TIER_WEIGHTS[tier]),
                   "zone": _zone_tag(tf_loc["120m"], j_e, sd), **ex}
            rec = r131._apply_tier_weight(rec, float(TIER_WEIGHTS[tier]))
            pools["PG120_Tiered|Base"].append(rec)
            if bool(tf_rk[("120m", sd)]["dual_expand"][j_e]):
                pools["PG120_Tiered|Plus_RiverExpand"].append(rec)
            else:
                pools["PG120_Tiered|Blocked_RiverExpand"].append(rec)

        for sd in (1, -1):
            rk_m = tf_rk[("120m", sd)]
            o_m, _, _, c_m, _, ma_m = r132._mirror_chart_arrays(ch120, sd)
            m20_m, m35_m = ma_m[20], ma_m[35]
            for j_r in range(125, n120 - 1):
                if not (np.isfinite(m35_m[j_r - 1]) and m20_m[j_r] > m35_m[j_r] and m35_m[j_r] > m35_m[j_r - 1] and c_m[j_r] > o_m[j_r]):
                    continue
                sl_p, r_den, _ = r124.causal_swing_stop(ch120, j_r, sd, tick, atr_floor=0.5)
                if r123.compute_river_state_ch(ch120, j_r, sd) == "counter_river_headwind":
                    continue
                ex = r128.sim_xch3_stepbe_causal(ch120, j_r, n120 - 1, sd, float(sl_p), float(r_den), cost_info, tc120, step_be=False)
                busy = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
                rand_pools["Rand_Wait3R|120m"].append({
                    "sym": sym, "symbol": sym, "tf": "120m", "micro_tf": "120m", "pair": "Rand:120m",
                    "side": sd, "j": j_r, "busy_idx": busy, "entry_close_ts": int(tc120[j_r]),
                    "tier_weight": 1.0, "zone": _zone_tag(tf_loc["120m"], j_r, sd),
                    "dual_expand": bool(rk_m["dual_expand"][j_r]), **ex,
                })

    for mtf, utf in core.LIVE_5_FRACTAL_PAIRS:
        if mtf not in tf_bars or utf not in tf_bars:
            continue
        ds_M, ds_m = tf_bars[mtf], tf_bars[utf]
        pm, tc_m = tf_prep[utf], tf_tc[utf]
        pair_lbl = f"{mtf}->{utf}"
        is_small = utf in SMALL_TFS_SET
        exec_M, mp, _ = core.build_macro_to_micro_map(ds_M, ds_m, mtf, enable_live_tail=False)
        pM_exec = core.prepare_series(exec_M, include_long_mas=True)
        sigs_48, _ = core.generate_d3_minimal_combo_signals(pM_exec, pm, exec_M, ds_m, mp, mtf, utf, symbol=sym, tick_size=tick)
        # Check macro M river expansion (g20_35 expanding on pM_exec at T_closed)
        m20_M, m35_M, atr_M = pM_exec["M"][20], pM_exec["M"][35], pM_exec["A"]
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
            rec48 = {
                "sym": sym, "symbol": sym, "tf": utf, "micro_tf": utf, "pair": pair_lbl,
                "side": side0, "j": j_e, "entry_close_ts": int(tc_m[j_e]),
                "exit_idx": ex_i0, "exit_close_ts": int(tc_m[ex_i0]),
                "breakeven_idx": int(be_i0) if be_i0 is not None else None,
                "breakeven_close_ts": int(tc_m[int(be_i0)]) if be_i0 is not None else None,
                "bars_held": ex_i0 - j_e, "exit_reason": r_x0.get("exit_reason", ""),
                "mfe_r": float(r_x0.get("mfe_r", max(gross_r0, 0.0))),
                "gross_r": gross_r0, "net_2t_r": gross_r0 - c_2t0, "net_d57_r": gross_r0 - c_d57_0,
                "stop_ticks": risk0 / tick, "risk_pts": risk0, "entry_p": float(sg["entry_p"]),
                "stop_pct": risk0 / max(float(sg["entry_p"]), 1e-9),
                "one_lot_risk_rmb": risk0 * float(cost_info["multiplier"]), "tier": 1,
            }
            tc_idx = int(sg["T_closed"])
            macro_exp = False
            if tc_idx >= 5 and m20_M[tc_idx] is not None and m35_M[tc_idx] is not None and m20_M[tc_idx - 5] is not None and m35_M[tc_idx - 5] is not None and atr_M[tc_idx]:
                g_now = side0 * (float(m20_M[tc_idx]) - float(m35_M[tc_idx])) / max(float(atr_M[tc_idx]), 2.0 * tick)
                g_prv = side0 * (float(m20_M[tc_idx - 5]) - float(m35_M[tc_idx - 5])) / max(float(atr_M[tc_idx - 5] or atr_M[tc_idx]), 2.0 * tick)
                macro_exp = (g_now > 0.0) and (g_now > g_prv)
            pools["Run48_Base|Base"].append(rec48)
            if macro_exp:
                pools["Run48_Base|Plus_MacroRiverExpand"].append(rec48)
            else:
                pools["Run48_Base|Blocked_MacroRiverExpand"].append(rec48)

    # ------------------------------------------------------------------
    # Module 3B: WorkType A (BigTrend Wait3R) vs WorkType B (non-BigTrend MA20-35 + Codex F2/F4)
    # ------------------------------------------------------------------
    wta_exit_modes = ("Wait3R", "StepBE", "FastClose2R")
    wtb_exit_modes = ("Wait3R", "StepBE", "FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo")

    for tf in ("3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m"):
        if tf not in tf_bars:
            continue
        ch, tc, n = tf_ch[tf], tf_tc[tf], len(tf_bars[tf])
        dm_map = tf_danger[tf]
        is_small = tf in SMALL_TFS_SET
        for sd in (1, -1):
            rk_m = tf_rk[(tf, sd)]
            zp_sigs = {int(s["j"]): s for s in r133.scan_zero_param_subvalley_resume(ch, tick, sd, min_j=125)}
            zp_rel_sigs = {int(s["j"]): s for s in scan_zp_relaxed_m10dip(ch, tick, sd, min_j=125)}
            p1_sigs_list = scan_pool_ablation(ch, tick, sd, min_j=125, fix_b1_b3a_reset=True, fix_brokespine_realign=True)
            p1_by_j: Dict[int, Dict[str, Any]] = {}
            for psg in p1_sigs_list:
                jj = int(psg["j"])
                if jj not in p1_by_j or float(psg["risk"]) < float(p1_by_j[jj]["risk"]):
                    p1_by_j[jj] = psg

            # Combined ZP candidate map (V5 = zp_sigs U zp_rel_sigs)
            all_zp_j = dict(zp_rel_sigs)
            all_zp_j.update(zp_sigs)

            # WorkType A entries: macro_big == True, triggered by ZP_V5 or P1_Fix12
            cand_wta_js = sorted(set(all_zp_j.keys()) | set(p1_by_j.keys()))
            for j_e in cand_wta_js:
                if j_e >= n - 1 or not bool(rk_m["macro_big"][j_e]):
                    continue
                sig = all_zp_j.get(j_e) or p1_by_j[j_e]
                st_t, rk, sl_p = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["sl_p"])
                zone = _zone_tag(tf_loc[tf], j_e, sd) if tf in tf_loc else "NA"

                # Gate domains: (1) All15_14t on 10m..240m; (2) LC6 on 3m..10m
                for dom_lbl, gate_m in (("All15_10m_60m", "All15_14t"), ("All15_15m_60m", "All15_14t"),
                                        ("All15_120m_240m", "All15_14t"), ("LC6_3m_10m", "LC6")):
                    if dom_lbl == "All15_10m_60m" and tf not in ("10m", "15m", "30m", "60m"):
                        continue
                    if dom_lbl == "All15_15m_60m" and tf not in ("15m", "30m", "60m"):
                        continue
                    if dom_lbl == "All15_120m_240m" and tf not in ("120m", "240m"):
                        continue
                    if dom_lbl == "LC6_3m_10m" and tf not in ("3m", "5m", "10m"):
                        continue
                    if not _pass_gate(st_t, rk, gate_m):
                        continue
                    for exm in wta_exit_modes:
                        ex = sim_worktype_b_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                                                   exit_mode=exm, danger_mask_side=dm_map[sd],
                                                   macro_big_mask_side=rk_m["macro_big"])
                        rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"WTA:{tf}",
                               "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex}
                        pools[f"WTA|{dom_lbl}|{exm}"].append(rec)
                        if dom_lbl == "All15_10m_60m" and tf in ("10m", "30m", "60m"):
                            pools[f"WTA|{tf}|{exm}"].append(rec)
                        if exm == "Wait3R":
                            if dom_lbl == "All15_10m_60m":
                                pools["Combo_FastClose|All15_10m_60m"].append(rec)
                                pools["Combo_DynamicPromote|All15_10m_60m"].append(rec)
                                pools["Combo_ContFailPromo|All15_10m_60m"].append(rec)
                                pools["Combo_StepBE|All15_10m_60m"].append(rec)
                            elif dom_lbl == "LC6_3m_10m":
                                pools["Combo_FastClose|LC6_3m_10m"].append(rec)
                                pools["Combo_DynamicPromote|LC6_3m_10m"].append(rec)
                                pools["Combo_ContFailPromo|LC6_3m_10m"].append(rec)
                                pools["Combo_StepBE|LC6_3m_10m"].append(rec)

            # WorkType B entries: NOT macro_big, local_20_35 expanding, strict ZP_V4 (sub_C + F2 + F4 + body>wick)
            for j_e, sig in sorted(zp_sigs.items()):
                if j_e >= n - 1:
                    continue
                if bool(rk_m["macro_big"][j_e]) or not bool(rk_m["local_20_35"][j_e]):
                    continue
                st_t, rk, sl_p = float(sig["stop_ticks"]), float(sig["risk"]), float(sig["sl_p"])
                f2_ok = bool(rk_m["codex_f2"][j_e])
                wc25_ok = bool(rk_m["w_close_25"][j_e])
                zone = _zone_tag(tf_loc[tf], j_e, sd) if tf in tf_loc else "NA"

                for dom_lbl, gate_m in (("All15_10m_60m", "All15_14t"), ("All15_15m_60m", "All15_14t"),
                                        ("LC6_3m_10m", "LC6")):
                    if dom_lbl == "All15_10m_60m" and tf not in ("10m", "15m", "30m", "60m"):
                        continue
                    if dom_lbl == "All15_15m_60m" and tf not in ("15m", "30m", "60m"):
                        continue
                    if dom_lbl == "LC6_3m_10m" and tf not in ("3m", "5m", "10m"):
                        continue
                    if not _pass_gate(st_t, rk, gate_m):
                        continue

                    # Entry F2 ablation under StepBE and DynamicPromote
                    if not f2_ok:
                        ex_nf2 = sim_worktype_b_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                                                       exit_mode="DynamicPromote", danger_mask_side=dm_map[sd],
                                                       macro_big_mask_side=rk_m["macro_big"])
                        pools[f"WTB_Blocked_By_F2|{dom_lbl}"].append({
                            "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"WTB:{tf}",
                            "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex_nf2,
                        })
                        continue

                    for exm in wtb_exit_modes:
                        ex = sim_worktype_b_causal(ch, j_e, n - 1, sd, sl_p, rk, cost_info, tc,
                                                   exit_mode=exm, danger_mask_side=dm_map[sd],
                                                   macro_big_mask_side=rk_m["macro_big"])
                        rec = {"sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"WTB:{tf}",
                               "side": sd, "j": j_e, "entry_close_ts": int(tc[j_e]), "tier": 1, "zone": zone, **ex}
                        pools[f"WTB|{dom_lbl}|{exm}"].append(rec)
                        if wc25_ok and exm in ("StepBE", "DynamicPromote"):
                            pools[f"WTB_WC25|{dom_lbl}|{exm}"].append(rec)
                        if dom_lbl == "All15_10m_60m" and tf in ("10m", "30m", "60m"):
                            pools[f"WTB|{tf}|{exm}"].append(rec)
                        if dom_lbl in ("All15_10m_60m", "LC6_3m_10m"):
                            if exm == "FastClose2R":
                                pools[f"Combo_FastClose|{dom_lbl}"].append(rec)
                            elif exm == "DynamicPromote":
                                pools[f"Combo_DynamicPromote|{dom_lbl}"].append(rec)
                            elif exm == "ContFail_Promo":
                                pools[f"Combo_ContFailPromo|{dom_lbl}"].append(rec)
                            elif exm == "StepBE":
                                pools[f"Combo_StepBE|{dom_lbl}"].append(rec)

            # Random StepBE pool for 10m..60m D-70 matched random comparison
            if tf in ("10m", "15m", "30m", "60m"):
                o_m, _, _, c_m, _, ma_m = r132._mirror_chart_arrays(ch, sd)
                m20_m, m35_m = ma_m[20], ma_m[35]
                for j_r in range(125, n - 1):
                    if not (np.isfinite(m35_m[j_r - 1]) and m20_m[j_r] > m35_m[j_r] and m35_m[j_r] > m35_m[j_r - 1] and c_m[j_r] > o_m[j_r]):
                        continue
                    sl_p, r_den, st_ticks = r124.causal_swing_stop(ch, j_r, sd, tick, atr_floor=0.5)
                    if is_small and st_ticks + 1e-9 < 14.0:
                        continue
                    if r123.compute_river_state_ch(ch, j_r, sd) == "counter_river_headwind":
                        continue
                    ex = r128.sim_xch3_stepbe_causal(ch, j_r, n - 1, sd, float(sl_p), float(r_den), cost_info, tc, step_be=True)
                    busy = int(ex["breakeven_idx"]) if ex.get("breakeven_idx") is not None else int(ex["exit_idx"])
                    rand_pools[f"Rand_StepBE|{tf}"].append({
                        "sym": sym, "symbol": sym, "tf": tf, "micro_tf": tf, "pair": f"RandSB:{tf}",
                        "side": sd, "j": j_r, "busy_idx": busy, "entry_close_ts": int(tc[j_r]),
                        "tier_weight": 1.0, "zone": _zone_tag(tf_loc[tf], j_r, sd),
                        "dual_expand": bool(rk_m["dual_expand"][j_r]), **ex,
                    })

    return {"root": root, "pools": dict(pools), "rand_pools": dict(rand_pools)}


def _zone_breakdown(trades: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    buckets = ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry")
    out: Dict[str, Any] = {}
    tot = len(trades)
    for b in buckets:
        sub = [float(t["net_2t_r"]) for t in trades if t.get("zone") == b]
        n = len(sub)
        out[b] = {
            "n": n,
            "share_pct": round(n / tot * 100.0, 1) if tot > 0 else 0.0,
            "sum_2t_r": round(sum(sub), 2),
            "avg_2t_r": round(sum(sub) / n, 4) if n > 0 else 0.0,
        }
    all_r = [float(t["net_2t_r"]) for t in trades]
    out["All"] = {"n": tot, "sum_2t_r": round(sum(all_r), 2), "avg_2t_r": round(sum(all_r) / tot, 4) if tot > 0 else 0.0}
    return out


def _eval_rand_20seeds(
    rand_by_sym_tf: Dict[Tuple[str, str], List[Dict[str, Any]]],
    target_trades: Sequence[Dict[str, Any]],
    filter_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> Dict[str, Any]:
    """20-seed count-matched K=1 random comparator grouped by (sym, tf)."""
    # Count accepted trades per (sym, tf)
    acc_strat = _k1_select(target_trades)
    counts: Dict[Tuple[str, str], int] = defaultdict(int)
    for t in acc_strat:
        counts[(str(t["sym"]), str(t["tf"]))] += 1

    seed_trades: List[List[Dict[str, Any]]] = [[] for _ in range(20)]
    for (sym, tf), target_n in sorted(counts.items()):
        pool_recs = rand_by_sym_tf.get((sym, tf), [])
        if filter_fn is not None:
            pool_recs = [r for r in pool_recs if filter_fn(r)]
        if not pool_recs or target_n <= 0:
            continue
        pool_recs = sorted(pool_recs, key=lambda r: (int(r["j"]), int(r["side"])))
        # Bisection over draw probability p in [0.0005, 1.0]
        def _sim_mean(p: float) -> Tuple[float, List[List[Dict[str, Any]]]]:
            out_s: List[List[Dict[str, Any]]] = []
            for s_idx in range(20):
                rng = np.random.default_rng(147500 + s_idx + zlib.crc32(f"{sym}|{tf}".encode()) % 10000)
                cur: List[Dict[str, Any]] = []
                busy_until = -1
                for rec in pool_recs:
                    jr = int(rec["j"])
                    if jr < busy_until:
                        continue
                    if p < 1.0 and rng.random() > p:
                        continue
                    busy_until = int(rec["busy_idx"])
                    cur.append(rec)
                out_s.append(cur)
            return float(np.mean([len(x) for x in out_s])), out_s

        m1, s1 = _sim_mean(1.0)
        if target_n >= m1 - 0.5:
            chosen = s1
        else:
            lo, hi = 0.0005, 1.0
            best_s = s1
            best_d = 1e9
            for _ in range(10):
                mid = 0.5 * (lo + hi)
                mm, sm = _sim_mean(mid)
                if abs(mm - target_n) < best_d:
                    best_d = abs(mm - target_n)
                    best_s = sm
                if mm > target_n:
                    hi = mid
                else:
                    lo = mid
            chosen = best_s
        for s_idx in range(20):
            seed_trades[s_idx].extend(chosen[s_idx])

    seed_evals = []
    seed_zones = []
    for s_idx in range(20):
        acc_s = _k1_select(seed_trades[s_idx])
        seed_zones.append(_zone_breakdown(acc_s))
        if acc_s:
            t_min = min(int(t["entry_close_ts"]) for t in acc_s)
            ev = _strip_vals(r123.evaluate_standalone_account(acc_s, t_min, CUTOFF_TS))
            seed_evals.append(ev)

    if not seed_evals:
        return {"n_med": 0}
    med_eval = {
        "n_med": int(np.median([e["n_trades"] for e in seed_evals])),
        "d57_ann_med": round(float(np.median([e["net_d57"]["ann_ret_pct"] for e in seed_evals])), 2),
        "2t_sum_med": round(float(np.median([e["net2t"]["sum_r"] for e in seed_evals])), 2),
        "2t_avg_med": round(float(np.median([e["net2t"]["avg_r"] for e in seed_evals])), 4),
        "dd_med": round(float(np.median([e["net_d57"]["max_dd_pct"] for e in seed_evals])), 1),
        "eq15_med": round(float(np.median([e["net_d57"]["eq15_ann_pct"] for e in seed_evals])), 2),
        "pf_med": round(float(np.median([e["net_d57"]["profit_factor"] for e in seed_evals])), 2),
    }
    med_zone: Dict[str, Any] = {}
    for b in ("BigTrend_Entry", "PureSWave_Entry", "Chop_Entry", "All"):
        med_zone[b] = {
            "n_med": round(float(np.median([z[b]["n"] for z in seed_zones])), 1),
            "sum_2t_med": round(float(np.median([z[b]["sum_2t_r"] for z in seed_zones])), 2),
            "avg_2t_med": round(float(np.median([z[b]["avg_2t_r"] for z in seed_zones])), 4),
        }
    return {"account": med_eval, "zones": med_zone}


def _render_report(res: Dict[str, Any]) -> str:
    sc = res["module0"]
    L: List[str] = []
    L.append("# Run 147 探索报告：双档河道稳定扩张 + Codex 好 K 耦合消融 & 工种 A/B（动态晋升 / 二次延续失败）双策略回测\n")
    L.append(f"- **数据截点 (`CUTOFF`)**：`{CUTOFF_STR}` · **脚本 SHA256**：`{res['script_sha12']}` · **耗时**：`{res['elapsed_sec']}s`")
    L.append(f"- **因果与对称自检 (`PASS`)**：`{sc['truncation_points']}` 点截断差=`{sc['truncation_diffs']}` / 镜像对称差=`{sc['symmetry_diffs']}` / 离场模拟器镜像最大误差=`{sc['sim_symmetry_max_diff']}`")
    L.append("")

    # Module 0
    L.append("## 一、Module 0：`18` 份 `STR-V2-0012` 样本与全库 `STR-V2-0012` 公平富集识别（`j±2` 5 根窗）\n")
    L.append("| 口径 / 模型 | `18` 样本命中 | `18` 样本 `±2` 背景覆盖 | `18` 样本公平富集 | 全 `STR-V2-0012` (`N={valid_n}`) 召回 | 全库背景覆盖 | 全库公平富集 |".format(
        valid_n=next(iter(sc["full_s0012_recall"].values()))["valid_n"]
    ))
    L.append("| :--- | :---: | ---: | ---: | :---: | ---: | ---: |")
    for k in ("ZP_V0", "ZP_V5", "P1_V0", "P1_Fix12", "P12_Fix12", "WorkType_AB"):
        s18 = sc["samples_18_summary"][k]
        sf = sc["full_s0012_recall"][k]
        L.append(
            f"| `{k}` | `{s18['hits']}/{s18['n']} ({s18['hit_rate_pct']}%)` | `{s18['bg5_cov_pct']}%` | **`{s18['fair_lift']}x`** | "
            f"`{sf['hits']} ({sf['recall_pct']}%)` | `{sf['bg5_cov_pct']}%` | **`{sf['fair_lift']}x`** |"
        )
    L.append("")

    # Module 1
    L.append("## 二、Module 1：底座一 `ZP_SubV` 单变量消融（固定 `StepBE`）与被拦边际交易拆解\n")
    L.append("| 域 · 变体 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57 (PF)` | `Des25-26 D-57` | 前向 `11-09` (`N/2tR`) | 肥尾保留% |")
    L.append("| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |")
    for row in res["module1_zp_table"]:
        L.append(row)
    L.append("\n### 2.1 `ZP_SubV` 被拦/新增边际交易集净期望（非重合单笔质量）\n")
    L.append("| 域 · 边际交易集 | 笔数 | `D-57 SumR (均R)` | `2t SumR (均R)` | 胜率 | 前向 `11-09` (`N/2tR`) |")
    L.append("| :--- | ---: | :---: | :---: | ---: | :---: |")
    for row in res["module1_zp_marginal"]:
        L.append(row)
    L.append("")

    # Module 2
    L.append("## 三、Module 2：底座二 `NR-Pool 1` 死锁修复与 Codex F2 单变量消融（《补丁准入四条》）\n")
    L.append("| 域 · 变体 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57 (PF)` | `Des25-26 D-57` | 前向 `11-09` (`N/2tR`) | 肥尾保留% |")
    L.append("| :--- | ---: | :---: | ---: | ---: | :---: | :---: | :---: | :---: | ---: |")
    for row in res["module2_p1_table"]:
        L.append(row)
    L.append("\n### 3.1 `NR-Pool 1` 边际新增 / 拦截交易集质量\n")
    L.append("| 边际交易集 | 笔数 | `D-57 SumR (均R)` | `2t SumR (均R)` | 胜率 | 前向 `11-09` (`N/2tR`) |")
    L.append("| :--- | ---: | :---: | :---: | ---: | :---: |")
    for row in res["module2_p1_marginal"]:
        L.append(row)
    L.append("")

    # Module 3A
    L.append("## 四、Module 3A：底座三（`U3-Wave_Tiered` / `P-G120_Tiered` / `Run48_Base`）`Slot A` 河道扩张消融 + 随机对照\n")
    L.append("| 策略 · 变体 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | PF | `Pre25 D-57` | `Des25-26 D-57` | 肥尾保留% | 同离场随机 (`2t SumR / Eq15`) |")
    L.append("| :--- | ---: | :---: | ---: | ---: | ---: | :---: | :---: | ---: | :---: |")
    for row in res["module3_base3_table"]:
        L.append(row)
    L.append("")

    # Module 3B
    L.append("## 五、Module 3B：工种 A（大趋势死拿）vs 工种 B（非大趋势 `MA20-35` 扩张 × Codex F2/F4 严入场）离场配对 & 双策略合成\n")
    L.append("### 5.1 固定同一批工种 A / 工种 B 入场的离场单变量对决（写法 A 动态晋升 vs 写法 B 二次延续失败）\n")
    L.append("| 工种 · 域 · 离场方案 | 笔数 | `D-57` 年化 (`2t SumR`) | `2t 均R` | 最大回撤 | **`等15%DD`** | 胜率 / PF | `Pre25 D-57` | `Des25-26 D-57` | 肥尾保留% |")
    L.append("| :--- | ---: | :---: | ---: | ---: | ---: | :---: | :---: | :---: | ---: |")
    for row in res["module3_ab_exit_table"]:
        L.append(row)
    L.append("\n### 5.2 工种 A + 工种 B 双策略合成账户与 `D-70` 按入场位置归因（vs 20 种子匹配笔数随机）\n")
    L.append("| 组合 / 策略 | 笔数 | `D-57` 年化 (`2t SumR`) | 最大回撤 | **`等15%DD`** | PF | `BigTrend_Entry 均R (Δ随机)` | `PureSWave_Entry 均R (Δ随机)` | `Chop_Entry 均R (Δ随机)` |")
    L.append("| :--- | ---: | :---: | ---: | ---: | ---: | :---: | :---: | :---: |")
    for row in res["module3_d70_table"]:
        L.append(row)
    L.append("")
    return "\n".join(L) + "\n"


def main() -> None:
    t0 = time.time()
    cost_table = r123.load_full_cost_table()
    sc = run_module0_selfcheck_and_samples(cost_table)
    print(f"[Run 147] Self-check & 18 samples done in {time.time()-t0:.1f}s: "
          f"trunc={sc['truncation_diffs']}, sym={sc['symmetry_diffs']}, sim_sym={sc['sim_symmetry_max_diff']}, "
          f"18s={ {k: v['hits'] for k, v in sc['samples_18_summary'].items()} }", flush=True)

    tasks = [(root, cost_table[root]) for root in sorted(cost_table.keys())]
    merged_pools: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    rand_by_sym_tf: Dict[Tuple[str, str], Dict[str, List[Dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))

    with Pool(processes=6) as pool:
        for res_sym in pool.map(process_symbol_worker, tasks):
            for pk, trs in res_sym["pools"].items():
                merged_pools[pk].extend(trs)
            for rk, rtrs in res_sym["rand_pools"].items():
                exm, tf = rk.split("|", 1)
                sym = f"KQ.i@{res_sym['root']}"
                rand_by_sym_tf[(sym, tf)][exm].extend(rtrs)

    def _fmt_acc_row(label: str, raw: Sequence[Dict[str, Any]], base_acc: Optional[Sequence[Dict[str, Any]]] = None) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
        acc = _k1_select(raw)
        ev = _eval_pack(raw, do_k1=True)
        f, p, d, fw = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"], ev["Forward"]
        if f.get("n_trades", 0) == 0:
            return f"| `{label}` | `0` | — | — | — | — | — | — | — | — |", ev, acc
        ft = _fat_tail_retain_pct(base_acc, acc) if base_acc is not None else 100.0
        pre_str = f"`{p['net_d57']['ann_ret_pct']:+.1f}% ({p['net_d57']['profit_factor']:.2f})`" if p.get("n_trades", 0) >= 5 else "`—`"
        des_str = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
        row = (
            f"| `{label}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
            f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
            f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | "
            f"{pre_str} | {des_str} | `{fw['n']} / {fw['sum_2t_r']:+.2f}R` | `{ft:.1f}%` |"
        )
        return row, ev, acc

    # Evaluate Module 1 (ZP)
    m1_rows, m1_marg, m1_json = [], [], {}
    for bk in ("ZP_5m10m_LC6", "ZP_Small3_10_LC6", "ZP_10m_All15", "ZP_30m_All15", "ZP_15m30m_All15"):
        base_acc = _k1_select(merged_pools.get(f"{bk}|V0_Base", []))
        for vn in ("V0_Base", "V1_RiverExpand", "V2_CodexF2", "V3_AllowM10Dip", "V4_Expand_CodexF2", "V5_All3"):
            k = f"{bk}|{vn}"
            row, ev, _ = _fmt_acc_row(k, merged_pools.get(k, []), base_acc if vn != "V0_Base" else None)
            m1_rows.append(row)
            m1_json[k] = ev
        for mn in ("Blocked_RiverExpand", "Blocked_CodexF2", "Added_V3"):
            k = f"{bk}|{mn}"
            ms = _marginal_summary(merged_pools.get(k, []))
            m1_json[k] = ms
            m1_marg.append(f"| `{k}` | `{ms['n']}` | `{ms['sum_d57_r']:+.1f}R ({ms['avg_d57_r']:+.4f})` | `{ms['sum_2t_r']:+.1f}R ({ms['avg_2t_r']:+.4f})` | `{ms['wr_pct']:.1f}%` | `{ms['fwd_n']} / {ms['fwd_2t_r']:+.2f}R` |")

    # Evaluate Module 2 (NR-Pool 1)
    m2_rows, m2_marg, m2_json = [], [], {}
    for bk in ("P1_B3B_LC6_3_10m", "P1_All_AllTFs", "P1_Youth_AllTFs", "P1_All_Mid15_60m", "P1_All_Big120_240m"):
        base_acc = _k1_select(merged_pools.get(f"{bk}|V0_Base", []))
        for vn in ("V0_Base", "Fix1_B1Reset", "Fix2_SpineRealign", "Fix3_StrictExpand5b", "Fix4_CodexF2", "Fix12_ResetAndRealign"):
            k = f"{bk}|{vn}"
            row, ev, _ = _fmt_acc_row(k, merged_pools.get(k, []), base_acc if vn != "V0_Base" else None)
            m2_rows.append(row)
            m2_json[k] = ev
    for mn in ("P1_Marginal_Added|Fix1_B1Reset", "P1_Marginal_Added|Fix2_SpineRealign", "P1_Marginal_Added|Fix12_ResetAndRealign",
               "P1_Marginal_Blocked|Fix3_StrictExpand5b", "P1_Marginal_Blocked|Fix4_CodexF2"):
        ms = _marginal_summary(merged_pools.get(mn, []))
        m2_json[mn] = ms
        m2_marg.append(f"| `{mn}` | `{ms['n']}` | `{ms['sum_d57_r']:+.1f}R ({ms['avg_d57_r']:+.4f})` | `{ms['sum_2t_r']:+.1f}R ({ms['avg_2t_r']:+.4f})` | `{ms['wr_pct']:.1f}%` | `{ms['fwd_n']} / {ms['fwd_2t_r']:+.2f}R` |")

    # Evaluate Module 3A (Base 3 + Random)
    m3_base3_rows, m3_base3_json = [], {}
    rand_wait_map = {k: v["Rand_Wait3R"] for k, v in rand_by_sym_tf.items() if "Rand_Wait3R" in v}
    rand_step_map = {k: v["Rand_StepBE"] for k, v in rand_by_sym_tf.items() if "Rand_StepBE" in v}

    for strat_key, var_list, use_rand in (
        ("U3_Wave_Tiered", ("Base", "Plus_RiverExpand", "Blocked_RiverExpand"), True),
        ("PG120_Tiered", ("Base", "Plus_RiverExpand", "Blocked_RiverExpand"), True),
        ("Run48_Base", ("Base", "Plus_MacroRiverExpand", "Blocked_MacroRiverExpand"), False),
    ):
        base_acc = _k1_select(merged_pools.get(f"{strat_key}|Base", []))
        for vn in var_list:
            k = f"{strat_key}|{vn}"
            trs = merged_pools.get(k, [])
            acc = _k1_select(trs)
            ev = _eval_pack(trs, do_k1=True)
            f, p, d = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"]
            ft = _fat_tail_retain_pct(base_acc, acc) if vn != "Base" else 100.0
            rnd_str = "`—`"
            rnd_obj = {}
            if use_rand and not vn.startswith("Blocked_") and acc:
                fn = (lambda r: bool(r["dual_expand"])) if "Plus_" in vn else None
                rnd_obj = _eval_rand_20seeds(rand_wait_map, trs, filter_fn=fn)
                if rnd_obj.get("account"):
                    ra = rnd_obj["account"]
                    rnd_str = f"`{ra['2t_sum_med']:+.1f}R / {ra['eq15_med']:+.2f}%`"
            m3_base3_json[k] = {"account": ev, "fat_tail_retain_pct": ft, "rand": rnd_obj}
            if f.get("n_trades", 0) == 0:
                m3_base3_rows.append(f"| `{k}` | `0` | — | — | — | — | — | — | `{ft:.1f}%` | {rnd_str} |")
                continue
            pre_s = f"`{p['net_d57']['ann_ret_pct']:+.1f}%`" if p.get("n_trades", 0) >= 5 else "`—`"
            des_s = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
            m3_base3_rows.append(
                f"| `{k}` | `{f.get('n_trades', 0)}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
                f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
                f"`{f['net_d57']['profit_factor']:.2f}` | {pre_s} | {des_s} | `{ft:.1f}%` | {rnd_str} |"
            )

    # Evaluate Module 3B (WorkType A vs WorkType B exit pairing)
    m3_ab_rows, m3_ab_json = [], {}

    def _fmt_wt_row(label: str, raw: Sequence[Dict[str, Any]], base_acc: Optional[Sequence[Dict[str, Any]]]) -> Tuple[str, Dict[str, Any], List[Dict[str, Any]]]:
        acc = _k1_select(raw)
        ev = _eval_pack(raw, do_k1=True)
        f, p, d = ev["Full"], ev["Pre2025"], ev["Design_2025_2026"]
        if f.get("n_trades", 0) == 0:
            return f"| `{label}` | `0` | — | — | — | — | — | — | — | — |", ev, acc
        ft = _fat_tail_retain_pct(base_acc, acc) if base_acc is not None else 100.0
        pre_s = f"`{p['net_d57']['ann_ret_pct']:+.1f}%`" if p.get("n_trades", 0) >= 5 else "`—`"
        des_s = f"`{d['net_d57']['ann_ret_pct']:+.1f}%`" if d.get("n_trades", 0) > 0 else "`—`"
        row = (
            f"| `{label}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
            f"`{f['net2t']['avg_r']:+.4f}` | `{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | "
            f"`{f['net_d57']['win_rate_pct']:.1f}% / {f['net_d57']['profit_factor']:.2f}` | {pre_s} | {des_s} | `{ft:.1f}%` |"
        )
        return row, ev, acc

    for dom_lbl in ("All15_10m_60m", "All15_15m_60m", "All15_120m_240m", "LC6_3m_10m", "10m", "30m", "60m"):
        b_wta = _k1_select(merged_pools.get(f"WTA|{dom_lbl}|Wait3R", []))
        for exm in ("Wait3R", "StepBE", "FastClose2R"):
            k = f"WTA|{dom_lbl}|{exm}"
            if not merged_pools.get(k):
                continue
            r_s, ev, _ = _fmt_wt_row(k, merged_pools[k], b_wta if exm != "Wait3R" else None)
            m3_ab_rows.append(r_s)
            m3_ab_json[k] = ev

    for dom_lbl in ("All15_10m_60m", "All15_15m_60m", "LC6_3m_10m", "10m", "30m", "60m"):
        b_wtb = _k1_select(merged_pools.get(f"WTB|{dom_lbl}|Wait3R", []))
        for exm in ("Wait3R", "StepBE", "FastClose2R", "DynamicPromote", "ContFail_Pure", "ContFail_Promo"):
            k = f"WTB|{dom_lbl}|{exm}"
            if not merged_pools.get(k):
                continue
            r_s, ev, _ = _fmt_wt_row(k, merged_pools[k], b_wtb if exm != "Wait3R" else None)
            m3_ab_rows.append(r_s)
            m3_ab_json[k] = ev
        if dom_lbl in ("All15_10m_60m", "LC6_3m_10m"):
            for exm in ("StepBE", "DynamicPromote"):
                kw = f"WTB_WC25|{dom_lbl}|{exm}"
                r_s, ev, _ = _fmt_wt_row(kw, merged_pools.get(kw, []), b_wtb)
                m3_ab_rows.append(r_s)
                m3_ab_json[kw] = ev
            ms_nf2 = _marginal_summary(merged_pools.get(f"WTB_Blocked_By_F2|{dom_lbl}", []))
            m3_ab_json[f"WTB_Blocked_By_F2|{dom_lbl}"] = ms_nf2
            m1_marg.append(f"| `WTB_Blocked_By_F2|{dom_lbl}` | `{ms_nf2['n']}` | `{ms_nf2['sum_d57_r']:+.1f}R ({ms_nf2['avg_d57_r']:+.4f})` | `{ms_nf2['sum_2t_r']:+.1f}R ({ms_nf2['avg_2t_r']:+.4f})` | `{ms_nf2['wr_pct']:.1f}%` | `{ms_nf2['fwd_n']} / {ms_nf2['fwd_2t_r']:+.2f}R` |")

    # Module 3B-2: Combo accounts + D-70 Entry-Location Zone Attribution vs 20-seed Matched Random
    d70_rows, d70_json = [], {}
    d70_targets = (
        ("Combo_StepBE|All15_10m_60m", rand_step_map),
        ("Combo_FastClose|All15_10m_60m", rand_step_map),
        ("Combo_DynamicPromote|All15_10m_60m", rand_step_map),
        ("Combo_ContFailPromo|All15_10m_60m", rand_step_map),
        ("WTA|All15_10m_60m|Wait3R", rand_wait_map),
        ("WTB|All15_10m_60m|DynamicPromote", rand_step_map),
        ("WTB|All15_10m_60m|FastClose2R", rand_step_map),
        ("U3_Wave_Tiered|Base", rand_wait_map),
        ("U3_Wave_Tiered|Plus_RiverExpand", rand_wait_map),
        ("PG120_Tiered|Base", rand_wait_map),
        ("PG120_Tiered|Plus_RiverExpand", rand_wait_map),
        ("Combo_DynamicPromote|LC6_3m_10m", None),
        ("Combo_ContFailPromo|LC6_3m_10m", None),
    )
    for k, rmap in d70_targets:
        trs = merged_pools.get(k, [])
        acc = _k1_select(trs)
        ev = _eval_pack(trs, do_k1=True)
        zb = _zone_breakdown(acc)
        has_zones = any(t.get("zone") not in (None, "NA") for t in acc)
        rnd_obj = _eval_rand_20seeds(rmap, trs) if has_zones and rmap else {}
        d70_json[k] = {"account": ev, "zones": zb, "rand": rnd_obj}
        f = ev["Full"]
        if f.get("n_trades", 0) == 0:
            continue
        def _zf(b_name: str) -> str:
            s_z = zb[b_name]
            if rnd_obj.get("zones"):
                rz = rnd_obj["zones"][b_name]
                return f"`{s_z['avg_2t_r']:+.3f}` (`Δ{s_z['avg_2t_r'] - rz['avg_2t_med']:+.3f}`, `n={s_z['n']}`)"
            return f"`{s_z['avg_2t_r']:+.3f}` (`n={s_z['n']}`)"

        d70_rows.append(
            f"| `{k}` | `{f['n_trades']}` | **`{f['net_d57']['ann_ret_pct']:+.2f}%`** (`{f['net2t']['sum_r']:+.1f}R`) | "
            f"`{f['net_d57']['max_dd_pct']:.1f}%` | **`{f['net_d57']['eq15_ann_pct']:+.2f}%`** | `{f['net_d57']['profit_factor']:.2f}` | "
            f"{_zf('BigTrend_Entry')} | {_zf('PureSWave_Entry')} | {_zf('Chop_Entry')} |"
        )

    sha12 = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()[:12]
    res = {
        "run_id": 147,
        "cutoff_str": CUTOFF_STR,
        "cutoff_ts": CUTOFF_TS,
        "script_sha12": sha12,
        "elapsed_sec": round(time.time() - t0, 1),
        "module0": sc,
        "module1_zp": m1_json,
        "module1_zp_table": m1_rows,
        "module1_zp_marginal": m1_marg,
        "module2_p1": m2_json,
        "module2_p1_table": m2_rows,
        "module2_p1_marginal": m2_marg,
        "module3_base3": m3_base3_json,
        "module3_base3_table": m3_base3_rows,
        "module3_ab_exit": m3_ab_json,
        "module3_ab_exit_table": m3_ab_rows,
        "module3_d70": d70_json,
        "module3_d70_table": d70_rows,
    }
    (RUN_DIR / "results_run147.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float))
    rep = _render_report(res)
    (RUN_DIR / "report.md").write_text(rep, encoding="utf-8")
    print(f"[Run 147] Finished in {res['elapsed_sec']}s. SHA={sha12}", flush=True)


if __name__ == "__main__":
    main()
