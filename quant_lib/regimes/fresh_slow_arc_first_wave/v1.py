"""慢线圆弧首浪 / “只做第一次” 状态机 (`v1`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  复用 `quant_lib/regimes/ma_primitives/arc.py` 的抗毛刺单均线圆弧算子（按周期 p 缩放步长 h_p）：
    - 慢线集合 S(5_10_20) = (20, 35, 60)，S(10_20_35) = (35, 50, 60)。
    - 新鲜圆弧激活区 fresh_mask[scale][side][t] = exists p in S(scale): (rev_arc_dir_p[t] OR arc_to_line_dir_p[t])，
      其中 max_age_p = 1.50（距零轴翻转极点最多 1.5*p 根 K 线内且未转反向直线）。
    - 每当 fresh_mask 由 False -> True 时递增慢线圆弧轮次编号 arc_cycle_id（在同一轮趋势延续期间保持同一 ID，直到下一轮全新圆弧启动）。
    - 另设纯均线交叉对照轮次 trend_cycle_id：side * (SMA20 - SMA35) 由 <=0 翻 >0 时递增 1。

  5 档状态机放行规则 (`FRESH_POLICIES`, 仅决定是否开仓，不阻断已持仓离场):
    0. Base                   : 全部放行
    1. F1_FreshArcAnySlow     : 仅当 fresh_mask[scale][side][j] 为 True（外围慢线刚在画翻转圆弧或刚转直线）时放行
    2. F2_FirstHitPerArcCycle : 同一轮慢线圆弧周期 arc_cycle_id 内，同方向只放行第 1 个信号，后续同向信号全屏蔽（“只做第一次”）
    3. F3_FreshArc_StrictFirst: 同时要求处于 fresh_mask 内，且为该轮圆弧同方向第 1 个信号
    4. F4_FirstHit_NoArcReq   : 纯金/死叉轮次对照——不看圆弧，每轮 MA20×MA35 顺向区间内只做第 1 个信号
"""
from __future__ import annotations

from typing import Any, Dict, List, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import (
    _compute_causal_sma,
    precompute_ma_primitives_context,
)
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc

VERSION = "1.0.0-fsa"

SCALE_SLOW_PERIODS: Dict[str, Tuple[int, ...]] = {
    "5_10_20": (20, 35, 60),
    "10_20_35": (35, 50, 60),
}

FRESH_POLICIES: Tuple[str, ...] = (
    "Base",
    "F1_FreshArcAnySlow",
    "F2_FirstHitPerArcCycle",
    "F3_FreshArc_StrictFirst",
    "F4_FirstHit_NoArcReq",
)


def precompute_fresh_arc_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    slow_periods: Sequence[int] = (20, 35, 50, 60),
    max_age_p: float = 1.50,
) -> Dict[str, Any]:
    """Precompute causal, mirror-invariant slow-MA arc masks & cycle IDs."""
    n = len(c)
    ma_ctx = precompute_ma_primitives_context(o, h, l, c, periods=slow_periods)
    arc_by_p = {int(p): scan_ma_arc(ma_ctx, int(p), max_age_p=max_age_p) for p in slow_periods}

    fresh_by_scale: Dict[str, Dict[int, np.ndarray]] = {}
    cycle_by_scale: Dict[str, Dict[int, np.ndarray]] = {}
    for sk, ps in SCALE_SLOW_PERIODS.items():
        fresh_by_scale[sk] = {}
        cycle_by_scale[sk] = {}
        for sd in (1, -1):
            sfx = "up" if sd == 1 else "dn"
            fm = np.zeros(n, dtype=bool)
            for p in ps:
                if p in arc_by_p:
                    fm |= arc_by_p[p][f"rev_arc_{sfx}"] | arc_by_p[p][f"arc_to_line_{sfx}"]
            cid = np.zeros(n, dtype=np.int32)
            cur_id = 0
            prev = False
            for i in range(n):
                cur = bool(fm[i])
                if cur and (not prev):
                    cur_id += 1
                cid[i] = cur_id
                prev = cur
            fresh_by_scale[sk][sd] = fm
            cycle_by_scale[sk][sd] = cid

    c0 = c.astype(np.float64) - (float(c[0]) if n > 0 else 0.0)
    m20 = _compute_causal_sma(c0, 20)
    m35 = _compute_causal_sma(c0, 35)
    diff20_35 = m20 - m35
    trend_cycle: Dict[int, np.ndarray] = {}
    for sd in (1, -1):
        bull = np.isfinite(diff20_35) & ((float(sd) * diff20_35) > 0.0)
        tcid = np.zeros(n, dtype=np.int32)
        cur_id = 0
        prev = False
        for i in range(n):
            cur = bool(bull[i])
            if cur and (not prev):
                cur_id += 1
            tcid[i] = cur_id
            prev = cur
        trend_cycle[sd] = tcid

    return {
        "n": int(n),
        "ma_ctx": ma_ctx,
        "arc_by_p": arc_by_p,
        "fresh_by_scale": fresh_by_scale,
        "cycle_by_scale": cycle_by_scale,
        "trend_cycle": trend_cycle,
    }


def filter_signals_by_first_wave(
    signals: Sequence[Dict[str, Any]],
    ctx: Dict[str, Any],
    scale_key: str,
    policy: str,
) -> List[bool]:
    """Return boolean keep-mask aligned with `signals` under first-wave / fresh-arc policy."""
    if policy not in FRESH_POLICIES:
        raise ValueError(f"Unsupported policy={policy}; expected one of {FRESH_POLICIES}")
    n_sig = len(signals)
    if policy == "Base" or n_sig == 0:
        return [True] * n_sig

    keep = [False] * n_sig
    order = sorted(
        range(n_sig),
        key=lambda idx: (int(signals[idx].get("sig_idx", signals[idx].get("j", 0))), int(signals[idx]["side"])),
    )

    fresh_map = ctx["fresh_by_scale"][scale_key]
    cycle_map = ctx["cycle_by_scale"][scale_key]
    trend_map = ctx["trend_cycle"]
    seen_arc: set[Tuple[int, int]] = set()
    seen_trend: set[Tuple[int, int]] = set()

    for idx in order:
        sig = signals[idx]
        j = int(sig.get("sig_idx", sig.get("j", 0)))
        sd = int(sig["side"])
        if policy == "F1_FreshArcAnySlow":
            keep[idx] = bool(fresh_map[sd][j])
        elif policy == "F2_FirstHitPerArcCycle":
            cid = int(cycle_map[sd][j])
            key = (sd, cid)
            if key not in seen_arc:
                seen_arc.add(key)
                keep[idx] = True
        elif policy == "F3_FreshArc_StrictFirst":
            is_fr = bool(fresh_map[sd][j])
            cid = int(cycle_map[sd][j])
            key = (sd, cid)
            if is_fr and key not in seen_arc:
                seen_arc.add(key)
                keep[idx] = True
        elif policy == "F4_FirstHit_NoArcReq":
            tcid = int(trend_map[sd][j])
            key = (sd, tcid)
            if key not in seen_trend:
                seen_trend.add(key)
                keep[idx] = True

    return keep
