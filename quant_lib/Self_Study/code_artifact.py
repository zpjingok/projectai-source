#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
causal_surge_self_learner.py
纯 OHLC 严格因果 & 100% 多空镜像对称：连涨/爆拉行情自学习与反事实解剖引擎
融合：
  1. 拓扑事件粗筛 + 客观动力学拐点寻优 j*（零未来函数，自动去重防标签自相关，不强求命中人工 j=0）
  2. Triple-Barrier 前向首达条件概率 (+3 ATR vs -1 ATR) + 事后 3/5/20 根 & MFE/MAE 全景轨迹解剖
  3. 三大数学几何视角（流形相空间弹性、FIR 历史扣抵真空阻抗、分形路径与局部正交回归突刺）共 9 个无量纲特征
  4. 跨时间切片（Walk-Forward Folds）稳健增益验证 + “形似神散（Twin Failure）”自动归因报告
"""

from __future__ import annotations
import argparse
import json
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd


# ============================================================================
# 1. 基础严格因果算子与多空极性镜像变换
# ============================================================================

FEATURE_NAMES: List[str] = [
    "F1_elastic_spring",     # 视角1: 相空间阻尼弹性恢复比
    "F2_laminar_order",      # 视角1: 均线丝带层流共线有序度 [-1, 1]
    "F3_macro_curvature",    # 视角1: 慢线 MA35 微分几何曲率
    "F4_deduct_vacuum_20",   # 视角2: MA20 已知历史扣抵真空度 (零未来函数预判均线阻力)
    "F5_deduct_vacuum_35",   # 视角2: MA35 已知历史扣抵真空度
    "F6_candle_pull_work",   # 视角2: K线对均线簇瞬时穿透做功
    "F7_area_retention",     # 视角2: 走廊正负冲量积分留存比
    "F8_fractal_compress",   # 视角3: 前序蓄势分形极差压缩度
    "F9_ols_innov_z",        # 视角3: 局部正交线性回归外推突刺残差 Z
]


def compute_causal_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, period: int = 14) -> np.ndarray:
    """严格因果简单移动平均 True Range (SMA-TR)，保证多空价格取反时绝对不变。"""
    n = len(close)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = high[0] - low[0]
    prev_c = close[:-1]
    tr[1:] = np.maximum(
        high[1:] - low[1:],
        np.maximum(np.abs(high[1:] - prev_c), np.abs(low[1:] - prev_c)),
    )
    atr = pd.Series(tr).rolling(period, min_periods=period).mean().to_numpy()
    return atr


def compute_sma(arr: np.ndarray, period: int) -> np.ndarray:
    """严格因果纯 SMA。"""
    return pd.Series(arr).rolling(period, min_periods=period).mean().to_numpy()


def compute_directional_features(
    open_: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    sigma: int,
    atr_period: int = 14,
) -> Tuple[np.ndarray, np.ndarray]:
    """
    对给定方向极性 sigma in {+1 (多), -1 (空)} 计算：
      - features: shape (N, 9)，第 j 行仅依赖 <= j 的已收盘 OHLC 数据（100% 严格因果）
      - candidate_mask: shape (N,) bool，无参拓扑事件粗筛掩码（避免在垃圾震荡逐根重叠打标）
    当 (O, H, L, C) -> (-O, -L, -H, -C) 且 sigma -> -sigma 时，输出逐位精确相等（100% 镜像对称）。
    """
    assert sigma in (1, -1), "sigma must be +1 or -1"
    n = len(close)
    atr = compute_causal_atr(high, low, close, atr_period)
    safe_atr = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)

    # 极性对齐序列: 多头看原序列，空头看精确镜像序列 (-O, -L, -H, -C)
    o_s = sigma * open_
    c_s = sigma * close
    if sigma == 1:
        h_s = high.copy()
        l_s = low.copy()
    else:
        h_s = -low
        l_s = -high

    # 纯 SMA 均线簇
    m5 = compute_sma(c_s, 5)
    m10 = compute_sma(c_s, 10)
    m20 = compute_sma(c_s, 20)
    m35 = compute_sma(c_s, 35)

    # 归一化均线一阶速度 v_N(j) = (M_N(j) - M_N(j-1)) / ATR(j)
    def norm_vel(m: np.ndarray, step: int = 1) -> np.ndarray:
        v = np.full(n, np.nan, dtype=np.float64)
        v[step:] = (m[step:] - m[:-step]) / (step * safe_atr[step:])
        return v

    v5 = norm_vel(m5, 1)
    v10 = norm_vel(m10, 1)
    v20 = norm_vel(m20, 1)
    v35 = norm_vel(m35, 1)

    # --- 视角 1: 流形力学与相空间弹性 ---
    g12 = (m10 - m20) / safe_atr
    dg12 = np.full(n, np.nan, dtype=np.float64)
    dg12[1:] = g12[1:] - g12[:-1]
    ddg12 = np.full(n, np.nan, dtype=np.float64)
    ddg12[2:] = dg12[2:] - dg12[1:-1]

    m20_3step = np.full(n, np.nan, dtype=np.float64)
    m20_3step[3:] = np.sign(m20[3:] - m20[:-3])
    f1_elastic = (ddg12 / (1.0 + np.abs(v20))) * m20_3step

    # 丝带层流有序度 (自然尺度权重 1/sqrt(N))
    periods = np.array([5.0, 10.0, 20.0, 35.0])
    weights = (1.0 / np.sqrt(periods))
    weights /= np.linalg.norm(weights)
    v_stack = np.vstack([v5, v10, v20, v35])  # (4, N)
    v_norm = np.sqrt(np.sum(v_stack ** 2, axis=0) + 1e-12)
    f2_laminar = np.sum(weights[:, None] * v_stack, axis=0) / v_norm

    # 慢线 MA35 微分几何曲率
    v35_lag3 = np.full(n, np.nan, dtype=np.float64)
    v35_lag3[3:] = v35[:-3]
    f3_macro_curv = (v35 - v35_lag3) / np.power(1.0 + v35 ** 2, 1.5)

    # --- 视角 2: FIR 已知历史扣抵真空度与 K 线穿透做功 ---
    def deduct_vacuum(lookback_n: int) -> np.ndarray:
        out = np.full(n, np.nan, dtype=np.float64)
        for j in range(lookback_n, n):
            known_anchor_mean = (c_s[j - lookback_n + 1] + c_s[j - lookback_n + 2] + c_s[j - lookback_n + 3]) / 3.0
            out[j] = (c_s[j] - known_anchor_mean) / safe_atr[j]
        return out

    f4_vac20 = deduct_vacuum(20)
    f5_vac35 = deduct_vacuum(35)

    # K 线穿透做功
    body = c_s - o_s
    reject_wick = np.minimum(o_s, c_s) - l_s
    pull_layers = np.full(n, np.nan, dtype=np.float64)
    for j in range(35, n):
        cnt = (
            float(c_s[j] > c_s[j - 5])
            + float(c_s[j] > c_s[j - 10])
            + float(c_s[j] > c_s[j - 20])
            + float(c_s[j] > c_s[j - 35])
        ) / 4.0
        pull_layers[j] = cnt
    f6_pull_work = ((body + 0.5 * reject_wick) / safe_atr) * pull_layers

    # 15 根走廊正负积分面积留存比
    pos_g = pd.Series(np.maximum(0.0, g12)).rolling(15, min_periods=15).sum().to_numpy()
    neg_g = pd.Series(np.maximum(0.0, -g12)).rolling(15, min_periods=15).sum().to_numpy()
    abs_g = pd.Series(np.abs(g12)).rolling(15, min_periods=15).sum().to_numpy()
    f7_area_ret = (pos_g - neg_g) / (abs_g + 1e-9)

    # --- 视角 3: 分形路径紧致度与局部正交线性回归外推突刺 ---
    ws, wl = 5, 15
    rng_s = (
        pd.Series(h_s).rolling(ws, min_periods=ws).max().to_numpy()
        - pd.Series(l_s).rolling(ws, min_periods=ws).min().to_numpy()
    )
    rng_l = (
        pd.Series(h_s).rolling(wl, min_periods=wl).max().to_numpy()
        - pd.Series(l_s).rolling(wl, min_periods=wl).min().to_numpy()
    )
    f8_compress = 1.0 - rng_s / (rng_l + 1e-9)

    # 过去 L=12 根 (j-12 .. j-1) 线性拟合，预测 j 的外推标准化残差
    ols_len = 12
    f9_innov_z = np.full(n, np.nan, dtype=np.float64)
    x_vec = np.arange(ols_len, dtype=np.float64)
    x_mean = x_vec.mean()
    x_var = np.sum((x_vec - x_mean) ** 2)
    for j in range(max(35, ols_len + 1), n):
        if not np.isfinite(safe_atr[j]):
            continue
        y_seg = c_s[j - ols_len : j]
        y_mean = np.mean(y_seg)
        beta = np.sum((x_vec - x_mean) * (y_seg - y_mean)) / x_var
        alpha = y_mean - beta * x_mean
        y_hat_seg = alpha + beta * x_vec
        s_res = math.sqrt(float(np.mean((y_seg - y_hat_seg) ** 2)))
        pred_j = alpha + beta * float(ols_len)
        denom = max(s_res, 0.20 * safe_atr[j])
        f9_innov_z[j] = (c_s[j] - pred_j) / denom

    features = np.column_stack([
        f1_elastic,
        f2_laminar,
        f3_macro_curv,
        f4_vac20,
        f5_vac35,
        f6_pull_work,
        f7_area_ret,
        f8_compress,
        f9_innov_z,
    ])

    # --- 无魔法数字的纯符号拓扑粗筛器 (Candidate Ignition Event) ---
    v5_accel = np.zeros(n, dtype=bool)
    v5_accel[1:] = v5[1:] > v5[:-1]
    valid_rows = np.all(np.isfinite(features), axis=1)
    candidate_mask = valid_rows & (v20 >= 0.0) & (body > 0.0) & v5_accel

    return features, candidate_mask


def deduplicate_optimal_triggers(
    candidate_mask: np.ndarray,
    ignition_score: np.ndarray,
    cooldown_bars: int = 8,
) -> List[int]:
    """因果冷却去重器：严格仅使用过去冷却状态（零未来偷看），消除相邻重叠标签。"""
    selected: List[int] = []
    last_idx = -cooldown_bars - 1
    for j in range(len(candidate_mask)):
        if candidate_mask[j] and np.isfinite(ignition_score[j]):
            if j - last_idx >= cooldown_bars:
                selected.append(j)
                last_idx = j
    return selected


# ============================================================================
# 2. 前向多维标签评估器（仅在训练/研究阶段用于生成 Ground Truth Y，绝不混入特征 X）
# ============================================================================

@dataclass
class ForwardOutcome:
    bar_idx: int
    sigma: int
    tb_win_3_1: int          # 1 = 20根内先触及 +3 ATR 而未先触及 -1 ATR; 0 = 先触及 -1 ATR 或未达标
    first_hit_bar: int       # 首次触及边界的相对根数
    ret_3: float             # 3根净收益 (ATR 倍数)
    ret_5: float             # 5根净收益 (ATR 倍数)
    ret_20: float            # 20根净收益 (ATR 倍数)
    mfe_20: float            # 20根最大顺向峰值盈利 (ATR 倍数)
    mae_5: float             # 5根内最大逆向浮亏 (ATR 倍数)
    path_efficiency: float   # 爆拉纯度: ret_20 / sum(|bar_chg|)
    bucket: str              # TRUE_SURGE / TWIN_FAILURE / MFE_GIVEBACK / CHOP


def evaluate_forward_outcomes(
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr: np.ndarray,
    event_indices: List[int],
    sigma: int,
    horizon: int = 20,
    tp_atr: float = 3.0,
    sl_atr: float = 1.0,
) -> List[ForwardOutcome]:
    """评估候选点 j 事后 (j+1 .. j+horizon) 的真实市场结果。"""
    n = len(close)
    outcomes: List[ForwardOutcome] = []

    for j in event_indices:
        if j + horizon >= n or not np.isfinite(atr[j]) or atr[j] <= 1e-12:
            continue

        entry_c = close[j]
        unit = atr[j]

        tb_win = 0
        hit_bar = horizon
        resolved = False

        mfe_20 = 0.0
        mae_5 = 0.0

        for step in range(1, horizon + 1):
            k = j + step
            if sigma == 1:
                fav_exc = (high[k] - entry_c) / unit
                adv_exc = (entry_c - low[k]) / unit
            else:
                fav_exc = (entry_c - low[k]) / unit
                adv_exc = (high[k] - entry_c) / unit

            if fav_exc > mfe_20:
                mfe_20 = fav_exc
            if step <= 5 and adv_exc > mae_5:
                mae_5 = adv_exc

            if not resolved:
                hit_sl = adv_exc >= sl_atr
                hit_tp = fav_exc >= tp_atr
                if hit_sl and hit_tp:
                    tb_win = 0
                    hit_bar = step
                    resolved = True
                elif hit_sl:
                    tb_win = 0
                    hit_bar = step
                    resolved = True
                elif hit_tp:
                    tb_win = 1
                    hit_bar = step
                    resolved = True

        ret_3 = sigma * (close[j + 3] - entry_c) / unit
        ret_5 = sigma * (close[j + 5] - entry_c) / unit
        ret_20 = sigma * (close[j + horizon] - entry_c) / unit

        seg_c = close[j : j + horizon + 1]
        path_len = float(np.sum(np.abs(np.diff(seg_c)))) / unit
        path_eff = ret_20 / (path_len + 1e-9)

        if tb_win == 1 and ret_20 >= 2.0:
            bucket = "TRUE_SURGE"
        elif tb_win == 0 and mae_5 >= sl_atr and mfe_20 < 1.0:
            bucket = "TWIN_FAILURE"
        elif mfe_20 >= 2.5 and ret_20 <= 0.3:
            bucket = "MFE_GIVEBACK"
        else:
            bucket = "CHOP"

        outcomes.append(
            ForwardOutcome(
                bar_idx=j,
                sigma=sigma,
                tb_win_3_1=tb_win,
                first_hit_bar=hit_bar,
                ret_3=float(ret_3),
                ret_5=float(ret_5),
                ret_20=float(ret_20),
                mfe_20=float(mfe_20),
                mae_5=float(mae_5),
                path_efficiency=float(path_eff),
                bucket=bucket,
            )
        )
    return outcomes


# ============================================================================
# 3. 跨切片稳健条件概率学习器 (Opus 概率 Lift + 反过拟合跨期一致性检验)
# ============================================================================

@dataclass
class FeatureRuleAudit:
    feature_name: str
    direction_sign: int
    global_base_prob: float
    top_tercile_prob: float
    prob_lift_ratio: float
    mean_mfe_top: float
    fold_consistency: float
    twin_failure_delta_z: float


def run_walk_forward_feature_audit(
    X: np.ndarray,
    outcomes: List[ForwardOutcome],
    n_folds: int = 3,
) -> List[FeatureRuleAudit]:
    """按时间轴分段验证特征条件概率增益的一致性，并对比真爆拉与双生失败单。"""
    m = len(outcomes)
    if m < 15:
        return []

    y_tb = np.array([o.tb_win_3_1 for o in outcomes], dtype=np.float64)
    mfe_arr = np.array([o.mfe_20 for o in outcomes], dtype=np.float64)
    buckets = [o.bucket for o in outcomes]

    base_prob = float(np.mean(y_tb)) + 1e-9
    surge_mask = np.array([b == "TRUE_SURGE" for b in buckets], dtype=bool)
    fail_mask = np.array([b == "TWIN_FAILURE" for b in buckets], dtype=bool)

    fold_edges = np.linspace(0, m, n_folds + 1, dtype=int)
    audits: List[FeatureRuleAudit] = []

    for col_idx, fname in enumerate(FEATURE_NAMES):
        f_vals = X[:, col_idx]
        q_low, q_high = np.nanpercentile(f_vals, [33.3, 66.7])

        prob_high = float(np.mean(y_tb[f_vals >= q_high])) if np.any(f_vals >= q_high) else base_prob
        prob_low = float(np.mean(y_tb[f_vals <= q_low])) if np.any(f_vals <= q_low) else base_prob

        if prob_high >= prob_low:
            sign_dir = 1
            best_mask = f_vals >= q_high
            best_prob = prob_high
        else:
            sign_dir = -1
            best_mask = f_vals <= q_low
            best_prob = prob_low

        consistent_folds = 0
        valid_folds = 0
        for f_i in range(n_folds):
            s_idx, e_idx = fold_edges[f_i], fold_edges[f_i + 1]
            if e_idx - s_idx < 5:
                continue
            valid_folds += 1
            sub_f = f_vals[s_idx:e_idx]
            sub_y = y_tb[s_idx:e_idx]
            sub_base = float(np.mean(sub_y))
            sub_q = np.nanpercentile(sub_f, 66.7 if sign_dir == 1 else 33.3)
            sub_sel = (sub_f >= sub_q) if sign_dir == 1 else (sub_f <= sub_q)
            if np.any(sub_sel) and float(np.mean(sub_y[sub_sel])) > sub_base:
                consistent_folds += 1

        fold_cons = consistent_folds / max(valid_folds, 1)

        if np.sum(surge_mask) >= 3 and np.sum(fail_mask) >= 3:
            mu_s = float(np.mean(f_vals[surge_mask]))
            mu_f = float(np.mean(f_vals[fail_mask]))
            pooled_sd = math.sqrt(
                0.5 * (float(np.var(f_vals[surge_mask])) + float(np.var(f_vals[fail_mask]))) + 1e-9
            )
            cohen_d = (mu_s - mu_f) / pooled_sd
        else:
            cohen_d = 0.0

        audits.append(
            FeatureRuleAudit(
                feature_name=fname,
                direction_sign=sign_dir,
                global_base_prob=base_prob,
                top_tercile_prob=best_prob,
                prob_lift_ratio=best_prob / base_prob,
                mean_mfe_top=float(np.mean(mfe_arr[best_mask])) if np.any(best_mask) else 0.0,
                fold_consistency=fold_cons,
                twin_failure_delta_z=cohen_d,
            )
        )

    audits.sort(key=lambda a: (round(a.fold_consistency, 2), a.prob_lift_ratio), reverse=True)
    return audits


# ============================================================================
# 4. 人工粗标样本邻域 j* 寻优与“形似而失败”双生样本挖掘器
# ============================================================================

def analyze_user_anchors_and_twins(
    features_pos: np.ndarray,
    features_neg: np.ndarray,
    cand_pos: np.ndarray,
    cand_neg: np.ndarray,
    high: np.ndarray,
    low: np.ndarray,
    close: np.ndarray,
    atr: np.ndarray,
    anchors: List[Dict],
    search_radius: int = 10,
) -> Dict:
    """在样本标注结构区间内客观寻找最优动力学拐点 j*，并挖掘相似成功/失败对比。"""
    n = len(close)
    anchor_opt_vectors: List[np.ndarray] = []
    anchor_records: List[Dict] = []

    for item in anchors:
        raw_idx = int(item["bar_index"])
        sigma = int(item.get("sigma", 1))
        feats = features_pos if sigma == 1 else features_neg
        cands = cand_pos if sigma == 1 else cand_neg

        lo_i = max(35, raw_idx - search_radius)
        hi_i = min(n - 21, raw_idx + search_radius)
        if lo_i >= hi_i:
            continue

        seg_scores = feats[lo_i : hi_i + 1, 5] + 0.5 * feats[lo_i : hi_i + 1, 8] + 0.5 * feats[lo_i : hi_i + 1, 0]
        seg_cands = cands[lo_i : hi_i + 1]
        if np.any(seg_cands):
            masked_scores = np.where(seg_cands, seg_scores, -1e9)
            j_star = lo_i + int(np.nanargmax(masked_scores))
        else:
            j_star = lo_i + int(np.nanargmax(seg_scores))

        anchor_opt_vectors.append(feats[j_star])
        out_star = evaluate_forward_outcomes(high, low, close, atr, [j_star], sigma=sigma)[0]
        anchor_records.append({
            "raw_anchor": raw_idx,
            "optimal_j_star": j_star,
            "shift_bars": j_star - raw_idx,
            "sigma": sigma,
            "mfe_20_atr": round(out_star.mfe_20, 2),
            "tb_win_3_1": out_star.tb_win_3_1,
        })

    if not anchor_opt_vectors:
        return {"anchors": [], "twin_comparison": {}}

    proto_mat = np.vstack(anchor_opt_vectors)
    proto_mean = np.nanmean(proto_mat, axis=0)

    all_cands_idx_pos = deduplicate_optimal_triggers(cand_pos, features_pos[:, 5] + features_pos[:, 8])
    all_cands_idx_neg = deduplicate_optimal_triggers(cand_neg, features_neg[:, 5] + features_neg[:, 8])

    pool_X: List[np.ndarray] = []
    pool_out: List[ForwardOutcome] = []
    for sigma, idxs, fmat in [(1, all_cands_idx_pos, features_pos), (-1, all_cands_idx_neg, features_neg)]:
        outs = evaluate_forward_outcomes(high, low, close, atr, idxs, sigma=sigma)
        out_map = {o.bar_idx: o for o in outs}
        for idx in idxs:
            if idx in out_map:
                pool_X.append(fmat[idx])
                pool_out.append(out_map[idx])

    if len(pool_X) < 10:
        return {"anchors": anchor_records, "twin_comparison": {}}

    pool_mat = np.vstack(pool_X)
    pool_sd = np.nanstd(pool_mat, axis=0) + 1e-6
    dists = np.linalg.norm((pool_mat - proto_mean) / pool_sd, axis=1)

    sim_cutoff = np.percentile(dists, 30.0)
    sim_indices = np.where(dists <= sim_cutoff)[0]

    sim_wins = [i for i in sim_indices if pool_out[i].tb_win_3_1 == 1]
    sim_fails = [i for i in sim_indices if pool_out[i].tb_win_3_1 == 0 and pool_out[i].mae_5 >= 1.0]

    diff_summary: Dict[str, Dict[str, float]] = {}
    if sim_wins and sim_fails:
        for c_i, fname in enumerate(FEATURE_NAMES):
            w_med = float(np.median(pool_mat[sim_wins, c_i]))
            f_med = float(np.median(pool_mat[sim_fails, c_i]))
            diff_summary[fname] = {
                "similar_win_median": round(w_med, 3),
                "similar_fail_median": round(f_med, 3),
                "win_minus_fail": round(w_med - f_med, 3),
            }

    return {
        "anchors": anchor_records,
        "similar_total": int(len(sim_indices)),
        "similar_win_rate_3_1": round(len(sim_wins) / max(len(sim_indices), 1), 3),
        "twin_comparison": diff_summary,
    }


# ============================================================================
# 5. 严格因果性 (Zero Lookahead) 与 100% 多空镜像对称自动化单元测试
# ============================================================================

def run_strict_invariance_selftest() -> str:
    rng = np.random.default_rng(42)
    n = 1500
    rets = rng.normal(0.0, 0.8, size=n)
    for start in range(100, n - 60, 120):
        rets[start : start + 12] += 0.65
        rets[start + 12 : start + 17] -= 0.25
        rets[start + 17 : start + 32] += 0.85

    close = 1000.0 + np.cumsum(rets)
    open_ = np.empty(n)
    open_[0] = close[0]
    open_[1:] = close[:-1] + rng.normal(0, 0.15, size=n - 1)
    high = np.maximum(open_, close) + np.abs(rng.normal(0.35, 0.2, size=n))
    low = np.minimum(open_, close) - np.abs(rng.normal(0.35, 0.2, size=n))

    test_j = 600
    f_orig, c_orig = compute_directional_features(open_, high, low, close, sigma=1)

    close_mut = close.copy()
    high_mut = high.copy()
    low_mut = low.copy()
    open_mut = open_.copy()
    close_mut[test_j + 1 :] *= 3.5
    high_mut[test_j + 1 :] *= 4.0
    low_mut[test_j + 1 :] *= 0.2
    open_mut[test_j + 1 :] *= 3.5

    f_mut, c_mut = compute_directional_features(open_mut, high_mut, low_mut, close_mut, sigma=1)
    max_causal_diff = float(np.nanmax(np.abs(f_orig[: test_j + 1] - f_mut[: test_j + 1])))
    cand_causal_equal = bool(np.array_equal(c_orig[: test_j + 1], c_mut[: test_j + 1]))
    assert max_causal_diff == 0.0 and cand_causal_equal, f"因果测试失败! diff={max_causal_diff}"

    mirror_offset = 5000.0
    o_inv = mirror_offset - open_
    h_inv = mirror_offset - low
    l_inv = mirror_offset - high
    c_inv = mirror_offset - close

    f_short_mirror, c_short_mirror = compute_directional_features(o_inv, h_inv, l_inv, c_inv, sigma=-1)
    valid = np.isfinite(f_orig)
    max_sym_diff = float(np.max(np.abs(f_orig[valid] - f_short_mirror[valid])))
    cand_sym_equal = bool(np.array_equal(c_orig, c_short_mirror))
    assert max_sym_diff < 1e-11 and cand_sym_equal, f"多空镜像测试失败! diff={max_sym_diff}"

    atr = compute_causal_atr(high, low, close, 14)
    f_neg, c_neg = compute_directional_features(open_, high, low, close, sigma=-1)

    idx_pos = deduplicate_optimal_triggers(c_orig, f_orig[:, 5] + f_orig[:, 8])
    idx_neg = deduplicate_optimal_triggers(c_neg, f_neg[:, 5] + f_neg[:, 8])

    out_pos = evaluate_forward_outcomes(high, low, close, atr, idx_pos, sigma=1)
    out_neg = evaluate_forward_outcomes(high, low, close, atr, idx_neg, sigma=-1)

    X_all = np.vstack(
        [f_orig[[o.bar_idx for o in out_pos]], f_neg[[o.bar_idx for o in out_neg]]]
    )
    outcomes_all = out_pos + out_neg
    audits = run_walk_forward_feature_audit(X_all, outcomes_all, n_folds=3)

    lines = [
        "# 自检与合成行情自学习验证报告",
        f"- **严格因果零未来检验 (<= j 篡改未来数据最大误差)**: `{max_causal_diff:.12f}` (PASS)",
        f"- **100% 多空镜像对称检验 (多空翻转最大误差)**: `{max_sym_diff:.12e}` (PASS)",
        f"- **独立去重拓扑候选事件总数**: `{len(outcomes_all)}` (多头 `{len(out_pos)}`, 空头 `{len(out_neg)}`)",
        "",
        "| 排名 | 几何特征名称 | 作用方向 | 候选基准胜率(+3/-1 ATR) | 最优分位条件胜率 | 概率增益 Lift | 最优分位20根均MFE | 跨期切片一致率 | 真爆拉 vs 形似失败 (Cohen's d) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for rank, a in enumerate(audits, 1):
        sign_str = "越大越好 (+)" if a.direction_sign > 0 else "越小越好 (-)"
        lines.append(
            f"| {rank} | `{a.feature_name}` | {sign_str} | {a.global_base_prob:.1%} | "
            f"**{a.top_tercile_prob:.1%}** | **{a.prob_lift_ratio:.2f}x** | "
            f"{a.mean_mfe_top:.2f} ATR | {a.fold_consistency:.0%} | {a.twin_failure_delta_z:+.2f} |"
        )
    return "\n".join(lines)


def run_on_dataframe(
    df: pd.DataFrame,
    anchors: Optional[List[Dict]] = None,
    n_folds: int = 4,
) -> str:
    req_cols = {"open", "high", "low", "close"}
    cols_lower = {c.lower(): c for c in df.columns}
    if not req_cols.issubset(cols_lower.keys()):
        raise ValueError(f"CSV 必须包含列: {req_cols}，当前列: {list(df.columns)}")

    open_ = df[cols_lower["open"]].to_numpy(dtype=np.float64)
    high = df[cols_lower["high"]].to_numpy(dtype=np.float64)
    low = df[cols_lower["low"]].to_numpy(dtype=np.float64)
    close = df[cols_lower["close"]].to_numpy(dtype=np.float64)

    atr = compute_causal_atr(high, low, close, 14)
    f_pos, c_pos = compute_directional_features(open_, high, low, close, sigma=1)
    f_neg, c_neg = compute_directional_features(open_, high, low, close, sigma=-1)

    idx_pos = deduplicate_optimal_triggers(c_pos, f_pos[:, 5] + f_pos[:, 8])
    idx_neg = deduplicate_optimal_triggers(c_neg, f_neg[:, 5] + f_neg[:, 8])

    out_pos = evaluate_forward_outcomes(high, low, close, atr, idx_pos, sigma=1)
    out_neg = evaluate_forward_outcomes(high, low, close, atr, idx_neg, sigma=-1)

    paired = [(o.bar_idx, f_pos[o.bar_idx], o) for o in out_pos] + [
        (o.bar_idx, f_neg[o.bar_idx], o) for o in out_neg
    ]
    paired.sort(key=lambda x: x[0])

    X_all = np.vstack([p[1] for p in paired])
    outcomes_all = [p[2] for p in paired]
    audits = run_walk_forward_feature_audit(X_all, outcomes_all, n_folds=n_folds)

    bucket_counts: Dict[str, int] = {}
    for o in outcomes_all:
        bucket_counts[o.bucket] = bucket_counts.get(o.bucket, 0) + 1

    md = [
        "# 连涨/爆拉行情因果自学习与反事实解剖报告",
        f"- **总输入 K 线数**: `{len(df)}`",
        f"- **去重后独立候选结构事件数**: `{len(outcomes_all)}` (多头 `{len(out_pos)}`, 空头 `{len(out_neg)}`)",
        f"- **四象限客观轨迹分布**: `{json.dumps(bucket_counts, ensure_ascii=False)}`",
        "",
        "## 一、 跨时间切片条件概率增益（Opus Triple-Barrier + MFE 审计）",
        "| 排名 | 几何特征 | 方向 | 基准胜率(+3/-1 ATR) | 最优分位胜率 | 增益 Lift | 20根平均MFE | 跨期切片一致率 | 真爆拉 vs 形似失败 (Cohen's d) |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for rk, a in enumerate(audits, 1):
        s_txt = "+" if a.direction_sign > 0 else "-"
        md.append(
            f"| {rk} | `{a.feature_name}` | `{s_txt}` | {a.global_base_prob:.1%} | "
            f"**{a.top_tercile_prob:.1%}** | **{a.prob_lift_ratio:.2f}x** | "
            f"{a.mean_mfe_top:.2f} ATR | {a.fold_consistency:.0%} | {a.twin_failure_delta_z:+.2f} |"
        )

    if anchors:
        twin_res = analyze_user_anchors_and_twins(
            f_pos, f_neg, c_pos, c_neg, high, low, close, atr, anchors
        )
        md.extend([
            "",
            "## 二、 用户粗标样本的客观拐点 j* 寻优与“形似却失败”双生解剖",
            f"- **高相似历史形态总数**: `{twin_res.get('similar_total', 0)}`",
            f"- **高相似形态 +3/-1 ATR 真实胜率**: `{twin_res.get('similar_win_rate_3_1', 0.0):.1%}`",
            "",
            "### 1. 样本锚点邻域最优动力学触发点 j* 对照（不强拧 j=0）",
            "```json",
            json.dumps(twin_res.get("anchors", []), indent=2, ensure_ascii=False),
            "```",
            "",
            "### 2. 为什么长得像你的样本却失败？（Similar_Win vs Similar_Fail 中位数对比）",
            "```json",
            json.dumps(twin_res.get("twin_comparison", {}), indent=2, ensure_ascii=False),
            "```",
        ])

    return "\n".join(md)


def main() -> None:
    parser = argparse.ArgumentParser(description="纯 OHLC 严格因果爆拉行情自学习引擎")
    parser.add_argument("--csv", type=str, default="", help="输入 OHLC CSV 文件路径")
    parser.add_argument("--anchors", type=str, default="", help="可选：用户粗标样本 JSON 路径 [{'bar_index': 520, 'sigma': 1}]")
    parser.add_argument("--folds", type=int, default=4, help="跨年份/时间段验证折数")
    parser.add_argument("--out_report", type=str, default="", help="输出 Markdown 报告路径")
    parser.add_argument("--selftest", action="store_true", help="运行严格因果与100%%多空镜像单元测试")
    args = parser.parse_args()

    if args.selftest or not args.csv:
        report = run_strict_invariance_selftest()
    else:
        df = pd.read_csv(args.csv)
        anchors = None
        if args.anchors:
            with open(args.anchors, "r", encoding="utf-8") as f:
                anchors = json.load(f)
        report = run_on_dataframe(df, anchors=anchors, n_folds=args.folds)

    if args.out_report:
        with open(args.out_report, "w", encoding="utf-8") as f:
            f.write(report)
    print(report)


if __name__ == "__main__":
    main()