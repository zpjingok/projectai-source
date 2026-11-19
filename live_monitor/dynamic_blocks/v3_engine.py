"""动态均线状态识别引擎 v3（模块化正交纯算子 · 修复 P0/P1/P2 审查缺陷）.

核心升级（相对 v1/v2）：
1. 因果性与断档隔离：SMA/EMA/ATR 按 gap_before 分段重置；ATR(14) 前缀严格因果不回填未来值。
2. 统一预热尺度：所有三线走廊 T(f,m,s) 统一 idx >= s + 15 且近期无断档（seg_len >= 12）。
3. 显式正交双深度指标：
   - continuous_active_depth_N_star ∈ {0,3,5,10,20,35,60,120}（从 MA3 起严格连续同向且排列单调，遇首处断层即止）；
   - max_broken_carrier_depth ∈ {0,10,20,35,60,120}（慢线载体层最大受损周期，0=全完好）。
4. MA10×MA20 传导去退窗与状态拆分：
   - 拆分 curr_push 与 tail_drop_20，结合去退窗 EMA20 二阶导 d2_ema20 防退窗阶跃误报；
   - 新增 STATE_C_MA10_REVERSED（慢载体仍同向而 MA5/MA10 已翻负逆转）；
   - B1（MA20 现正真减速 + MA10 冲刺）与 B2（MA20 刚从减速恢复 + MA10 强重加速/抢先超车）；
   - STATE_A 增加慢载体 MA35/MA60（可用范围内）稳定性校验；记录 decel_onset_idx。
5. 下一根临界收盘价严谨分离：
   - P_keep_sma_f = C[t+1-f]、P_keep_ema_f = EMA_f[t]、P_above_sma_f = SMA_f[t]、
     P_keep_f_strict = max/min(P_keep_sma_f, P_keep_ema_f)。
6. 自上而下路由器 v3：仅向严格更低周期下钻；显式区分 STAGE3_WITH_STATE_B_WATCH；透传 as_of/stale_tfs。
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

VERSION = "v3"
MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)
TRIADS: Tuple[Tuple[int, int, int], ...] = (
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 60),
    (35, 60, 120),
)
FULL_LADDER: Tuple[int, ...] = (3, 5, 10, 20, 35, 60, 120)
CARRIER_LADDER: Tuple[int, ...] = (10, 20, 35, 60, 120)
MACRO_ANCHOR_ORDER: Tuple[int, ...] = (60, 35, 20)
TIMEFRAME_ORDER: Tuple[str, ...] = ("2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m")

STAGE_PRIORITY: Tuple[str, ...] = (
    "Stage3_Buy1_CorridorTurn",
    "Stage3_Buy2_ReCrossResume",
    "Stage2_CorridorPullback",
    "Stage1_ImpulseExpand",
    "Stage4_CruiseOrbit",
    "Stage4_SecondExpDecay",
    "Stage2_MidPause",
)

CASCADE_LABELS: Dict[str, str] = {
    "STATE_C_MA10_REVERSED": "🔴MA10逆向(空仓等重启)",
    "STATE_C_CASCADE_DECEL": "🔴三级减速(空仓/快退)",
    "STATE_B_SLOW_THEN_FAST": "🟠慢缓快冲(慎追防尾涨)",
    "STATE_ARC_BUILD": "🟣成弧蓄势(10拉20成弧)",
    "STATE_ARC_FAILED_SHIFT": "⚠️35缓成弧失败(转35-60或等35复归)",
    "STATE_A_FAST_SLOW_UP": "🟢快缓慢升(良性)",
    "NEUTRAL": "常规",
}


def _is_gap(bar: Dict[str, Any]) -> bool:
    v = bar.get("gap_before")
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in ("true", "yes", "1")
    if isinstance(v, (int, float)):
        return math.isfinite(float(v)) and float(v) > 0
    return False


def _segment_lengths(bars: Sequence[Dict[str, Any]]) -> List[int]:
    """计算每根 K 线在无 gap_before 连续段中的累计根数."""
    lengths: List[int] = []
    cur = 0
    for i, bar in enumerate(bars):
        if i == 0 or _is_gap(bar):
            cur = 1
        else:
            cur += 1
        lengths.append(cur)
    return lengths


def compute_sma_v3(closes: Sequence[float], period: int, seg_lens: Sequence[int]) -> List[float]:
    """分段因果 SMA：遇 gap_before 立即清空窗口重新预热."""
    n = len(closes)
    out = [math.nan] * n
    if n == 0 or period <= 0:
        return out
    rolling_sum = 0.0
    for i in range(n):
        c = closes[i]
        sl = seg_lens[i]
        if sl == 1:
            rolling_sum = 0.0
        if not math.isfinite(c):
            rolling_sum = 0.0
            continue
        rolling_sum += c
        if sl > period:
            rolling_sum -= closes[i - period]
        if sl >= period:
            out[i] = rolling_sum / period
    return out


def compute_ema_v3(closes: Sequence[float], period: int, seg_lens: Sequence[int]) -> List[float]:
    """分段因果 EMA：遇 gap_before 重新用首段 SMA 播种."""
    n = len(closes)
    out = [math.nan] * n
    if n == 0 or period <= 0:
        return out
    alpha = 2.0 / (period + 1.0)
    rolling_sum = 0.0
    prev = math.nan
    for i in range(n):
        c = closes[i]
        sl = seg_lens[i]
        if sl == 1:
            rolling_sum = 0.0
            prev = math.nan
        if not math.isfinite(c):
            rolling_sum = 0.0
            prev = math.nan
            continue
        if sl <= period:
            rolling_sum += c
            if sl == period:
                prev = rolling_sum / period
                out[i] = prev
        else:
            prev = alpha * c + (1.0 - alpha) * prev
            out[i] = prev
    return out


def compute_atr_v3(bars: Sequence[Dict[str, Any]], seg_lens: Sequence[int], period: int = 14) -> List[float]:
    """严格因果 ATR：断档处仅用当前 H-L，前 period-1 根使用已知前缀均值，绝不回填未来 TR."""
    n = len(bars)
    out = [math.nan] * n
    if n == 0 or period <= 0:
        return out
    trs: List[float] = []
    rolling_sum = 0.0
    for i, b in enumerate(bars):
        h = float(b["high"])
        l = float(b["low"])
        if seg_lens[i] == 1:
            tr = max(h - l, 1e-9)
            rolling_sum = 0.0
        else:
            pc = float(bars[i - 1]["close"])
            tr = max(h - l, abs(h - pc), abs(l - pc), 1e-9)
        trs.append(tr)
        sl = seg_lens[i]
        rolling_sum += tr
        if sl > period:
            rolling_sum -= trs[i - period]
            out[i] = rolling_sum / period
        else:
            out[i] = rolling_sum / sl
    return out


def _finite(*vals: float) -> bool:
    return all(math.isfinite(v) for v in vals)


def evaluate_triad_at_v3(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    seg_lens: Sequence[int],
    idx: int,
    triad: Tuple[int, int, int],
) -> Dict[str, Any]:
    """零魔法数字三线走廊算子 T(f, m, s) v3."""
    f, m, s = triad
    if idx < s + 15 or seg_lens[idx] < max(12, s):
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": 0, "stage": "INSUFFICIENT_DATA"}

    ma_f, ma_m, ma_s = smas[f], smas[m], smas[s]
    ema_f, ema_m, ema_s = emas[f], emas[m], emas[s]
    ma_3, ma_5 = smas[3], smas[5]
    ema_3 = emas[3]

    if not _finite(
        ma_s[idx], ma_s[idx - 1], ma_s[idx - 15],
        ema_s[idx], ema_s[idx - 1], ema_s[idx - 15],
        ma_f[idx], ma_f[idx - 1], ma_m[idx], ma_m[idx - 1],
        ema_f[idx], ema_f[idx - 1], ema_m[idx], ema_m[idx - 1],
        ma_3[idx], ma_3[idx - 1], ma_5[idx], ma_5[idx - 1],
        ema_3[idx], ema_3[idx - 1],
    ):
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": 0, "stage": "INSUFFICIENT_DATA"}

    dma_s_now = ma_s[idx] - ma_s[idx - 1]
    dema_s_now = ema_s[idx] - ema_s[idx - 1]
    dma_f_now = ma_f[idx] - ma_f[idx - 1]
    dma_m_now = ma_m[idx] - ma_m[idx - 1]
    dema_f_now = ema_f[idx] - ema_f[idx - 1]
    dema_m_now = ema_m[idx] - ema_m[idx - 1]
    dma_3_now = ma_3[idx] - ma_3[idx - 1]
    dema_3_now = ema_3[idx] - ema_3[idx - 1]
    dma_5_now = ma_5[idx] - ma_5[idx - 1]

    def _carrier_ok_at(k: int, cand_side: int) -> bool:
        if k < 1 or not _finite(ma_s[k], ma_s[k - 1], ema_s[k], ema_s[k - 1]):
            return False
        ds_k = ma_s[k] - ma_s[k - 1]
        des_k = ema_s[k] - ema_s[k - 1]
        if cand_side * ds_k > 0 and cand_side * des_k > 0:
            return True
        # 去退窗防误杀：EMA_s 同向且 m-s 走廊同侧扩张时，豁免 SMA_s 微幅退窗钝化/甩尾
        if cand_side * des_k > 0 and _finite(ma_m[k], ma_m[k - 1], ma_m[idx], ma_s[idx]):
            gms_k = cand_side * (ma_m[k] - ma_s[k])
            gms_prev = cand_side * (ma_m[k - 1] - ma_s[k - 1])
            gms_now = cand_side * (ma_m[idx] - ma_s[idx])
            if (gms_k > 0 or gms_now > 0) and gms_k >= gms_prev and cand_side * ds_k > -0.35 * abs(des_k):
                return True
        return False

    if _carrier_ok_at(idx, 1) and (
        ma_f[idx] > ma_s[idx]
        or (
            ema_f[idx] > ema_s[idx]
            and ma_3[idx] > ma_s[idx]
            and ma_f[idx] > ma_m[idx]
            and dma_3_now > dma_5_now > 0
            and dma_f_now > dma_m_now > 0
        )
    ):
        side = 1
    elif _carrier_ok_at(idx, -1) and (
        ma_f[idx] < ma_s[idx]
        or (
            ema_f[idx] < ema_s[idx]
            and ma_3[idx] < ma_s[idx]
            and ma_f[idx] < ma_m[idx]
            and dma_3_now < dma_5_now < 0
            and dma_f_now < dma_m_now < 0
        )
    ):
        side = -1
    else:
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": 0, "stage": "NO_CARRIER"}

    # 逆向高阶空头/多头栈（MA20/35/60未破且MA35仍逆向）下的 5-10-20 反弹，一旦 MA20 减速或载体未连续企稳 5 根，即不抢占宏观方向
    counter_stack_intact = (
        s == 20
        and _finite(smas[35][idx], smas[35][idx - 1], smas[60][idx])
        and side * (ma_s[idx] - smas[35][idx]) < 0
        and side * (smas[35][idx] - smas[60][idx]) < 0
        and side * (smas[35][idx] - smas[35][idx - 1]) < 0
    )
    if counter_stack_intact and idx >= 2 and _finite(ma_s[idx - 2], ema_s[idx - 2]):
        d2_s20 = (ma_s[idx] - ma_s[idx - 1]) - (ma_s[idx - 1] - ma_s[idx - 2])
        d2_es20 = (ema_s[idx] - ema_s[idx - 1]) - (ema_s[idx - 1] - ema_s[idx - 2])
        ma20_decel_against = (
            side * d2_es20 < -abs(dema_s_now) * 0.05
            and side * d2_s20 < -abs(dma_s_now) * 0.05
        )
        if ma20_decel_against:
            return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": side, "stage": "CARRIER_WAVERING"}

    carrier_unbroken_5 = True
    for k in range(idx - 4, idx + 1):
        if not _finite(ma_s[k], ma_s[k - 1], ema_s[k], ema_s[k - 1], ma_f[k]):
            carrier_unbroken_5 = False
            break
        if (
            not _carrier_ok_at(k, side)
            or side * (ma_f[k] - ma_s[k]) <= 0
        ):
            carrier_unbroken_5 = False
            break

    gap_fm_now = side * (ma_f[idx] - ma_m[idx])
    gap_fm_prev = side * (ma_f[idx - 1] - ma_m[idx - 1])
    gap_ms_now = side * (ma_m[idx] - ma_s[idx])
    gap_ms_prev = side * (ma_m[idx - 1] - ma_s[idx - 1])
    gap_fs_now = side * (ma_f[idx] - ma_s[idx])
    gap_fs_prev = side * (ma_f[idx - 1] - ma_s[idx - 1])
    s_slope_aligned = _carrier_ok_at(idx, side)

    all_5_slopes_aligned = (
        side * dma_3_now > 0
        and side * dma_5_now > 0
        and side * dma_f_now > 0
        and side * dma_m_now > 0
        and s_slope_aligned
    )

    if not carrier_unbroken_5:
        ema_order_ok = side * (ema_f[idx] - ema_m[idx]) > 0 and side * (ema_f[idx] - ema_s[idx]) > 0
        if (
            not counter_stack_intact
            and all_5_slopes_aligned
            and gap_fm_now > 0
            and gap_fm_now > gap_fm_prev
            and gap_fs_now > gap_fs_prev
            and (gap_ms_now > 0 or ema_order_ok)
        ):
            return {
                "triad": f"{f}-{m}-{s}",
                "f": f,
                "m": m,
                "s": s,
                "side": side,
                "stage": "Stage1_ImpulseExpand",
                "in_corridor": False,
                "had_corridor_12": False,
                "curr_exp_3_weaker_than_prev": False,
            }
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": side, "stage": "CARRIER_WAVERING"}

    had_pb_5 = any(
        _finite(ma_f[k], ma_f[k - 1], ma_m[k])
        and (side * (ma_f[k] - ma_f[k - 1]) <= 0 or side * (ma_f[k] - ma_m[k]) <= 0)
        for k in range(idx - 5, idx)
    )
    had_ma5_pb_3 = (
        any(_finite(ma_f[k], ma_f[k - 1]) and side * (ma_f[k] - ma_f[k - 1]) <= 0 for k in range(idx - 3, idx))
        and any(_finite(ma_5[k], ma_5[k - 1]) and side * (ma_5[k] - ma_5[k - 1]) <= 0 for k in range(idx - 3, idx))
        and (
            any(_finite(ma_3[k], ma_3[k - 1]) and side * (ma_3[k] - ma_3[k - 1]) <= 0 for k in range(idx - 3, idx))
            or any(_finite(ma_3[k], ma_5[k]) and side * (ma_3[k] - ma_5[k]) < 0 for k in range(idx - 3, idx))
        )
    )
    had_corridor_12 = any(
        _finite(ma_f[k], ma_m[k], ma_s[k])
        and side * (ma_f[k] - ma_m[k]) <= 0
        and side * (ma_f[k] - ma_s[k]) > 0
        for k in range(idx - 12, idx)
    )
    in_corridor_now = side * (ma_f[idx] - ma_m[idx]) <= 0 and side * (ma_f[idx] - ma_s[idx]) > 0
    f_pulling_back_now = side * dma_f_now <= 0

    curr_exp_3 = side * (ma_f[idx] - ma_f[idx - 3]) if _finite(ma_f[idx - 3]) else 0.0
    exp_vals = [
        side * (ma_f[k] - ma_f[k - 3])
        for k in range(idx - 18, idx - 3)
        if k >= 3 and _finite(ma_f[k], ma_f[k - 3])
    ]
    prev_exp_peak = max(exp_vals) if exp_vals else curr_exp_3

    if f_pulling_back_now or in_corridor_now:
        if (
            in_corridor_now
            and side * dma_f_now > 0
            and side * dma_3_now > 0
            and side * dma_5_now > 0
            and side * (closes[idx] - ma_m[idx]) > 0
            and (gap_fm_now > gap_fm_prev or side * (dema_f_now - dema_m_now) > 0)
        ):
            stage = "Stage3_Buy1_CorridorTurn"
        else:
            stage = "Stage2_CorridorPullback"
    else:
        dma_f_prev = (ma_f[idx - 1] - ma_f[idx - 2]) if idx >= 2 and _finite(ma_f[idx - 2]) else dma_f_now
        ms_relay_expanding = gap_ms_now > 0 and gap_ms_now > gap_ms_prev
        fm_reexpanding = (
            gap_fm_now > gap_fm_prev
            or (
                had_ma5_pb_3
                and (
                    (gap_fm_now > 0 and side * (dema_f_now - dema_m_now) > 0)
                    or ms_relay_expanding
                )
                and side * (dma_3_now - dma_5_now) > 0
                and side * (dma_f_now - dma_f_prev) > 0
            )
        )
        s1_slopes_ok = (
            all_5_slopes_aligned
            or (
                side * dema_3_now > 0
                and side * dma_5_now > 0
                and side * dma_f_now > 0
                and side * dma_m_now > 0
                and s_slope_aligned
                and gap_fm_now > gap_fm_prev
            )
        )
        fs_expanding = gap_fs_now > gap_fs_prev or (had_ma5_pb_3 and ms_relay_expanding)
        if all_5_slopes_aligned and (had_pb_5 or had_corridor_12) and fm_reexpanding:
            stage = (
                "Stage4_SecondExpDecay"
                if (curr_exp_3 < prev_exp_peak and not fs_expanding)
                else "Stage3_Buy2_ReCrossResume"
            )
        elif s1_slopes_ok and gap_fs_now > gap_fs_prev and gap_ms_now > 0:
            stage = "Stage1_ImpulseExpand"
        elif side * dma_f_now > 0 and side * dma_m_now > 0 and gap_ms_now > 0:
            stage = (
                "Stage4_SecondExpDecay"
                if (curr_exp_3 < prev_exp_peak and gap_fm_now < gap_fm_prev)
                else "Stage4_CruiseOrbit"
            )
        else:
            stage = "Stage2_MidPause"

    return {
        "triad": f"{f}-{m}-{s}",
        "f": f,
        "m": m,
        "s": s,
        "side": side,
        "stage": stage,
        "in_corridor": in_corridor_now,
        "had_corridor_12": had_corridor_12,
        "curr_exp_3_weaker_than_prev": bool(curr_exp_3 < prev_exp_peak),
    }


def compute_macro_and_depths_v3(
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    idx: int,
) -> Tuple[int, int, int]:
    """返回 (macro_side, continuous_active_depth_N_star, max_broken_carrier_depth)."""
    macro_side = 0
    if idx >= 1:
        if _finite(smas[20][idx], smas[35][idx], smas[35][idx - 1], smas[60][idx], smas[60][idx - 1]):
            d35 = smas[35][idx] - smas[35][idx - 1]
            d60 = smas[60][idx] - smas[60][idx - 1]
            has_120 = _finite(smas[120][idx])
            if smas[20][idx] < smas[35][idx] < smas[60][idx] and d35 < 0 and (
                d60 <= 0 or (has_120 and smas[60][idx] < smas[120][idx] and d35 < -abs(d60))
            ):
                macro_side = -1
            elif smas[20][idx] > smas[35][idx] > smas[60][idx] and d35 > 0 and (
                d60 >= 0 or (has_120 and smas[60][idx] > smas[120][idx] and d35 > abs(d60))
            ):
                macro_side = 1
        if macro_side == 0:
            for anchor_p in MACRO_ANCHOR_ORDER:
                s_now, s_prev = smas[anchor_p][idx], smas[anchor_p][idx - 1]
                e_now, e_prev = emas[anchor_p][idx], emas[anchor_p][idx - 1]
                if not _finite(s_now, s_prev, e_now, e_prev):
                    continue
                dma_p = s_now - s_prev
                dema_p = e_now - e_prev
                if dma_p > 0 and dema_p > 0:
                    macro_side = 1
                    break
                if dma_p < 0 and dema_p < 0:
                    macro_side = -1
                    break

    if macro_side == 0 or idx < 1:
        return macro_side, 0, 0

    cont_n_star, broken_depth = compute_depths_for_side_v3(smas, emas, idx, macro_side)
    return macro_side, cont_n_star, broken_depth


def compute_depths_for_side_v3(
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    idx: int,
    side: int,
) -> Tuple[int, int]:
    """基于给定方向 side 计算连续激活深度 N* 与慢载体最大受损周期."""
    if side == 0 or idx < 1:
        return 0, 0

    cont_n_star = 0
    prev_p: Optional[int] = None
    for p in FULL_LADDER:
        s_now, s_prev = smas[p][idx], smas[p][idx - 1]
        e_now, e_prev = emas[p][idx], emas[p][idx - 1]
        if not _finite(s_now, s_prev, e_now, e_prev):
            break
        dma_p = s_now - s_prev
        dema_p = e_now - e_prev
        if side * dma_p <= 0 or side * dema_p <= 0:
            break
        if prev_p is not None and side * (smas[prev_p][idx] - s_now) <= 0:
            break
        cont_n_star = p
        prev_p = p

    max_broken = 0
    for p in CARRIER_LADDER:
        s_now, s_prev = smas[p][idx], smas[p][idx - 1]
        e_now, e_prev = emas[p][idx], emas[p][idx - 1]
        if not _finite(s_now, s_prev, e_now, e_prev):
            continue
        if side * (s_now - s_prev) <= 0 or side * (e_now - e_prev) <= 0:
            max_broken = p
    return cont_n_star, max_broken


def evaluate_ma10_ma20_cascade_v3(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    seg_lens: Sequence[int],
    idx: int,
    side: int,
) -> Dict[str, Any]:
    """评估第 idx 根已收盘 K 线的 MA10×MA20 动态传导关系（v3 去退窗 + 双因子分解 + MA10逆向）."""
    if (
        side == 0
        or idx < 25
        or seg_lens[idx] < 22
        or not _finite(
            smas[20][idx], smas[20][idx - 1], smas[20][idx - 2],
            emas[20][idx], emas[20][idx - 1], emas[20][idx - 2],
            smas[10][idx], smas[10][idx - 1], smas[10][idx - 2],
            emas[10][idx], emas[10][idx - 1], emas[10][idx - 2],
            smas[5][idx], smas[5][idx - 1],
            smas[3][idx], smas[3][idx - 1],
        )
    ):
        return {
            "cascade_state": "NEUTRAL",
            "cascade_label": CASCADE_LABELS["NEUTRAL"],
            "decel_onset_idx": None,
            "slopes": {},
        }

    d3 = smas[3][idx] - smas[3][idx - 1]
    d5 = smas[5][idx] - smas[5][idx - 1]
    d10 = smas[10][idx] - smas[10][idx - 1]
    d10_prev = smas[10][idx - 1] - smas[10][idx - 2]
    d20 = smas[20][idx] - smas[20][idx - 1]
    d20_prev = smas[20][idx - 1] - smas[20][idx - 2]
    d2_10 = d10 - d10_prev
    d2_20 = d20 - d20_prev

    de10 = emas[10][idx] - emas[10][idx - 1]
    d2e10 = de10 - (emas[10][idx - 1] - emas[10][idx - 2])
    de20 = emas[20][idx] - emas[20][idx - 1]
    d2e20 = de20 - (emas[20][idx - 1] - emas[20][idx - 2])

    curr_push = side * (closes[idx] - closes[idx - 1])
    tail_drop_20 = -side * (closes[idx - 20] - closes[idx - 21]) if seg_lens[idx] >= 22 else 0.0

    g10_20 = smas[10][idx] - smas[20][idx]
    d_gap10_20 = side * (d10 - d20)

    slow_carrier_ok = True
    for p in (35, 60):
        s_now, s_prev = smas[p][idx], smas[p][idx - 1]
        e_now, e_prev = emas[p][idx], emas[p][idx - 1]
        if _finite(s_now, s_prev, e_now, e_prev):
            if side * (s_now - s_prev) <= 0 or side * (e_now - e_prev) <= 0:
                slow_carrier_ok = False

    eps_e20 = 0.0
    eps_s20 = 0.0
    has_ma35 = seg_lens[idx] >= 35 and _finite(smas[35][idx], smas[35][idx - 1])
    has_ma35_d2 = seg_lens[idx] >= 37 and _finite(
        smas[35][idx], smas[35][idx - 1], smas[35][idx - 2],
        emas[35][idx], emas[35][idx - 1], emas[35][idx - 2],
    )
    has_ma60 = seg_lens[idx] >= 60 and _finite(smas[60][idx], smas[60][idx - 1])
    mature20_35 = (not has_ma35) or side * (smas[20][idx] - smas[35][idx]) > 0
    ma20_decel_now = side * de20 > 0 and side * d2e20 < -eps_e20 and side * d2_20 < -eps_s20

    d35 = (smas[35][idx] - smas[35][idx - 1]) if has_ma35 else 0.0
    d2_35 = (d35 - (smas[35][idx - 1] - smas[35][idx - 2])) if has_ma35_d2 else 0.0
    de35 = (emas[35][idx] - emas[35][idx - 1]) if has_ma35_d2 else 0.0
    d2e35 = (de35 - (emas[35][idx - 1] - emas[35][idx - 2])) if has_ma35_d2 else 0.0

    recent_ma20_decel_idx: Optional[int] = None
    for j in range(max(25, idx - 3), idx):
        if seg_lens[j] < 22:
            continue
        j_e_now, j_e_prev, j_e_prev2 = emas[20][j], emas[20][j - 1], emas[20][j - 2]
        if not _finite(j_e_now, j_e_prev, j_e_prev2):
            continue
        je20 = j_e_now - j_e_prev
        j2e20 = je20 - (j_e_prev - j_e_prev2)
        if side * je20 > 0 and side * j2e20 < 0:
            recent_ma20_decel_idx = j

    counter_side = -side
    ma35_decel_shift = (
        has_ma35_d2
        and (
            side * de35 <= 0
            or side * d2_35 < -abs(d35) * 0.02
            or side * d2e35 < -abs(de35) * 0.02
        )
    )
    arc_failed_shift = (
        has_ma35_d2
        and has_ma60
        and side * (smas[20][idx] - smas[35][idx]) > 0
        and side * (smas[35][idx] - smas[60][idx]) > 0
        and side * d35 > 0
        and side * g10_20 < 0
        and counter_side * d20 > 0
        and counter_side * de20 > 0
        and counter_side * d2_20 < -eps_s20
        and counter_side * d2e20 < -eps_e20
        and ma35_decel_shift
    )
    ma35_support_arc = (
        has_ma35_d2
        and (
            (side * d35 >= 0 and side * de35 >= 0)
            or (side * de35 > 0 and side * d2_35 > 0 and side * d2e35 > 0)
        )
    )

    cascade_state = "NEUTRAL"
    if arc_failed_shift:
        cascade_state = "STATE_ARC_FAILED_SHIFT"
    elif (
        mature20_35
        and side * d10 <= 0
        and side * d5 <= 0
        and (side * d2e20 < -eps_e20 or side * d20 <= 0 or side * g10_20 <= 0)
    ):
        cascade_state = "STATE_C_MA10_REVERSED"
    elif side * g10_20 > 0:
        if (
            has_ma35
            and side * (smas[20][idx] - smas[35][idx]) <= 0
            and side * d20 > 0
            and side * de20 > 0
            and not ma20_decel_now
            and side * d2e20 >= -eps_e20
            and ma35_support_arc
        ):
            cascade_state = "STATE_ARC_BUILD"
        elif (
            mature20_35
            and (side * d5 <= 0 or side * d3 < side * d5)
            and side * d2_10 < 0
            and (side * d2e20 < -eps_e20 or side * d2_20 < -eps_s20)
            and d_gap10_20 < 0
        ):
            cascade_state = "STATE_C_CASCADE_DECEL"
        elif mature20_35:
            b1 = ma20_decel_now and (
                (side * d5 > 0 and side * d10 > 0 and side * d2_10 > 0)
                or (
                    side * d10 > side * d20
                    and side * d3 > 0
                    and side * d5 > 0
                    and (side * d3 > side * d5 or side * d5 > side * d10)
                )
            )
            prev_de20 = emas[20][idx - 1] - emas[20][idx - 2]
            prev_d2e20 = prev_de20 - (emas[20][idx - 2] - emas[20][idx - 3]) if idx >= 26 and _finite(emas[20][idx - 3]) else 0.0
            just_resumed_after_decel = side * prev_de20 > 0 and side * prev_d2e20 < 0 and side * d10_prev > 0
            b2 = (
                side * de20 > 0
                and side * d2e20 > eps_e20
                and side * d5 > 0
                and side * d2_10 > 0
                and side * d3 > side * d5
                and (
                    (recent_ma20_decel_idx is not None and d_gap10_20 < 0 and side * d2_10 > side * d2_20)
                    or (just_resumed_after_decel and side * d10 > side * d20)
                )
            )
            if b1 or b2:
                cascade_state = "STATE_B_SLOW_THEN_FAST"
            elif (
                (side * d10 <= 0 or side * d2_10 < 0 or (d_gap10_20 < 0 and side * d10 < side * d20))
                and side * d20 > 0
                and side * de20 > 0
                and side * d2e20 >= -eps_e20
                and slow_carrier_ok
            ):
                cascade_state = "STATE_A_FAST_SLOW_UP"

    decel_onset_idx: Optional[int] = None
    if cascade_state != "NEUTRAL":
        onset = idx
        lower_bound = max(25, idx - 20)
        for j in range(idx, lower_bound - 1, -1):
            if seg_lens[j] < 22 or not _finite(smas[10][j], smas[10][j - 2], emas[20][j], emas[20][j - 2]):
                break
            j_d2_10 = (smas[10][j] - smas[10][j - 1]) - (smas[10][j - 1] - smas[10][j - 2])
            j_d2e20 = (emas[20][j] - emas[20][j - 1]) - (emas[20][j - 1] - emas[20][j - 2])
            j_d10 = smas[10][j] - smas[10][j - 1]
            if side * j_d2e20 < 0 or side * j_d2_10 < 0 or side * j_d10 <= 0:
                onset = j
            else:
                break
        if cascade_state == "STATE_B_SLOW_THEN_FAST" and recent_ma20_decel_idx is not None:
            onset = min(onset, recent_ma20_decel_idx)
        decel_onset_idx = onset

    return {
        "cascade_state": cascade_state,
        "cascade_label": CASCADE_LABELS[cascade_state],
        "decel_onset_idx": decel_onset_idx,
        "slopes": {
            "d3": round(d3, 4),
            "d5": round(d5, 4),
            "d10": round(d10, 4),
            "d20": round(d20, 4),
            "d2_10": round(d2_10, 4),
            "d2_20": round(d2_20, 4),
            "d_ema10": round(de10, 4),
            "d2_ema10": round(d2e10, 4),
            "d_ema20": round(de20, 4),
            "d2_ema20": round(d2e20, 4),
            "d_gap10_20": round(d_gap10_20, 4),
            "curr_push": round(curr_push, 4),
            "tail_drop_20": round(tail_drop_20, 4),
        },
    }


def project_next_bar_v3(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    atrs: Sequence[float],
    seg_lens: Sequence[int],
    idx: int,
    side: int,
    triad: Tuple[int, int, int] = (10, 20, 35),
) -> Dict[str, Any]:
    """严格因果反解 t+1 良性维持全部 7 项临界收盘价（修正 EMA/SMA 混淆 BUG）."""
    f, m, s = triad
    if side == 0 or idx < s or seg_lens[idx] < s + 1:
        return {}
    sma_f = smas[f][idx]
    ema_f = emas[f][idx]
    c_now = float(closes[idx])
    atr_raw = atrs[idx]
    c_drop_f = float(closes[idx + 1 - f])
    c_prev_drop_f = float(closes[idx - f])
    c_drop_m = float(closes[idx + 1 - m])
    c_drop_s = float(closes[idx + 1 - s])
    if not _finite(sma_f, ema_f, c_now, atr_raw, c_drop_f, c_prev_drop_f, c_drop_m, c_drop_s):
        return {}

    atr_now = max(float(atr_raw), 1e-9)
    p_keep_sma_f = c_drop_f
    p_keep_ema_f = float(ema_f)
    p_above_sma_f = float(sma_f)
    p_keep_f_strict = max(p_keep_sma_f, p_keep_ema_f) if side > 0 else min(p_keep_sma_f, p_keep_ema_f)
    p_accel_f = c_now + (c_drop_f - c_prev_drop_f)
    p_expand_fm = (m * c_drop_f - f * c_drop_m) / float(m - f)
    p_expand_fs = (s * c_drop_f - f * c_drop_s) / float(s - f)
    p_keep_sma_s = c_drop_s
    op = ">" if side > 0 else "<"

    return {
        "triad": f"{f}-{m}-{s}",
        "side": "LONG" if side > 0 else "SHORT",
        "close_now": round(c_now, 4),
        "atr_now": round(atr_now, 4),
        "inequality_op": op,
        "P_keep_sma_f": round(p_keep_sma_f, 4),
        "P_keep_ema_f": round(p_keep_ema_f, 4),
        "P_above_sma_f": round(p_above_sma_f, 4),
        "P_keep_f_strict": round(p_keep_f_strict, 4),
        "P_accel_f": round(p_accel_f, 4),
        "P_expand_fm": round(p_expand_fm, 4),
        "P_expand_fs": round(p_expand_fs, 4),
        "P_keep_sma_s": round(p_keep_sma_s, 4),
        "cushion_keep_f_atr": round(side * (c_now - p_keep_f_strict) / atr_now, 2),
        "cushion_keep_sma_f_atr": round(side * (c_now - p_keep_sma_f) / atr_now, 2),
        "cushion_keep_ema_f_atr": round(side * (c_now - p_keep_ema_f) / atr_now, 2),
        "cushion_accel_f_atr": round(side * (c_now - p_accel_f) / atr_now, 2),
        "cushion_expand_fm_atr": round(side * (c_now - p_expand_fm) / atr_now, 2),
        "cushion_expand_fs_atr": round(side * (c_now - p_expand_fs) / atr_now, 2),
        "cushion_keep_s_atr": round(side * (c_now - p_keep_sma_s) / atr_now, 2),
    }


def _bar_last_time_str(bar: Dict[str, Any]) -> str:
    raw_src = bar.get("source_time") or bar.get("datetime")
    if isinstance(raw_src, str) and raw_src.strip() and not raw_src.strip().isdigit():
        return raw_src.strip().replace("T", " ")[:16]
    if isinstance(bar.get("time"), int):
        return datetime.fromtimestamp(int(bar["time"]), timezone.utc).strftime("%Y-%m-%d %H:%M")
    return str(bar.get("time") or "")


def analyze_timeline_v3(bars: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """逐 K 线严格因果输出 v3 状态时间轴（与前端 JS analyzeSeriesTimeline 字段级对齐）."""
    n = len(bars)
    if n == 0:
        return []

    closes = [float(b["close"]) for b in bars]
    seg_lens = _segment_lengths(bars)
    smas = {p: compute_sma_v3(closes, p, seg_lens) for p in MA_PERIODS}
    emas = {p: compute_ema_v3(closes, p, seg_lens) for p in MA_PERIODS}
    atrs = compute_atr_v3(bars, seg_lens, 14)

    rows: List[Dict[str, Any]] = []
    for idx in range(n):
        bar = bars[idx]
        if idx < 35 or seg_lens[idx] < 20 or not _finite(smas[20][idx], smas[20][idx - 1], emas[20][idx], emas[20][idx - 1]):
            rows.append({
                "index": idx,
                "time": bar.get("time"),
                "last_time": _bar_last_time_str(bar),
                "close": round(closes[idx], 4),
                "atr": round(atrs[idx], 4) if math.isfinite(atrs[idx]) else 0.0,
                "side": "FLAT",
                "side_int": 0,
                "active_triad": "10-20-35",
                "triad": [10, 20, 35],
                "stage": "INSUFFICIENT",
                "has_stage3": False,
                "stage3_triad": None,
                "stage3_stage": None,
                "stage3_triads": [],
                "triad_states": [],
                "cascade_state": "NEUTRAL",
                "cascade_label": CASCADE_LABELS["NEUTRAL"],
                "decel_onset_idx": None,
                "slopes": {},
                "continuous_active_depth_N_star": 0,
                "max_broken_carrier_depth": 0,
                "overlap_triads": [],
                "overlap_count": 0,
                "highlight_periods": [],
                "highlight_triad": "NONE",
                "wide_corridor": {"pair": "NONE", "width_atr": 0.0, "d_gap_atr": 0.0, "expanding": False, "is_wide": False},
                "next_bar_projection": {},
            })
            continue

        triad_states = [evaluate_triad_at_v3(closes, smas, emas, seg_lens, idx, t) for t in TRIADS]
        macro_side, macro_cont_n_star, macro_broken = compute_macro_and_depths_v3(smas, emas, idx)

        active_triad_info: Optional[Dict[str, Any]] = None
        for target_stage in STAGE_PRIORITY:
            hit = next((st for st in triad_states if st.get("stage") == target_stage), None)
            if hit is not None:
                active_triad_info = hit
                break
        if active_triad_info is None:
            active_triad_info = {"triad": "10-20-35", "f": 10, "m": 20, "s": 35, "side": macro_side, "stage": "Chop_NoCarrier"}

        act_side = int(active_triad_info.get("side") or macro_side)
        act_stage = str(active_triad_info.get("stage") or "Chop_NoCarrier")
        act_triad = (int(active_triad_info["f"]), int(active_triad_info["m"]), int(active_triad_info["s"]))

        stage3_hits = [
            st for st in triad_states
            if st.get("stage") in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume")
        ]
        has_stage3 = len(stage3_hits) > 0
        primary_s3 = stage3_hits[0] if stage3_hits else None

        if act_side == macro_side:
            cont_n_star, max_broken = macro_cont_n_star, macro_broken
        else:
            cont_n_star, max_broken = compute_depths_for_side_v3(smas, emas, idx, act_side)

        all_carriers_aligned = (
            act_side != 0
            and all(
                _finite(smas[p][idx], smas[p][idx - 1], emas[p][idx], emas[p][idx - 1])
                and act_side * (smas[p][idx] - smas[p][idx - 1]) > 0
                and act_side * (emas[p][idx] - emas[p][idx - 1]) > 0
                for p in (10, 20, 35, 60)
            )
            and act_side * (smas[10][idx] - smas[20][idx]) > 0
            and act_side * (smas[20][idx] - smas[35][idx]) > 0
            and act_side * (smas[35][idx] - smas[60][idx]) > 0
        )

        if all_carriers_aligned:
            gap_now = act_side * (smas[10][idx] - smas[60][idx])
            gap_prev = act_side * (smas[10][idx - 1] - smas[60][idx - 1])
            if act_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"):
                archetype, morphology = "Type2_InFans_STrend_Resume", "Fans+S-Trend合流"
            elif gap_now > gap_prev:
                archetype, morphology = "Type2_Fans", "Fans(彩虹发散)"
            else:
                archetype, morphology = "Type2_Orbit", "Orbit(平行轨道)"
        elif act_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage2_CorridorPullback", "Stage1_ImpulseExpand"):
            archetype, morphology = "Type1_STrend_Corridor", f"S-Corridor({active_triad_info['triad']})"
        elif act_stage in ("Stage4_CruiseOrbit", "Stage4_SecondExpDecay"):
            archetype, morphology = "Type2_Orbit", f"Orbit({active_triad_info['triad']})"
        else:
            archetype, morphology = "Chop_Transition", "Chop(震荡/转换)"

        cascade_info = evaluate_ma10_ma20_cascade_v3(closes, smas, emas, seg_lens, idx, act_side)
        display_triad = act_triad
        if (
            cascade_info["cascade_state"] == "STATE_ARC_FAILED_SHIFT"
            and (active_triad_info["triad"] in ("5-10-20", "10-20-35") or act_stage == "Chop_NoCarrier")
        ):
            display_triad = (20, 35, 60)
        elif not has_stage3 and cascade_info["cascade_state"] == "STATE_ARC_BUILD":
            display_triad = (10, 20, 35)
        display_triad_str = f"{display_triad[0]}-{display_triad[1]}-{display_triad[2]}"

        overlap_triads: List[str] = []
        if act_side != 0:
            if (
                cascade_info["cascade_state"] == "STATE_ARC_FAILED_SHIFT"
                or (not has_stage3 and cascade_info["cascade_state"] == "STATE_ARC_BUILD")
            ):
                overlap_triads = [display_triad_str] if display_triad_str != "NONE" else []
            else:
                if has_stage3:
                    target_stages = ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage1_ImpulseExpand")
                elif act_stage in ("Stage1_ImpulseExpand", "Stage2_CorridorPullback"):
                    target_stages = ("Stage1_ImpulseExpand", "Stage2_CorridorPullback")
                else:
                    target_stages = (act_stage,)
                overlap_triads = [
                    st["triad"]
                    for st in triad_states
                    if int(st.get("side") or 0) == act_side and st.get("stage") in target_stages
                ]
                if display_triad_str != "NONE" and display_triad_str not in overlap_triads:
                    overlap_triads.append(display_triad_str)
            highlight_periods = sorted({int(x) for ts in overlap_triads for x in ts.split("-")})
            if not highlight_periods:
                highlight_periods = list(display_triad)
            highlight_triad = "-".join(str(p) for p in highlight_periods)
            overlap_count = len(overlap_triads)
        else:
            highlight_periods = []
            highlight_triad = "NONE"
            overlap_count = 0

        wide_corridor: Dict[str, Any] = {
            "pair": "NONE",
            "width_atr": 0.0,
            "d_gap_atr": 0.0,
            "expanding": False,
            "is_wide": False,
        }
        if act_side != 0 and math.isfinite(atrs[idx]) and atrs[idx] > 0:
            best_w = -1.0
            for p1, p2 in ((10, 20), (20, 35), (35, 60)):
                if not _finite(smas[p1][idx], smas[p2][idx], smas[p1][idx - 1], smas[p2][idx - 1], emas[p2][idx], emas[p2][idx - 1]):
                    continue
                gap_pair_now = act_side * (smas[p1][idx] - smas[p2][idx])
                dema_slow = emas[p2][idx] - emas[p2][idx - 1]
                if gap_pair_now > 0 and act_side * dema_slow > 0:
                    gap_pair_prev = act_side * (smas[p1][idx - 1] - smas[p2][idx - 1])
                    w_atr = gap_pair_now / atrs[idx]
                    dg_atr = (gap_pair_now - gap_pair_prev) / atrs[idx]
                    exp_pair = dg_atr > 0
                    is_w = bool(w_atr >= 0.5 or (w_atr >= 0.25 and exp_pair and dg_atr >= 0.04))
                    if w_atr > best_w:
                        best_w = w_atr
                        wide_corridor = {
                            "pair": f"{p1}-{p2}",
                            "width_atr": round(w_atr, 4),
                            "d_gap_atr": round(dg_atr, 4),
                            "expanding": bool(exp_pair),
                            "is_wide": is_w,
                        }

        proj = project_next_bar_v3(closes, smas, emas, atrs, seg_lens, idx, act_side, display_triad) if act_side != 0 else {}

        rows.append({
            "index": idx,
            "time": bar.get("time"),
            "last_time": _bar_last_time_str(bar),
            "close": round(closes[idx], 4),
            "atr": round(atrs[idx], 4),
            "side": "LONG" if act_side > 0 else ("SHORT" if act_side < 0 else "FLAT"),
            "side_int": act_side,
            "archetype": archetype,
            "morphology": morphology,
            "active_triad": display_triad_str,
            "triad": list(display_triad),
            "stage": act_stage,
            "has_stage3": has_stage3,
            "stage3_triad": primary_s3["triad"] if primary_s3 else None,
            "stage3_stage": primary_s3["stage"] if primary_s3 else None,
            "stage3_triads": [st["triad"] for st in stage3_hits],
            "triad_states": triad_states,
            "cascade_state": cascade_info["cascade_state"],
            "cascade_label": cascade_info["cascade_label"],
            "decel_onset_idx": cascade_info["decel_onset_idx"],
            "slopes": cascade_info["slopes"],
            "continuous_active_depth_N_star": cont_n_star,
            "max_broken_carrier_depth": max_broken,
            "overlap_triads": overlap_triads,
            "overlap_count": overlap_count,
            "highlight_periods": highlight_periods,
            "highlight_triad": highlight_triad,
            "wide_corridor": wide_corridor,
            "next_bar_projection": proj,
        })
    return rows


def analyze_bar_series_v3(bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """对单个 (品种, 周期) K 线序列执行 v3 最新已完成棒诊断."""
    n = len(bars)
    if n < 36:
        return {"status": "INSUFFICIENT_BARS", "version": VERSION, "n_bars": n}
    timeline = analyze_timeline_v3(bars)
    last = timeline[-1]
    if last.get("stage") == "INSUFFICIENT":
        return {"status": "INSUFFICIENT_BARS", "version": VERSION, "n_bars": n, "last_time": last.get("last_time")}
    return {
        "status": "OK",
        "version": VERSION,
        "last_time": last["last_time"],
        "close": last["close"],
        "atr": last["atr"],
        "side": last["side"],
        "side_int": last["side_int"],
        "archetype": last.get("archetype", "Chop_Transition"),
        "morphology": last.get("morphology", "Chop(震荡/转换)"),
        "active_triad": last["active_triad"],
        "stage": last["stage"],
        "has_stage3": last["has_stage3"],
        "stage3_triads": last["stage3_triads"],
        "cascade_state": last["cascade_state"],
        "cascade_label": last["cascade_label"],
        "decel_onset_idx": last["decel_onset_idx"],
        "slopes": last["slopes"],
        "continuous_active_depth_N_star": last["continuous_active_depth_N_star"],
        "max_broken_carrier_depth": last["max_broken_carrier_depth"],
        "overlap_triads": last["overlap_triads"],
        "overlap_count": last["overlap_count"],
        "highlight_periods": last["highlight_periods"],
        "highlight_triad": last["highlight_triad"],
        "wide_corridor": last["wide_corridor"],
        "next_bar_projection": last["next_bar_projection"],
    }


def _parse_date_ord(dt_str: Any) -> Optional[int]:
    if not isinstance(dt_str, str) or len(dt_str) < 10:
        return None
    try:
        return datetime.strptime(dt_str[:10], "%Y-%m-%d").toordinal()
    except ValueError:
        return None


def route_symbol_strategy_pool_v3(tf_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """基于 9 个周期的状态向量生成严格向下穿越的 Top-Down 路由指令，并标注 S3+B 与数据时效."""
    per_tf_last_time: Dict[str, Optional[str]] = {}
    date_ords: Dict[str, int] = {}
    for tf in TIMEFRAME_ORDER:
        cell = tf_map.get(tf, {})
        lt = cell.get("last_time")
        per_tf_last_time[tf] = lt if isinstance(lt, str) and lt else None
        ord_val = _parse_date_ord(lt)
        if ord_val is not None and cell.get("status") == "OK":
            date_ords[tf] = ord_val

    max_ord = max(date_ords.values()) if date_ords else None
    stale_tfs = [
        tf for tf, ord_val in date_ords.items()
        if max_ord is not None and max_ord - ord_val >= 2
    ]
    as_of = max((v for v in per_tf_last_time.values() if v), default=None)

    macro_tf = "1d"
    if tf_map.get("1d", {}).get("side_int", 0) == 0:
        for cand in ("240m", "120m", "2d"):
            if tf_map.get(cand, {}).get("side_int", 0) != 0:
                macro_tf = cand
                break

    macro_info = tf_map.get(macro_tf, {})
    macro_side = int(macro_info.get("side_int", 0))
    macro_side_str = macro_info.get("side", "FLAT")
    macro_stage = macro_info.get("stage", "Chop_NoCarrier")
    macro_morph = macro_info.get("morphology", "Chop")
    macro_triad = macro_info.get("active_triad", "10-20-35")
    macro_cascade = macro_info.get("cascade_state", "NEUTRAL")
    macro_has_s3 = bool(macro_info.get("has_stage3") or str(macro_stage).startswith("Stage3"))

    if macro_side == 0:
        return {
            "as_of": as_of,
            "per_tf_last_time": per_tf_last_time,
            "stale_tfs": stale_tfs,
            "macro_anchor_tf": macro_tf,
            "macro_direction": "FLAT",
            "macro_state": f"{macro_morph} / {macro_stage}",
            "permission": "PAUSE_TREND_POOL (休眠等待大级别载体成型)",
            "aligned_routes": [],
            "counter_warnings": [],
            "action_summary": "大级别 (1d/240m/120m/2d) 均无单向未损慢线载体，趋势策略池挂起。",
        }

    macro_idx = TIMEFRAME_ORDER.index(macro_tf) if macro_tf in TIMEFRAME_ORDER else 1
    sub_tfs = TIMEFRAME_ORDER[macro_idx + 1:]

    aligned_exec_routes: List[str] = []
    counter_warnings: List[str] = []
    if stale_tfs:
        counter_warnings.append(f"数据时效不一致: {', '.join(stale_tfs)} 落后最新日期 >=2 日")

    for sub_tf in sub_tfs:
        sub = tf_map.get(sub_tf, {})
        sub_side = int(sub.get("side_int", 0))
        sub_stage = str(sub.get("stage", ""))
        sub_morph = str(sub.get("morphology", ""))
        sub_cascade = str(sub.get("cascade_state", "NEUTRAL"))
        sub_has_s3 = bool(sub.get("has_stage3") or sub_stage.startswith("Stage3"))

        if sub_side == macro_side:
            if sub_cascade in ("STATE_C_CASCADE_DECEL", "STATE_C_MA10_REVERSED"):
                tag = "🔴MA10逆向" if sub_cascade == "STATE_C_MA10_REVERSED" else "🔴三级减速"
                s3_note = "(虽有S3但快线退潮优先警戒)" if sub_has_s3 else ""
                counter_warnings.append(f"{sub_tf}[{tag}]{s3_note}: 严禁追新单/建议空仓或快退")
            elif sub_has_s3 and sub_cascade == "STATE_B_SLOW_THEN_FAST":
                msg = f"{sub_tf}[🚀S3+🟠B并存]: S3合流买点与慢缓快冲同步出现，慎防尾涨冲高回落"
                aligned_exec_routes.append(msg)
                counter_warnings.append(msg)
            elif sub_cascade == "STATE_B_SLOW_THEN_FAST":
                counter_warnings.append(f"{sub_tf}[🟠慢缓快冲]: MA20减速或刚恢复、快线偏冲，严禁盲追防尾涨")
            elif sub_cascade == "STATE_ARC_FAILED_SHIFT":
                aligned_exec_routes.append(f"{sub_tf}[⚠️35缓·转35-60]: 10-20-35成弧失败，转观察35-60是否成弧或等35复归")
            elif sub_has_s3:
                aligned_exec_routes.append(f"{sub_tf}[{sub_morph} {sub_stage}]: 顺大势 S-Trend 三阶段合流买点")
            elif sub_cascade == "STATE_A_FAST_SLOW_UP":
                aligned_exec_routes.append(f"{sub_tf}[🟢快缓慢升]: MA10歇脚但载体稳升，良性等合流")
            elif "Fans" in sub_morph or sub_stage == "Stage1_ImpulseExpand":
                aligned_exec_routes.append(f"{sub_tf}[{sub_morph}]: 顺大势扇形拉开")
            elif "Orbit" in sub_morph or sub_stage == "Stage4_CruiseOrbit":
                aligned_exec_routes.append(f"{sub_tf}[{sub_morph}]: 顺大势轨道巡航")
            elif sub_stage == "Stage2_CorridorPullback":
                aligned_exec_routes.append(f"{sub_tf}[{sub_morph} Stage2 减震蓄势]: 慢线零受损，盯拐头")
        elif sub_side == -macro_side:
            if sub_stage == "Stage4_SecondExpDecay" or sub_cascade.startswith("STATE_C"):
                counter_warnings.append(f"{sub_tf}[逆大势衰退/{sub_cascade}]: 逆势动能衰竭，准备顺 {macro_tf} 接力")
            else:
                counter_warnings.append(f"{sub_tf}[逆大势 {sub_morph}]: 小周期逆势未竭，暂缓追单")

    if macro_cascade in ("STATE_C_CASCADE_DECEL", "STATE_C_MA10_REVERSED"):
        permission = f"HIGH_RISK_HOLD_OR_FLAT ({macro_side_str} 大周期 {macro_cascade} · 严禁追新单)"
    elif macro_has_s3 and macro_cascade == "STATE_B_SLOW_THEN_FAST":
        permission = f"STAGE3_WITH_STATE_B_WATCH ({macro_side_str} 大周期 S3买点+🟠B警戒 · 防尾涨冲高回落)"
    elif macro_cascade == "STATE_B_SLOW_THEN_FAST":
        permission = f"CAUTION_NO_CHASE ({macro_side_str} 大周期慢缓快冲 · 老单观察/新单防尾涨)"
    elif macro_cascade == "STATE_ARC_FAILED_SHIFT":
        permission = f"WATCH_HIGHER_ARC ({macro_side_str} 大周期35缓成弧失败 · 转观察35-60或等35复归)"
    elif macro_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage1_ImpulseExpand"):
        permission = f"ACTIVE_FULL ({macro_side_str} 主升/主跌共振段 · 全功率顺势策略池)"
    elif macro_stage == "Stage2_CorridorPullback":
        permission = f"WAIT_TURN_OR_DECAY ({macro_side_str} 大周期二阶段走廊回调蓄势)"
    elif macro_stage == "Stage4_SecondExpDecay":
        permission = f"TIGHTEN_EXIT_NO_CHASE ({macro_side_str} 大周期四阶段二次展开衰退)"
    else:
        permission = f"SELECTIVE_ALIGN ({macro_side_str} 大周期轨道巡航)"

    parts: List[str] = []
    if aligned_exec_routes:
        parts.append("顺势执行点: " + "；".join(aligned_exec_routes[:3]))
    if counter_warnings:
        parts.append("跨周期风控: " + "；".join(counter_warnings[:2]))
    if not parts:
        parts.append("等待严格子周期出现同向 S-Trend 走廊拐头或轨道回踩。")

    return {
        "as_of": as_of,
        "per_tf_last_time": per_tf_last_time,
        "stale_tfs": stale_tfs,
        "macro_anchor_tf": macro_tf,
        "macro_direction": macro_side_str,
        "macro_state": f"{macro_morph}[{macro_triad}] / {macro_stage}",
        "permission": permission,
        "aligned_routes": aligned_exec_routes,
        "counter_warnings": counter_warnings,
        "action_summary": " | ".join(parts),
    }
