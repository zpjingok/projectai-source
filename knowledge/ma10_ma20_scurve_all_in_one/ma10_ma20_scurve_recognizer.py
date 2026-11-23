#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MA10-MA20 纯微分几何 "优雅 S 形态 + 慢线稳步推进" 行情识别器
================================================================================
核心设计思想：
  严格只依赖 (MA10, MA20) 双均线序列自身的微分几何与运动学关系（零 K 线形态依赖、
  零 ATR 依赖、零其他均线依赖），跨品种、跨周期（3m / 15m / 60m / s60m / 240m / 1d）
  无量纲等比识别以下结构：
    1. [慢线稳步推进公理 Axiom I]  MA20 在交叉后呈高单调性、高线性度准匀速推进；
    2. [零拖累解耦公理 Axiom II]   MA10 走 S 弯回调减速期间，MA20 推进速度不衰减、曲率受强阻尼；
    3. [快线优雅S公理 Axiom III]   MA10 经历“一阶超调张开 -> 腰部有界平滑减速 -> 拐点重新抬头”，
                                   去趋势残差高度契合三次多项式标准 S 曲线，拒绝锯齿震荡与深 V 崩盘。

支持用法：
  1. Python 模块导入：
       from ma10_ma20_scurve_recognizer import recognize_ma10_ma20_scurve, SCurveConfig
       signals_df = recognize_ma10_ma20_scurve(df, mode="causal")
  2. 命令行扫描单文件（CSV / JSON / JSON.GZ）：
       python3 ma10_ma20_scurve_recognizer.py --input data.csv --mode causal --output hits.csv
  3. 命令行直接验证 favorite-samples 样本压缩包：
       python3 ma10_ma20_scurve_recognizer.py --verify-zip favorite-samples-2026-11-22.zip
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import gzip
import io
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union
import zipfile

import numpy as np
import pandas as pd


# ==============================================================================
# 一、参数配置（全部为无量纲纯几何比例阈值，天然跨周期跨品种尺度不变）
# ==============================================================================

@dataclass(frozen=True)
class SCurveConfig:
    """MA10-MA20 优雅 S 形态纯几何量化配置"""

    fast_period: int = 10
    slow_period: int = 20

    # 内生历史尺度滚动窗口 W（仅用 |ΔMA10| 与 |MA10 - MA20| 自身历史均值过滤死水横盘微米级噪点）
    scale_lookback: int = 50
    scale_min_periods: int = 15

    # 拓扑时间比例窗（以 10-20 为基准，若更改均线周期按 fast_period / 10 自动等比缩放）
    min_total_bars: int = 10          # L = j - t_cross + 1 最小总跨度
    max_total_bars: int = 22          # L = j - t_cross + 1 最大总跨度
    min_stage1_bars: int = 5          # L1 = t_peak - t_cross + 1（S 上半弧张开段）最小跨度
    max_stage1_bars: int = 15         # L1 最大跨度
    min_stage2_bars: int = 3          # L2 = j - t_peak（S 腰部减速收拢段）最小跨度
    max_stage2_bars: int = 10         # L2 最大跨度

    # 公理 I：MA20 稳步推进（Slow-Curve Steady Propulsion）
    min_ma20_er: float = 0.98         # 路径效率比 ER_20 = (S[j]-S[t0]) / Σ|v20| >= 0.98
    min_ma20_step_tol: float = -1e-9  # 交叉后 MA20 单根最小速度 >= 0（严禁慢线回头）
    min_ma20_r2: float = 0.90         # MA20 准直线最小二乘拟合优度 R^2_20 >= 0.90

    # 公理 II：S 弯过程不拖累 MA20 推进（Decoupled Immunity）
    min_ma20_vel_retain: float = 0.85 # Stage2 慢线均速 / Stage1 慢线均速 >= 0.85（S腰不减速拖累）
    min_ma20_end_vel_ratio: float = 0.70  # 拐点当根 v20[j] / 全段慢线均速 >= 0.70
    max_curv_damping_ratio: float = 0.62  # 二阶曲率标准差比 std(a20) / std(a10) <= 0.62

    # 公理 III：MA10 完美优雅 "S" 形态（Graceful Cubic S-Morphology）
    min_eq_overshoot: float = 1.65    # 均衡滞后超调比 O_eq = G_peak / (lag_diff * mean_v20) >= 1.65
    min_gap_tension: float = 1.25     # 峰值走廊宽度 / 历史平均走廊宽度 >= 1.25
    min_vel_tension: float = 1.60     # Stage1 最大快线速度 / 历史平均快线速度 >= 1.60
    min_vel_decay_ratio: float = -0.42  # 腰部最小斜率比 λ_v = v10_min / v10_max 下限（拦截深V暴跌）
    max_vel_decay_ratio: float = 0.08   # 腰部最小斜率比 λ_v 上限（必须明显走平或微勾，形成真S腰）
    min_gap_retrace: float = 0.28     # 拐点处走廊收拢比 (G_peak - G[j]) / G_peak >= 0.28
    max_gap_retrace: float = 1.20     # 拐点处走廊收拢比上限 <= 1.20（允许如 S-0622 浅吻慢线）
    min_pocket_kiss_ratio: float = -0.20  # S腰最低点 G_min / G_peak >= -0.20（拒绝有效死叉破位）
    min_s_cubic_r2: float = 0.84      # MA10 去趋势残差对三次多项式 S 曲线拟合优度 R^2 >= 0.84
    max_dgap_sign_flips: int = 3      # 走廊一阶差分符号翻转次数上限（拒绝锯齿状双顶/多峰揉搓）

    # 可选公理 IV（仅 mode="complete_s" 离线完整形态确认时启用）：下半弧二次发散确认
    complete_s_post_bars: int = 5     # 拐点后最大观察窗口 [j+1 .. min(n-1, j+K)]
    min_post_reexpand_ratio: float = 0.85  # 拐点后快线速度恢复至 >= 0.85 * 慢线速度（重新张口）

    # 同一交叉周期去重策略："first"（取首个因果拐点，推荐实盘/标注对齐）、"best"（取最高优雅分）、"none"
    deduplicate_by_cross: str = "first"

    def scaled_bounds(self) -> Tuple[int, int, int, int, int, int, float]:
        """按均线周期比自动缩放时间跨度与均衡相位差 lag_diff = (P_slow - P_fast) / 2"""
        scale = self.fast_period / 10.0
        lag_diff = 0.5 * (self.slow_period - self.fast_period)
        l_min = max(5, int(round(self.min_total_bars * scale)))
        l_max = max(l_min + 2, int(round(self.max_total_bars * scale)))
        l1_min = max(3, int(round(self.min_stage1_bars * scale)))
        l1_max = max(l1_min + 1, int(round(self.max_stage1_bars * scale)))
        l2_min = max(2, int(round(self.min_stage2_bars * scale)))
        l2_max = max(l2_min + 1, int(round(self.max_stage2_bars * scale)))
        return l_min, l_max, l1_min, l1_max, l2_min, l2_max, lag_diff


# ==============================================================================
# 二、基础工具函数：Gap-Reset 均线计算与多项式几何拟合
# ==============================================================================

def _is_truthy_gap(val: Any) -> bool:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return False
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, (int, float, np.integer, np.floating)):
        return float(val) != 0.0
    if isinstance(val, str):
        return val.strip().lower() in ("true", "1", "yes", "y", "gap")
    return False


def compute_gap_reset_sma(
    close: Sequence[float],
    period: int,
    gap_before: Optional[Sequence[Any]] = None,
    is_complete: Optional[Sequence[Any]] = None,
) -> np.ndarray:
    """
    严格对齐 close_sma_completed_gap_reset_v1：
    仅在连续已完成 K 线上计算简单移动平均 SMA；若遇到 gap_before=True，则重置连续窗口计数。
    """
    c = np.asarray(close, dtype=float)
    n = len(c)
    out = np.full(n, np.nan, dtype=float)
    if period <= 0 or n < period:
        return out

    run_sum = 0.0
    run_len = 0
    buf_start = 0

    for i in range(n):
        if gap_before is not None and _is_truthy_gap(gap_before[i]):
            run_sum = 0.0
            run_len = 0
            buf_start = i

        comp_ok = True
        if is_complete is not None and is_complete[i] is not None:
            v = is_complete[i]
            if isinstance(v, str):
                comp_ok = v.strip().lower() not in ("false", "0", "no")
            else:
                comp_ok = bool(v)

        if not comp_ok or np.isnan(c[i]):
            run_sum = 0.0
            run_len = 0
            buf_start = i + 1
            continue

        run_sum += c[i]
        run_len += 1
        if run_len > period:
            run_sum -= c[i - period]
            run_len = period
        if run_len == period and (i - buf_start + 1) >= period:
            out[i] = run_sum / period

    return out


def _linear_r2(y: np.ndarray) -> Tuple[float, float]:
    """计算序列 y 对等距时间轴 τ = 0..m-1 的一阶线性拟合斜率与决定系数 R^2"""
    m = len(y)
    if m < 3:
        return 0.0, 1.0
    tau = np.arange(m, dtype=float)
    t_mean = 0.5 * (m - 1)
    dt = tau - t_mean
    y_mean = float(np.mean(y))
    dy = y - y_mean
    ss_tot = float(np.dot(dy, dy))
    if ss_tot <= 1e-20:
        return 0.0, 0.0
    ss_tt = float(np.dot(dt, dt))
    slope = float(np.dot(dt, dy) / ss_tt)
    resid = dy - slope * dt
    ss_res = float(np.dot(resid, resid))
    r2 = max(0.0, min(1.0, 1.0 - ss_res / ss_tot))
    return slope, r2


def _detrended_cubic_s_r2(y: np.ndarray) -> float:
    """
    提取序列 y 去除一阶线性趋势后的纯净形态残差 y_tilde，
    并计算其与三次多项式 P_3(τ) = c3*τ^3 + c2*τ^2 + c1*τ + c0（标准单拐点 S 曲线族）的拟合优度 R^2。
    """
    m = len(y)
    if m < 5:
        return 0.0
    tau = np.linspace(-1.0, 1.0, m)
    slope, intercept = np.polyfit(tau, y, 1)
    y_tilde = y - (slope * tau + intercept)
    ss_tot = float(np.sum((y_tilde - np.mean(y_tilde)) ** 2))
    if ss_tot <= 1e-20:
        return 0.0
    coeffs = np.polyfit(tau, y_tilde, 3)
    y_hat = np.polyval(coeffs, tau)
    ss_res = float(np.sum((y_tilde - y_hat) ** 2))
    return max(0.0, min(1.0, 1.0 - ss_res / ss_tot))


# ==============================================================================
# 三、四大解耦几何积木（Axiom I / II / III + 优雅度评分）
# ==============================================================================

def check_ma20_steady_propulsion(
    S_seg: np.ndarray,
    v20_after_cross: np.ndarray,
    cfg: SCurveConfig,
) -> Optional[Dict[str, float]]:
    """
    积木 1（公理 I）：检验 MA20 在整个 S 形态区间内是否稳步推进
    """
    dS_net = float(S_seg[-1] - S_seg[0])
    path_S = float(np.sum(np.abs(v20_after_cross)))
    if dS_net <= 0.0 or path_S <= 0.0:
        return None

    er_20 = dS_net / path_S
    min_v20 = float(np.min(v20_after_cross))
    if er_20 < cfg.min_ma20_er or min_v20 < cfg.min_ma20_step_tol:
        return None

    slope_20, r2_20 = _linear_r2(S_seg)
    if slope_20 <= 0.0 or r2_20 < cfg.min_ma20_r2:
        return None

    chord = np.linspace(S_seg[0], S_seg[-1], len(S_seg))
    max_bow_ratio = float(np.max(np.abs(S_seg - chord)) / dS_net)

    return {
        "er_20": er_20,
        "r2_20": r2_20,
        "mean_v20": float(np.mean(v20_after_cross)),
        "min_v20": min_v20,
        "ma20_max_bow": max_bow_ratio,
    }


def check_ma20_decoupled_immunity(
    v10_seg: np.ndarray,
    v20_seg: np.ndarray,
    L1: int,
    mean_v20: float,
    cfg: SCurveConfig,
) -> Optional[Dict[str, float]]:
    """
    积木 2（公理 II）：检验 MA10 形成 S 腰减速回调时，是否完全未影响 MA20 的推进
    """
    v20_stage1 = v20_seg[1:L1]      # t_cross + 1 .. t_peak
    v20_stage2 = v20_seg[L1:]       # t_peak + 1 .. j
    if len(v20_stage1) == 0 or len(v20_stage2) == 0:
        return None

    mean_v20_s1 = float(np.mean(v20_stage1))
    mean_v20_s2 = float(np.mean(v20_stage2))
    if mean_v20_s1 <= 0.0:
        return None

    # 1. Stage 2 推进速度保持率
    v20_retain = mean_v20_s2 / mean_v20_s1
    if v20_retain < cfg.min_ma20_vel_retain:
        return None

    # 2. 拐点末端推进延续性
    end_vel_ratio = float(v20_seg[-1]) / mean_v20 if mean_v20 > 0 else 0.0
    if end_vel_ratio < cfg.min_ma20_end_vel_ratio:
        return None

    # 3. 二阶曲率阻尼比：慢线加速度标准差显著小于快线加速度标准差
    a10_seg = np.diff(v10_seg)
    a20_seg = np.diff(v20_seg)
    std_a10 = float(np.std(a10_seg))
    std_a20 = float(np.std(a20_seg))
    if std_a10 <= 1e-15:
        return None
    curv_ratio = std_a20 / std_a10
    if curv_ratio > cfg.max_curv_damping_ratio:
        return None

    return {
        "v20_retain": v20_retain,
        "v20_end_ratio": end_vel_ratio,
        "curv_ratio": curv_ratio,
    }


def check_ma10_graceful_s_geometry(
    F_seg: np.ndarray,
    G_seg: np.ndarray,
    v10_seg: np.ndarray,
    L1: int,
    mean_v20: float,
    lag_diff: float,
    scale_gap_j: float,
    scale_v10_j: float,
    cfg: SCurveConfig,
) -> Optional[Dict[str, float]]:
    """
    积木 3（公理 III）：检验 MA10 是否形成饱满、平滑、有界收敛再抬头的优雅 "S" 曲线
    """
    G_peak = float(G_seg[L1 - 1])
    v10_stage1 = v10_seg[:L1]
    v10_stage2 = v10_seg[L1:]

    v10_max = float(np.max(v10_stage1))
    v10_min = float(np.min(v10_stage2))
    if v10_max <= 0.0 or G_peak <= 0.0:
        return None

    # 1. 均衡滞后超调比 O_eq 与内生历史张力过滤（剔除横盘微幅杂波）
    eq_gap = lag_diff * mean_v20
    if eq_gap <= 0.0:
        return None
    overshoot_eq = G_peak / eq_gap
    tension_gap = G_peak / scale_gap_j
    tension_vel = v10_max / scale_v10_j
    if (
        overshoot_eq < cfg.min_eq_overshoot
        or tension_gap < cfg.min_gap_tension
        or tension_vel < cfg.min_vel_tension
    ):
        return None

    # 2. 腰部双向有界斜率衰减律 λ_v = v10_min / v10_max
    vel_ratio = v10_min / v10_max
    if not (cfg.min_vel_decay_ratio <= vel_ratio <= cfg.max_vel_decay_ratio):
        return None

    # 3. 走廊收拢幅度与浅吻底线
    G_min_s2 = float(np.min(G_seg[L1:]))
    retrace_j = (G_peak - float(G_seg[-1])) / G_peak
    pocket_kiss_ratio = G_min_s2 / G_peak
    if not (cfg.min_gap_retrace <= retrace_j <= cfg.max_gap_retrace):
        return None
    if pocket_kiss_ratio < cfg.min_pocket_kiss_ratio:
        return None

    # 4. 去趋势三次多项式 S 曲线正交拟合优度 R^2_{S,cubic}
    r2_s_cubic = _detrended_cubic_s_r2(F_seg)
    if r2_s_cubic < cfg.min_s_cubic_r2:
        return None

    # 5. 走廊包络单峰平滑度（防止双顶/锯齿震荡混入）
    dG = np.diff(G_seg)
    dG_nz = dG[np.abs(dG) > 1e-12]
    dG_flips = int(np.sum(np.diff(np.sign(dG_nz)) != 0)) if len(dG_nz) > 1 else 0
    if dG_flips > cfg.max_dgap_sign_flips:
        return None

    return {
        "overshoot_eq": overshoot_eq,
        "tension_gap": tension_gap,
        "tension_vel": tension_vel,
        "vel_ratio": vel_ratio,
        "retrace_j": retrace_j,
        "pocket_kiss_ratio": pocket_kiss_ratio,
        "r2_s_cubic": r2_s_cubic,
        "dG_flips": float(dG_flips),
    }


def compute_elegance_score(m1: Dict[str, float], m2: Dict[str, float], m3: Dict[str, float]) -> float:
    """
    积木 4：综合几何优雅度评分（0 ~ 100 分）
      - 慢线准直推进分（25分）：由 R^2_20 决定
      - 慢线抗扰解耦分（25分）：由 Stage2 速度保持率 ρ_retain 与二阶曲率阻尼比 κ_ratio 决定
      - 快线三次S拟合分（30分）：由去趋势三次S曲线拟合优度 R^2_{S,cubic} 决定
      - 腰部曲率匀称分（20分）：腰部斜率衰减比越接近黄金甜点区间 [-0.20, -0.05] 得分越高
    """
    s_steady = 25.0 * float(np.clip((m1["r2_20"] - 0.88) / 0.11, 0.0, 1.0))
    s_decouple = 25.0 * (
        0.5 * float(np.clip((m2["v20_retain"] - 0.85) / 0.65, 0.0, 1.0))
        + 0.5 * float(np.clip((0.65 - m2["curv_ratio"]) / 0.30, 0.0, 1.0))
    )
    s_cubic = 30.0 * float(np.clip((m3["r2_s_cubic"] - 0.82) / 0.16, 0.0, 1.0))
    s_waist = 20.0 * float(np.clip(1.0 - abs(m3["vel_ratio"] - (-0.14)) / 0.30, 0.0, 1.0))
    return round(s_steady + s_decouple + s_cubic + s_waist, 2)


# ==============================================================================
# 四、主识别引擎（支持 DataFrame / 数组输入，支持 causal 与 complete_s 双模式）
# ==============================================================================

def recognize_ma10_ma20_scurve(
    data: Union[pd.DataFrame, Dict[str, Sequence[Any]]],
    mode: str = "causal",
    directions: Sequence[str] = ("long", "short"),
    config: Optional[SCurveConfig] = None,
) -> pd.DataFrame:
    """
    在给定行情序列中识别所有满足“MA20稳步推进 + MA10优雅S形态且不拖累MA20”的信号点。

    参数：
      data: 包含 `ma10` 和 `ma20` 列的 DataFrame/字典；若无 `ma10`/`ma20` 列则自动从 `close` 计算。
      mode:
        - "causal"（默认，无未来函数）：在 S 腰部减速结束、MA10 首根重新抬头加速拐点 j 即刻触发；
        - "complete_s"（离线完整形态提取）：额外验证拐点后 complete_s_post_bars 根内快线重新追上慢线斜率二次张开。
      directions: ("long", "short") 或其子集。
      config: SCurveConfig 参数实例。

    返回：
      包含每个命中窗口完整拓扑锚点与几何量化指标的 pandas.DataFrame。
    """
    if mode not in ("causal", "complete_s"):
        raise ValueError(f"Unsupported mode={mode!r}; choose 'causal' or 'complete_s'.")

    cfg = config or SCurveConfig()
    df = data if isinstance(data, pd.DataFrame) else pd.DataFrame(data)
    n = len(df)
    if n == 0:
        return pd.DataFrame()

    ma_fast_col = f"ma{cfg.fast_period}"
    ma_slow_col = f"ma{cfg.slow_period}"
    gap_col = df["gap_before"].values if "gap_before" in df.columns else None
    comp_col = df["is_complete"].values if "is_complete" in df.columns else None

    if ma_fast_col in df.columns and df[ma_fast_col].notna().any():
        ma10 = df[ma_fast_col].astype(float).values
    elif "close" in df.columns:
        ma10 = compute_gap_reset_sma(df["close"].values, cfg.fast_period, gap_col, comp_col)
    else:
        raise ValueError(f"Input data must contain either '{ma_fast_col}' or 'close'.")

    if ma_slow_col in df.columns and df[ma_slow_col].notna().any():
        ma20 = df[ma_slow_col].astype(float).values
    elif "close" in df.columns:
        ma20 = compute_gap_reset_sma(df["close"].values, cfg.slow_period, gap_col, comp_col)
    else:
        raise ValueError(f"Input data must contain either '{ma_slow_col}' or 'close'.")

    # 标记连续性断点：任何 S 形态区间内部不得跨越 gap_before 断点
    gap_flags = np.zeros(n, dtype=bool)
    if gap_col is not None:
        for idx in range(n):
            if _is_truthy_gap(gap_col[idx]):
                gap_flags[idx] = True
    gap_prefix = np.cumsum(gap_flags.astype(int))

    # 纯均线内生历史尺度（严格因果滚动均值）
    raw_dv10 = np.abs(np.diff(ma10, prepend=np.nan))
    raw_dv10[gap_flags] = np.nan
    raw_gap = np.abs(ma10 - ma20)
    scale_v10 = pd.Series(raw_dv10).rolling(cfg.scale_lookback, min_periods=cfg.scale_min_periods).mean().values
    scale_gap = pd.Series(raw_gap).rolling(cfg.scale_lookback, min_periods=cfg.scale_min_periods).mean().values

    l_min, l_max, l1_min, l1_max, l2_min, l2_max, lag_diff = cfg.scaled_bounds()
    min_required_post = 1 if mode == "complete_s" else 0

    time_col = df["time"].values if "time" in df.columns else np.arange(n)
    src_time_col = (
        df["source_time"].values
        if "source_time" in df.columns
        else (df["trading_date"].values if "trading_date" in df.columns else time_col)
    )

    raw_candidates: List[Dict[str, Any]] = []

    for direction in directions:
        sgn = 1.0 if direction == "long" else -1.0
        F = sgn * ma10
        S = sgn * ma20
        G = F - S
        v10 = np.diff(F, prepend=np.nan)
        v20 = np.diff(S, prepend=np.nan)
        a10 = np.diff(v10, prepend=np.nan)

        start_j = max(cfg.slow_period + l_min, 2)
        end_j = n - min_required_post

        for j in range(start_j, end_j):
            if (
                np.isnan(F[j])
                or np.isnan(S[j])
                or np.isnan(scale_v10[j])
                or np.isnan(scale_gap[j])
                or scale_v10[j] <= 1e-12
                or scale_gap[j] <= 1e-12
            ):
                continue

            # 拓扑触发条件：j 处于 S 腰部减速谷底刚转正加速的拐点
            if not (v10[j] > 0.0 and a10[j] > 0.0):
                continue

            is_hook_turn = v10[j - 1] <= 0.0
            is_flat_waist_turn = (
                j >= 2
                and v10[j - 1] > 0.0
                and v10[j - 2] > v10[j - 1] < v10[j]
            )
            is_one_bar_confirm = (
                j >= 2
                and v10[j - 2] <= 0.0
                and 0.0 < v10[j - 1] < v10[j]
            )
            if not (is_hook_turn or is_flat_waist_turn or is_one_bar_confirm):
                continue

            # 回溯最近一次金叉/死叉起点 t_cross ∈ [j - l_max + 1 .. j - l_min + 1]
            search_hi = j - l_min + 1
            search_lo = max(1, j - l_max + 1)
            t_cross: Optional[int] = None
            for t in range(search_hi, search_lo - 1, -1):
                if np.isnan(G[t - 1]) or np.isnan(G[t]):
                    break
                if G[t - 1] <= 0.0 and G[t] > 0.0:
                    t_cross = t
                    break
            if t_cross is None:
                continue

            post_end = min(n - 1, j + cfg.complete_s_post_bars) if mode == "complete_s" else j
            if (gap_prefix[post_end] - gap_prefix[t_cross - 1]) > 0:
                continue
            if np.any(np.isnan(F[t_cross - 1 : post_end + 1])) or np.any(np.isnan(S[t_cross - 1 : post_end + 1])):
                continue

            # 定位上半弧走廊峰值点 t_peak
            G_seg = G[t_cross : j + 1]
            rel_peak = int(np.argmax(G_seg))
            t_peak = t_cross + rel_peak
            L1 = rel_peak + 1
            L2 = j - t_peak
            L_total = j - t_cross + 1

            if not (l1_min <= L1 <= l1_max and l2_min <= L2 <= l2_max):
                continue
            if np.any(G_seg[:L1] <= 0.0):
                continue

            F_seg = F[t_cross : j + 1]
            S_seg = S[t_cross : j + 1]
            v10_seg = v10[t_cross : j + 1]
            v20_seg = v20[t_cross : j + 1]

            # 依次校验三大几何公理积木
            m1 = check_ma20_steady_propulsion(S_seg, v20_seg[1:], cfg)
            if m1 is None:
                continue

            m2 = check_ma20_decoupled_immunity(v10_seg, v20_seg, L1, m1["mean_v20"], cfg)
            if m2 is None:
                continue

            m3 = check_ma10_graceful_s_geometry(
                F_seg=F_seg,
                G_seg=G_seg,
                v10_seg=v10_seg,
                L1=L1,
                mean_v20=m1["mean_v20"],
                lag_diff=lag_diff,
                scale_gap_j=float(scale_gap[j]),
                scale_v10_j=float(scale_v10[j]),
                cfg=cfg,
            )
            if m3 is None:
                continue

            # 若为 complete_s 完整形态模式，校验下半弧二次张口确认
            t_reexpand: Optional[int] = None
            if mode == "complete_s":
                v10_post = v10[j + 1 : post_end + 1]
                v20_post = v20[j + 1 : post_end + 1]
                if len(v10_post) == 0 or np.min(v10_post) <= 0.0 or np.min(v20_post) < cfg.min_ma20_step_tol:
                    continue
                ratios_post = v10_post / np.maximum(v20_post, 1e-12)
                if float(np.max(ratios_post)) < cfg.min_post_reexpand_ratio:
                    continue
                for offset_k in range(len(v10_post)):
                    if ratios_post[offset_k] >= cfg.min_post_reexpand_ratio:
                        t_reexpand = j + 1 + offset_k
                        break

            score = compute_elegance_score(m1, m2, m3)

            raw_candidates.append({
                "direction": direction,
                "t_cross_idx": int(t_cross),
                "t_peak_idx": int(t_peak),
                "t_turn_idx": int(j),
                "t_reexpand_idx": int(t_reexpand) if t_reexpand is not None else None,
                "cross_time": src_time_col[t_cross],
                "peak_time": src_time_col[t_peak],
                "turn_time": src_time_col[j],
                "turn_epoch": time_col[j],
                "L1_bars": int(L1),
                "L2_bars": int(L2),
                "L_total_bars": int(L_total),
                "ma10_at_turn": round(float(ma10[j]), 6),
                "ma20_at_turn": round(float(ma20[j]), 6),
                "er_20": round(m1["er_20"], 4),
                "r2_20": round(m1["r2_20"], 4),
                "v20_retain": round(m2["v20_retain"], 4),
                "curv_ratio": round(m2["curv_ratio"], 4),
                "overshoot_eq": round(m3["overshoot_eq"], 4),
                "vel_ratio": round(m3["vel_ratio"], 4),
                "retrace_j": round(m3["retrace_j"], 4),
                "pocket_kiss_ratio": round(m3["pocket_kiss_ratio"], 4),
                "r2_s_cubic": round(m3["r2_s_cubic"], 4),
                "elegance_score": score,
            })

    if not raw_candidates:
        return pd.DataFrame()

    cand_df = pd.DataFrame(raw_candidates)

    # 同一 (direction, t_cross_idx) 交叉周期去重
    if cfg.deduplicate_by_cross == "first":
        cand_df = (
            cand_df.sort_values(["t_turn_idx", "elegance_score"], ascending=[True, False])
            .drop_duplicates(subset=["direction", "t_cross_idx"], keep="first")
            .sort_values("t_turn_idx")
            .reset_index(drop=True)
        )
    elif cfg.deduplicate_by_cross == "best":
        cand_df = (
            cand_df.sort_values(["elegance_score", "t_turn_idx"], ascending=[False, True])
            .drop_duplicates(subset=["direction", "t_cross_idx"], keep="first")
            .sort_values("t_turn_idx")
            .reset_index(drop=True)
        )
    else:
        cand_df = cand_df.sort_values("t_turn_idx").reset_index(drop=True)

    return cand_df


# ==============================================================================
# 五、数据加载与精选样本集一键基准校验（CLI 辅助功能）
# ==============================================================================

def load_bars_from_file(path: str) -> pd.DataFrame:
    """支持直接加载 CSV、JSON 快照、或 .json.gz 压缩数据集"""
    if path.endswith(".csv"):
        return pd.read_csv(path, encoding="utf-8-sig")
    if path.endswith(".json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            obj = json.load(f)
        return pd.DataFrame(obj["bars"] if isinstance(obj, dict) and "bars" in obj else obj)
    if path.endswith(".json"):
        with open(path, "r", encoding="utf-8") as f:
            obj = json.load(f)
        if isinstance(obj, dict) and "bars" in obj:
            return pd.DataFrame(obj["bars"])
        return pd.DataFrame(obj)
    raise ValueError(f"Unsupported input file extension: {path}")


def verify_favorite_samples_zip(zip_path: str, mode: str = "causal") -> pd.DataFrame:
    """
    针对 favorite-samples-*.zip 导出的标准研究包，自动对全部样本执行识别回测，
    输出每个样本的命中状态、拐点对齐误差（bar_offset）及核心几何指标。
    """
    rows: List[Dict[str, Any]] = []
    with zipfile.ZipFile(zip_path, "r") as zf:
        manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
        for item in manifest.get("samples", []):
            sid = item["sample_id"]
            sample = json.loads(zf.read(item["sample_path"]).decode("utf-8"))
            snap_raw = json.loads(zf.read(item["snapshot_path"]).decode("utf-8"))
            if snap_raw.get("schema") == "frozen-dataset-ref/v1":
                sha = snap_raw["sha256"]
                gz_member = f"strategy-research-v2/_objects/datasets/v1/sha256/{sha}.json.gz"
                with gzip.open(io.BytesIO(zf.read(gz_member)), "rt", encoding="utf-8") as gf:
                    snap_raw = json.load(gf)

            df = pd.DataFrame(snap_raw["bars"])
            target_idx = int(df.index[df["time"] == sample["main_judgment_time"]][0])
            hits = recognize_ma10_ma20_scurve(df, mode=mode)

            matched = pd.DataFrame()
            if not hits.empty:
                same_dir = hits[hits["direction"] == sample["direction"]].copy()
                if not same_dir.empty:
                    same_dir["bar_offset"] = same_dir["t_turn_idx"] - target_idx
                    near = same_dir[same_dir["bar_offset"].abs() <= 1]
                    if not near.empty:
                        matched = near.iloc[[0]]

            if not matched.empty:
                m = matched.iloc[0]
                rows.append({
                    "sample_id": sid,
                    "contract": sample["contract_id"],
                    "timeframe": sample["timeframe"],
                    "direction": sample["direction"],
                    "total_bars": len(df),
                    "matched": True,
                    "bar_offset": int(m["bar_offset"]),
                    "L1_L2": f"{int(m['L1_bars'])}+{int(m['L2_bars'])}",
                    "er_20": m["er_20"],
                    "r2_20": m["r2_20"],
                    "v20_retain": m["v20_retain"],
                    "curv_ratio": m["curv_ratio"],
                    "overshoot_eq": m["overshoot_eq"],
                    "vel_ratio": m["vel_ratio"],
                    "r2_s_cubic": m["r2_s_cubic"],
                    "elegance_score": m["elegance_score"],
                    "dataset_hits": len(hits),
                })
            else:
                rows.append({
                    "sample_id": sid,
                    "contract": sample["contract_id"],
                    "timeframe": sample["timeframe"],
                    "direction": sample["direction"],
                    "total_bars": len(df),
                    "matched": False,
                    "bar_offset": None,
                    "L1_L2": None,
                    "er_20": None,
                    "r2_20": None,
                    "v20_retain": None,
                    "curv_ratio": None,
                    "overshoot_eq": None,
                    "vel_ratio": None,
                    "r2_s_cubic": None,
                    "elegance_score": None,
                    "dataset_hits": len(hits),
                })
    return pd.DataFrame(rows)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="MA10-MA20 纯几何优雅 S 形态行情识别器（支持 CSV/JSON 扫描与样本集验证）"
    )
    parser.add_argument("--input", type=str, help="待扫描的 K 线文件路径（.csv / .json / .json.gz）")
    parser.add_argument("--verify-zip", type=str, help="验证 favorite-samples-*.zip 样本包")
    parser.add_argument(
        "--mode",
        type=str,
        default="causal",
        choices=["causal", "complete_s"],
        help="识别模式：causal（实时拐点无未来函数）或 complete_s（含拐点后二次张口完整S确认）",
    )
    parser.add_argument(
        "--direction",
        type=str,
        default="both",
        choices=["both", "long", "short"],
        help="扫描方向：both / long / short",
    )
    parser.add_argument("--output", type=str, help="将识别结果导出为 .csv 或 .json 文件")
    args = parser.parse_args()

    if args.verify_zip:
        res = verify_favorite_samples_zip(args.verify_zip, mode=args.mode)
        pd.set_option("display.max_columns", 25)
        pd.set_option("display.width", 200)
        print(f"=== Favorite Samples 几何识别验证报告 (mode={args.mode}) ===")
        print(res.to_string(index=False))
        passed = int(res["matched"].sum())
        total_b = int(res["total_bars"].sum())
        total_h = int(res["dataset_hits"].sum())
        print(
            f"\n命中率: {passed}/{len(res)} ({passed / max(1, len(res)) * 100:.1f}%) | "
            f"全库总K线: {total_b} | 全库总触发数: {total_h} ({total_h / max(1, total_b) * 100:.3f}%)"
        )
        if args.output:
            if args.output.endswith(".json"):
                res.to_json(args.output, orient="records", force_ascii=False, indent=2)
            else:
                res.to_csv(args.output, index=False, encoding="utf-8-sig")
        return

    if args.input:
        dirs = ("long", "short") if args.direction == "both" else (args.direction,)
        df = load_bars_from_file(args.input)
        hits = recognize_ma10_ma20_scurve(df, mode=args.mode, directions=dirs)
        pd.set_option("display.max_columns", 25)
        pd.set_option("display.width", 200)
        print(f"扫描完成：共 {len(df)} 根 K 线，识别出 {len(hits)} 个 MA10-MA20 优雅 S 形态信号 (mode={args.mode})")
        if not hits.empty:
            print(hits.to_string(index=False))
        if args.output:
            if args.output.endswith(".json"):
                hits.to_json(args.output, orient="records", force_ascii=False, indent=2)
            else:
                hits.to_csv(args.output, index=False, encoding="utf-8-sig")
            print(f"结果已保存至: {args.output}")
        return

    parser.print_help()


if __name__ == "__main__":
    main()