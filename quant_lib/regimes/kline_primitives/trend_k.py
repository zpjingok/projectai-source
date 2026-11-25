r"""顺势延续K（1~5K）中性几何识别积木（`quant_lib/regimes/kline_primitives/trend_k.py`）。

数学公式（方向极性 $d \in \{+1, -1\}$，连续 K 线棒序纯 OHLC）：
1. 均线动态背景门控：`MA(5,10,20)` 或 `MA(10,20,35)` 满足 Mode 1（双线发散）、Mode 2（三线发散）或 Mode 3（趋势中回调恢复）；
2. 末端确认柱强实体：$d(C_t - O_t)/R_t \ge 0.40$；
3. 按窗口 $m \in [1, 5]$ 取最短满足以下条件之紧凑区间 $[s, t]$：
   - 前序趋势同向：$d(C_{s-1} - C_{s-L}) > 0$（$L = 10$）；
   - 箱体幅度与收盘锁定：$R_{\text{box}}/\text{ATR}_{14}(t) \ge 0.90$，$P_{\text{dir}} \ge 0.85$，净位移效率 $d(C_t - O_s)/R_{\text{box}} \ge 0.55$；
   - **`S-0341` 逆势大 K 滞后否决器**：若 $m \ge 4$ 且前段 $[s, t-3]$ 存在任一柱满足 $-d(C_k - O_k) \ge 1.20 \cdot \text{ATR}_{14}(t)$（大逆势实体拖延 3+ 根才收回），否决该组信号。

白话含义：在顺畅均线趋势背景下，1~5 根紧凑 K 线以高净位移效率顺向推进并锁定在箱体极值端，同时剔除前段含超大逆势柱、磨蹭 3 根以上才收回的乏力组合。
"""
from __future__ import annotations

import math
from typing import Any

import numpy as np

from .primitives import (
    _apply_first_confirmation_dicts,
    _fmt_kma_tag,
    bar_geometry,
    calc_p_dir,
    check_ma_cross_and_turn,
    check_ma_environment_any,
    prepare_kline_arrays,
    safe_tick_size,
)


def scan_trend_k(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    min_bars: int = 1,
    max_bars: int = 5,
    trend_lookback: int = 10,
    p_dir_min: float = 0.85,
    net_disp_min: float = 0.55,
    confirm_body_min: float = 0.40,
    box_atr_min: float = 0.90,
    hesitation_counter_atr: float = 1.20,
) -> list[dict[str, Any]]:
    """扫描已完成 K 线序列中的顺势K（1~5K 延续）结构。"""
    if len(bars) < 35:
        return []
    prep = prepare_kline_arrays(bars)
    n = prep["n"]
    o0, h0, l0, c0 = prep["o0"], prep["h0"], prep["l0"], prep["c0"]
    h_raw, l_raw = prep["h"], prep["l"]
    atr = prep["atr"]
    ic = prep["ic"]
    gb = prep["gb"]
    tick = safe_tick_size(symbol)

    out: list[dict[str, Any]] = []
    for t in range(max(35, trend_lookback + max_bars), n):
        if not ic[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue

        for side in (1, -1):
            g_t = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if g_t["body_ratio"] < confirm_body_min:
                continue

            ma_ok, ma_matched = check_ma_environment_any(prep, t, side, fast_p=5, mid_p=10, slow_p=20)
            if not ma_ok:
                ma_ok, ma_matched = check_ma_environment_any(prep, t, side, fast_p=10, mid_p=20, slow_p=35)
                if ma_ok:
                    ma_matched = f"{ma_matched}(10/20/35)"
            if not ma_ok:
                continue

            best_sig: dict[str, Any] | None = None
            for m in range(min_bars, max_bars + 1):
                s_idx = t - m + 1
                if s_idx < trend_lookback:
                    continue
                if np.any(gb[s_idx + 1 : t + 1]) or not np.all(ic[s_idx : t + 1]):
                    continue

                prev_trend_move = side * float(c0[s_idx - 1] - c0[s_idx - trend_lookback])
                if prev_trend_move <= 0.0:
                    continue

                box_low = float(np.min(l0[s_idx : t + 1]))
                box_high = float(np.max(h0[s_idx : t + 1]))
                r_box = box_high - box_low
                if r_box <= 0.0 or (r_box / atr_t) < box_atr_min:
                    continue

                p_dir = calc_p_dir(float(c0[t]), box_low, box_high, side)
                if (not math.isfinite(p_dir)) or p_dir < p_dir_min:
                    continue

                net_disp = side * float(c0[t] - o0[s_idx]) / r_box
                if net_disp < net_disp_min:
                    continue

                # S-0341 反例过滤：窗口 >= 4 根且前段存在 >= 1.2 ATR 逆势大实体柱拖延 3+ 根才收回
                if m >= 4:
                    has_big_counter = False
                    for k in range(s_idx, t - 2):
                        counter_body = -side * float(c0[k] - o0[k])
                        if counter_body >= hesitation_counter_atr * atr_t:
                            has_big_counter = True
                            break
                    if has_big_counter:
                        continue

                kma = check_ma_cross_and_turn(prep, t, s_idx, side)
                raw_box_low = float(np.min(l_raw[s_idx : t + 1]))
                raw_box_high = float(np.max(h_raw[s_idx : t + 1]))
                raw_ext = raw_box_low if side == 1 else raw_box_high
                sl_ref = round(raw_ext - tick if side == 1 else raw_ext + tick, 6)
                kma_lbl = _fmt_kma_tag(kma)
                note = (
                    f"顺势K({m}K·{ma_matched}) · P_dir={p_dir:.2f} 净效={net_disp*100:.0f}% "
                    f"幅={r_box/atr_t:.1f}A" + (f" · {kma_lbl}" if kma_lbl else "")
                )
                best_sig = {
                    "sig_idx": t,
                    "start_idx": s_idx,
                    "box_low": raw_box_low,
                    "box_high": raw_box_high,
                    "box_label": "顺势K",
                    "side": side,
                    "ref_price": sl_ref,
                    "sl_price": sl_ref,
                    "trig": f"TrendK_{m}B_{ma_matched}",
                    "note": note,
                }
                break
            if best_sig is not None:
                out.append(best_sig)
    return _apply_first_confirmation_dicts(out)


scan_goodk_trend = scan_trend_k
