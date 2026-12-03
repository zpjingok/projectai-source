#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
arc_spoon_regime_engine.py
Phase II: 纯 OHLC 微分几何“圆弧-直线-S弯-勺子-大均线势能-K线带动均线”状态转移自学习引擎
硬性底线：
  1. 100% 严格因果（第 j 根的一切几何算子与状态归类仅使用 <= j 已收盘 OHLC，零未来函数）
  2. 100% 多空镜像对称（价格取反 + 方向 sigma 取反时，所有曲率、势能、状态序列逐位精确相等）
核心能力：
  - 自动识别 6 大动力学状态 (S0_CHOP, S1_ARC_IGNITE, S2_PARALLEL_TRACK, S3_SCURVE_PULLBACK, S4_SCURVE_TRIGGER, S5_SPOON_DECAY)
  - 自动统计爆拉行情“前 15 根怎么来、后 20 根怎么走”的马尔可夫状态演变链
  - 自动执行四桶轨迹解剖 (Bucket A 瞬死 / B 电梯回吐 / C 慢磨占槽 / D 真肥尾标杆)
  - 跨时间折 (H1/H2/Folds) 同号一致性死锁 + Soft Sizing (1.0R / 0.35R / 0R) 软仓位路由验证
"""

from __future__ import annotations
import argparse
import json
import math
from dataclasses import dataclass
from typing import Dict, List, Tuple

import numpy as np
import pandas as pd


STATE_LABELS: List[str] = [
    "S0_CHOP",             # 0: 无势能盘整
    "S1_ARC_IGNITE",       # 1: 正圆弧起爆/势能转换开始
    "S2_PARALLEL_TRACK",   # 2: 先圆弧后直线的平行均线轨道
    "S3_SCURVE_PULLBACK",  # 3: 大均线势能稳固下的小均线回调弧
    "S4_SCURVE_TRIGGER",   # 4: 势能不变 + 小S弯完成 + K线带动均线点火点 j*
    "S5_SPOON_DECAY",      # 5: 先直线后负圆弧的“勺子”离场预警/禁入态
]

GEOM_FEATURE_NAMES: List[str] = [
    "G1_fast_curvature",      # MA10 有向微分曲率
    "G2_mid_curvature",       # MA20 有向微分曲率
    "G3_mid_rectilinearity",  # MA20 局部直线度 [0, 1]
    "G4_track_score",         # 先圆弧后直线“轨道”得分
    "G5_spoon_score",         # 先直线后圆弧“勺子”预警得分
    "G6_scurve_inflection",   # 小均线反向双圆弧 S 弯拐点积分
    "G7_macro_potential",     # MA60 大均线稳步势能信噪比
    "G8_k_ma_torque_couple",  # 好K组合带动均线角速度耦合功
    "G9_pullback_absorption", # 逆向K线不改慢线势能的抗跌吸收度
]


# ============================================================================
# 1. 严格因果局部多项式微分算子（零未来 Savitzky-Golay 末端解析解）
# ============================================================================

def _causal_poly2_endpoint_derivatives(
    series: np.ndarray,
    norm_scale: np.ndarray,
    window: int = 9,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """
    在每个时刻 j，仅用 [j-window+1 .. j] 的历史序列，除以当前固定标尺 norm_scale[j]，
    做二次正交最小二乘拟合 y(tau) = c0 + c1*tau + c2*tau^2 (tau in [-(W-1)..0])，
    返回右端点 tau=0 处的：
      - y1: 一阶导数 y'(j) = c1
      - y2: 二阶导数 y''(j) = 2 * c2
      - rect: 一次线性拟合优度 R^2 (直线度 Rectilinearity in [0, 1])
    """
    n = len(series)
    y1 = np.full(n, np.nan, dtype=np.float64)
    y2 = np.full(n, np.nan, dtype=np.float64)
    rect = np.full(n, np.nan, dtype=np.float64)

    if n < window:
        return y1, y2, rect

    tau = np.arange(-(window - 1), 1, dtype=np.float64)
    X_quad = np.column_stack([np.ones(window), tau, tau ** 2])
    pinv_quad = np.linalg.pinv(X_quad)

    tau_mean = tau.mean()
    tau_centered = tau - tau_mean
    tau_ss = float(np.sum(tau_centered ** 2))

    windows = np.lib.stride_tricks.sliding_window_view(series, window_shape=window)
    scales = norm_scale[window - 1 :]
    valid = np.isfinite(scales) & (scales > 1e-12) & np.all(np.isfinite(windows), axis=1)

    normed_w = np.where(valid[:, None], windows / np.where(valid[:, None], scales[:, None], 1.0), np.nan)

    c1_arr = normed_w @ pinv_quad[1]
    c2_arr = normed_w @ pinv_quad[2]

    w_mean = np.mean(normed_w, axis=1, keepdims=True)
    w_centered = normed_w - w_mean
    beta_lin = (w_centered @ tau_centered) / tau_ss
    ss_tot = np.sum(w_centered ** 2, axis=1)
    ss_reg = (beta_lin ** 2) * tau_ss
    r2_lin = np.where(ss_tot > 1e-10, np.clip(ss_reg / (ss_tot + 1e-12), 0.0, 1.0), 1.0)

    y1[window - 1 :] = np.where(valid, c1_arr, np.nan)
    y2[window - 1 :] = np.where(valid, 2.0 * c2_arr, np.nan)
    rect[window - 1 :] = np.where(valid, r2_lin, np.nan)
    return y1, y2, rect


def compute_causal_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    """严格因果 SMA-TR，多空翻转完全不敏感。"""
    n = len(close)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    tr[1:] = np.maximum(
        high[1:] - low[1:],
        np.maximum(np.abs(high[1:] - close[:-1]), np.abs(low[1:] - close[:-1])),
    )
    return pd.Series(tr).rolling(period, min_periods=period).mean().to_numpy()


def compute_sma(arr: np.ndarray, period: int) -> np.ndarray:
    return pd.Series(arr).rolling(period, min_periods=period).mean().to_numpy()


# ============================================================================
# 2. 核心引擎：计算 9 大微分几何/势能算子与 6 态动力学符号序列
# ============================================================================

def compute_geometric_regimes(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    sigma: int,
    poly_win: int = 9,
) -> Tuple[np.ndarray, np.ndarray]:
    assert sigma in (1, -1)
    n = len(close)
    atr = compute_causal_atr(high, low, close, 14)
    safe_atr = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)

    o_s = sigma * open_
    c_s = sigma * close
    h_s = high.copy() if sigma == 1 else -low
    l_s = low.copy() if sigma == 1 else -high

    m10 = compute_sma(c_s, 10)
    m20 = compute_sma(c_s, 20)
    m35 = compute_sma(c_s, 35)
    m60 = compute_sma(c_s, 60)

    y1_10, y2_10, _ = _causal_poly2_endpoint_derivatives(m10, safe_atr, window=poly_win)
    y1_20, y2_20, rect_20 = _causal_poly2_endpoint_derivatives(m20, safe_atr, window=poly_win)
    y1_35, _, _ = _causal_poly2_endpoint_derivatives(m35, safe_atr, window=poly_win)

    g1_kap10 = y2_10 / np.power(1.0 + y1_10 ** 2, 1.5)
    g2_kap20 = y2_20 / np.power(1.0 + y1_20 ** 2, 1.5)
    g3_rect20 = rect_20

    g4_track = np.full(n, np.nan, dtype=np.float64)
    g5_spoon = np.full(n, np.nan, dtype=np.float64)
    lag = poly_win
    for j in range(lag, n):
        if np.isfinite(g2_kap20[j - lag]) and np.isfinite(g3_rect20[j]):
            g4_track[j] = max(0.0, g2_kap20[j - lag]) * g3_rect20[j] * float(y1_20[j] > 0.0)
            g5_spoon[j] = g3_rect20[j - lag] * max(0.0, -g2_kap20[j]) * float(y1_20[j - lag] > 0.0)

    g6_scurve = np.full(n, np.nan, dtype=np.float64)
    for j in range(6, n):
        if np.all(np.isfinite(g1_kap10[j - 6 : j + 1])) and np.isfinite(y1_35[j]):
            max_prior_neg_arc = float(np.max(-g1_kap10[j - 6 : j - 1]))
            curr_pos_arc = max(0.0, float(g1_kap10[j]))
            g6_scurve[j] = max(0.0, max_prior_neg_arc) * curr_pos_arc * float(y1_35[j] > 0.0)

    v60_raw = np.full(n, np.nan, dtype=np.float64)
    v60_raw[1:] = m60[1:] - m60[:-1]
    g7_potential = np.full(n, np.nan, dtype=np.float64)
    pot_w = 15
    for j in range(60 + pot_w, n):
        if not np.isfinite(safe_atr[j]):
            continue
        seg_v = v60_raw[j - pot_w + 1 : j + 1] / safe_atr[j]
        if np.all(np.isfinite(seg_v)):
            g7_potential[j] = float(np.mean(seg_v)) / (float(np.std(seg_v)) + 0.05)

    v10 = np.full(n, np.nan, dtype=np.float64)
    v20 = np.full(n, np.nan, dtype=np.float64)
    v35 = np.full(n, np.nan, dtype=np.float64)
    v10[1:] = (m10[1:] - m10[:-1]) / safe_atr[1:]
    v20[1:] = (m20[1:] - m20[:-1]) / safe_atr[1:]
    v35[1:] = (m35[1:] - m35[:-1]) / safe_atr[1:]

    candle_work_1 = (c_s - o_s) + 0.5 * (np.minimum(o_s, c_s) - l_s)
    g8_couple = np.full(n, np.nan, dtype=np.float64)
    g9_absorb = np.full(n, np.nan, dtype=np.float64)

    for j in range(60 + pot_w, n):
        if not np.isfinite(safe_atr[j]):
            continue
        best_couple = 0.0
        for m in (1, 2, 3):
            ik = float(np.sum(candle_work_1[j - m + 1 : j + 1])) / (math.sqrt(m) * safe_atr[j])
            d_omega = 0.5 * ((v10[j] - v10[j - m]) + (v20[j] - v20[j - m]))
            if np.isfinite(d_omega) and ik > 0.0 and d_omega > 0.0:
                best_couple = max(best_couple, ik * d_omega)
        g8_couple[j] = best_couple

        prior_bear_ik = float(np.sum(candle_work_1[j - 3 : j])) / (math.sqrt(3.0) * safe_atr[j])
        if prior_bear_ik < 0.0 and v35[j - 3] > 0.0 and v35[j] > 0.0:
            retention = min(1.5, v35[j] / (v35[j - 3] + 1e-6))
            g9_absorb[j] = (-prior_bear_ik) * retention
        else:
            g9_absorb[j] = 0.0

    geom_features = np.column_stack([
        g1_kap10,
        g2_kap20,
        g3_rect20,
        g4_track,
        g5_spoon,
        g6_scurve,
        g7_potential,
        g8_couple,
        g9_absorb,
    ])

    state_seq = np.full(n, -1, dtype=np.int32)
    valid_mask = np.all(np.isfinite(geom_features), axis=1)

    for j in range(n):
        if not valid_mask[j]:
            continue

        has_macro_pot = g7_potential[j] >= 0.8 and v35[j] > 0.0
        aligned_ribbon = (m10[j] > m20[j]) and (m20[j] > m35[j])
        recent_pullback = any(state_seq[max(0, j - 5) : j] == 3)

        if (g5_spoon[j] > 0.015 and v10[j] < v20[j]) or (
            y1_20[j - 4] > 0.05 and g2_kap20[j] < -0.015 and c_s[j] < m10[j]
        ):
            state_seq[j] = 5  # S5_SPOON_DECAY
        elif has_macro_pot and (recent_pullback or g9_absorb[j] > 0.0) and g6_scurve[j] > 0.0 and g8_couple[j] > 0.02:
            state_seq[j] = 4  # S4_SCURVE_TRIGGER
        elif has_macro_pot and (v10[j] <= 0.0 or g1_kap10[j] < 0.0) and c_s[j] >= m35[j]:
            state_seq[j] = 3  # S3_SCURVE_PULLBACK
        elif has_macro_pot and aligned_ribbon and g3_rect20[j] >= 0.82 and v20[j] > 0.0:
            state_seq[j] = 2  # S2_PARALLEL_TRACK
        elif g2_kap20[j] > 0.008 and g8_couple[j] > 0.04 and v10[j] > v20[j]:
            state_seq[j] = 1  # S1_ARC_IGNITE
        else:
            state_seq[j] = 0  # S0_CHOP

    return geom_features, state_seq


# ============================================================================
# 3. 四桶客观轨迹解剖器（对齐笔记 Bucket A/B/C/D 规范 + 软仓位评估）
# ============================================================================

@dataclass
class TradeAnatomy:
    bar_idx: int
    sigma: int
    entry_state: int
    prior_5_state: int
    prior_10_state: int
    post_5_state: int
    post_15_state: int
    net_r_20: float
    mfe_r: float
    mae_r: float
    bars_held: int
    bucket: str
    soft_weight: float


def dissect_candidate_trades(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr: np.ndarray,
    geom_features: np.ndarray,
    state_seq: np.ndarray,
    sigma: int,
    horizon: int = 22,
    stop_atr_mult: float = 1.2,
    cost_r: float = 0.06,
    cooldown: int = 8,
) -> List[TradeAnatomy]:
    n = len(close)
    results: List[TradeAnatomy] = []
    last_trig = -cooldown - 1

    for j in range(78, n - horizon - 1):
        if state_seq[j] < 0 or not np.isfinite(atr[j]) or atr[j] <= 1e-12:
            continue
        if geom_features[j, 7] <= 0.025:
            continue
        if j - last_trig < cooldown:
            continue
        last_trig = j

        risk_unit = stop_atr_mult * atr[j]
        entry_px = close[j]

        mfe_r = 0.0
        mae_r = 0.0
        stopped_bar = -1

        for step in range(1, horizon + 1):
            k = j + step
            if sigma == 1:
                fav = (high[k] - entry_px) / risk_unit
                adv = (entry_px - low[k]) / risk_unit
            else:
                fav = (entry_px - low[k]) / risk_unit
                adv = (high[k] - entry_px) / risk_unit

            if adv >= 1.0 and stopped_bar < 0:
                stopped_bar = step
                mae_r = max(mae_r, 1.0)
                break
            mfe_r = max(mfe_r, fav)
            mae_r = max(mae_r, adv)

        if stopped_bar > 0:
            net_r = -1.0 - cost_r
            held = stopped_bar
        else:
            raw_exit_r = sigma * (close[j + horizon] - entry_px) / risk_unit
            net_r = raw_exit_r - cost_r
            held = horizon

        if net_r <= -0.8 and mfe_r < 0.5:
            bucket = "Bucket_A_InstantStop"
        elif mfe_r >= 2.5 and net_r <= 0.3:
            bucket = "Bucket_B_Giveback"
        elif held >= 20 and mfe_r < 1.0 and net_r < 0.2:
            bucket = "Bucket_C_Zombie"
        elif net_r >= 3.0 or mfe_r >= 3.5:
            bucket = "Bucket_D_Runner"
        else:
            bucket = "Bucket_Mid_Normal"

        recent_spoon = any(state_seq[j - 3 : j + 1] == 5) or (geom_features[j, 4] > 0.012)
        strong_resonance = (state_seq[j] in (2, 4)) and (geom_features[j, 6] >= 1.0)
        if recent_spoon:
            w_soft = 0.0
        elif strong_resonance:
            w_soft = 1.0
        else:
            w_soft = 0.35

        results.append(
            TradeAnatomy(
                bar_idx=j,
                sigma=sigma,
                entry_state=int(state_seq[j]),
                prior_5_state=int(state_seq[j - 5]),
                prior_10_state=int(state_seq[j - 10]),
                post_5_state=int(state_seq[j + 5]),
                post_15_state=int(state_seq[j + 15]),
                net_r_20=float(net_r),
                mfe_r=float(mfe_r),
                mae_r=float(mae_r),
                bars_held=held,
                bucket=bucket,
                soft_weight=w_soft,
            )
        )

    return results


# ============================================================================
# 4. 前后序马尔可夫演变矩阵与跨期三折同号死锁审计
# ============================================================================

def summarize_regime_evolution_and_guards(
    trades: List[TradeAnatomy],
    n_folds: int = 3,
) -> Dict:
    if not trades:
        return {}

    trades_sorted = sorted(trades, key=lambda t: t.bar_idx)
    m = len(trades_sorted)

    by_prior_state: Dict[str, Dict[str, float]] = {}
    for st_code, st_name in enumerate(STATE_LABELS):
        sub = [t for t in trades_sorted if t.prior_5_state == st_code]
        if not sub:
            continue
        by_prior_state[st_name] = {
            "count": len(sub),
            "mean_net_R": round(float(np.mean([t.net_r_20 for t in sub])), 3),
            "bucket_D_runner_rate": round(sum(t.bucket == "Bucket_D_Runner" for t in sub) / len(sub), 3),
            "bucket_A_instant_stop_rate": round(sum(t.bucket == "Bucket_A_InstantStop" for t in sub) / len(sub), 3),
        }

    runners = [t for t in trades_sorted if t.bucket == "Bucket_D_Runner"]
    instant_stops = [t for t in trades_sorted if t.bucket == "Bucket_A_InstantStop"]

    def top_state_dist(sub_list: List[TradeAnatomy], attr: str) -> Dict[str, float]:
        if not sub_list:
            return {}
        counts: Dict[str, int] = {}
        for x in sub_list:
            code = getattr(x, attr)
            if 0 <= code < len(STATE_LABELS):
                lbl = STATE_LABELS[code]
                counts[lbl] = counts.get(lbl, 0) + 1
        return {k: round(v / len(sub_list), 3) for k, v in sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:3]}

    evolution_signature = {
        "True_Runners_Pre10": top_state_dist(runners, "prior_10_state"),
        "True_Runners_Pre5": top_state_dist(runners, "prior_5_state"),
        "True_Runners_AtTrigger": top_state_dist(runners, "entry_state"),
        "True_Runners_Post5": top_state_dist(runners, "post_5_state"),
        "Instant_Stops_Pre5": top_state_dist(instant_stops, "prior_5_state"),
        "Instant_Stops_AtTrigger": top_state_dist(instant_stops, "entry_state"),
    }

    post5_spoon = [t for t in trades_sorted if t.post_5_state == 5]
    post5_track = [t for t in trades_sorted if t.post_5_state == 2]
    spoon_exit_audit = {
        "post5_in_SPOON_count": len(post5_spoon),
        "post5_in_SPOON_mean_final_R": round(float(np.mean([t.net_r_20 for t in post5_spoon])), 3) if post5_spoon else 0.0,
        "post5_in_TRACK_count": len(post5_track),
        "post5_in_TRACK_mean_final_R": round(float(np.mean([t.net_r_20 for t in post5_track])), 3) if post5_track else 0.0,
    }

    raw_total_r = float(np.sum([t.net_r_20 for t in trades_sorted]))
    soft_total_r = float(np.sum([t.net_r_20 * t.soft_weight for t in trades_sorted]))
    raw_risk_units = float(len(trades_sorted))
    soft_risk_units = float(np.sum([t.soft_weight for t in trades_sorted])) + 1e-9

    runner_kept_non_zero = sum(t.soft_weight > 0.0 for t in runners) / max(len(runners), 1)

    fold_edges = np.linspace(0, m, n_folds + 1, dtype=int)
    fold_lifts: List[float] = []
    for fi in range(n_folds):
        sub_f = trades_sorted[fold_edges[fi] : fold_edges[fi + 1]]
        if not sub_f:
            continue
        r_raw_mean = float(np.mean([t.net_r_20 for t in sub_f]))
        w_sum = float(np.sum([t.soft_weight for t in sub_f])) + 1e-9
        r_soft_per_unit = float(np.sum([t.net_r_20 * t.soft_weight for t in sub_f])) / w_sum
        fold_lifts.append(round(r_soft_per_unit - r_raw_mean, 3))

    bucket_dist: Dict[str, int] = {}
    for t in trades_sorted:
        bucket_dist[t.bucket] = bucket_dist.get(t.bucket, 0) + 1

    return {
        "total_candidates": m,
        "bucket_distribution": bucket_dist,
        "by_prior_5_bar_regime": by_prior_state,
        "evolution_signature": evolution_signature,
        "spoon_exit_sensor_audit": spoon_exit_audit,
        "soft_sizing_evaluation": {
            "raw_1R_total_net_R": round(raw_total_r, 2),
            "soft_sized_total_net_R": round(soft_total_r, 2),
            "raw_expectancy_per_1R_risk": round(raw_total_r / raw_risk_units, 3),
            "soft_expectancy_per_1R_risk": round(soft_total_r / soft_risk_units, 3),
            "bucket_D_runner_participation_rate": round(runner_kept_non_zero, 3),
            "fold_expectancy_lifts": fold_lifts,
            "all_folds_positive_lift": all(x > 0 for x in fold_lifts) if fold_lifts else False,
        },
    }


# ============================================================================
# 5. 严格因果 & 100% 多空对称单元测试 + 合成“圆弧-轨道-S弯-勺子”验证
# ============================================================================

def run_phase2_selftest() -> str:
    rng = np.random.default_rng(2026)
    n = 2400

    drift = np.zeros(n, dtype=np.float64)
    cursor = 90
    direction = 1.0
    while cursor + 150 < n:
        for k in range(18):
            drift[cursor + k] = direction * (0.04 * (k + 1))
        drift[cursor + 18 : cursor + 40] = direction * 0.55
        drift[cursor + 40 : cursor + 46] = -direction * 0.32
        drift[cursor + 46 : cursor + 74] = direction * 0.85
        for k in range(16):
            drift[cursor + 74 + k] = direction * (0.45 - 0.055 * k)
        drift[cursor + 83] = direction * 1.15
        drift[cursor + 90 : cursor + 115] = -direction * 0.70

        cursor += 140
        direction *= -1.0

    rets = drift + rng.normal(0.0, 0.42, size=n)
    close = 2000.0 + np.cumsum(rets)
    open_ = np.empty(n)
    open_[0] = close[0]
    open_[1:] = close[:-1] + rng.normal(0.0, 0.08, size=n - 1)
    high = np.maximum(open_, close) + np.abs(rng.normal(0.28, 0.15, size=n))
    low = np.minimum(open_, close) - np.abs(rng.normal(0.28, 0.15, size=n))

    cut_j = 950
    g_orig, s_orig = compute_geometric_regimes(open_, high, low, close, sigma=1)

    o_m, h_m, l_m, c_m = open_.copy(), high.copy(), low.copy(), close.copy()
    c_m[cut_j + 1 :] *= 5.0
    h_m[cut_j + 1 :] *= 6.0
    l_m[cut_j + 1 :] *= 0.1
    o_m[cut_j + 1 :] *= 5.0

    g_mut, s_mut = compute_geometric_regimes(o_m, h_m, l_m, c_m, sigma=1)
    causal_err = float(np.nanmax(np.abs(g_orig[: cut_j + 1] - g_mut[: cut_j + 1])))
    state_causal_ok = bool(np.array_equal(s_orig[: cut_j + 1], s_mut[: cut_j + 1]))
    assert causal_err == 0.0 and state_causal_ok, f"因果截断失败: err={causal_err}"

    M_const = 10000.0
    g_mirror, s_mirror = compute_geometric_regimes(
        M_const - open_,
        M_const - low,
        M_const - high,
        M_const - close,
        sigma=-1,
    )
    valid_g = np.isfinite(g_orig)
    sym_err = float(np.max(np.abs(g_orig[valid_g] - g_mirror[valid_g])))
    state_sym_ok = bool(np.array_equal(s_orig, s_mirror))
    assert sym_err < 1e-11 and state_sym_ok, f"多空镜像对称失败: err={sym_err}"

    atr = compute_causal_atr(high, low, close, 14)
    g_short, s_short = compute_geometric_regimes(open_, high, low, close, sigma=-1)

    trades_long = dissect_candidate_trades(high, low, close, atr, g_orig, s_orig, sigma=1)
    trades_short = dissect_candidate_trades(high, low, close, atr, g_short, s_short, sigma=-1)
    summary = summarize_regime_evolution_and_guards(trades_long + trades_short, n_folds=3)

    md = [
        "# Phase II 自检与“圆弧-直线-S弯-勺子”演变自学习验证报告",
        f"- **严格因果零未来校验 (<= j 篡改未来数据最大误差)**: `{causal_err:.12f}` (PASS)",
        f"- **100% 多空镜像对称校验 (翻转价格与极性最大误差)**: `{sym_err:.12e}` (PASS)",
        f"- **多空总考察候选数**: `{summary['total_candidates']}` (多 `{len(trades_long)}`, 空 `{len(trades_short)}`)",
        f"- **客观四桶轨迹分布**: `{json.dumps(summary['bucket_distribution'], ensure_ascii=False)}`",
        "",
        "## 1. 入场前 5 根所处“均线演变状态”对事后盈亏与爆拉率的决定性影响",
        "| 入场前 5 根背景状态 | 样本数 | 22根平均净 R | Bucket_D 真爆拉率 | Bucket_A 瞬死止损率 |",
        "| :--- | :---: | :---: | :---: | :---: |",
    ]
    for st_name, stats in summary["by_prior_5_bar_regime"].items():
        md.append(
            f"| `{st_name}` | {stats['count']} | **{stats['mean_net_R']:+.3f}R** | "
            f"{stats['bucket_D_runner_rate']:.1%} | {stats['bucket_A_instant_stop_rate']:.1%} |"
        )

    md.extend([
        "",
        "## 2. 真爆拉标杆 (Bucket_D) vs 瞬死假信号 (Bucket_A) 的前后序演变指纹",
        "```json",
        json.dumps(summary["evolution_signature"], indent=2, ensure_ascii=False),
        "```",
        "",
        "## 3. “勺子预警 (S5_SPOON_DECAY)”作为动态离场传感器的客观验证",
        "```json",
        json.dumps(summary["spoon_exit_sensor_audit"], indent=2, ensure_ascii=False),
        "```",
        "",
        "## 4. 连续软仓位路由 (1.0R / 0.35R / 0R) 跨期三折同号增益审计",
        "```json",
        json.dumps(summary["soft_sizing_evaluation"], indent=2, ensure_ascii=False),
        "```",
    ])
    return "\n".join(md)


def run_on_csv(csv_path: str, n_folds: int = 3) -> str:
    df = pd.read_csv(csv_path)
    cols = {c.lower(): c for c in df.columns}
    for req in ("open", "high", "low", "close"):
        if req not in cols:
            raise ValueError(f"CSV 缺少必需字段 {req}, 当前列: {list(df.columns)}")

    open_ = df[cols["open"]].to_numpy(dtype=np.float64)
    high = df[cols["high"]].to_numpy(dtype=np.float64)
    low = df[cols["low"]].to_numpy(dtype=np.float64)
    close = df[cols["close"]].to_numpy(dtype=np.float64)

    atr = compute_causal_atr(high, low, close, 14)
    g_l, s_l = compute_geometric_regimes(open_, high, low, close, sigma=1)
    g_s, s_s = compute_geometric_regimes(open_, high, low, close, sigma=-1)

    t_l = dissect_candidate_trades(high, low, close, atr, g_l, s_l, sigma=1)
    t_s = dissect_candidate_trades(high, low, close, atr, g_s, s_s, sigma=-1)
    summary = summarize_regime_evolution_and_guards(t_l + t_s, n_folds=n_folds)

    return "# 实盘历史数据：圆弧-直线-勺子演变自学习报告\n\n```json\n" + json.dumps(summary, indent=2, ensure_ascii=False) + "\n```"


def main() -> None:
    parser = argparse.ArgumentParser(description="Phase II 圆弧-直线-勺子微分几何状态机与自学习引擎")
    parser.add_argument("--csv", type=str, default="", help="输入连续 OHLC CSV 路径")
    parser.add_argument("--folds", type=int, default=3, help="时间顺序分段验证折数")
    parser.add_argument("--out_report", type=str, default="", help="保存 Markdown 报告路径")
    parser.add_argument("--selftest", action="store_true", help="运行严格因果/对称自检与合成全周期演变实验")
    args = parser.parse_args()

    if args.selftest or not args.csv:
        report = run_phase2_selftest()
    else:
        report = run_on_csv(args.csv, n_folds=args.folds)

    if args.out_report:
        with open(args.out_report, "w", encoding="utf-8") as f:
            f.write(report)
    print(report)


if __name__ == "__main__":
    main()