#!/usr/bin/env python3
"""全周期同构均线动态关系扫描器、动态策略池路由器与下一根 K 线临界收盘价预判器 (D-71).

核心职责（只读扫描，不修改实盘 config.json / positions.json）：
1. 零魔法数字多尺度三线走廊算子 T(f, m, s)，覆盖 (5,10,20), (10,20,35), (20,35,60), (35,60,120) 四档尺度阶梯；
2. 剥离 SMA 旧窗退场伪影 (tail_drop)：同时检验 SMA 斜率与无退窗 EMA 斜率 / 当期净推力 (C - MA_s)；
3. 识别两大行情母体与四阶段生命周期：
   - 母体一 (Type1_STrend_Corridor)：Stage 1 拉开 -> Stage 2 收敛减震(底线零受损) -> Stage 3 再拉开合流(买点①/②) -> Stage 4 延伸或二次展开衰退；
   - 母体二 (Type2_Fans / Type2_Orbit)：在已成型的彩虹发散 (Fans) 或平行轨道 (Orbit) 中寻找本级或下钻 1 级的次级 S-Trend / 轨道回踩 / 微停顿入场；
4. "走一步看一步"下一根 K 线良性维持临界收盘价反解器 (project_next_bar_critical_prices)：
   严格基于第 t 根已收盘数据，精确反解第 t+1 根维持斜率顺势 (P_keep)、斜率加速 (P_accel)、双线扩口 (P_expand) 与底线不破 (P_carrier) 的临界收盘价及 ATR 安全垫；
5. 扫描 15 品种 × 9 周期 (2d, 1d, 240m, 120m, 60m, 30m, 15m, 10m, 5m)，生成 JSON 状态矩阵与 Markdown 看板。
"""
from __future__ import annotations

import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
for p in (HERE, ROOT, ROOT / "research-ui"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

import data_adapter
from signal_detector import normalize_completed_bars


def load_bars(
    symbol: str,
    timeframe: str,
    contract_id: Optional[str] = None,
    limit: int = 1000,
) -> List[Dict[str, Any]]:
    """通过 research-ui data_adapter 读取并标准化已收盘 K 线（严格不含未收盘 bar）."""
    cid = contract_id or f"tianqin:{symbol}"
    ds = data_adapter.bars(ROOT, symbol, timeframe, limit=limit, contract_id=cid, copy_result=False)
    return normalize_completed_bars(ds.get("bars", []), max_bars=limit)

TIMEFRAMES: Tuple[str, ...] = ("2d", "1d", "240m", "120m", "60m", "30m", "15m", "10m", "5m")
MA_PERIODS: Tuple[int, ...] = (3, 5, 10, 20, 35, 50, 60, 120)
TRIADS: Tuple[Tuple[int, int, int], ...] = (
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 60),
    (35, 60, 120),
)
CARRIER_LADDER: Tuple[int, ...] = (10, 20, 35, 60, 120)


def _compute_sma(closes: Sequence[float], period: int) -> List[float]:
    n = len(closes)
    out = [math.nan] * n
    if n < period or period <= 0:
        return out
    s = sum(closes[:period])
    out[period - 1] = s / period
    for i in range(period, n):
        s += closes[i] - closes[i - period]
        out[i] = s / period
    return out


def _compute_ema(closes: Sequence[float], period: int) -> List[float]:
    n = len(closes)
    out = [math.nan] * n
    if n < period or period <= 0:
        return out
    alpha = 2.0 / (period + 1.0)
    seed = sum(closes[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, n):
        prev = alpha * closes[i] + (1.0 - alpha) * prev
        out[i] = prev
    return out


def _compute_atr(bars: Sequence[Dict[str, Any]], period: int = 14) -> List[float]:
    n = len(bars)
    out = [math.nan] * n
    if n == 0:
        return out
    trs: List[float] = []
    for i, b in enumerate(bars):
        h = float(b["high"])
        l = float(b["low"])
        if i == 0:
            tr = h - l
        else:
            pc = float(bars[i - 1]["close"])
            tr = max(h - l, abs(h - pc), abs(l - pc))
        trs.append(max(tr, 1e-9))
    if n < period:
        avg = sum(trs) / n
        return [avg] * n
    s = sum(trs[:period])
    out[period - 1] = s / period
    for i in range(period, n):
        s += trs[i] - trs[i - period]
        out[i] = s / period
    for i in range(period - 1):
        out[i] = out[period - 1]
    return out


def project_next_bar_critical_prices(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    atrs: Sequence[float],
    idx: int,
    side: int,
    triad: Tuple[int, int, int] = (10, 20, 35),
) -> Dict[str, Any]:
    """严格基于第 idx 根已收盘数据，反解第 idx+1 根维持良性发展的临界收盘价 (D-71 §0.4).

    全部公式均为严格代数恒等反解，零未来函数：
    1. 保快线 SMA 斜率顺势线: P_keep_sma_f = C[idx + 1 - f]
    2. 保快线去退窗 EMA 斜率顺势线: P_keep_ema_f = MA_f[idx]
    3. 保快线斜率正加速线: P_accel_f = C[idx] + (C[idx + 1 - f] - C[idx - f])
    4. 保快-中双线继续扩口线: P_expand_fm = (m * C[idx + 1 - f] - f * C[idx + 1 - m]) / (m - f)
    5. 保快-慢双线继续扩口线: P_expand_fs = (s * C[idx + 1 - f] - f * C[idx + 1 - s]) / (s - f)
    6. 保底层慢线 SMA 斜率不翻向: P_keep_sma_s = C[idx + 1 - s]
    """
    f, m, s = triad
    if idx < s or side == 0:
        return {}
    c_now = float(closes[idx])
    atr_now = max(float(atrs[idx]), 1e-9)

    c_drop_f = float(closes[idx + 1 - f])
    c_prev_drop_f = float(closes[idx - f])
    c_drop_m = float(closes[idx + 1 - m])
    c_drop_s = float(closes[idx + 1 - s])

    p_keep_sma_f = c_drop_f
    p_keep_ema_f = float(smas[f][idx])
    p_accel_f = c_now + (c_drop_f - c_prev_drop_f)
    p_expand_fm = (m * c_drop_f - f * c_drop_m) / float(m - f)
    p_expand_fs = (s * c_drop_f - f * c_drop_s) / float(s - f)
    p_keep_sma_s = c_drop_s

    # 去退窗与 SMA 双保险：多头取 max(c_drop_f, MA_f)，空头取 min(c_drop_f, MA_f)
    if side > 0:
        p_keep_f_strict = max(p_keep_sma_f, p_keep_ema_f)
    else:
        p_keep_f_strict = min(p_keep_sma_f, p_keep_ema_f)

    cushion_keep_f_atr = side * (c_now - p_keep_f_strict) / atr_now
    cushion_accel_f_atr = side * (c_now - p_accel_f) / atr_now
    cushion_expand_fm_atr = side * (c_now - p_expand_fm) / atr_now
    cushion_expand_fs_atr = side * (c_now - p_expand_fs) / atr_now
    cushion_keep_s_atr = side * (c_now - p_keep_sma_s) / atr_now

    op = ">" if side > 0 else "<"
    return {
        "triad": f"{f}-{m}-{s}",
        "side": "LONG" if side > 0 else "SHORT",
        "close_now": round(c_now, 4),
        "atr_now": round(atr_now, 4),
        "inequality_op": op,
        "P_keep_sma_f": round(p_keep_sma_f, 4),
        "P_keep_ema_f": round(p_keep_ema_f, 4),
        "P_keep_f_strict": round(p_keep_f_strict, 4),
        "P_accel_f": round(p_accel_f, 4),
        "P_expand_fm": round(p_expand_fm, 4),
        "P_expand_fs": round(p_expand_fs, 4),
        "P_keep_sma_s": round(p_keep_sma_s, 4),
        "cushion_keep_f_atr": round(cushion_keep_f_atr, 2),
        "cushion_accel_f_atr": round(cushion_accel_f_atr, 2),
        "cushion_expand_fm_atr": round(cushion_expand_fm_atr, 2),
        "cushion_expand_fs_atr": round(cushion_expand_fs_atr, 2),
        "cushion_keep_s_atr": round(cushion_keep_s_atr, 2),
    }


def evaluate_triad_at(
    closes: Sequence[float],
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    idx: int,
    triad: Tuple[int, int, int],
) -> Dict[str, Any]:
    """零魔法数字三线走廊算子 T(f, m, s) 在第 idx 根 K 线的状态判定."""
    f, m, s = triad
    if idx < max(s + 20, 80):
        return {"triad": f"{f}-{m}-{s}", "side": 0, "stage": "INSUFFICIENT_DATA"}

    ma_f = smas[f]
    ma_m = smas[m]
    ma_s = smas[s]
    ema_s = emas[s]
    ma_3 = smas[3]
    ma_5 = smas[5]

    if math.isnan(ma_s[idx - 15]) or math.isnan(ema_s[idx - 15]):
        return {"triad": f"{f}-{m}-{s}", "side": 0, "stage": "INSUFFICIENT_DATA"}

    # 判定慢线载体方向 side (要求 SMA_s 与去退窗 EMA_s 同向)
    dma_s_now = ma_s[idx] - ma_s[idx - 1]
    dema_s_now = ema_s[idx] - ema_s[idx - 1]
    dma_f_now = ma_f[idx] - ma_f[idx - 1]
    dma_m_now = ma_m[idx] - ma_m[idx - 1]
    dma_3_now = ma_3[idx] - ma_3[idx - 1]
    dma_5_now = ma_5[idx] - ma_5[idx - 1]

    side = 0
    if dma_s_now > 0 and dema_s_now > 0 and ma_f[idx] > ma_s[idx]:
        side = 1
    elif dma_s_now < 0 and dema_s_now < 0 and ma_f[idx] < ma_s[idx]:
        side = -1
    else:
        return {"triad": f"{f}-{m}-{s}", "side": 0, "stage": "NO_CARRIER"}

    # 检查过去 5 根慢线载体零受损 (side * dMA_s > 0, side * dEMA_s > 0, side * (MA_f - MA_s) > 0)
    carrier_unbroken_5 = all(
        side * (ma_s[k] - ma_s[k - 1]) > 0
        and side * (ema_s[k] - ema_s[k - 1]) > 0
        and side * (ma_f[k] - ma_s[k]) > 0
        for k in range(idx - 4, idx + 1)
    )
    if not carrier_unbroken_5:
        return {"triad": f"{f}-{m}-{s}", "side": side, "stage": "CARRIER_WAVERING"}

    # 检查过去 12 根内是否发生过快线回调 (side * dMA_f <= 0) 或进入 MA_m ~ MA_s 减震走廊 (side * (MA_f - MA_m) <= 0)
    had_pb_5 = any(
        side * (ma_f[k] - ma_f[k - 1]) <= 0 or side * (ma_f[k] - ma_m[k]) <= 0
        for k in range(idx - 5, idx)
    )
    had_corridor_12 = any(
        side * (ma_f[k] - ma_m[k]) <= 0 and side * (ma_f[k] - ma_s[k]) > 0
        for k in range(idx - 12, idx)
    )
    in_corridor_now = side * (ma_f[idx] - ma_m[idx]) <= 0 and side * (ma_f[idx] - ma_s[idx]) > 0
    f_pulling_back_now = side * dma_f_now <= 0

    gap_fm_now = side * (ma_f[idx] - ma_m[idx])
    gap_fm_prev = side * (ma_f[idx - 1] - ma_m[idx - 1])
    gap_ms_now = side * (ma_m[idx] - ma_s[idx])
    gap_fs_now = side * (ma_f[idx] - ma_s[idx])
    gap_fs_prev = side * (ma_f[idx - 1] - ma_s[idx - 1])

    # 检查二次展开力度衰退 (Stage 4_Decay):
    # 当前快线距离前一次回调后已经展开，但最近 3 根快线推进速度 < 过去 18 根内前一波 3 根推进峰值，且中/慢线开口减速
    curr_exp_3 = side * (ma_f[idx] - ma_f[idx - 3])
    prev_exp_peak = max(
        side * (ma_f[k] - ma_f[k - 3]) for k in range(idx - 18, idx - 3)
    )

    # 阶段分类（纯序关系，零魔法数字）
    if f_pulling_back_now or in_corridor_now:
        # 若在走廊内快线已经率先拐头 (side * dMA_f > 0) 且 MA3/MA5 顺势 + 收盘站上 MA_m -> Stage 3-① (走廊内拐头买点①)
        if (
            in_corridor_now
            and side * dma_f_now > 0
            and side * dma_3_now > 0
            and side * dma_5_now > 0
            and side * (closes[idx] - ma_m[idx]) > 0
        ):
            stage = "Stage3_Buy1_CorridorTurn"
        else:
            stage = "Stage2_CorridorPullback"
    else:
        # 当前 MA_f 在 MA_m 顺势侧且 dMA_f > 0
        all_5_slopes_aligned = (
            side * dma_3_now > 0
            and side * dma_5_now > 0
            and side * dma_f_now > 0
            and side * dma_m_now > 0
            and side * dma_s_now > 0
        )
        # 买点②：刚从走廊重穿 MA_m 或刚从快线回调恢复（过去 8 根内有过回调/走廊，且当前 5 线同向扩口）
        if all_5_slopes_aligned and (had_pb_5 or had_corridor_12) and gap_fm_now > gap_fm_prev:
            if curr_exp_3 < prev_exp_peak and (gap_fs_now <= gap_fs_prev):
                stage = "Stage4_SecondExpDecay"
            else:
                stage = "Stage3_Buy2_ReCrossResume"
        elif all_5_slopes_aligned and gap_fs_now > gap_fs_prev and gap_ms_now > 0:
            stage = "Stage1_ImpulseExpand"
        elif side * dma_f_now > 0 and side * dma_m_now > 0 and gap_ms_now > 0:
            if curr_exp_3 < prev_exp_peak and gap_fm_now < gap_fm_prev:
                stage = "Stage4_SecondExpDecay"
            else:
                stage = "Stage4_CruiseOrbit"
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


def analyze_bar_series(bars: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """对单个 (品种, 周期) 的 K 线序列做完整的零魔法数字均线动态关系诊断."""
    n = len(bars)
    if n < 150:
        return {"status": "INSUFFICIENT_BARS", "n_bars": n}

    closes = [float(b["close"]) for b in bars]
    smas = {p: _compute_sma(closes, p) for p in MA_PERIODS}
    emas = {p: _compute_ema(closes, p) for p in MA_PERIODS}
    atrs = _compute_atr(bars, 14)
    idx = n - 1
    last_bar = bars[idx]
    raw_src = last_bar.get("source_time") or last_bar.get("datetime")
    if isinstance(raw_src, str) and raw_src.strip() and not raw_src.strip().isdigit():
        last_time = raw_src.strip().replace("T", " ")[:16]
    elif isinstance(last_bar.get("time"), int):
        last_time = datetime.fromtimestamp(int(last_bar["time"]), timezone.utc).strftime("%Y-%m-%d %H:%M")
    else:
        last_time = str(last_bar.get("time") or "")

    # 1. 计算评估四个三线走廊算子 T(f, m, s)
    triad_states: List[Dict[str, Any]] = []
    for triad in TRIADS:
        st = evaluate_triad_at(closes, smas, emas, idx, triad)
        triad_states.append(st)

    # 2. 判定底层载体方向与穿透深度 N*(t) in {0, 10, 20, 35, 60, 120}
    # 以最慢有效载体 (60 或 35) 定主方向
    macro_side = 0
    for anchor_p in (60, 35, 20):
        dma_p = smas[anchor_p][idx] - smas[anchor_p][idx - 1]
        dema_p = emas[anchor_p][idx] - emas[anchor_p][idx - 1]
        if dma_p > 0 and dema_p > 0:
            macro_side = 1
            break
        if dma_p < 0 and dema_p < 0:
            macro_side = -1
            break

    # 计算穿透深度 N*(t)：在 macro_side 下，被回调穿透（斜率翻反或跌破下一级载体）的最大周期
    penetration_depth = 0
    if macro_side != 0:
        for p in CARRIER_LADDER:
            dma_p = smas[p][idx] - smas[p][idx - 1]
            dema_p = emas[p][idx] - emas[p][idx - 1]
            if macro_side * dma_p <= 0 or macro_side * dema_p <= 0:
                penetration_depth = p

    # 3. 归类两大母体与主导阶段
    # 优先挑出处于 Stage3 (买点①/②) 或 Stage2 (走廊蓄势) 或 Stage1 (起爆拉开) 的核心尺度档位
    active_triad_info: Optional[Dict[str, Any]] = None
    priority_order = (
        "Stage3_Buy1_CorridorTurn",
        "Stage3_Buy2_ReCrossResume",
        "Stage2_CorridorPullback",
        "Stage1_ImpulseExpand",
        "Stage4_CruiseOrbit",
        "Stage4_SecondExpDecay",
        "Stage2_MidPause",
    )
    for target_stage in priority_order:
        for st in triad_states:
            if st.get("stage") == target_stage:
                active_triad_info = st
                break
        if active_triad_info is not None:
            break

    if active_triad_info is None:
        active_triad_info = {
            "triad": "10-20-35",
            "f": 10,
            "m": 20,
            "s": 35,
            "side": macro_side,
            "stage": "Chop_NoCarrier",
        }

    act_side = int(active_triad_info.get("side") or macro_side)
    act_stage = str(active_triad_info.get("stage") or "Chop_NoCarrier")
    act_triad_tuple = (
        int(active_triad_info.get("f", 10)),
        int(active_triad_info.get("m", 20)),
        int(active_triad_info.get("s", 35)),
    )

    # 判断是否属于母体二 (Type2_Fans 彩虹多线发散 或 Type2_Orbit 平行轨道)
    # 若 (10,20,35) 与 (20,35,60) 均同向顺排且全部斜率顺势：
    all_carriers_aligned = (
        act_side != 0
        and all(
            act_side * (smas[p][idx] - smas[p][idx - 1]) > 0
            and act_side * (emas[p][idx] - emas[p][idx - 1]) > 0
            for p in (10, 20, 35, 60)
        )
        and act_side * (smas[10][idx] - smas[20][idx]) > 0
        and act_side * (smas[20][idx] - smas[35][idx]) > 0
        and act_side * (smas[35][idx] - smas[60][idx]) > 0
    )

    if all_carriers_aligned:
        gap_10_60_now = act_side * (smas[10][idx] - smas[60][idx])
        gap_10_60_prev = act_side * (smas[10][idx - 1] - smas[60][idx - 1])
        if act_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"):
            archetype = "Type2_InFans_STrend_Resume"
            morphology = "Fans+S-Trend合流"
        elif gap_10_60_now > gap_10_60_prev:
            archetype = "Type2_Fans"
            morphology = "Fans(彩虹发散)"
        else:
            archetype = "Type2_Orbit"
            morphology = "Orbit(平行轨道)"
    elif act_stage in (
        "Stage3_Buy1_CorridorTurn",
        "Stage3_Buy2_ReCrossResume",
        "Stage2_CorridorPullback",
        "Stage1_ImpulseExpand",
    ):
        archetype = "Type1_STrend_Corridor"
        morphology = f"S-Corridor({active_triad_info['triad']})"
    elif act_stage in ("Stage4_CruiseOrbit", "Stage4_SecondExpDecay"):
        archetype = "Type2_Orbit"
        morphology = f"Orbit({active_triad_info['triad']})"
    else:
        archetype = "Chop_Transition"
        morphology = "Chop(震荡/转换)"

    # 4. 计算"走一步看一步"下一根 K 线良性维持临界收盘价
    next_bar_proj = (
        project_next_bar_critical_prices(
            closes=closes,
            smas=smas,
            atrs=atrs,
            idx=idx,
            side=act_side,
            triad=act_triad_tuple,
        )
        if act_side != 0
        else {}
    )

    return {
        "status": "OK",
        "last_time": last_time,
        "close": round(closes[idx], 4),
        "atr": round(atrs[idx], 4),
        "side": "LONG" if act_side > 0 else ("SHORT" if act_side < 0 else "FLAT"),
        "side_int": act_side,
        "archetype": archetype,
        "morphology": morphology,
        "active_triad": active_triad_info["triad"],
        "stage": act_stage,
        "penetration_depth_N_star": penetration_depth,
        "triad_details": [
            {
                "triad": t["triad"],
                "side": "LONG" if t.get("side", 0) > 0 else ("SHORT" if t.get("side", 0) < 0 else "FLAT"),
                "stage": t.get("stage", ""),
            }
            for t in triad_states
        ],
        "next_bar_projection": next_bar_proj,
    }


def route_symbol_strategy_pool(tf_map: Dict[str, Dict[str, Any]]) -> Dict[str, Any]:
    """基于 9 个周期的状态向量，生成自上而下 (Top-Down) 的动态策略池路由指令 (D-71 §0.4)."""
    # 1. 选定宏观定调周期（优先 1d，其次 240m / 120m）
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

    if macro_side == 0:
        return {
            "macro_anchor_tf": macro_tf,
            "macro_direction": "FLAT",
            "macro_state": f"{macro_morph} / {macro_stage}",
            "permission": "PAUSE_TREND_POOL (休眠等待大级别载体成型)",
            "recommended_execution_tfs": [],
            "action_summary": "大级别 (1d/240m/120m) 均无单向未损慢线载体，趋势策略池挂起，严禁高频试错。",
        }

    # 2. 扫描中观 (240m/120m/60m/30m) 与微观 (15m/10m/5m) 的同向/反向共振形态
    aligned_exec_routes: List[str] = []
    counter_warnings: List[str] = []

    for sub_tf in ("240m", "120m", "60m", "30m", "15m", "10m", "5m"):
        if sub_tf == macro_tf:
            continue
        sub = tf_map.get(sub_tf, {})
        sub_side = int(sub.get("side_int", 0))
        sub_stage = str(sub.get("stage", ""))
        sub_morph = str(sub.get("morphology", ""))
        sub_triad = str(sub.get("active_triad", ""))

        if sub_side == macro_side:
            if sub_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"):
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph} {sub_stage}]: 触发顺大势 S-Trend 三阶段合流买点，启用 S-Trend 主仓入场"
                )
            elif "Fans" in sub_morph or sub_stage == "Stage1_ImpulseExpand":
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph}]: 顺大势扇形拉开，启用 Fans 微停顿 (B3B) 或下钻一级周期找 S-Trend 切入"
                )
            elif "Orbit" in sub_morph or sub_stage == "Stage4_CruiseOrbit":
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph}]: 顺大势平行轨道巡航，启用轨道回踩出入场策略 (M-Chan)"
                )
            elif sub_stage == "Stage2_CorridorPullback":
                aligned_exec_routes.append(
                    f"{sub_tf}[{sub_morph} Stage2 减震蓄势]: 慢线载体零受损，盯紧走廊内快线拐头或下一级周期翻向买点"
                )
        elif sub_side == -macro_side:
            if sub_stage == "Stage4_SecondExpDecay":
                counter_warnings.append(
                    f"{sub_tf}[逆大势反弹/回调出现二次展开衰退 Stage4_Decay]: 逆势动能衰竭，准备顺 {macro_tf} ({macro_side_str}) 试探先锋仓"
                )
            else:
                counter_warnings.append(
                    f"{sub_tf}[逆大势 {sub_morph} {sub_stage}]: 小周期正处逆势走廊/轨道，主周期顺势单暂缓摸顶抄底，若做短线严禁死拿"
                )

    # 3. 结合大周期所处阶段给出总路由指令
    if macro_stage in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume", "Stage1_ImpulseExpand"):
        permission = f"ACTIVE_FULL ({macro_side_str} 主升/主跌共振段 · 全功率顺势策略池)"
    elif macro_stage == "Stage2_CorridorPullback":
        permission = f"WAIT_TURN_OR_DECAY ({macro_side_str} 大周期二阶段走廊回调蓄势 · 等小周期逆势轨道衰退后切入)"
    elif macro_stage == "Stage4_SecondExpDecay":
        permission = f"TIGHTEN_EXIT_NO_CHASE ({macro_side_str} 大周期四阶段二次展开衰退 · 收紧离场/禁止追高杀跌)"
    else:
        permission = f"SELECTIVE_ALIGN ({macro_side_str} 大周期轨道巡航 · 仅做小周期同向 Stage3/轨道回踩)"

    summary_parts: List[str] = []
    if aligned_exec_routes:
        summary_parts.append("顺势执行点: " + "；".join(aligned_exec_routes[:3]))
    if counter_warnings:
        summary_parts.append("跨周期风控: " + "；".join(counter_warnings[:2]))
    if not summary_parts:
        summary_parts.append("等待子周期出现同向 S-Trend 走廊拐头或轨道回踩。")

    return {
        "macro_anchor_tf": macro_tf,
        "macro_direction": macro_side_str,
        "macro_state": f"{macro_morph}[{macro_triad}] / {macro_stage}",
        "permission": permission,
        "aligned_routes": aligned_exec_routes,
        "counter_warnings": counter_warnings,
        "action_summary": " | ".join(summary_parts),
    }


def scan_all_symbols(
    symbols: Optional[Sequence[Union[str, Dict[str, Any]]]] = None,
    timeframes: Sequence[str] = TIMEFRAMES,
) -> Dict[str, Any]:
    """扫描全部品种 × 9 周期并生成完整矩阵与路由表."""
    if symbols is None:
        cfg_path = HERE / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        raw_symbols = list(cfg.get("symbols", []))
    else:
        raw_symbols = list(symbols)

    symbol_entries: List[Tuple[str, Optional[str]]] = []
    for item in raw_symbols:
        if isinstance(item, dict):
            symbol_entries.append((str(item["symbol"]), item.get("contract_id")))
        else:
            symbol_entries.append((str(item), None))

    matrix: Dict[str, Dict[str, Any]] = {}
    routes: Dict[str, Dict[str, Any]] = {}
    sym_names: List[str] = []

    for sym, cid in symbol_entries:
        sym_names.append(sym)
        sym_tfs: Dict[str, Any] = {}
        for tf in timeframes:
            bars = load_bars(sym, tf, contract_id=cid)
            if not bars:
                sym_tfs[tf] = {"status": "NO_DATA"}
                continue
            sym_tfs[tf] = analyze_bar_series(bars)
        matrix[sym] = sym_tfs
        routes[sym] = route_symbol_strategy_pool(sym_tfs)

    return {
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "timeframes": list(timeframes),
        "triads": ["5-10-20", "10-20-35", "20-35-60", "35-60-120"],
        "symbols": sym_names,
        "routes": routes,
        "matrix": matrix,
    }


def _short_cell(cell: Dict[str, Any]) -> str:
    if cell.get("status") != "OK":
        return "—"
    side_icon = "🟢多" if cell["side"] == "LONG" else ("🔴空" if cell["side"] == "SHORT" else "⚪平")
    stage_short_map = {
        "Stage1_ImpulseExpand": "S1拉开",
        "Stage2_CorridorPullback": "S2走廊蓄势",
        "Stage2_MidPause": "S2微停",
        "Stage3_Buy1_CorridorTurn": "★S3买①拐头",
        "Stage3_Buy2_ReCrossResume": "★★S3买②合流",
        "Stage4_CruiseOrbit": "S4轨道巡航",
        "Stage4_SecondExpDecay": "⚠S4二次衰退",
        "Chop_NoCarrier": "震荡",
    }
    st_s = stage_short_map.get(cell["stage"], cell["stage"])
    morph = cell["morphology"].split("(")[0]
    triad = cell["active_triad"]
    return f"{side_icon} `{morph}`({triad}) {st_s}"


def render_markdown_dashboard(payload: Dict[str, Any]) -> str:
    """将全周期动态均线状态矩阵与策略池路由渲染为 Markdown 看板."""
    lines: List[str] = []
    lines.append("# 全周期动态均线状态矩阵与动态策略池路由看板（D-71 零魔法数字版）")
    lines.append("")
    lines.append(
        f"- **生成时间**：`{payload['generated_at']}` | **覆盖尺度阶梯**：`{(5,10,20), (10,20,35), (20,35,60), (35,60,120)}` | **底层去退窗校验**：`SMA + EMA` 双重慢线零受损"
    )
    lines.append(
        "- **两大行情母体**：① **母体一 (`S-Corridor`)**：先拉开(`S1`) → 收敛进 `MA_m~MA_s` 减震走廊且慢线零受损(`S2`) → 快线拐头(`★S3买①`) / 重穿中线五线合流(`★★S3买②`)；② **母体二 (`Fans / Orbit`)**：在已成型的彩虹发散或平行轨道中找本级或下钻 1 级的次级 `S-Trend` / 轨道回踩切入。"
    )
    lines.append("")

    # 表 1：15 品种 × 9 周期 全景状态矩阵
    tfs = payload["timeframes"]
    lines.append("## 一、15 品种 × 9 周期同构状态矩阵")
    lines.append("")
    header = "| 品种 | " + " | ".join(tfs) + " |"
    sep = "|---|" + "|".join(["---"] * len(tfs)) + "|"
    lines.append(header)
    lines.append(sep)
    for sym in payload["symbols"]:
        sym_tfs = payload["matrix"].get(sym, {})
        row_cells = [_short_cell(sym_tfs.get(tf, {})) for tf in tfs]
        lines.append(f"| **`{sym}`** | " + " | ".join(row_cells) + " |")
    lines.append("")

    # 表 2：自上而下 (Top-Down) 动态策略池路由指令表
    lines.append("## 二、自上而下 (Top-Down) 动态策略池路由指令")
    lines.append("")
    lines.append("| 品种 | 宏观定调周期与状态 | 策略池总权限 | 跨周期协同执行与风控指令 |")
    lines.append("|---|---|---|---|")
    for sym in payload["symbols"]:
        rt = payload["routes"].get(sym, {})
        anchor = f"`{rt.get('macro_anchor_tf', '-')}` {rt.get('macro_direction', '')} (`{rt.get('macro_state', '')}`)"
        perm = f"`{rt.get('permission', '')}`"
        act = str(rt.get("action_summary", "")).replace(" | ", "<br>").replace("|", "｜")
        lines.append(f"| **`{sym}`** | {anchor} | {perm} | {act} |")
    lines.append("")

    # 表 3："走一步看一步"——下一根 K 线良性维持临界收盘价预判表 (展示各品种 1d / 240m / 60m / 15m 当前活跃周期)
    lines.append("## 三、“走一步看一步”——下一根 K 线良性维持临界收盘价反解预判表（严格因果，零未来函数）")
    lines.append("")
    lines.append(
        "> 记号说明：在当前第 $t$ 根已收盘 K 线后，下一根 $t+1$ 根收盘价 $C_{t+1}$ 满足表中不等式（多头 `>`、空头 `<`），即可维持对应均线斜率顺势（$P_{\\text{keep}}$）、斜率加速（$P_{\\text{accel}}$）、双线扩口（$P_{\\text{expand}}$）与底层慢线不翻向（$P_{\\text{carrier}}$）。括号内为当前收盘价距临界线的 `ATR` 安全垫倍数（正值越大越安全，负值代表下一根需顺势推进才能维持）。"
    )
    lines.append("")
    lines.append(
        "| 品种 | 周期 | 最新收盘时间 | 方向 & 形态阶段 | 活跃三线 `(f-m-s)` | 当前收盘 (`ATR`) | 保快线斜率 $P_{\\text{keep}}^{(f)}$ (`安全垫`) | 保快线加速 $P_{\\text{accel}}^{(f)}$ | 保快中扩口 $P_{\\text{expand}}^{(f,m)}$ | 保快慢扩口 $P_{\\text{expand}}^{(f,s)}$ (`安全垫`) | 保慢线底线 $P_{\\text{carrier}}^{(s)}$ (`安全垫`) |"
    )
    lines.append("|---|---|---|---|---|---:|---:|---:|---:|---:|---:|")

    focus_tfs = ("1d", "240m", "60m", "15m")
    for sym in payload["symbols"]:
        sym_tfs = payload["matrix"].get(sym, {})
        for tf in focus_tfs:
            cell = sym_tfs.get(tf, {})
            if cell.get("status") != "OK" or cell.get("side_int", 0) == 0:
                continue
            proj = cell.get("next_bar_projection") or {}
            if not proj:
                continue
            op = proj["inequality_op"]
            side_icon = "🟢多" if cell["side"] == "LONG" else "🔴空"
            lines.append(
                f"| **`{sym}`** | `{tf}` | `{cell['last_time']}` | {side_icon} `{cell['stage']}` | `{proj['triad']}` | "
                f"`{proj['close_now']}` (`{proj['atr_now']}`) | "
                f"`{op} {proj['P_keep_f_strict']}` (`{proj['cushion_keep_f_atr']:+.2f} ATR`) | "
                f"`{op} {proj['P_accel_f']}` | "
                f"`{op} {proj['P_expand_fm']}` | "
                f"`{op} {proj['P_expand_fs']}` (`{proj['cushion_expand_fs_atr']:+.2f} ATR`) | "
                f"`{op} {proj['P_keep_sma_s']}` (`{proj['cushion_keep_s_atr']:+.2f} ATR`) |"
            )

    lines.append("")
    return "\n".join(lines)


def main() -> None:
    payload = scan_all_symbols()
    state_dir = ROOT / "live_monitor" / "state"
    state_dir.mkdir(parents=True, exist_ok=True)

    json_path = state_dir / "ma_dynamic_state_matrix.json"
    md_path = state_dir / "全周期动态均线状态与策略池路由看板.md"

    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown_dashboard(payload), encoding="utf-8")

    # 汇总统计
    s3_hits: List[str] = []
    for sym in payload["symbols"]:
        for tf in payload["timeframes"]:
            c = payload["matrix"][sym].get(tf, {})
            if c.get("stage") in ("Stage3_Buy1_CorridorTurn", "Stage3_Buy2_ReCrossResume"):
                s3_hits.append(f"{sym}.{tf}({c['side']} {c['active_triad']} {c['stage']})")

    print(f"[MA Dynamic State Scanner] Wrote JSON -> {json_path}")
    print(f"[MA Dynamic State Scanner] Wrote Markdown -> {md_path}")
    print(f"[MA Dynamic State Scanner] Current Stage 3 Buy①/② hits across 15x9 grid ({len(s3_hits)}):")
    for h in s3_hits:
        print(f"  - {h}")


if __name__ == "__main__":
    main()
