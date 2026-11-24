#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
STR-V2-0012 · 双反向弯弧四阶段 S 形态识别器 (V4.7 · 主策略零改动 + 独立『双线S+圆底慢线+影响力K共振』分支版)
========================================================================================
默认适用均线组：MA10 - MA20 - MA35（自动挂载超快线 MA5 与先行交叉线 MA3；支持切换其他周期组）。

核心几何与物理体系（100% 严格因果 <= j，零未来函数，100% 多空完全镜像对称）：
1. 四阶段时间区间魔数 []（针对 MA10-20-35）：
   - 1-1 主拉升加速期 L1_1 : [4, 9] 根（浅蓝线 MA5 顺畅拉开，达峰前中途掉速比 <= 0.18）
   - 1-2 逐步失速期 L1_2   : [3, 8] 根（众数 5 根；MA5 先收敛，MA10 维持正斜率缓步递减）
   - 阶段 1 总长 L1        : [9, 14] 根（阶段 1 整体 MA5 斜率单峰多余折返比 <= 1.70）
   - 阶段 2 回调期 L2      : [4, 8] 根（二阶段 >= 4 根，确保双反向弯弧完整舒展；可通过 --min-l2 调整）
   - 全波段总长 L_total    : [13, 20] 根（完整装入 MA20 窗口，保证二阶段绿线均速快于一阶段）

2. 动态拉幅-时长耦合的回调留白底线（dyn_cush_min）：
   - 一阶段快中线拉得越大 (pull_mult = G_peak / ref_gap) 或时间越长 (L1_bg)，回调越不能太深；
   - 一阶段拉得温和紧凑 (pull_mult <= 1.85 且 L1_bg <= 7，如 S-0622)，甚至轻触中线 MA20 也没事！
     dyn_cush_min = clip(-0.15 + 0.11*(pull_mult - 1.80) + 0.035*(L1_bg - 7), -0.15, 0.30)

3. 双反向弯弧（1-2↔2 压顶弯弧 Arc1  vs  2↔3 反向翘头弯弧 Arc2）曲率与衔接度量：
   - 第一弯弧 Arc1 (曲率 kappa1 < 0)：衡量从快线斜率峰值点 i_pk 到二阶段腰部点 i_w 的归一化转角
     arc1_turn、平均曲率 |kappa1|、多棒均匀圆润度 arc1_roundness (拒绝单棒死折角) 与上拱弦弓高 sag1；
   - 第二弯弧 Arc2 (反向曲率 kappa2 > 0)：利用两步零未来函数平盘扣抵速率 (hat_v10_1, hat_v10_2)
     闭合翘头弧尾，衡量反向转角 arc2_turn、平均反向曲率 kappa2 与下凹反向弦弓深 sag2；
   - 双弧曲率对称衔接比 arc_kappa_ratio = kappa2 / |kappa1| in [0.35, 1.80]（1.0 为完美对称 S），
     叠加稳定上推的中线 MA20 与慢线 MA35，精准刻画肉眼和谐好看的完整 S 形态。
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd


# ==============================================================================
# 0. 默认周期映射与配置参数 (V4.7 主策略零改动 + 独立『双线S·中线TMA平滑·圆底慢线·影响力K共振』分支)
# ==============================================================================

def default_bg_period(fast_period: int, slow_period: int) -> int:
    """给定快慢均线周期，返回默认第三条背景均线周期（10-20 -> 35）。"""
    pair = (int(fast_period), int(slow_period))
    mapping = {
        (5, 10): 20,
        (10, 20): 35,
        (20, 35): 50,
        (20, 40): 60,
        (35, 50): 60,
        (35, 60): 90,
        (60, 120): 250,
    }
    if pair in mapping:
        return mapping[pair]
    return max(slow_period + 5, int(round(slow_period * 1.75)))


@dataclass(frozen=True)
class ThreeLineRelayConfig:
    fast_period: int = 10
    slow_period: int = 20
    bg_period: Optional[int] = None

    # 第三阶段进入模式开关（默认最新两层提前判断；classic 可一键还原旧版谷底后 2 根确认）
    stage3_mode: str = "tiered_adaptive"
    # V4.5 强势初生浅调开关（已默认开启）：当 MA20-MA35 从负→正并持续逐步展开（如 S-0584 / S-0479）时，允许浅蓝贴吻不破与极浅快停回调
    allow_fresh_shallow: bool = True
    # V4.6 次级观察开关（默认关闭）：若中慢线 20-35 顺畅展开，但快线 1-1 偏短、1-2 失速过长导致 2 阶段零下凹弧 (如纯碱 15m)，默认剔除；开启后仅降级保留为最低档 OK
    allow_mid_carrier_ok: bool = False
    # V4.7 策略分支路由开关：
    #   - "trend_relay"        : 默认顺势三线接力主策略（与 V4.6 100% 完全一致）
    #   - "rounded_turn_burst" : 独立新分支『双线S蓄势 + TMA中线去毛刺 + 慢线圆底弧拐头 + 影响力K双线共振释放（逆大河见好就收）』
    #   - "both"               : 同时运行主策略与新分支，并输出 strategy_branch 与 exit_regime_hint 字段区分
    strategy_branch: str = "trend_relay"
    # V4.7 纯双线测试开关（默认关闭）：拿掉第三条背景慢线 MA35 约束，仅检验快中双线 (如 MA10-20 含 MA5) 的 S 形态
    ignore_bg_ma: bool = False
    # V4.7 中线三角弦斜率平滑开关（新分支自动启用；主分支可选开启）：用 w=3*scale 弦斜率消除 SMA 20根前旧毛刺退窗引起的小波动
    use_tma_mid_smooth: bool = False
    # V4.7 单棒影响力 K 提前 1 根豁免开关（默认关闭，严格采用客观两步正曲率拐点 j*；仅在大样本对比单棒抢跑分布时传 --allow-impact-1bar 开启）
    allow_impact_1bar: bool = False

    # === 四阶段与双弯弧横跨时间区间魔数 []（针对 MA10-20-35 归纳）===
    l1_1_range: Tuple[int, int] = (4, 9)           # 1-1 主拉升加速期 [4, 9] 根
    l1_2_range: Tuple[int, int] = (3, 8)           # 1-2 逐步失速期 [3, 8] 根（众数 5 根）
    l1_total_range: Tuple[int, int] = (9, 14)      # 阶段 1 总根数 [9, 14] 根
    l2_range: Tuple[int, int] = (3, 8)             # 阶段 2 回调期 [3, 8] 根（三线常规 >=4 根；若为 3 根须满足 1-2+2 >= 6 根）
    l2_std_crown_min: int = 4                      # 标准三线皇冠二阶段下限 4 根（或 1-2+2 >= 6 且双弧跨度 >= 9）
    l2_std_crown_max: int = 6                      # 大幅拉开型皇冠二阶段上限 6 根（温和拉升轻触中线型允许至 8 根）
    l12_plus_l2_range: Tuple[int, int] = (6, 14)   # 【1-2 + 2 阶段合计区间】= [6, 14] 根（三线核心带 [8, 14]，中位数 11 根）
    dual_arc_span_range: Tuple[int, int] = (8, 16) # 【两反向弯弧完整横跨区间】(i_pk -> j) = [8, 16] 根（局部双弯核至少 >= 5 根）
    ltot_range: Tuple[int, int] = (13, 20)         # 全波段总跨度 [13, 20] 根（完整装入 MA20 记忆窗）

    # === 阶段时长比例魔数 [] ===
    ratio_12_11_range: Tuple[float, float] = (0.35, 2.05)
    ratio_2_1_range: Tuple[float, float] = (0.26, 0.85)
    ratio_2_1_std_crown_max: float = 0.56

    # === 超快线 MA5 一阶段顺畅度与二阶段真穿线回踩魔数 ===
    min_er_5_pull: float = 0.85
    max_ma5_pullup_predip: float = 0.18
    max_ma5_stage1_wiggle: float = 1.70
    max_v10_stall_end_ratio: float = 0.65
    max_v10_12_tail_rebound: float = 0.035      # 1-2 终点斜率相对 1-2 最低斜率最大允许反弹比（滤除失速后又二次加速如 S-0678/S-0679）
    min_sag_12_arch: float = 0.10               # 1-2 阶段 [t5p..tp+1] 蓝线相对直弦最小上拱弓高比（滤除 1-2 段 MA10 笔直硬插如 S-0679）
    min_ma5_stall_bar_frac: float = 0.60
    g5_dip_range: Tuple[float, float] = (-0.55, -0.03)
    g5_dip_crown_range: Tuple[float, float] = (-0.49, -0.04)
    max_g5_trigger_ratio: float = 0.30
    min_er_g5_down: float = 0.65

    # === 动态拉幅-时长耦合留白与一阶段拉幅上限参数 ===
    bulge_coeff: float = 0.28
    min_hist_gap_mult: float = 0.90
    max_hist_gap_mult: float = 10.00            # 滤除前期完全死水直线后 11 倍以上垂直断崖异动（如 #27 纸浆 11.29x）
    dyn_cush_floor: float = -0.15              # 拉幅温和紧凑时最低允许轻触/贴吻中线 (-0.15)
    dyn_cush_ceil: float = 0.30                # 拉幅巨大且时间长时要求高位浅回调底线 (+0.30)
    dyn_cush_pull_slope: float = 0.11          # 每超 1.80 倍基准间距抬高留白底线的斜率
    dyn_cush_len_slope: float = 0.035          # 每超 7 根蓝绿拉升时长抬高留白底线的斜率

    # === 双反向弯弧 (Arc1: 1-2↔2 压顶弧  vs  Arc2: 2↔3 反向翘头弧) 对称与圆润魔数 ===
    arc1_turn_range: Tuple[float, float] = (2.20, 9.00)     # 第一弯弧相对中线速度转角区间
    min_arc2_turn: float = 0.50                             # 第二弯弧反向翘头最小转角
    arc_kappa_ratio_range: Tuple[float, float] = (0.25, 2.10)        # 双弯弧反向曲率比宽口径
    arc_kappa_crown_range: Tuple[float, float] = (0.35, 1.80)        # 皇冠级双弯弧反向曲率对称比
    min_arc1_roundness: float = 0.50                        # 第一弯弧多棒均匀圆润度下限
    min_arc1_crown_roundness: float = 0.56                  # 皇冠级第一弯弧圆润度下限
    min_sag1_crown: float = 0.28                            # 皇冠级第一弯弧弦弓高下限
    min_sag2_base: float = 0.012                            # V4.6 第二弯弧真实反向托底下凹弦深底线（滤除快线全程单拱无下凹如沪锡/纯碱 sag2=0.000）
    min_sag2_crown: float = 0.03                            # 标准皇冠级第二弯弧反向弦弓深下限
    max_s2_v10_rebound: float = 0.065                       # V4.6 拱顶后下弯段 [tp..i_w] 快线斜率最大允许二次加速反弹比（滤除沪锡 15m 失速后再加速 0.183）
    # V4.4 真实已实现第二弯弧圆润加速与双弯弧匹配参数（消除 V 型单棒尖折角、W 二次探底与有上弧无下弧）：
    min_er_v5_rec: float = 0.66                             # MA5 第二弯弧从速度谷底回升至 j 的单向效率下限（皇冠级 >= 0.72）
    min_er_v5_rec_crown: float = 0.72                       # 皇冠级 MA5 第二弯弧回升效率下限
    max_v5_rec_w_dip: float = 0.27                          # MA5 第二弯弧回升途中最大允许二次回撤比（滤除 #05/#39/#49 W 双底折腾）
    ma5_arc_kappa_range: Tuple[float, float] = (0.24, 4.85) # MA5 已完全闭合的第二弯弧与第一弯弧平均曲率比区间
    real_arc_kappa_1s_range: Tuple[float, float] = (0.35, 1.65)  # MA10 仅用 1 步平盘扣抵的真实双弧曲率对称比（滤除 #06/#23 2.1x 尖刺）
    min_trigger_dc_ratio: float = 0.18                      # 触发棒顺势推进幅度 (Close[j]-Close[j-1])/G_peak 下限（滤除阴线/十字星假触发）
    min_v5_over_v20_j: float = 0.55                         # 标准二阶段(L2>=4)触发时 MA5 斜率与 MA20 斜率最小比值（拒绝浅蓝线趴平）
    max_v20_stage2_accel: float = 2.60                      # 二阶段绿线相对一阶段均速最大加速倍数（滤除一阶段绿线死平后突拐如 #25 4.28x）
    min_h_tp_ratio: float = -0.18                           # 拱顶 tp 处绿黄间距 H20_35[tp]/G_peak 下限（滤除深 V 坑底绿线全程压在黄线下如 #25）

    # === V4.5 中慢线速度节奏三定律参数（1-1 稳步不抢跑；若有加速须在 1-2~2~3 持续递进释放而不半途泄气）===
    max_v20_11_over_cruise: float = 0.92                    # 1-1 主拉升期中线均速相对后续 [t5p..j] 巡航均速上限（滤除 #05/#23/#44 在 1-1 提前抢跑透支）
    max_v20_s1_over_v10pk: float = 0.56                     # 一阶段中线最高斜率相对快线峰值斜率上限（防止一阶段中线大幅猛冲）
    max_s1_dv20_over_v10pk: float = 0.11                    # 一阶段中线单棒正向平均加速度相对快线峰值斜率上限
    max_dv20_12_norm: float = 0.16                          # 1-2 阶段中线归一化加速度上限（防止 1-2 孤立猛冲后二阶段掉速如 S-0679）
    min_v20_j_over_tp: float = 1.03                         # 触发点 j 中线速度相对拱顶 tp 中线速度下限（保证 1-2~2~3 加速一路延续到第 3 阶段）
    min_v20_j_over_2a: float = 1.01                         # 触发点 j 中线速度相对 2 阶段前半段均速下限（滤除 #12/#49 半途加速后在 j 前泄气）

    # === V4.5 绿黄负→正持续展开 · 强势初生浅调开关支路参数 (allow_fresh_shallow=True 时生效) ===
    fresh_min_pull_mult: float = 2.50                       # 强势初生支路最小一阶段拉开倍数（S-0479=4.56, S-0584=9.60）
    fresh_min_h_j_ratio: float = 0.30                       # 触发点 j 处绿黄正开口 H20_35[j]/G_peak 下限
    fresh_min_er_h_expand: float = 0.94                     # [t10_0+1..j] 绿黄差值单向持续展开效率比下限
    fresh_min_pos_dh_frac: float = 0.90                     # [t10_0+1..j] 绿黄差值逐根正展开占比下限
    fresh_max_g5_dip_ratio: float = 0.15                    # 允许浅蓝线贴吻蓝线不破（g5_dip <= +0.15，即至少收窄 85% 开口）
    fresh_max_cushion_crown: float = 0.86                   # 允许蓝线高位悬空浅回调（留白上限放宽至 0.86）
    fresh_max_raw_waist: float = 0.10                       # 允许蓝线仅横移放缓而不反向抬头（腰部斜率比 <= +0.10）
    fresh_max_tail_rebound: float = 0.065                   # 允许强势单边拱顶小幅顺势阴/阳线（尾段微弹 <= 0.065）

    # === 三线波浪承托魔数 ===
    raw_waist_range: Tuple[float, float] = (-0.40, 0.06)
    max_stage2_mean_v10_ratio: float = 0.20
    min_open_er: float = 0.80
    min_open_bg_er: float = 0.75
    min_close_er: float = 0.78
    min_down_smooth: float = 0.65
    min_turn_smooth: float = 0.72
    max_slow_cv: float = 0.58
    min_slow_keep_ratio: float = 0.38
    min_v20_stage2_accel: float = 1.05
    min_bg3_over_v20: float = 0.12

    def resolved_bg_period(self) -> int:
        if self.bg_period is not None and self.bg_period > self.slow_period:
            return int(self.bg_period)
        return default_bg_period(self.fast_period, self.slow_period)

    def aux_periods(self) -> Tuple[int, int]:
        p_l1 = max(2, int(round(0.3 * self.fast_period)))
        p_u5 = max(p_l1 + 1, int(round(0.5 * self.fast_period)))
        return p_l1, p_u5

    def scaled_ranges(self) -> dict:
        scale = float(self.fast_period) / 10.0
        gamma = float(self.slow_period) / float(self.fast_period)
        if self.fast_period <= 1 or self.slow_period <= self.fast_period:
            raise ValueError(f"要求 1 < fast_period < slow_period，当前为 ({self.fast_period}, {self.slow_period})")

        def _sc(rng: Tuple[int, int], lo_floor: int = 2) -> Tuple[int, int]:
            a = max(lo_floor, int(round(rng[0] * scale)))
            b = max(a + 1, int(round(rng[1] * scale)))
            return (a, b)

        return {
            "scale": scale,
            "gamma": gamma,
            "l1_1": _sc(self.l1_1_range, 3),
            "l1_2": _sc(self.l1_2_range, 2),
            "l1_tot": _sc(self.l1_total_range, 6),
            "l2": _sc(self.l2_range, 3),
            "l2_scan": _sc((2, self.l2_range[1]) if self.allow_fresh_shallow else self.l2_range, 2 if self.allow_fresh_shallow else 3),
            "l2_std_crown_min": max(3, int(round(self.l2_std_crown_min * scale))),
            "l2_std_crown_max": max(4, int(round(self.l2_std_crown_max * scale))),
            "l12_l2": _sc(self.l12_plus_l2_range, 5),
            "dual_arc": _sc(self.dual_arc_span_range, 6),
            "ltot": _sc(self.ltot_range, 10),
            "k_conf": max(2, int(round(2 * np.sqrt(scale)))),
            "lookback": max(20, int(round(50 * scale))),
        }


# ==============================================================================
# 1. 严格因果 SMA 与多步零未来函数平盘扣抵算子
# ==============================================================================

def _is_truthy_gap(val: object) -> bool:
    if val is None or (isinstance(val, float) and np.isnan(val)):
        return False
    if isinstance(val, (bool, np.bool_)):
        return bool(val)
    if isinstance(val, (int, np.integer, float, np.floating)):
        return float(val) != 0.0
    return str(val).strip().lower() in ("true", "1", "yes", "t")


def compute_gap_reset_sma(
    close: np.ndarray,
    period: int,
    gap_before: Optional[np.ndarray] = None,
    is_complete: Optional[np.ndarray] = None,
) -> np.ndarray:
    n = len(close)
    out = np.full(n, np.nan, dtype=float)
    buf: List[float] = []
    for i in range(n):
        if gap_before is not None and i > 0 and _is_truthy_gap(gap_before[i]):
            buf.clear()
        if is_complete is not None and not _is_truthy_gap(is_complete[i]):
            continue
        c = float(close[i])
        if np.isnan(c):
            buf.clear()
            continue
        buf.append(c)
        if len(buf) > period:
            buf.pop(0)
        if len(buf) == period:
            out[i] = float(np.mean(buf))
    return out


def compute_flat_deduct_velocity(
    c_sgn: np.ndarray,
    period: int,
    gap_prefix: np.ndarray,
    step_ahead: int = 1,
) -> np.ndarray:
    """
    严格因果“平盘扣抵”第 step_ahead 步预判速率算子（100% 零未来函数）：
      假设未来收盘价维持当根收盘价 C_j 不变，则第 step_ahead 步均线变化率精确为：
      hat_v_P^{(m)}(j) = (c_sgn[j] - c_sgn[j - P + m]) / P   (1 <= m < P)
    仅读取 <= j 的历史已收盘价，绝不触碰 j 之后任何数据。
    """
    n = len(c_sgn)
    out = np.full(n, np.nan, dtype=float)
    if period <= step_ahead or step_ahead < 1 or n < period:
        return out
    idx = np.arange(period - step_ahead, n)
    prev = idx - period + step_ahead
    no_gap = (gap_prefix[idx] - np.where(prev > 0, gap_prefix[prev - 1], 0)) == 0
    valid = no_gap & (~np.isnan(c_sgn[idx])) & (~np.isnan(c_sgn[prev]))
    out[idx[valid]] = (c_sgn[idx[valid]] - c_sgn[prev[valid]]) / float(period)
    return out


# ==============================================================================
# 2. 双反向弯弧四阶段主识别引擎
# ==============================================================================

GRADE_RANK = {"OK": 1, "GOOD": 2, "BEST": 3, "CROWN_BEST": 4}


def recognize_three_line_s_relay(
    df: pd.DataFrame,
    config: Optional[ThreeLineRelayConfig] = None,
    directions: Iterable[str] = ("long", "short"),
    min_grade: str = "OK",
    only_cascade: bool = False,
) -> pd.DataFrame:
    cfg = config or ThreeLineRelayConfig()
    if cfg.stage3_mode not in ("tiered_adaptive", "classic"):
        raise ValueError(f"stage3_mode 仅支持 'tiered_adaptive' 或 'classic'，当前为 {cfg.stage3_mode}")
    if cfg.strategy_branch not in ("trend_relay", "rounded_turn_burst", "both"):
        raise ValueError(f"strategy_branch 仅支持 'trend_relay' / 'rounded_turn_burst' / 'both'，当前为 {cfg.strategy_branch}")

    p_bg = cfg.resolved_bg_period()
    p_l1, p_u5 = cfg.aux_periods()
    sr = cfg.scaled_ranges()
    scale, gamma = sr["scale"], sr["gamma"]
    L1_1_R, L1_2_R, L1_TOT_R = sr["l1_1"], sr["l1_2"], sr["l1_tot"]
    L2_R, L2_SCAN_R, L2_CROWN_MIN, L2_STD_CROWN_MAX, L12_L2_R, DUAL_ARC_R, LTOT_R = (
        sr["l2"], sr["l2_scan"], sr["l2_std_crown_min"], sr["l2_std_crown_max"], sr["l12_l2"], sr["dual_arc"], sr["ltot"]
    )
    k_conf, lookback = sr["k_conf"], sr["lookback"]

    n = len(df)
    if n == 0:
        return pd.DataFrame()

    gap_col = df["gap_before"].values if "gap_before" in df.columns else None
    comp_col = df["is_complete"].values if "is_complete" in df.columns else None
    close_raw = df["close"].astype(float).values
    open_raw = df["open"].astype(float).values if "open" in df.columns and df["open"].notna().any() else None

    def _get_ma(p: int) -> np.ndarray:
        col = f"ma{p}"
        if col in df.columns and df[col].notna().any():
            return df[col].astype(float).values
        return compute_gap_reset_sma(close_raw, p, gap_col, comp_col)

    ma3 = _get_ma(p_l1)
    ma5 = _get_ma(p_u5)
    ma10 = _get_ma(cfg.fast_period)
    ma20 = _get_ma(cfg.slow_period)
    ma35 = _get_ma(p_bg)
    p_river = max(p_bg + int(round(15 * scale)), int(round(cfg.slow_period * 3.0)))
    ma_river = _get_ma(p_river)

    gap_flags = (
        np.array([_is_truthy_gap(v) for v in gap_col], dtype=bool)
        if gap_col is not None
        else np.zeros(n, dtype=bool)
    )
    gap_prefix = np.cumsum(gap_flags.astype(int))

    ref_gap = pd.Series(np.abs(ma10 - ma20)).rolling(lookback, min_periods=12).median().values
    ts_col = (
        df["source_time"].values
        if "source_time" in df.columns
        else (df["time"].values if "time" in df.columns else np.arange(n))
    )

    w_chord = max(2, int(cfg.fast_period // 8))
    min_rank = GRADE_RANK.get(min_grade.upper(), 1)
    candidates: List[dict] = []
    start_j = max(cfg.slow_period + 10, LTOT_R[0] + 4)

    for direction in directions:
        if direction not in ("long", "short"):
            raise ValueError(f"未知方向: {direction}")
        sgn = 1.0 if direction == "long" else -1.0

        c_sgn = sgn * close_raw
        o_sgn = (sgn * open_raw) if open_raw is not None else None
        F3, U5, F10, S20, Y35, R_riv = sgn * ma3, sgn * ma5, sgn * ma10, sgn * ma20, sgn * ma35, sgn * ma_river

        G3_5 = F3 - U5
        G5_10 = U5 - F10
        G10_20 = F10 - S20
        K10_35 = F10 - Y35
        H20_35 = S20 - Y35

        v3 = np.diff(F3, prepend=np.nan)
        v5 = np.diff(U5, prepend=np.nan)
        v10 = np.diff(F10, prepend=np.nan)
        v20 = np.diff(S20, prepend=np.nan)
        v35 = np.diff(Y35, prepend=np.nan)

        dG3_5 = v3 - v5
        dG5_10 = v5 - v10
        dG10_20 = v10 - v20
        dK10_35 = v10 - v35
        dH20_35 = v20 - v35

        v_riv = np.diff(R_riv, prepend=np.nan)
        w_tma = max(3, int(round(3 * scale)))
        v20_tma = pd.Series(v20).rolling(w_tma, min_periods=1).mean().values
        v10_c = pd.Series(v10).rolling(w_chord, min_periods=1).mean().values
        v20_c = v20_tma if cfg.use_tma_mid_smooth else pd.Series(v20).rolling(w_chord, min_periods=1).mean().values

        hat_v3 = compute_flat_deduct_velocity(c_sgn, p_l1, gap_prefix, 1)
        hat_v5 = compute_flat_deduct_velocity(c_sgn, p_u5, gap_prefix, 1)
        hat_v10_1 = compute_flat_deduct_velocity(c_sgn, cfg.fast_period, gap_prefix, 1)
        hat_v10_2 = compute_flat_deduct_velocity(c_sgn, cfg.fast_period, gap_prefix, 2)
        hat_v35_1 = compute_flat_deduct_velocity(c_sgn, p_bg, gap_prefix, 1)
        hat_dG3_5 = hat_v3 - hat_v5

        for j in range(start_j, n):
            if np.isnan(G10_20[j]) or (not cfg.ignore_bg_ma and np.isnan(Y35[j])) or np.isnan(ref_gap[j]) or ref_gap[j] <= 1e-12:
                continue
            if (
                np.isnan(G3_5[j])
                or np.isnan(G5_10[j])
                or np.isnan(hat_v10_1[j])
                or np.isnan(hat_v10_2[j])
                or np.isnan(hat_dG3_5[j])
            ):
                continue

            # ------------------------------------------------------------------
            # Step 1: 定位拱顶 tp 与谷底 tb（二阶段 >= 4 根，保证双弯弧充分舒展）
            # ------------------------------------------------------------------
            if cfg.stage3_mode == "classic":
                tb = j - k_conf
                if tb < 10 or dG10_20[tb] > 0.0 or not np.all(dG10_20[tb + 1 : j + 1] > 0.0):
                    continue
                p_lo, p_hi = max(5, tb - L2_SCAN_R[1]), tb - L2_SCAN_R[0]
                if p_hi < p_lo or np.all(np.isnan(G10_20[p_lo : p_hi + 1])):
                    continue
                tp = p_lo + int(np.nanargmax(G10_20[p_lo : p_hi + 1]))
                if G10_20[tp] <= 0.0 or G10_20[tp] < np.nanmax(G10_20[tp : tb + 1]):
                    continue
            else:
                p_lo = max(6, j - L2_SCAN_R[1])
                p_hi = j - L2_SCAN_R[0]
                if p_hi < p_lo or np.all(np.isnan(G10_20[p_lo : p_hi + 1])):
                    continue
                tp = p_lo + int(np.nanargmax(G10_20[p_lo : p_hi + 1]))
                if G10_20[tp] <= 0.0 or G10_20[tp] < np.nanmax(G10_20[tp : j + 1]):
                    continue
                tb = tp + 1 + int(np.nanargmin(G10_20[tp + 1 : j + 1]))
                if j - tb > k_conf:
                    continue

            L2 = (tb - tp) if cfg.stage3_mode == "classic" else (j - tp)
            if not (L2_SCAN_R[0] <= L2 <= L2_SCAN_R[1]):
                continue

            # ------------------------------------------------------------------
            # Step 2: 拆分阶段 1 为【1-1 主拉升 [t_start..t5p]】与【1-2 逐步失速 [t5p+1..tp]】
            # ------------------------------------------------------------------
            g5_lo = max(3, tp - L1_2_R[1])
            g5_hi = tp - L1_2_R[0]
            if g5_hi < g5_lo or np.all(np.isnan(G5_10[g5_lo : g5_hi + 1])):
                continue
            t5p = g5_lo + int(np.nanargmax(G5_10[g5_lo : g5_hi + 1]))
            if G5_10[t5p] < np.nanmax(G5_10[t5p : tp + 1]):
                continue
            L1_2 = tp - t5p
            if not (L1_2_R[0] <= L1_2 <= L1_2_R[1]) or G5_10[t5p] <= 0.0:
                continue

            t_start: Optional[int] = None
            scan_s_lo = max(2, t5p - L1_1_R[1] + 1)
            for cand in range(t5p, scan_s_lo - 1, -1):
                if np.isnan(G5_10[cand - 1]):
                    break
                if G5_10[cand - 1] <= 0.0 < G5_10[cand]:
                    t_start = cand
                    break
                if G5_10[cand] > 0.0 and dG5_10[cand - 1] <= 0.0 < dG5_10[cand] and (t5p - cand + 1) >= L1_1_R[0]:
                    t_start = cand
                    break
            if t_start is None:
                continue

            t10_0: Optional[int] = None
            for cand in range(tp - 1, max(2, t_start - 2) - 1, -1):
                if np.isnan(G10_20[cand - 1]):
                    break
                if G10_20[cand - 1] <= 0.0 < G10_20[cand]:
                    t10_0 = cand
                    break
                if (
                    G10_20[cand] > 0.0
                    and dG10_20[cand - 1] <= 0.0 < dG10_20[cand]
                    and (tp - cand + 1) >= max(4, int(round(5 * scale)))
                ):
                    t10_0 = cand
                    break
            if t10_0 is None:
                continue

            first_idx = min(t_start, t10_0)
            if (gap_prefix[j] - gap_prefix[first_idx - 1]) > 0:
                continue
            # V4.6 确保 t5p 与 tp 分别为阶段 1 全程真实主峰，禁止失速回落后把次高肩部当成假起点/假拱顶
            if G5_10[t5p] < np.nanmax(G5_10[t_start : tp + 1]) or G10_20[tp] < np.nanmax(G10_20[t10_0 : j + 1]):
                continue
            if np.any(np.isnan(F10[first_idx - 1 : j + 1])) or np.any(np.isnan(S20[first_idx - 1 : j + 1])):
                continue

            L1_1 = t5p - t_start + 1
            L1 = tp - t_start + 1
            L1_bg = tp - t10_0 + 1
            L_tot = (tb - t_start + 1) if cfg.stage3_mode == "classic" else (j - t_start + 1)

            L12_plus_L2 = L1_2 + L2
            if not (
                L1_1_R[0] <= L1_1 <= L1_1_R[1]
                and L1_TOT_R[0] <= L1 <= L1_TOT_R[1]
                and L12_L2_R[0] <= L12_plus_L2 <= L12_L2_R[1]
                and LTOT_R[0] <= L_tot <= LTOT_R[1]
            ):
                continue
            ratio_12_11 = L1_2 / float(L1_1)
            ratio_2_1 = L2 / float(L1)
            if not (cfg.ratio_12_11_range[0] <= ratio_12_11 <= cfg.ratio_12_11_range[1]):
                continue

            # V4.5 判定是否处于“MA20-MA35 从负→正并持续逐步展开”的阶段性初生强势背景 (S-0584 / S-0479 同源特征)
            G_peak_pre = float(G10_20[tp])
            pull_mult_pre = G_peak_pre / max(float(ref_gap[j]), 1e-12)
            dh_fresh_seg = dH20_35[t10_0 + 1 : j + 1]
            dh_fresh_valid = dh_fresh_seg[~np.isnan(dh_fresh_seg)]
            er_h_expand = (
                float((H20_35[j] - H20_35[t10_0]) / max(np.sum(np.abs(dh_fresh_valid)), 1e-12))
                if len(dh_fresh_valid) > 0 and not np.isnan(H20_35[t10_0]) and not np.isnan(H20_35[j])
                else 0.0
            )
            pos_dh_frac = float(np.mean(dh_fresh_valid > 0.0)) if len(dh_fresh_valid) > 0 else 0.0
            v20_fr_seg = v20[t5p : j + 1]
            v35_fr_seg = v35[t5p : j + 1]
            cv20_fr = float(np.std(v20_fr_seg) / max(float(np.mean(v20_fr_seg)), 1e-12))
            cv35_fr = float(np.std(v35_fr_seg) / max(abs(float(np.mean(v35_fr_seg))), 1e-12))
            h_min_start = min(
                float(H20_35[t_start]) if not np.isnan(H20_35[t_start]) else 1.0,
                float(H20_35[t10_0]) if not np.isnan(H20_35[t10_0]) else 1.0,
            )
            # 机制 B：在 1-2 ~ 2 ~ 3 全过程中线持续单调递进加速 (v20_11 < v20_12a < v20_12b < v20_2 < v20[j])，
            # 快线被下方持续提速的中线推着走（必须跟随加速），自然形成极浅回调即恢复顺畅趋势（典型如 S-0479: 0.70→0.81→0.96→1.14→1.30→1.46）
            mid12_pre = t5p + max(1, (tp - t5p) // 2)
            v20_11_pre = float(np.mean(v20[t_start : t5p + 1]))
            v20_12a_pre = float(np.mean(v20[t5p + 1 : mid12_pre + 1]))
            v20_12b_pre = float(np.mean(v20[mid12_pre : tp + 1]))
            v20_2_pre = float(np.mean(v20[tp + 1 : j + 1]))
            is_mid_12_to_3_cont_accel = bool(
                0.0 < v20_11_pre < v20_12a_pre < v20_12b_pre < v20_2_pre < float(v20[j])
                and not np.isnan(H20_35[tp])
                and float(H20_35[tp]) > 0.0
                and float(H20_35[j] / max(G_peak_pre, 1e-12)) >= cfg.fresh_min_h_j_ratio
                and er_h_expand >= 0.90
                and pos_dh_frac >= 0.88
                and cfg.fresh_min_pull_mult <= pull_mult_pre <= cfg.max_hist_gap_mult
                and cv20_fr <= 0.35
                and cv35_fr <= 0.35
                and float(np.mean(v35_fr_seg)) > 0.0
            )
            is_fresh_neg2pos_bg = bool(
                (
                    h_min_start < 0.0
                    and not np.isnan(H20_35[tp])
                    and float(H20_35[tp]) > 0.0
                    and float(H20_35[j] / max(G_peak_pre, 1e-12)) >= cfg.fresh_min_h_j_ratio
                    and er_h_expand >= cfg.fresh_min_er_h_expand
                    and pos_dh_frac >= cfg.fresh_min_pos_dh_frac
                    and cfg.fresh_min_pull_mult <= pull_mult_pre <= cfg.max_hist_gap_mult
                    and cv20_fr <= 0.35
                    and cv35_fr <= 0.35
                    and float(np.mean(v35_fr_seg)) > 0.0
                )
                or is_mid_12_to_3_cont_accel
            )
            fresh_shallow_active = bool(cfg.allow_fresh_shallow and is_fresh_neg2pos_bg and L12_plus_L2 >= max(6, int(round(8 * scale))))

            if not fresh_shallow_active:
                if not (L2_R[0] <= L2 <= L2_R[1]):
                    continue
                if not (cfg.ratio_2_1_range[0] <= ratio_2_1 <= cfg.ratio_2_1_range[1]):
                    continue
            else:
                if not (0.15 <= ratio_2_1 <= cfg.ratio_2_1_range[1]):
                    continue

            # ------------------------------------------------------------------
            # Step 3: 一阶段浅蓝线顺畅度、1-2 逐步失速与二阶段 MA5 穿线真回踩
            # ------------------------------------------------------------------
            if np.any(G5_10[t_start : t5p + 1] <= 0.0):
                continue
            dg5_11 = dG5_10[t_start : t5p + 1]
            er_5_pull = float(np.sum(dg5_11) / max(np.sum(np.abs(dg5_11)), 1e-12))
            if er_5_pull < cfg.min_er_5_pull:
                continue

            v5_11 = v5[t_start : t5p + 1]
            ip5_11 = int(np.argmax(v5_11))
            v5_pre_pk = v5_11[: ip5_11 + 1]
            pre_dip_5 = float(np.max(np.maximum.accumulate(v5_pre_pk) - v5_pre_pk) / max(float(v5_11[ip5_11]), 1e-12))

            v5_s1 = v5[t_start : tp + 1]
            ip5_s1 = int(np.argmax(v5_s1))
            ideal_var_5 = float((v5_s1[ip5_s1] - v5_s1[0]) + (v5_s1[ip5_s1] - v5_s1[-1]))
            wiggle_v5_s1 = (float(np.sum(np.abs(np.diff(v5_s1)))) - ideal_var_5) / max(float(v5_s1[ip5_s1]), 1e-12)

            v10_12 = v10[t5p + 1 : tp + 1]
            v10_pk1 = float(np.max(v10[t_start : tp + 1]))
            if v10_pk1 <= 0.0 or np.any(v10_12 <= 0.0):
                continue
            v10_tp_ratio = float(v10[tp] / v10_pk1)
            stall_5_frac = float(np.mean(dG5_10[t5p + 1 : tp + 1] < 0.0))
            if v10_tp_ratio > cfg.max_v10_stall_end_ratio or stall_5_frac < cfg.min_ma5_stall_bar_frac:
                continue

            # 1-2 阶段“真实逐步失速”双护栏（精准拦截 S-0678 二次加速 与 S-0679 笔直斜插无弧）：
            # (a) 禁止 1-2 阶段失速后在末端又加速回升：末端两步不得连续 dv10 > 0，且 v10[tp] 必须处于 1-2 最低点附近 (反弹 <= 3.5% v10_pk1)
            v10_12_full = v10[t5p : tp + 1]
            v10_12_tail_rebound = float((v10[tp] - np.min(v10_12_full)) / v10_pk1)
            max_tail_reb_eff = cfg.fresh_max_tail_rebound if fresh_shallow_active else cfg.max_v10_12_tail_rebound
            if v10_12_tail_rebound > max_tail_reb_eff:
                continue
            if len(v10_12_full) >= 3 and (v10[tp] > v10[tp - 1] > v10[tp - 2]):
                continue

            # (b) 禁止 1-2 阶段 MA10 笔直无弧度硬插后急折：检验 [t5p .. min(j, tp+1)] 蓝线相对直弦的上拱弓高 sag_12 >= 0.10 * G_peak
            e_12 = min(j, tp + 1)
            f10_12_arch = F10[t5p : e_12 + 1]
            ch_12 = np.linspace(f10_12_arch[0], f10_12_arch[-1], len(f10_12_arch))
            sag_12 = float(np.max(f10_12_arch - ch_12) / max(float(G10_20[tp]), 1e-12))
            if sag_12 < cfg.min_sag_12_arch:
                continue

            g5_pk = float(G5_10[t5p])
            g5_min_idx = tp + int(np.argmin(G5_10[tp : j + 1]))
            g5_min2 = float(G5_10[g5_min_idx])
            g5_dip_ratio = g5_min2 / max(g5_pk, 1e-12)
            g5_j_ratio = float(G5_10[j] / max(g5_pk, 1e-12))
            g5_dip_hi_eff = cfg.fresh_max_g5_dip_ratio if fresh_shallow_active else cfg.g5_dip_range[1]
            if not (cfg.g5_dip_range[0] <= g5_dip_ratio <= g5_dip_hi_eff):
                continue
            if cfg.stage3_mode == "tiered_adaptive" and g5_j_ratio > cfg.max_g5_trigger_ratio:
                continue
            er_g5_down = (
                float((g5_pk - g5_min2) / max(np.sum(np.abs(np.diff(G5_10[t5p : g5_min_idx + 1]))), 1e-12))
                if g5_min_idx > t5p
                else 0.0
            )
            if er_g5_down < cfg.min_er_g5_down:
                continue

            v10_pb_seg = v10[tp + 1 : j] if j > tp + 1 else v10[tp + 1 : j + 1]
            v10_min2 = float(np.min(v10_pb_seg))
            raw_waist = v10_min2 / v10_pk1
            mean_v10_2_ratio = float(np.mean(v10_pb_seg) / v10_pk1)
            waist_hi_eff = cfg.fresh_max_raw_waist if fresh_shallow_active else cfg.raw_waist_range[1]
            if not (cfg.raw_waist_range[0] <= raw_waist <= waist_hi_eff):
                continue
            if mean_v10_2_ratio > cfg.max_stage2_mean_v10_ratio:
                continue

            # ------------------------------------------------------------------
            # Step 4: 动态拉幅-时长耦合的回调留白底线（拉得大不能深调；拉得温和轻触中线也没事）
            # ------------------------------------------------------------------
            G_peak = float(G10_20[tp])
            G_min_pb = float(np.min(G10_20[tp + 1 : j + 1]))
            cushion_ratio = G_min_pb / max(G_peak, 1e-12)
            pull_mult = G_peak / max(float(ref_gap[j]), 1e-12)
            dS_12 = float(S20[j] - S20[t10_0])
            if dS_12 <= 0.0 or pull_mult < cfg.min_hist_gap_mult or pull_mult > cfg.max_hist_gap_mult:
                continue
            bulge_ratio = (G_peak - max(0.0, float(G10_20[t10_0 - 1]))) / dS_12
            if bulge_ratio < cfg.bulge_coeff * (gamma - 1.0):
                continue

            dyn_cush_min = float(
                np.clip(
                    cfg.dyn_cush_floor
                    + cfg.dyn_cush_pull_slope * (pull_mult - 1.80)
                    + cfg.dyn_cush_len_slope * (L1_bg / scale - 7.0),
                    cfg.dyn_cush_floor,
                    cfg.dyn_cush_ceil,
                )
            )
            if not (dyn_cush_min <= cushion_ratio <= 0.92):
                continue
            if cushion_ratio < 0.0 and not (F10[tb] > Y35[tb] and F10[j] > Y35[j]):
                continue
            if np.any(G10_20[t10_0 : tp + 1] <= 0.0):
                continue

            dg10_1 = dG10_20[t10_0 : tp + 1]
            dg10_2 = dG10_20[tp + 1 : tb + 1]
            # V4.6 严禁进入二阶段后蓝绿间距中途再次张开（11/11 正样本 dG10_20 全程严格 < 0；拦截沪锡 15m 失速再加速张口）
            if len(dg10_2) > 0 and np.any(dg10_2 > 1e-12):
                continue
            er_open = float(np.sum(dg10_1) / max(np.sum(np.abs(dg10_1)), 1e-12))
            er_close = float(-np.sum(dg10_2) / max(np.sum(np.abs(dg10_2)), 1e-12)) if len(dg10_2) > 0 else 1.0
            if er_open < cfg.min_open_er or er_close < cfg.min_close_er:
                continue

            if not cfg.ignore_bg_ma and not np.isnan(K10_35[t10_0]):
                dk_1 = dK10_35[t10_0 : tp + 1]
                er_open_bg = float(np.sum(dk_1) / max(np.sum(np.abs(dk_1)), 1e-12))
                if (
                    float(np.mean(dk_1)) <= 0.0
                    or float(K10_35[tp]) <= max(0.0, float(K10_35[t10_0]))
                    or er_open_bg < cfg.min_open_bg_er
                ):
                    continue
            else:
                er_open_bg = 1.0

            i1 = t_start + int(np.argmax(v10_c[t_start : tp + 1]))
            i2 = tp + 1 + int(np.argmin(v10_c[tp + 1 : j])) if j > tp + 1 else tp
            if i2 <= i1 or j <= i2:
                continue
            sd = float((v10_c[i1] - v10_c[i2]) / max(np.sum(np.abs(np.diff(v10_c[i1 : i2 + 1]))), 1e-12))
            su_raw = float((v10[j] - v10[i2]) / max(np.sum(np.abs(np.diff(v10[i2 : j + 1]))), 1e-12))
            su_j = float((v10_c[j] - v10_c[i2]) / max(np.sum(np.abs(np.diff(v10_c[i2 : j + 1]))), 1e-12))
            if fresh_shallow_active and L2 < L2_R[0]:
                su_j = max(su_j, su_raw)
            if sd < cfg.min_down_smooth or su_j < cfg.min_turn_smooth:
                continue

            # ------------------------------------------------------------------
            # Step 5: 第三阶段两层进入判断（保持最新标准不变）
            # ------------------------------------------------------------------
            main_s5_pre_ok = bool(v10_c[j] > 0.0 or g5_j_ratio >= -0.15)
            branch_s5_pre_ok = bool(
                cfg.allow_impact_1bar
                and cfg.strategy_branch != "trend_relay"
                and v10[j] > 0.0
                and G3_5[j - 1] <= 0.0 < G3_5[j]
            )
            if v5[j] <= 0.0 or c_sgn[j] <= U5[j] or c_sgn[j] <= F10[j] or not (main_s5_pre_ok or branch_s5_pre_ok):
                continue
            h0_gp = float(abs(H20_35[t10_0]) / max(G_peak, 1e-12)) if not np.isnan(H20_35[t10_0]) else 0.15

            if cfg.stage3_mode == "classic":
                stage3_trig = "classic_2bar"
                is_impact_dual_release = False
            else:
                is_perfect_pre3 = bool(
                    er_open >= 0.85
                    and er_close >= 0.85
                    and sd >= 0.75
                    and cushion_ratio >= max(0.0, dyn_cush_min)
                    and (
                        h0_gp <= 0.42 * (cfg.slow_period / 20.0)
                        or (not np.isnan(H20_35[t10_0]) and abs(H20_35[t10_0]) <= max(0.0, G10_20[tb]))
                    )
                )
                had_lead_pb = bool(np.min(G3_5[tp : j]) <= 0.0)
                hat_fast_turn = bool(hat_v10_1[j] > 0.0 and (hat_v10_1[j] >= v10[j] or v10[j] > v10[j - 1]))

                if (
                    is_perfect_pre3
                    and G3_5[j - 1] <= 0.0 < G3_5[j]
                    and v10[j] >= 0.0
                    and v10_c[j] >= 0.0
                    and (v10[j] + hat_v10_1[j] > 0.0)
                    and (G3_5[j] + hat_dG3_5[j] > 0.0)
                ):
                    stage3_trig = "tier1_ma3x5_cross"
                else:
                    cond_1_fast = bool(
                        (G3_5[j] > 0.0 or dG3_5[j] > 0.0)
                        and v10[j] > 0.0
                        and v10[j] > v10[j - 1]
                        and hat_v10_1[j] > 0.0
                        and dG10_20[j] > dG10_20[j - 1]
                    )
                    cond_2_ma35 = bool(
                        had_lead_pb
                        and G3_5[j] > 0.0
                        and dG3_5[j] > 0.0
                        and v10[j] > 0.0
                        and (hat_dG3_5[j] > 0.0 or hat_fast_turn)
                    )
                    if cond_1_fast:
                        stage3_trig = "tier2_fast_turn"
                    elif cond_2_ma35:
                        stage3_trig = "tier2_ma35_deduct"
                    else:
                        continue

                # V4.4 真实顺势推进与快线正向曲率确认：拒绝当根收跌/停滞假触发（如 #18/#19/#44/#49）及 MA10 仍在减速压顶
                dc_j_ratio = float((c_sgn[j] - c_sgn[j - 1]) / max(G_peak, 1e-12))
                body_j_ratio = (
                    float((c_sgn[j] - o_sgn[j]) / max(G_peak, 1e-12))
                    if (o_sgn is not None and not np.isnan(o_sgn[j]))
                    else dc_j_ratio
                )
                body_share_j = (
                    float((c_sgn[j] - o_sgn[j]) / max(c_sgn[j] - c_sgn[j - 1], 1e-12))
                    if (o_sgn is not None and not np.isnan(o_sgn[j]) and (c_sgn[j] - c_sgn[j - 1]) > 1e-12)
                    else 1.0
                )
                # V4.7 影响力 K 线双线同步释放判据（零魔法常数纯结构共振）：
                #   1) 二阶段快线原本真实下弯 (v10[j-1] < 0, raw_waist <= -0.10)，当根收盘一举攻克 10 根前扣抵令 v10[j] > 0 且 hat_v10_1[j] > 0；
                #   2) 先行线 MA3×MA5 同棒顺势金叉 (G3_5[j-1] <= 0 < G3_5[j])，且当根为非跳空饱满实体阳/阴线 (body >= 0.35*Gp 且占涨跌 >= 65%)；
                #   3) 同一根影响力 K 同时把中线斜率推升至本轮行情启动以来最高峰 (v20[j] >= max(v20[t_start..j])) 且较二阶段均值跃升 >= 1.35 倍！
                is_impact_dual_release = bool(
                    cfg.allow_impact_1bar
                    and raw_waist <= -0.10
                    and v10[j - 1] < 0.0 < v10[j]
                    and hat_v10_1[j] > 0.0
                    and G3_5[j - 1] <= 0.0 < G3_5[j]
                    and v20[j] >= float(np.max(v20[t_start : j + 1])) - 1e-9
                    and (j > tp + 1 and v20[j] >= 1.35 * float(np.mean(v20[tp + 1 : j])))
                    and dc_j_ratio >= 0.35
                    and body_j_ratio >= 0.35
                    and body_share_j >= 0.65
                )
                used_fresh_relax = bool(
                    fresh_shallow_active and (L2 < L2_R[0] or g5_dip_ratio > cfg.g5_dip_range[1] or cushion_ratio > 0.68)
                )
                min_dc_eff = max(0.25, cfg.min_trigger_dc_ratio) if used_fresh_relax else cfg.min_trigger_dc_ratio
                if dc_j_ratio < min_dc_eff or not (v10[j] > v10[j - 1]):
                    continue
                if used_fresh_relax and stage3_trig != "tier1_ma3x5_cross":
                    continue

            # ------------------------------------------------------------------
            # Step 6: 绿线加速承托与黄线背景托底
            # ------------------------------------------------------------------
            cs = min(tp - 1, t10_0 + max(1, int(round(2.6 * scale))))
            v20_seg = v20_c[cs : j + 1]
            mean_v20 = float(np.mean(v20_seg))
            if mean_v20 <= 0.0:
                continue

            v20_1_mean = float(np.mean(v20[t10_0 : tp + 1]))
            v20_2_mean = float(np.mean(v20[tp + 1 : j + 1]))
            if v20_1_mean <= 0.0:
                continue
            v20_accel = v20_2_mean / v20_1_mean
            if v20_accel < cfg.min_v20_stage2_accel or v20_accel > cfg.max_v20_stage2_accel:
                continue
            h_tp_ratio = float(H20_35[tp] / max(G_peak, 1e-12)) if not np.isnan(H20_35[tp]) else 0.0
            if h_tp_ratio < cfg.min_h_tp_ratio:
                continue
            if cfg.stage3_mode != "classic" and L2 >= max(3, int(round(4 * scale))):
                if float(v5[j] / max(float(v20[j]), 1e-12)) < cfg.min_v5_over_v20_j:
                    continue

            slow_cv = float(np.std(v20_seg) / mean_v20)
            v20_keep = float(np.min(v20_seg / np.maximum(np.maximum.accumulate(v20_seg), 1e-12)))

            # TMA 3-棒因果弦斜率稳定性（吸收 20 根前退窗毛刺如天然橡胶 10m 14:40~14:50 小波动）
            v20_tma_seg = v20_tma[cs : j + 1]
            tma_mean = float(np.mean(v20_tma_seg))
            tma_cv = float(np.std(v20_tma_seg) / max(tma_mean, 1e-12)) if tma_mean > 0.0 else 9.9
            tma_keep = (
                float(np.min(v20_tma_seg / np.maximum(np.maximum.accumulate(v20_tma_seg), 1e-12)))
                if tma_mean > 0.0 and np.all(v20_tma_seg > 0.0)
                else 0.0
            )

            main_mid_ok = bool(
                (slow_cv <= cfg.max_slow_cv or v20_accel >= 1.50)
                and (v20_keep >= cfg.min_slow_keep_ratio or (v20_keep >= 0.12 and v20_accel >= 1.50 and cushion_ratio <= 0.15))
            )
            branch_tma_mid_ok = bool(tma_mean > 0.0 and tma_keep >= 0.55 and (tma_cv <= 0.68 or v20_accel >= 1.40))

            if cfg.ignore_bg_ma:
                bg3_ratio = 1.0
                main_bg_ok = True
                rounded_bg_ok = True
            else:
                dh2_valid = dH20_35[tp + 1 : j + 1]
                dh2_valid = dh2_valid[~np.isnan(dh2_valid)]
                dh2_pos = bool(len(dh2_valid) > 0 and float(np.mean(dh2_valid)) > 0.0)
                bg3_ratio = float(np.mean(v35[max(tp + 1, j - 2) : j + 1]) / v20_2_mean) if not np.isnan(v35[j]) else np.nan
                main_bg_ok = bool(
                    S20[j] > Y35[j]
                    and v35[j] > 0.0
                    and dh2_pos
                    and not np.isnan(bg3_ratio)
                    and bg3_ratio >= cfg.min_bg3_over_v20
                )
                # 慢线圆底弧拐头判据（纯斜率二阶抬升关系：一阶段初慢线仍在下行 v35<0，经圆底收敛至触发点转平/转正 v35[j]>=0 且中慢开口加速扩大）
                v35_s1_early = float(np.mean(v35[t_start : t5p + 1]))
                v35_s2_late = float(np.mean(v35[tp + 1 : j + 1]))
                rounded_bg_ok = bool(
                    S20[j] > Y35[j]
                    and dh2_pos
                    and dH20_35[j] > 0.0
                    and v35_s1_early < 0.0
                    and v35_s2_late > v35_s1_early
                    and (v35[j] > 0.0 or (not np.isnan(hat_v35_1[j]) and hat_v35_1[j] > 0.0))
                )

            pass_main_s6 = bool(main_mid_ok and main_bg_ok)
            pass_round_s6 = bool(branch_tma_mid_ok and (rounded_bg_ok or (is_impact_dual_release and main_bg_ok)) and (0.05 <= cushion_ratio <= 0.65) and raw_waist <= -0.10)

            if cfg.strategy_branch == "trend_relay" and not pass_main_s6:
                continue
            if cfg.strategy_branch == "rounded_turn_burst" and not pass_round_s6:
                continue
            if cfg.strategy_branch == "both" and not (pass_main_s6 or pass_round_s6):
                continue

            # V4.5 中慢线三段速度节奏三定律：
            # 定律 1 & 2: 一阶段 (1-1 & 1-2) 中线稳步蓄力、不跟风猛冲透支（否则冲高后恰好撞上快线二阶段回调而泄气）
            dv20_arr = np.diff(v20, prepend=np.nan)
            v20_s1_max = float(np.max(v20[t_start : tp + 1]))
            v20_s1pk_over_v10pk = v20_s1_max / max(v10_pk1, 1e-12)
            dv20_s1_seg = dv20_arr[t_start + 1 : tp + 1]
            dv20_s1_seg = dv20_s1_seg[~np.isnan(dv20_s1_seg)]
            s1_dv20_over_v10pk = (
                float(np.mean(np.maximum(0.0, dv20_s1_seg)) / max(v10_pk1, 1e-12)) if len(dv20_s1_seg) > 0 else 0.0
            )
            v20_all_ref = max(float(np.mean(v20[t10_0 : j + 1])), 1e-12)
            dv20_12_seg = dv20_arr[t5p + 1 : tp + 1]
            dv20_12_seg = dv20_12_seg[~np.isnan(dv20_12_seg)]
            dv20_12_norm = float(np.mean(dv20_12_seg) / v20_all_ref) if len(dv20_12_seg) > 0 else 0.0

            v20_cruise_ref = max(float(np.mean(v20[t5p : j + 1])), 1e-12)
            v20_11_over_cruise = float(np.mean(v20[t_start : t5p + 1])) / v20_cruise_ref
            if (
                v20_11_over_cruise > cfg.max_v20_11_over_cruise
                or v20_s1pk_over_v10pk > cfg.max_v20_s1_over_v10pk
                or s1_dv20_over_v10pk > cfg.max_s1_dv20_over_v10pk
                or dv20_12_norm > cfg.max_dv20_12_norm
            ):
                continue

            # 定律 3: 中线若有加速，须落在 2 阶段后半段 ~ 3 阶段同频释放（拒绝二阶段后半程中线衰竭如 #12/#49/S-0679）
            mid2_idx = tp + max(1, L2 // 2)
            v20_2a_mean = float(np.mean(v20[tp + 1 : mid2_idx + 1]))
            v20_j_over_tp = float(v20[j] / max(float(v20[tp]), 1e-12)) if v20[tp] > 1e-12 else 9.9
            v20_j_over_2a = float(v20[j] / max(v20_2a_mean, 1e-12)) if v20_2a_mean > 1e-12 else 9.9
            if cfg.stage3_mode != "classic":
                if v20_j_over_tp < cfg.min_v20_j_over_tp or v20_j_over_2a < cfg.min_v20_j_over_2a:
                    continue

            # ------------------------------------------------------------------
            # Step 7: 双反向弯弧 (Arc1: 1-2↔2  vs  Arc2: 2↔3) 曲率、圆润度与对称衔接度量
            # ------------------------------------------------------------------
            v20_ref = max(float(np.mean(v20[t10_0 : j + 1])), 1e-12)
            i_pk_raw = t_start + int(np.argmax(v10[t_start : tp + 1]))
            i_w_raw = (tp + 1 + int(np.argmin(v10[tp + 1 : j]))) if j > tp + 1 else tp

            # 第一弯弧 Arc1（1-2 与 2 之间的压顶下弯弧，曲率 kappa1 < 0）
            arc1_turn = float((v10[i_pk_raw] - v10[i_w_raw]) / v20_ref)
            kappa1 = arc1_turn / float(max(1, i_w_raw - i_pk_raw))
            dv_arc1 = np.diff(v10[i_pk_raw : i_w_raw + 1])
            arc1_roundness = 1.0 - (
                float(np.max(np.abs(dv_arc1)) / max(np.sum(np.abs(dv_arc1)), 1e-12)) if len(dv_arc1) > 0 else 1.0
            )
            a1_s, a1_e = t5p, min(j, i_w_raw + 1)
            chord1 = np.linspace(F10[a1_s], F10[a1_e], a1_e - a1_s + 1)
            sag1 = float(np.max(F10[a1_s : a1_e + 1] - chord1) / max(G_peak, 1e-12))

            # 第二弯弧 Arc2（2 与 3 之间的反向托底翘头弧，曲率 kappa2 > 0，两步因果平盘闭合）
            v10_end2 = float(max(v10[j], hat_v10_1[j], hat_v10_2[j]))
            arc2_turn = float((v10_end2 - v10[i_w_raw]) / v20_ref)
            kappa2 = arc2_turn / float(max(1, (j + 2) - i_w_raw))
            arc_kappa_ratio = kappa2 / max(kappa1, 1e-12)

            # V4.6 严禁拱顶后下弯失速段 [tp .. i_w] 出现中途二次加速反弹（如沪锡 15m v10: 748→308→492→521 反弹 0.183）
            v10_tp_iw = v10[tp : i_w_raw + 1]
            s2_v10_rebound = float(
                np.max(v10_tp_iw - np.minimum.accumulate(v10_tp_iw)) / max(v10_pk1, 1e-12)
            )
            if s2_v10_rebound > cfg.max_s2_v10_rebound:
                continue

            f10_ext = np.concatenate(
                [F10[tp : j + 1], [F10[j] + hat_v10_1[j], F10[j] + hat_v10_1[j] + hat_v10_2[j]]]
            )
            chord2 = np.linspace(f10_ext[0], f10_ext[-1], len(f10_ext))
            sag2 = float(np.max(chord2 - f10_ext) / max(G_peak, 1e-12))

            # V4.6 三阶段时长比例平衡律与第二弯弧真实下凹底线（精准识别纯碱 15m『1-1偏短 + 1-2失速过长 + 2阶段零下凹且撞高扣抵』）：
            c_rel_s1 = np.round(c_sgn[t_start : tp + 1] - c_sgn[t_start], 10)
            p_pk_idx = t_start + int(np.argmax(c_rel_s1))
            L_price_11 = int(p_pk_idx - t_start + 1)
            L_p11_above20 = int(max(0, p_pk_idx - t10_0 + 1))
            pos_glide_after_ppk = int(np.sum(v10[p_pk_idx + 1 : j] > 0.0))
            neg_v10_s2 = int(np.sum(v10[tp + 1 : j] <= 0.0))
            is_imbalanced_long_stall = bool(
                sag2 < cfg.min_sag2_base
                or (
                    neg_v10_s2 == 0
                    and (
                        pos_glide_after_ppk > L_price_11
                        or (L_p11_above20 <= max(2, int(round(3 * scale))) and pos_glide_after_ppk >= max(4, int(round(6 * scale))))
                    )
                )
            )
            if is_imbalanced_long_stall and not (cfg.allow_mid_carrier_ok and is_fresh_neg2pos_bg):
                continue

            used_fresh_relax_s7 = bool(
                cfg.stage3_mode != "classic"
                and fresh_shallow_active
                and (L2 < L2_R[0] or g5_dip_ratio > cfg.g5_dip_range[1] or cushion_ratio > 0.68)
            )
            # V4.4/V4.5 真实双弯弧匹配护栏
            i_v5_pk = t_start + int(np.argmax(v5[t_start : t5p + 1]))
            i_v5_min = (t5p + 1 + int(np.argmin(v5[t5p + 1 : j]))) if j > t5p + 1 else t5p
            len_v5_rec = int(j - i_v5_min)
            dv5_rec = np.diff(v5[i_v5_min : j + 1])
            er_v5_rec = (
                float((v5[j] - v5[i_v5_min]) / max(np.sum(np.abs(dv5_rec)), 1e-12)) if len(dv5_rec) > 0 else 0.0
            )
            v5_rec_seq = v5[i_v5_min : j + 1]
            v5_rec_w_dip = float(
                np.max(np.maximum.accumulate(v5_rec_seq) - v5_rec_seq) / max(float(v5[j] - v5[i_v5_min]), 1e-12)
            )
            k5_1 = float(v5[i_v5_pk] - v5[i_v5_min]) / float(max(1, i_v5_min - i_v5_pk))
            k5_2 = float(v5[j] - v5[i_v5_min]) / float(max(1, j - i_v5_min))
            k5_kappa_ratio = k5_2 / max(k5_1, 1e-12)

            v10_end2_1s = float(max(v10[j], hat_v10_1[j]))
            real_k1_raw = float(v10[i_pk_raw] - v10[i_w_raw]) / float(max(1, i_w_raw - i_pk_raw))
            real_k2_1s = float(v10_end2_1s - v10[i_w_raw]) / float(max(1, (j + 1) - i_w_raw))
            real_rho_1s = real_k2_1s / max(real_k1_raw, 1e-12)

            std_v5_2step_ok = True
            if not used_fresh_relax_s7:
                if cfg.stage3_mode != "classic":
                    if j < 2 or not (v5[j] > v5[j - 1] > v5[j - 2]) or len_v5_rec < 2:
                        std_v5_2step_ok = False
                if er_v5_rec < cfg.min_er_v5_rec or v5_rec_w_dip > cfg.max_v5_rec_w_dip:
                    std_v5_2step_ok = False
                if cfg.stage3_mode != "classic":
                    if not (cfg.ma5_arc_kappa_range[0] <= k5_kappa_ratio <= cfg.ma5_arc_kappa_range[1]):
                        std_v5_2step_ok = False
                    if not (cfg.real_arc_kappa_1s_range[0] <= real_rho_1s <= cfg.real_arc_kappa_1s_range[1]):
                        std_v5_2step_ok = False
            else:
                # 强势初生浅调支路 (如 S-0479)：要求 MA3 刚顺势穿越 MA5 且加速度强劲 (v3[j] > v5[j] > 0, v10[j] > v10[j-1])
                if not (v3[j] > v5[j] > 0.0 and v10[j] > v10[j - 1] > 0.0 and arc1_roundness >= 0.58):
                    std_v5_2step_ok = False

            impact_arc_ok = bool(
                is_impact_dual_release
                and sag2 >= 0.05
                and (cfg.real_arc_kappa_1s_range[0] <= real_rho_1s <= cfg.real_arc_kappa_1s_range[1])
                and er_v5_rec >= 0.90
                and v5_rec_w_dip <= 0.10
            )

            matched_main = bool(main_s5_pre_ok and pass_main_s6 and std_v5_2step_ok)
            matched_round_branch = bool(pass_round_s6 and (std_v5_2step_ok or impact_arc_ok))

            if cfg.strategy_branch == "trend_relay":
                if not matched_main:
                    continue
                active_branch = "trend_relay"
            elif cfg.strategy_branch == "rounded_turn_burst":
                if not matched_round_branch:
                    continue
                active_branch = "rounded_turn_burst"
            else:
                if matched_main:
                    active_branch = "trend_relay"
                elif matched_round_branch:
                    active_branch = "rounded_turn_burst"
                else:
                    continue

            if active_branch == "rounded_turn_burst" and is_impact_dual_release and not std_v5_2step_ok:
                stage3_trig = "tier1_impact_dual_release"

            dual_arc_span = int(j - i_pk_raw + 1)
            local_arc_core = int(j - max(t5p, tp - max(2, int(round(2 * scale)))))
            min_core_eff = max(3, int(round(4 * scale))) if used_fresh_relax_s7 else max(4, int(round(5 * scale)))
            min_arc2_eff = 0.25 if used_fresh_relax_s7 else cfg.min_arc2_turn
            if not (
                DUAL_ARC_R[0] <= dual_arc_span <= DUAL_ARC_R[1]
                and local_arc_core >= min_core_eff
                and cfg.arc1_turn_range[0] <= arc1_turn <= cfg.arc1_turn_range[1]
                and arc2_turn >= min_arc2_eff
                and cfg.arc_kappa_ratio_range[0] <= arc_kappa_ratio <= cfg.arc_kappa_ratio_range[1]
                and arc1_roundness >= cfg.min_arc1_roundness
                and sag1 >= 0.19
            ):
                continue

            s_arc_harmony = float(
                0.45 * np.clip(1.0 - abs(arc_kappa_ratio - 0.95) / 0.85, 0.0, 1.0)
                + 0.35 * np.clip((arc1_roundness - 0.50) / 0.30, 0.0, 1.0)
                + 0.20 * np.clip(min(sag1 / 0.45, 1.0) * 0.6 + min(sag2 / 0.15, 1.0) * 0.4, 0.0, 1.0)
            )

            # ------------------------------------------------------------------
            # Step 8: 皇冠级 (CROWN_BEST) 双路径定级（悬空标准型 + 紧凑轻触中线对称 S 型）
            # ------------------------------------------------------------------
            std_crown_ok = (
                (L2_CROWN_MIN <= L2 <= L2_STD_CROWN_MAX)
                and ratio_2_1 <= cfg.ratio_2_1_std_crown_max
                and (max(0.14, dyn_cush_min + 0.03) <= cushion_ratio <= 0.68)
                and v20_keep >= 0.39
                and slow_cv <= 0.52
                and h0_gp <= 0.43
            )
            compact_touch_crown_ok = (
                pull_mult <= 1.85
                and L1_bg <= int(round(7 * scale))
                and (-0.15 <= cushion_ratio < 0.14)
                and (0.50 <= arc_kappa_ratio <= 1.45)
                and sag1 >= 0.45
                and sag2 >= 0.20
                and arc1_roundness >= 0.65
                and v20_accel >= 1.50
                and h0_gp <= 0.70
            )

            v20_keep_eff = tma_keep if (cfg.use_tma_mid_smooth or active_branch == "rounded_turn_burst") else v20_keep
            is_wave_cascade = bool(
                cushion_ratio >= dyn_cush_min and (v20_keep_eff >= cfg.min_slow_keep_ratio or compact_touch_crown_ok)
            )
            if only_cascade and not is_wave_cascade:
                continue

            fresh_shallow_crown_ok = bool(
                used_fresh_relax_s7
                and (max(0.20, dyn_cush_min + 0.05) <= cushion_ratio <= cfg.fresh_max_cushion_crown)
                and v20_keep >= 0.50
                and slow_cv <= 0.35
                and h0_gp <= 0.43
                and er_g5_down >= 0.80
                and sag1 >= 0.22
            )
            waist_crown_ok = (
                (-0.38 <= raw_waist <= 0.01)
                or (0.01 < raw_waist <= 0.06 and g5_dip_ratio <= -0.20)
                or (fresh_shallow_crown_ok and raw_waist <= cfg.fresh_max_raw_waist)
            )
            g5_crown_ok = (
                (cfg.g5_dip_crown_range[0] <= g5_dip_ratio <= cfg.g5_dip_crown_range[1])
                or (fresh_shallow_crown_ok and -0.49 <= g5_dip_ratio <= cfg.fresh_max_g5_dip_ratio)
            )
            arc_crown_geom_ok = (
                (
                    cfg.arc_kappa_crown_range[0] <= arc_kappa_ratio <= cfg.arc_kappa_crown_range[1]
                    and sag1 >= cfg.min_sag1_crown
                    and sag2 >= cfg.min_sag2_crown
                    and (cfg.stage3_mode == "classic" or er_v5_rec >= cfg.min_er_v5_rec_crown)
                )
                or (
                    fresh_shallow_crown_ok
                    and sag2 >= cfg.min_sag2_base
                    and not is_imbalanced_long_stall
                    and arc_kappa_ratio >= 0.26
                    and arc1_roundness >= 0.60
                )
            )
            is_crown_best = bool(
                is_wave_cascade
                and (std_crown_ok or compact_touch_crown_ok or fresh_shallow_crown_ok)
                and waist_crown_ok
                and pre_dip_5 <= cfg.max_ma5_pullup_predip
                and wiggle_v5_s1 <= cfg.max_ma5_stage1_wiggle
                and g5_crown_ok
                and er_g5_down >= 0.68
                and mean_v10_2_ratio <= 0.16
                and arc_crown_geom_ok
                and arc1_roundness >= cfg.min_arc1_crown_roundness
                and sd >= 0.75
                and su_j >= 0.85
                and v20_accel >= 1.07
            )

            if is_imbalanced_long_stall:
                is_crown_best = False
                grade = "OK"
            elif is_crown_best:
                grade = "CROWN_BEST"
            elif is_wave_cascade and arc1_roundness >= 0.55 and sd >= 0.70 and su_j >= 0.80:
                grade = "BEST"
            elif is_wave_cascade:
                grade = "GOOD"
            else:
                grade = "OK"

            if GRADE_RANK[grade] < min_rank:
                continue

            score = round(
                26.0 * (0.5 * er_5_pull + 0.5 * er_g5_down)
                + 30.0 * s_arc_harmony
                + 24.0 * (0.45 * sd + 0.55 * su_j)
                + 20.0 * (
                    0.50 * float(np.clip(v20_keep_eff / 0.85, 0.0, 1.0))
                    + 0.50 * float(np.clip((v20_accel - 1.0) / 0.8, 0.0, 1.0))
                ),
                1,
            )

            is_counter_river = bool(
                (not np.isnan(R_riv[j]) and (S20[j] < R_riv[j] or v_riv[j] < 0.0))
                or active_branch == "rounded_turn_burst"
            )
            exit_regime_hint = "counter_river_quick_tp" if is_counter_river else "with_river_trend_hold"
            if active_branch == "rounded_turn_burst" and grade == "CROWN_BEST":
                is_crown_best = False
                grade = "BEST"
                if GRADE_RANK[grade] < min_rank:
                    continue

            candidates.append(
                {
                    "direction": direction,
                    "strategy_branch": active_branch,
                    "exit_regime_hint": exit_regime_hint,
                    "grade": grade,
                    "stage3_mode": cfg.stage3_mode,
                    "stage3_trigger": stage3_trig,
                    "is_wave_cascade": is_wave_cascade,
                    "is_crown_best": is_crown_best,
                    "relay_score": score,
                    "t_start_idx": int(t_start),
                    "t5p_idx": int(t5p),
                    "t0_idx": int(t10_0),
                    "tp_idx": int(tp),
                    "tb_idx": int(tb),
                    "trigger_j_idx": int(j),
                    "t_start_time": ts_col[t_start],
                    "t5p_time": ts_col[t5p],
                    "tp_time": ts_col[tp],
                    "trigger_time": ts_col[j],
                    "L1_1_bars": int(L1_1),
                    "L1_2_bars": int(L1_2),
                    "L1_bars": int(L1),
                    "L2_bars": int(L2),
                    "L12_plus_L2_bars": int(L12_plus_L2),
                    "dual_arc_bars": int(dual_arc_span),
                    "L_total_bars": int(L_tot),
                    "ratio_2_1": round(ratio_2_1, 2),
                    "pull_mult": round(pull_mult, 2),
                    "cushion_ratio": round(cushion_ratio, 3),
                    "dyn_cush_min": round(dyn_cush_min, 3),
                    "g5_dip_ratio": round(g5_dip_ratio, 3),
                    "ma5_pullup_predip": round(pre_dip_5, 3),
                    "v10_12_tail_rebound": round(v10_12_tail_rebound, 3),
                    "s2_v10_rebound": round(s2_v10_rebound, 3),
                    "L_price_11_bars": int(L_price_11),
                    "pos_glide_bars": int(pos_glide_after_ppk),
                    "is_long_stall_mid_only": bool(is_imbalanced_long_stall),
                    "sag_12": round(sag_12, 3),
                    "arc1_turn": round(arc1_turn, 2),
                    "arc2_turn": round(arc2_turn, 2),
                    "arc_kappa_ratio": round(arc_kappa_ratio, 2),
                    "real_rho_1s": round(real_rho_1s, 2),
                    "k5_kappa_ratio": round(k5_kappa_ratio, 2),
                    "er_v5_rec": round(er_v5_rec, 3),
                    "arc1_roundness": round(arc1_roundness, 3),
                    "sag1": round(sag1, 3),
                    "sag2": round(sag2, 3),
                    "s_arc_harmony": round(s_arc_harmony, 3),
                    "v20_stage2_accel": round(v20_accel, 3),
                    "v20_j_over_tp": round(v20_j_over_tp, 2),
                    "v20_j_over_2a": round(v20_j_over_2a, 2),
                    "is_fresh_neg2pos_bg": bool(is_fresh_neg2pos_bg),
                    "is_mid_12_to_3_accel": bool(is_mid_12_to_3_cont_accel),
                    "er_h_expand": round(er_h_expand, 3),
                }
            )

    if not candidates:
        return pd.DataFrame()

    cdf = pd.DataFrame(candidates)
    cdf["_rk"] = cdf["grade"].map(GRADE_RANK)
    cdf = cdf.sort_values(["_rk", "trigger_j_idx"], ascending=[False, True]).drop(columns=["_rk"])
    dedup_gap = max(10, int(round(10 * scale)))
    kept_rows = []
    for _, row in cdf.iterrows():
        conflict = False
        for prev in kept_rows:
            if row["direction"] != prev["direction"]:
                continue
            if (
                abs(int(row["tp_idx"]) - int(prev["tp_idx"])) <= 2
                or abs(int(row["trigger_j_idx"]) - int(prev["trigger_j_idx"])) <= dedup_gap
            ):
                conflict = True
                break
        if not conflict:
            kept_rows.append(row)
    return pd.DataFrame(kept_rows).sort_values("trigger_j_idx").reset_index(drop=True)


# ==============================================================================
# 3. 严格因果性与多空镜像对称性双模式自检
# ==============================================================================

def run_self_tests(df_sample: pd.DataFrame, config: Optional[ThreeLineRelayConfig] = None) -> None:
    base_cfg = config or ThreeLineRelayConfig()
    ma_cols = [c for c in df_sample.columns if c.startswith("ma") and c[2:].isdigit()]

    for mode in ("tiered_adaptive", "classic"):
        for fresh_sw in ({base_cfg.allow_fresh_shallow, False, True}):
            for br_mode in ({base_cfg.strategy_branch, "trend_relay", "rounded_turn_burst", "both"}):
                cfg = ThreeLineRelayConfig(
                    fast_period=base_cfg.fast_period,
                    slow_period=base_cfg.slow_period,
                    bg_period=base_cfg.bg_period,
                    stage3_mode=mode,
                    allow_fresh_shallow=fresh_sw,
                    allow_mid_carrier_ok=base_cfg.allow_mid_carrier_ok,
                    strategy_branch=br_mode,
                    ignore_bg_ma=base_cfg.ignore_bg_ma,
                    use_tma_mid_smooth=base_cfg.use_tma_mid_smooth,
                    allow_impact_1bar=base_cfg.allow_impact_1bar,
                    l2_range=base_cfg.l2_range,
                )
                hits = recognize_three_line_s_relay(df_sample, cfg)

                df_inv = df_sample.copy()
                df_inv["close"] = 10000.0 - df_sample["close"].astype(float)
                if "open" in df_sample.columns and df_sample["open"].notna().any():
                    df_inv["open"] = 10000.0 - df_sample["open"].astype(float)
                for mc in ma_cols:
                    df_inv[mc] = 10000.0 - df_sample[mc].astype(float)
                hits_inv = recognize_three_line_s_relay(df_inv, cfg)

                assert len(hits) == len(hits_inv), f"[{mode}] 镜像翻转后数量不一致: {len(hits)} vs {len(hits_inv)}"
                if not hits.empty:
                    for col in ("strategy_branch", "exit_regime_hint", "t_start_idx", "t5p_idx", "tp_idx", "trigger_j_idx", "grade", "v10_12_tail_rebound", "s2_v10_rebound", "pos_glide_bars", "sag_12", "sag2", "real_rho_1s", "k5_kappa_ratio", "er_v5_rec", "relay_score"):
                        assert hits[col].tolist() == hits_inv[col].tolist(), f"[{mode}] 镜像翻转字段 {col} 不一致"
                    flipped_dir = ["short" if d == "long" else "long" for d in hits["direction"].tolist()]
                    assert flipped_dir == hits_inv["direction"].tolist(), f"[{mode}] 镜像翻转方向不一致"

                if not hits.empty:
                    for _, row in hits.head(5).iterrows():
                        j = int(row["trigger_j_idx"])
                        df_trunc = df_sample.iloc[: j + 1].copy()
                        hits_trunc = recognize_three_line_s_relay(df_trunc, cfg)
                        m1 = hits_trunc[
                            (hits_trunc["trigger_j_idx"] == j) & (hits_trunc["direction"] == row["direction"])
                        ]
                        assert len(m1) == 1, f"[{mode}] 截断至 j={j} 后信号丢失，违反严格因果！"

                        if j + 5 < len(df_sample):
                            df_shock = df_sample.copy()
                            df_shock.loc[df_shock.index[j + 1 :], "close"] = df_shock["close"].iloc[j] * 0.35
                            if "open" in df_shock.columns:
                                df_shock.loc[df_shock.index[j + 1 :], "open"] = df_shock["close"].iloc[j] * 0.35
                            for mc in ma_cols:
                                df_shock.loc[df_shock.index[j + 1 :], mc] = np.nan
                            hits_shock = recognize_three_line_s_relay(df_shock, cfg)
                            m2 = hits_shock[
                                (hits_shock["trigger_j_idx"] == j) & (hits_shock["direction"] == row["direction"])
                            ]
                            assert len(m2) == 1 and float(m2.iloc[0]["relay_score"]) == float(row["relay_score"]), (
                                f"[{mode}] 未来数据篡改影响了 j={j} 的历史判定！"
                            )


    print("[SELF-TEST PASSED] V4.7 全模式与全分支组合均通过 100% 严格因果与多空镜像对称检验！")


# ==============================================================================
# 4. CLI 命令行入口
# ==============================================================================

def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="双反向弯弧四阶段 S 形态识别器 (V4.7 · 主策略零改动 + 独立圆底慢线影响力K共振分支版)")
    parser.add_argument("--input", "-i", required=True, help="输入 CSV/JSON 行情文件路径（需含 close 列）")
    parser.add_argument("--output", "-o", default="", help="输出命中结果 CSV 路径（可选）")
    parser.add_argument("--fast", type=int, default=10, help="快均线周期（默认 10）")
    parser.add_argument("--slow", type=int, default=20, help="中慢均线周期（默认 20）")
    parser.add_argument("--bg", type=int, default=0, help="第三条背景均线周期（默认 0 自动映射，10-20 对应 35）")
    parser.add_argument("--min-l2", type=int, default=4, help="皇冠级二阶段最少 K 线根数（MA10-20-35 默认 4；双线快速型可设 3）")
    parser.add_argument(
        "--stage3-mode",
        choices=["tiered_adaptive", "classic"],
        default="tiered_adaptive",
        help="第三阶段进入模式：tiered_adaptive（默认最新两层提前判断）或 classic（还原旧版 2 根确认）",
    )
    parser.add_argument(
        "--allow-fresh-shallow",
        dest="allow_fresh_shallow",
        action="store_true",
        default=True,
        help="开启『MA20-MA35 负→正持续逐步展开』强势初生浅调支路（已默认开启）",
    )
    parser.add_argument(
        "--no-fresh-shallow",
        dest="allow_fresh_shallow",
        action="store_false",
        help="关闭强势初生浅调支路，切回仅要求 L2>=4 且 MA5 必须穿线的严格标准模式",
    )
    parser.add_argument(
        "--allow-mid-carrier-ok",
        action="store_true",
        default=False,
        help="可选开启：保留『20-35顺畅展开但快线1-2失速过长无第二下凹弧(如纯碱15m)』样本并严格限制为最低档 OK（默认关闭直接剔除）",
    )
    parser.add_argument(
        "--strategy-branch",
        choices=["trend_relay", "rounded_turn_burst", "both"],
        default="trend_relay",
        help="策略分支选择：trend_relay（默认三线顺势接力主策略）、rounded_turn_burst（独立纯几何分支：双线S+TMA中线平滑+慢线圆底拐头+标准两步曲率拐点j*）、both（双分支同跑）",
    )
    parser.add_argument(
        "--ignore-bg-ma",
        action="store_true",
        default=False,
        help="纯双线测试模式：拿掉第三条背景慢线 MA35 约束，仅检验快中双线 (如 MA10-20 含 MA5) 的 S 形态",
    )
    parser.add_argument(
        "--tma-mid-smooth",
        action="store_true",
        default=False,
        help="在主分支中也启用 3 棒三角弦斜率平滑中线 MA20（消除 20 根前旧毛刺退窗引起的小波动）",
    )
    parser.add_argument(
        "--allow-impact-1bar",
        action="store_true",
        default=False,
        help="可选实验开关（默认关闭）：允许单棒实心影响力 K 绕开 MA5 两步曲率提前 1 根触发，供大样本回测对比 j=0 vs j* 收益分布",
    )
    parser.add_argument("--min-grade", default="OK", choices=["OK", "GOOD", "BEST", "CROWN_BEST"], help="最低等级过滤")
    parser.add_argument("--only-cascade", action="store_true", help="仅保留满足动态留白耦合与三线波浪承托的精粹样本")
    parser.add_argument("--self-test", action="store_true", help="在输入数据上执行双模式严格因果与多空对称自检")
    args = parser.parse_args(argv)

    if args.input.endswith(".json"):
        df = pd.read_json(args.input)
    else:
        df = pd.read_csv(args.input)

    cfg = ThreeLineRelayConfig(
        fast_period=args.fast,
        slow_period=args.slow,
        bg_period=(args.bg if args.bg > 0 else None),
        stage3_mode=args.stage3_mode,
        allow_fresh_shallow=args.allow_fresh_shallow,
        allow_mid_carrier_ok=args.allow_mid_carrier_ok,
        strategy_branch=args.strategy_branch,
        ignore_bg_ma=args.ignore_bg_ma,
        use_tma_mid_smooth=args.tma_mid_smooth,
        allow_impact_1bar=args.allow_impact_1bar,
        l2_std_crown_min=args.min_l2,
    )
    if args.self_test:
        run_self_tests(df, cfg)

    hits = recognize_three_line_s_relay(df, cfg, min_grade=args.min_grade, only_cascade=args.only_cascade)
    print(
        f"扫描完成 (MA{cfg.fast_period}-{cfg.slow_period}-{cfg.resolved_bg_period()}, L2>={args.min_l2}, "
        f"branch={cfg.strategy_branch}, ignore_bg={cfg.ignore_bg_ma}, stage3_mode={cfg.stage3_mode})：共识别出 {len(hits)} 个信号。"
    )
    if not hits.empty:
        print(hits.to_string(index=False))
    if args.output:
        hits.to_csv(args.output, index=False)
        print(f"已保存至: {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())