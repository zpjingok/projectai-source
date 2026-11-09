"""Multi-Timeframe Fractal Penetration Signal Detector for /live_monitor/.

Based on the validated findings from e08 Run 21 & Run 22:
- Macro timeframe (e.g. 60m, 120m, 1d) governs the trend and S pullback defense zone (MA5/10/20).
- Micro timeframe (e.g. 15m, 3m, 30m) captures the intra-bar rejection/turning point without waiting
  for macro bar close.
- Generates an exact micro-structural stop loss (extreme spike ± 1 tick), shrinking risk by 50-70%
  and boosting payoff ratios to 3.5:1+.
"""
from __future__ import annotations

import hashlib
import json
import math
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
if str(PROJECT_ROOT / "live_monitor") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "live_monitor"))

from signal_detector import (
    MA_COLORS,
    MA_PERIODS,
    PERIOD_LABELS,
    epoch_shanghai_wall_clock,
    normalize_completed_bars,
)

TF_SECONDS = {
    "1m": 60, "3m": 180, "5m": 300, "10m": 600, "15m": 900, "30m": 1800,
    "60m": 3600, "120m": 7200, "240m": 14400, "1d": 86400,
}

# Top 5 robust multi-timeframe pairs validated by Run 32 (fair window & bug-free):
# Strictly avoids 1m/3m micro-friction traps (avg_pnl < 2.0 pts) and 1d long-side drawdown.
FRACTAL_TOP5_PAIRS = [
    {"macro": "60m",  "micro": "10m", "role": "👑 日内主力", "tag": "main_swing_60_10", "ratio": "6:1"},
    {"macro": "60m",  "micro": "15m", "role": "🎯 日内波段", "tag": "swing_60_15", "ratio": "4:1"},
    {"macro": "30m",  "micro": "5m",  "role": "⚡ 敏捷狙击", "tag": "agile_30_5", "ratio": "6:1"},
    {"macro": "120m", "micro": "10m", "role": "🏹 深度穿透", "tag": "deep_penetration_120_10", "ratio": "12:1"},
    {"macro": "120m", "micro": "30m", "role": "🌊 隔夜波段", "tag": "overnight_swing_120_30", "ratio": "4:1"},
]


RESONANCE_LOOKBACK = 6
RESONANCE_SYNC = 3


def true_local_bend(
    series: list[float | None], i: int, direction: int, lookback: int = 8
) -> tuple[int, float] | None:
    """严格遵循 run43 与 research-ui/aesthetic/features.py 的 local_bend 定义：
    1. 窗口内必须存在前期顺势速度 pace > 0；
    2. 存在回落/走平谷底 trough < pace；
    3. 当前斜率已从谷底回升 (slopes[-1] > trough) 且方向为正 (slopes[-1] > 0)；
    4. 返回 (谷底距今根数 ago, 回调深度 depth = 1 - trough / pace)。
    """
    if i < lookback + 1:
        return None
    slopes: list[float] = []
    for j in range(i - lookback, i + 1):
        a, b = series[j], series[j - 1]
        if a is None or b is None:
            return None
        slopes.append(direction * (a - b))
    past = slopes[:-1]
    k = min(range(len(past)), key=lambda t: past[t])
    trough = past[k]
    pace = max(slopes[: k + 1])
    if slopes[-1] <= trough or slopes[-1] <= 0 or pace <= 0 or trough >= pace:
        return None
    ago = lookback - k
    depth = max(0.0, min(2.0, 1.0 - trough / pace))
    return ago, depth


def check_true_turn_sync(
    M_micro: dict[int, list[float | None]], idx_m: int, side: int, min_depth: float = 0.25
) -> bool:
    """检查 MA3, MA5, MA10, MA20 是否在 RESONANCE_SYNC (3根) 窗口内发生真实的谷底共振翘头 (run43 标准)。"""
    bends: dict[int, tuple[int, float]] = {}
    for p in (3, 5, 10, 20):
        b = true_local_bend(M_micro[p], idx_m, side, lookback=RESONANCE_LOOKBACK)
        if b is not None and b[1] >= min_depth:
            bends[p] = b
    if len(bends) < 2:
        return False
    agos = [v[0] for v in bends.values()]
    for idx_a in range(len(agos)):
        synced = sum(1 for idx_b in range(len(agos)) if abs(agos[idx_a] - agos[idx_b]) <= RESONANCE_SYNC)
        if synced >= 2:
            m3_now, m3_prev = M_micro[3][idx_m], M_micro[3][idx_m - 1]
            m5_now, m5_prev = M_micro[5][idx_m], M_micro[5][idx_m - 1]
            if m3_now is not None and m3_prev is not None and m5_now is not None and m5_prev is not None:
                if side * (m3_now - m3_prev) > 0 and side * (m5_now - m5_prev) >= 0:
                    return True
    return False


def find_last_closed_macro_idx(
    macro_times: list[int],
    t_micro: int,
    macro_tf: str,
) -> int:
    """Find the index of the latest macro bar that was strictly CLOSED at or before t_micro.

    Guarantees ZERO lookahead bias (addressing Run 32 Bug 2):
    In Tianqin data, bar `time` is the START time of the bar.
    If macro bar i is followed by bar i+1, bar i completed when bar i+1 started (macro_times[i+1]).
    Therefore, bar i is completed if and only if macro_times[i+1] <= t_micro.
    For the very last bar (index n-1), it completed if macro_times[-1] + duration <= t_micro.
    """
    n = len(macro_times)
    if n == 0:
        return -1
    macro_dur = TF_SECONDS.get(macro_tf, 3600)

    idx = -1
    for i in range(n - 1):
        if macro_times[i + 1] <= t_micro:
            idx = i
        else:
            break

    if idx == n - 2:
        if macro_times[-1] + macro_dur <= t_micro:
            idx = n - 1
    elif idx == -1 and n > 0:
        if macro_times[0] + macro_dur <= t_micro:
            idx = 0

    return idx


def compute_sma(values: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) < period:
        return out
    s = sum(values[:period])
    out[period - 1] = s / period
    for i in range(period, len(values)):
        s += values[i] - values[i - period]
        out[i] = s / period
    return out


def compute_atr14(bars: list[dict[str, Any]]) -> list[float | None]:
    out: list[float | None] = [None] * len(bars)
    if len(bars) < 14:
        return out
    trs: list[float] = []
    for i, b in enumerate(bars):
        h, l = float(b["high"]), float(b["low"])
        if i == 0:
            trs.append(h - l)
        else:
            prev_c = float(bars[i - 1]["close"])
            trs.append(max(h - l, abs(h - prev_c), abs(l - prev_c)))
    s = sum(trs[:14])
    out[13] = s / 14.0
    for i in range(14, len(bars)):
        s = s - trs[i - 14] + trs[i]
        out[i] = s / 14.0
    return out


def evaluate_fractal_penetration(
    macro_bars: list[dict[str, Any]],
    micro_bars: list[dict[str, Any]],
    *,
    symbol: str,
    contract_id: str,
    name: str,
    macro_tf: str,
    micro_tf: str,
    pair_role: str = "👑 日内主力",
    pair_tag: str = "main_swing",
    eval_micro_idx: int | None = None,
) -> list[dict[str, Any]]:
    """Evaluate whether the micro bar triggers a multi-timeframe fractal penetration signal."""
    if not macro_bars or not micro_bars or len(macro_bars) < 60 or len(micro_bars) < 60:
        return []

    target_m_idx = len(micro_bars) - 1 if eval_micro_idx is None else eval_micro_idx
    if target_m_idx < 10 or target_m_idx >= len(micro_bars):
        return []

    # 1. Micro series values
    closes_m = [float(b["close"]) for b in micro_bars]
    opens_m = [float(b["open"]) for b in micro_bars]
    highs_m = [float(b["high"]) for b in micro_bars]
    lows_m = [float(b["low"]) for b in micro_bars]
    times_m = [int(b["time"]) for b in micro_bars]

    atr_m_list = compute_atr14(micro_bars)
    at_m = atr_m_list[target_m_idx]
    if at_m is None or at_m <= 0:
        return []

    m3_m_list = compute_sma(closes_m, 3)
    m5_m_list = compute_sma(closes_m, 5)
    m10_m_list = compute_sma(closes_m, 10)
    m20_m_list = compute_sma(closes_m, 20)
    m35_m_list = compute_sma(closes_m, 35)
    m60_m_list = compute_sma(closes_m, 60)

    m3_m, m5_m = m3_m_list[target_m_idx], m5_m_list[target_m_idx]
    m10_m = m10_m_list[target_m_idx]
    m20_m = m20_m_list[target_m_idx]
    prev_m3_m = m3_m_list[target_m_idx - 1] if target_m_idx > 0 else m3_m
    if m3_m is None or m5_m is None or prev_m3_m is None:
        return []

    # 2. Find the macro bar strictly CLOSED at or before t_micro (Zero Look-ahead Bias)
    t_micro = times_m[target_m_idx]
    macro_times = [int(b["time"]) for b in macro_bars]
    idx_M = find_last_closed_macro_idx(macro_times, t_micro, macro_tf)

    if idx_M < 30:
        return []

    closes_M = [float(b["close"]) for b in macro_bars]
    atr_M_list = compute_atr14(macro_bars)
    at_M = atr_M_list[idx_M]
    if at_M is None or at_M <= 0:
        return []

    m5_M_list = compute_sma(closes_M, 5)
    m10_M_list = compute_sma(closes_M, 10)
    m20_M_list = compute_sma(closes_M, 20)
    m35_M_list = compute_sma(closes_M, 35)
    m60_M_list = compute_sma(closes_M, 60)

    m5_M = m5_M_list[idx_M]
    m10_M = m10_M_list[idx_M]
    m20_M = m20_M_list[idx_M]
    m35_M = m35_M_list[idx_M]
    m60_M = m60_M_list[idx_M]
    m35_M_prev = m35_M_list[idx_M - 3] if idx_M >= 3 else m35_M
    m20_M_prev = m20_M_list[idx_M - 3] if idx_M >= 3 else m20_M

    if any(x is None for x in (m5_M, m10_M, m20_M, m35_M, m60_M, m35_M_prev, m20_M_prev)):
        return []

    # 1. Macro trend environment (run43 F0/F1/F2 顺势与反横盘震荡过滤)
    is_short_env = (m20_M < m35_M) and (m35_M <= m35_M_prev)
    is_long_env = (m20_M > m35_M) and (m35_M >= m35_M_prev)
    if not (is_short_env or is_long_env):
        return []

    side = -1 if is_short_env else +1

    # F0: 大周期斜率、曲率与防暴冲
    m20_prev2 = m20_M_list[idx_M - 2] if idx_M >= 2 else m20_M
    m20_prev4 = m20_M_list[idx_M - 4] if idx_M >= 4 else m20_prev2
    slope_m20 = (m20_M - m20_prev2) / at_M
    prev_slope = (m20_prev2 - m20_prev4) / at_M
    curvature_m20 = slope_m20 - prev_slope
    fan_spread = abs(m20_M - m60_M) / at_M

    m20_prev5 = m20_M_list[idx_M - 5] if idx_M >= 5 else m20_prev4
    m20_prev10 = m20_M_list[idx_M - 10] if idx_M >= 10 else m20_prev5
    d5_recent = (m20_M - m20_prev5) / at_M if idx_M >= 5 else slope_m20
    d5_prior = (m20_prev5 - m20_prev10) / at_M if idx_M >= 10 else slope_m20
    true_trend_accel = abs(d5_recent - d5_prior)

    if is_long_env:
        if slope_m20 <= 0.05 or curvature_m20 < -0.15 or fan_spread > 3.5 or true_trend_accel > 1.2:
            return []
    else:
        if slope_m20 >= -0.05 or curvature_m20 > 0.15 or fan_spread > 3.5 or true_trend_accel > 1.2:
            return []

    # F1: MA20/MA35/MA60 三线严格顺序排列 + MA60 不逆势走坏
    m60_prev5 = m60_M_list[idx_M - 5] if idx_M >= 5 else m60_M
    if m60_prev5 is None:
        return []
    slope_m60_5 = side * (m60_M - m60_prev5) / at_M
    if side == 1:
        if not (m20_M > m35_M > m60_M) or slope_m60_5 < -0.05:
            return []
    else:
        if not (m20_M < m35_M < m60_M) or slope_m60_5 < -0.05:
            return []

    # F2: 反横盘纠缠闸门 (扇面最小张开度 >= 0.45 ATR + 过去 15 根内 MA10/MA20 交叉次数 <= 1)
    if fan_spread < 0.45:
        return []
    cross_cnt = 0
    for k in range(max(1, idx_M - 14), idx_M + 1):
        c10_cur, c20_cur = m10_M_list[k], m20_M_list[k]
        c10_prv, c20_prv = m10_M_list[k - 1], m20_M_list[k - 1]
        if c10_cur is not None and c20_cur is not None and c10_prv is not None and c20_prv is not None:
            d_curr = c10_cur - c20_cur
            d_prev = c10_prv - c20_prv
            if d_curr * d_prev <= 0 and (abs(d_curr) > 1e-9 or abs(d_prev) > 1e-9):
                cross_cnt += 1
    if cross_cnt >= 2:
        return []

    om = opens_m[target_m_idx]
    hm = highs_m[target_m_idx]
    lm = lows_m[target_m_idx]
    cm = closes_m[target_m_idx]
    bar_range = hm - lm
    if bar_range <= 0:
        return []

    upper_wick = hm - max(om, cm)
    lower_wick = min(om, cm) - lm
    prev_hm = highs_m[target_m_idx - 1] if target_m_idx > 0 else hm
    prev_lm = lows_m[target_m_idx - 1] if target_m_idx > 0 else lm

    # 2. 有界支撑/阻力带 (S1: 做空要求收盘不破 MA35 且最高价不越过 MA35 + 0.5*ATR; 做多镜像对称)
    if side == -1:
        touch_legacy = (hm >= m5_M - 0.2 * at_M) or (hm >= m10_M - 0.2 * at_M) or (hm >= m20_M - 0.4 * at_M)
        touch_bounded = touch_legacy and (cm <= m35_M) and (hm <= m35_M + 0.5 * at_M)
    else:
        touch_legacy = (lm <= m5_M + 0.2 * at_M) or (lm <= m10_M + 0.2 * at_M) or (lm <= m20_M + 0.4 * at_M)
        touch_bounded = touch_legacy and (cm >= m35_M) and (lm >= m35_M - 0.5 * at_M)
    if not touch_bounded:
        return []

    # 3. 带方向符号的黄金距离甜蜜区 (S3: 顺势微脱离但不可跌破，且离 MA10 不超标)
    if m20_m is None or m10_m is None:
        return []
    signed_dist_m20 = side * (cm - m20_m) / at_m
    signed_dist_m10 = side * (cm - m10_m) / at_m
    if not ((-0.3 <= signed_dist_m20 <= 1.2) and (signed_dist_m10 <= 1.0)):
        return []

    # 4. 微观触发器 (run43 S4B_pure_sync: 严格要求多MA谷底共振拐头 + 顺势K线突破MA5；探刺好K仅作五星共振加成)
    M_micro = {3: m3_m_list, 5: m5_m_list, 10: m10_m_list, 20: m20_m_list}
    is_converged = (max(m3_m, m5_m, m10_m) - min(m3_m, m5_m, m10_m)) <= 0.8 * at_m
    turn_synced = check_true_turn_sync(M_micro, target_m_idx, side)

    if side == -1:
        pure_wick_trig = (upper_wick >= 0.25 * bar_range) and (cm <= lm + 0.45 * bar_range)
        pure_sync_trig = is_converged and turn_synced and (cm < om) and (cm < m5_m)
    else:
        pure_wick_trig = (lower_wick >= 0.25 * bar_range) and (cm >= lm + 0.55 * bar_range)
        pure_sync_trig = is_converged and turn_synced and (cm > om) and (cm > m5_m)

    trigger = pure_sync_trig
    if not trigger:
        return []

    # 5. 结构止损与风险定义
    tick_size = 1.0
    entry_p = cm
    sl_p = round((max(hm, prev_hm) + tick_size) if side == -1 else (min(lm, prev_lm) - tick_size), 2)
    risk = round(abs(entry_p - sl_p), 2)
    if risk < 0.5 * at_m:
        risk = round(0.5 * at_m, 2)
        sl_p = round((entry_p + risk) if side == -1 else (entry_p - risk), 2)

    rej_reason = "🔥 均线拐头+探刺双共振(S4B+Wick)" if pure_wick_trig else "⚡ 多MA谷底共振拐头(S4B)"
    star_label = "★★★★★" if pure_wick_trig else "★★★★☆"
    macro_ma_status = "扇面展开反纠缠(F2)"

    sig = _build_fractal_signal_dict(
        micro_bars,
        target_m_idx,
        symbol=symbol,
        contract_id=contract_id,
        name=name,
        macro_tf=macro_tf,
        micro_tf=micro_tf,
        direction="short" if side == -1 else "long",
        pair_role=pair_role,
        pair_tag=pair_tag,
        entry_p=entry_p,
        sl_p=sl_p,
        risk=risk,
        at_m=at_m,
        at_M=at_M,
        macro_ma={"m5": m5_M, "m10": m10_M, "m20": m20_M, "m35": m35_M, "m60": m60_M},
        rejection_reason=rej_reason,
        is_probe_wick=pure_wick_trig,
        ma_dynamic_stars=star_label,
        macro_status=macro_ma_status,
    )
    # 注入 run43 专属特征字段
    sig["metrics"]["run43"] = {
        "entry_mode": "S4B_pure_sync",
        "sideways_filter": "F2_anti_chop",
        "macro_bar_time": int(macro_bars[idx_M]["time"]),
        "fan_spread": round(fan_spread, 3),
        "ma10_ma20_cross_cnt": cross_cnt,
        "signed_dist_m20": round(signed_dist_m20, 3),
        "signed_dist_m10": round(signed_dist_m10, 3),
        "pure_wick_trig": pure_wick_trig,
        "pure_sync_trig": pure_sync_trig,
    }
    return [sig]


def _build_fractal_signal_dict(
    micro_bars: list[dict[str, Any]],
    target_idx: int,
    *,
    symbol: str,
    contract_id: str,
    name: str,
    macro_tf: str,
    micro_tf: str,
    direction: str,
    pair_role: str,
    pair_tag: str,
    entry_p: float,
    sl_p: float,
    risk: float,
    at_m: float,
    at_M: float,
    macro_ma: dict[str, float],
    rejection_reason: str,
    is_probe_wick: bool = False,
    ma_dynamic_stars: str = "★★★☆☆",
    macro_status: str = "发散加速",
) -> dict[str, Any]:
    sig_bar = micro_bars[target_idx]
    sig_time = int(sig_bar["time"])
    sig_source_time = str(sig_bar["source_time"])
    dir_cn = "做多" if direction == "long" else "做空"

    start_seg_idx = max(0, target_idx - 8)
    bg_seg_idx = max(0, target_idx - 25)

    # MA segments for research-ui:
    # 1. Micro turning MAs (MA3, MA5) as pullback_end_evidence
    ma_segments: list[dict[str, Any]] = [
        {
            "id": f"fp-sync-ma3-{sig_time}",
            "period": 3,
            "start_time": int(micro_bars[start_seg_idx]["time"]),
            "end_time": sig_time,
            "annotation_role": "ma_attention",
            "semantic_role": "pullback_end_evidence",
            "note": f"微观执行({micro_tf})：MA3 拐头拒止",
        },
        {
            "id": f"fp-sync-ma5-{sig_time}",
            "period": 5,
            "start_time": int(micro_bars[start_seg_idx]["time"]),
            "end_time": sig_time,
            "annotation_role": "ma_attention",
            "semantic_role": "pullback_end_evidence",
            "note": f"微观执行({micro_tf})：MA5 关键防线",
        },
    ]

    # 2. Trend MAs (MA20, MA35, MA60) as trend_context
    for p in (20, 35, 60):
        ma_segments.append({
            "id": f"fp-bg-ma{p}-{sig_time}",
            "period": p,
            "start_time": int(micro_bars[bg_seg_idx]["time"]),
            "end_time": sig_time,
            "annotation_role": "ma_attention",
            "semantic_role": "trend_context",
            "note": f"顺势骨干 MA{p}（大级别 {macro_tf} 顺势共振 · {macro_status}）",
        })

    sig_id = f"FP_{symbol.replace('@', '_').replace('.', '_')}_{macro_tf}_{micro_tf}_{sig_time}_{direction}"
    tier_label = f"🔥 双共振S4B · {pair_role}" if is_probe_wick else f"⚡ S4B均线共振 · {pair_role}"
    note_str = (
        f"[{tier_label}] {name} ({symbol}) {macro_tf}->{micro_tf} {dir_cn} | "
        f"宏观 {macro_tf} 顺势({macro_status})触及 S 均线带 + 微观 {micro_tf} {rejection_reason} | "
        f"多MA共振 [{ma_dynamic_stars}] | 入场 @ {entry_p} | 结构止损 @ {sl_p} (风险 {risk} 点 / {risk/at_m:.2f} ATR)"
    )

    return {
        "signal_id": sig_id,
        "signal_type": "fractal_penetration",
        "tier": "tier1_action",
        "tier_label": tier_label,
        "is_probe_wick": is_probe_wick,
        "ma_dynamic_stars": ma_dynamic_stars,
        "macro_status": macro_status,
        "pair_role": pair_role,
        "pair_tag": pair_tag,
        "macro_tf": macro_tf,
        "micro_tf": micro_tf,
        "pair_name": f"{macro_tf} -> {micro_tf}",
        "depth_mode": f"fractal_{macro_tf}_{micro_tf}",
        "watch_reason": None,
        "symbol": symbol,
        "contract_id": contract_id,
        "name": name,
        "timeframe": micro_tf,
        "timeframe_label": PERIOD_LABELS.get(micro_tf, micro_tf),
        "direction": direction,
        "direction_cn": dir_cn,
        "bar_index": target_idx,
        "signal_time": sig_time,
        "signal_source_time": sig_source_time,
        "signal_close": float(entry_p),
        "entry_price": float(entry_p),
        "sl_price": float(sl_p),
        "risk_points": float(risk),
        "risk_atr": round(float(risk / at_m), 2),
        "atr14": round(float(at_m), 4),
        "macro_atr14": round(float(at_M), 4),
        "branch": "fractal_penetration",
        "branch_cn": f"{macro_tf}定势+{micro_tf}扣扳机",
        "k_tag": rejection_reason,
        "reason": f"宏观 {macro_tf} 顺势({macro_status}) + 微观 {micro_tf} {rejection_reason} [{ma_dynamic_stars}]",
        "consec_same_color": 1,
        "highlight_mas": {
            "sync_turning": [3, 5],
            "trend_backbone": [20, 35, 60],
        },
        "metrics": {
            "combo_stop_price": float(sl_p),
            "sl_price": float(sl_p),
            "risk_points": float(risk),
            "macro_tf": macro_tf,
            "micro_tf": micro_tf,
            "pair_role": pair_role,
            "rejection_reason": rejection_reason,
            "is_probe_wick": is_probe_wick,
            "ma_dynamic_stars": ma_dynamic_stars,
            "macro_status": macro_status,
        },
        "prefilled_sample_draft": {
            "purpose": "entry",
            "research_object": "ma",
            "contract_id": contract_id,
            "symbol": symbol,
            "timeframe": micro_tf,
            "direction": direction,
            "main_judgment_time": sig_time,
            "entry_time": sig_time,
            "entry_stop_loss": {
                "start_time": int(micro_bars[start_seg_idx]["time"]),
                "end_time": sig_time,
                "price": float(sl_p),
                "price_source": "manual",
                "note": f"微观极窄结构止损 @ {sl_p} (风险 {risk} 点)",
            },
            "ma_segments": ma_segments,
            "note": note_str,
        },
        "reviewed": False,
        "saved_sample_id": None,
    }
