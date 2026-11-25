r"""顶底连K（v2）中性几何识别积木（`quant_lib/regimes/kline_primitives/consec_k.py`）。

数学公式（方向极性 $d \in \{+1, -1\}$，连续 K 线棒序纯 OHLC）：
1. 末端确认柱 $t$ 为顺向强实体：$d(C_t - O_t) / R_t \ge 0.45$；
2. 按窗口长度 $m \in (4, 5, 6, 3)$ 试配箱体 $[s, t]$（无缺口且全完成柱）：
   - 箱体高度：$R_{\text{box}} = \max H_{[s,t]} - \min L_{[s,t]} \ge 1.10 \cdot \text{ATR}_{14}(t)$；
   - 极值锚点 $k^* = \arg\min L_{[s,t]}$（多）或 $\arg\max H_{[s,t]}$（空），且 $k^* < t$（极值不在末柱）；
   - 极值探测段 $[s, \min(t-1, k^*+1)]$ 内至少有 1 根逆向实体柱：$d(C_k - O_k) / R_k \le -0.18$；
   - 方向收盘锁定率：$P_{\text{dir}} \ge 0.66$，且若 $P_{\text{dir}} < 0.76$ 则要求末柱实体占比 $\ge 0.65$；
3. 可选 MA 交互（`require_ma_interact=True`）：整个箱体 $[s, t]$ 穿越或当根拐头至少 1 条 `MA(3,5,10,20,35,60)`。

白话含义：3~6 根 K 线内先由逆势 K 线探出局部顶/底极值，再由顺势强 K 线反包或连拔将收盘牢牢锁在箱体极值端，并伴随均线穿越/拐头。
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


def scan_consec_k(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    require_ma_interact: bool = True,
) -> list[dict[str, Any]]:
    """扫描已完成 K 线序列中的顶底连K（v2）结构。"""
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

        for side in (1, -1):
            g_t = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if g_t["body_ratio"] < 0.45:
                continue

            matched: dict[str, Any] | None = None
            for m in (4, 5, 6, 3):
                s_idx = t - m + 1
                if s_idx < 2 or np.any(gb[s_idx + 1 : t + 1]) or not np.all(ic[s_idx : t + 1]):
                    continue
                box_low = float(np.min(l0[s_idx : t + 1]))
                box_high = float(np.max(h0[s_idx : t + 1]))
                r_box = box_high - box_low
                if r_box <= 0.0 or (r_box / atr_t) < 1.10:
                    continue

                k_rel = int(np.argmin(l0[s_idx : t + 1])) if side == 1 else int(np.argmax(h0[s_idx : t + 1]))
                k_star = s_idx + k_rel
                if k_star == t:
                    continue

                has_counter = any(
                    bar_geometry(float(o0[k]), float(h0[k]), float(l0[k]), float(c0[k]), side)["body_ratio"] <= -0.18
                    for k in range(s_idx, min(t, k_star + 2))
                )
                if not has_counter:
                    continue

                p_dir = calc_p_dir(float(c0[t]), box_low, box_high, side)
                if (not math.isfinite(p_dir)) or p_dir < 0.66:
                    continue
                if p_dir < 0.76 and g_t["body_ratio"] < 0.65:
                    continue

                kma = check_ma_cross_and_turn(prep, t, s_idx, side)
                if require_ma_interact and (kma["cross_count"] < 1 and kma["turn_count"] < 1):
                    continue

                raw_box_low = float(np.min(l_raw[s_idx : t + 1]))
                raw_box_high = float(np.max(h_raw[s_idx : t + 1]))
                raw_ext = raw_box_low if side == 1 else raw_box_high
                sl_ref = round(raw_ext - tick if side == 1 else raw_ext + tick, 6)
                kma_lbl = _fmt_kma_tag(kma)
                box_lbl = "底连K" if side == 1 else "顶连K"
                note = (
                    f"{'底部连K' if side == 1 else '顶部连K'}({m}K) · P_dir={p_dir:.2f} "
                    f"箱幅={r_box/atr_t:.1f}A 末K实体={g_t['body_ratio']*100:.0f}%"
                    + (f" · {kma_lbl}" if kma_lbl else "")
                )
                matched = {
                    "sig_idx": t,
                    "start_idx": s_idx,
                    "box_low": raw_box_low,
                    "box_high": raw_box_high,
                    "box_label": box_lbl,
                    "side": side,
                    "ref_price": sl_ref,
                    "sl_price": sl_ref,
                    "trig": f"ConsecK_{m}B",
                    "note": note,
                }
                break
            if matched is not None:
                out.append(matched)
    return _apply_first_confirmation_dicts(out)


scan_goodk_consec = scan_consec_k
