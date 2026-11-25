r"""顶底分型（K3 / K>3）中性几何识别积木（`quant_lib/regimes/kline_primitives/fractal.py`）。

数学公式（方向极性 $d \in \{+1, -1\}$，严格因果、连续棒序）：
1. 在截断窗口 $[t - W + 1, t]$（$W = \text{max\_window\_bars} = 7$，遇 `gap_before` 从缺口起截断）内，从左向右严格因果合并包含关系，取最后 3 根合并柱 $(L, M, R)$ 且 $R$ 结束于当前完成柱 $t$；
2. 严格分型凹凸条件与极值凸度：
   - 底分型 ($d=+1$)：$M_L < \min(L_L, R_L) \land M_H < \min(L_H, R_H)$，凸度 $\min(L_L - M_L, R_L - M_L)/\text{ATR}_{14} \ge 0.15$，且 $C_t > M_H$ 破颈线；
   - 顶分型 ($d=-1$)：$M_H > \max(L_H, R_H) \land M_L > \max(L_L, R_L)$，凸度 $\min(M_H - L_H, M_H - R_H)/\text{ATR}_{14} \ge 0.15$，且 $C_t < M_L$ 破颈线；
3. 确认柱实体占比 $\ge 0.35$，整个分型箱体收盘锁定率 $P_{\text{dir}} \ge 0.80$；
4. 可选 MA 交互（`require_ma_interact=True`）：至少 1 条 `MA(3,5,10,20,35,60)` 穿越或拐头。

白话含义：在最近最多 7 根 K 线内处理完包含关系后，形成明确凹底/凸顶，且右侧最新一根以实体收盘突破中间极值柱颈线并收在箱体边缘。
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
    prepare_kline_arrays,
    safe_tick_size,
)


def _merge_inclusion_causal(
    highs: list[float], lows: list[float], indices: list[int], d: int
) -> list[tuple[float, float, int, int]]:
    """严格因果从左向右处理包含关系。"""
    merged: list[tuple[float, float, int, int]] = []
    for h, l, idx in zip(highs, lows, indices):
        if not merged:
            merged.append((h, l, idx, idx))
            continue
        ph, pl, p_start, _ = merged[-1]
        is_contained = (h <= ph and l >= pl) or (ph <= h and pl >= l)
        if not is_contained:
            merged.append((h, l, idx, idx))
        else:
            if len(merged) >= 2:
                up_trend = merged[-1][0] >= merged[-2][0]
            else:
                up_trend = d == -1
            if up_trend:
                merged[-1] = (max(ph, h), max(pl, l), p_start, idx)
            else:
                merged[-1] = (min(ph, h), min(pl, l), p_start, idx)
    return merged


def scan_fractal(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    max_window_bars: int = 7,
    p_dir_min: float = 0.80,
    confirm_body_min: float = 0.35,
    apex_prominence_atr: float = 0.15,
    require_ma_interact: bool = True,
) -> list[dict[str, Any]]:
    """扫描已完成 K 线序列中的顶底分型（K3 / K>3）结构。"""
    if len(bars) < 25:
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
    for t in range(25, n):
        if not ic[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue

        win_start = max(0, t - max_window_bars + 1)
        for k in range(t, win_start, -1):
            if gb[k]:
                win_start = k
                break
        if t - win_start + 1 < 3:
            continue

        sub_h = h0[win_start : t + 1].tolist()
        sub_l = l0[win_start : t + 1].tolist()
        sub_idx = list(range(win_start, t + 1))

        for side in (1, -1):
            merged = _merge_inclusion_causal(sub_h, sub_l, sub_idx, side)
            if len(merged) < 3:
                continue
            lh, ll, l_start, _ = merged[-3]
            mh, ml, m_start, m_end = merged[-2]
            rh, rl, _, r_end = merged[-1]
            if r_end != t:
                continue

            if side == 1:
                is_fractal = (ml < ll and ml < rl) and (mh < lh and mh < rh)
                prominence = min(ll - ml, rl - ml) / atr_t
                neck_break = float(c0[t]) > mh
            else:
                is_fractal = (mh > lh and mh > rh) and (ml > ll and ml > rl)
                prominence = min(mh - lh, mh - rh) / atr_t
                neck_break = float(c0[t]) < ml

            if (not is_fractal) or (not neck_break) or (prominence < apex_prominence_atr):
                continue

            g_t = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if g_t["body_ratio"] < confirm_body_min:
                continue

            box_low = float(np.min(l0[l_start : t + 1]))
            box_high = float(np.max(h0[l_start : t + 1]))
            p_dir = calc_p_dir(float(c0[t]), box_low, box_high, side)
            if (not math.isfinite(p_dir)) or p_dir < p_dir_min:
                continue

            kma = check_ma_cross_and_turn(prep, t, l_start, side)
            if require_ma_interact and (kma["cross_count"] < 1 and kma["turn_count"] < 1):
                continue

            raw_box_low = float(np.min(l_raw[l_start : t + 1]))
            raw_box_high = float(np.max(h_raw[l_start : t + 1]))
            raw_box_ext = float(np.min(l_raw[m_start : m_end + 1])) if side == 1 else float(np.max(h_raw[m_start : m_end + 1]))
            sl_ref = round(raw_box_ext - tick if side == 1 else raw_box_ext + tick, 6)
            span_bars = t - l_start + 1
            kma_lbl = _fmt_kma_tag(kma)
            box_lbl = "底分型" if side == 1 else "顶分型"
            note = (
                f"{box_lbl}({span_bars}K) · P_dir={p_dir:.2f} "
                f"凸度={prominence:.2f}A 末K实体={g_t['body_ratio']*100:.0f}%"
                + (f" · {kma_lbl}" if kma_lbl else "")
            )
            out.append({
                "sig_idx": t,
                "start_idx": l_start,
                "box_low": raw_box_low,
                "box_high": raw_box_high,
                "box_label": box_lbl,
                "side": side,
                "ref_price": sl_ref,
                "sl_price": sl_ref,
                "trig": "BottomFractal" if side == 1 else "TopFractal",
                "note": note,
            })
    return _apply_first_confirmation_dicts(out)


scan_goodk_fractal = scan_fractal
