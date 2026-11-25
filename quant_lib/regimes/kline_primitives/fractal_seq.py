r"""复合分型序列（先顶再连底 / 先底再连顶）中性几何识别积木（`quant_lib/regimes/kline_primitives/fractal_seq.py`）。

数学公式（基于 `scan_fractal` 输出的严格因果原始分型事件流，连续 K 线棒序）：
- 在时刻 $t$ 触发了方向为 $d \in \{+1, -1\}$ 的分型确认（`sig_idx == t`）；
- 回查严格早于 $t$ 的最近一个分型触发时刻 $t_{\text{prev}} < t$：
  1. 间距约束：$1 \le t - t_{\text{prev}} \le \text{max\_gap\_bars}$（默认 $12$ 根）；
  2. 极性反转：最近分型时刻 $t_{\text{prev}}$ 仅存在反向分型 $-d$（不含同向 $d$）；
  3. 触发极性继承当前确认分型 $d$：
     - $d = +1$：**先顶(-1)再连底(+1)**（`TopThenBottom`），多头趋势中代表小回调后再度确立底分型支撑；
     - $d = -1$：**先底(+1)再连顶(-1)**（`BottomThenTop`），空头趋势中代表小反抽后再度确立顶分型压制；
  4. 可选 MA 交互（`require_ma_interact=True`）：要求末端分型自身满足 `MA(3,5,10,20,35,60)` 穿越或拐头。

白话含义：在 12 根 K 线内先出现一个反向分型（如多头里先出顶分型压出小回调），紧接着又走出一个同向分型（再连底分型确立支撑），整体跨度取前一个分型起始柱到当前分型确认柱。
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from .fractal import scan_fractal
from .primitives import check_ma_cross_and_turn, prepare_kline_arrays


def scan_fractal_seq(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    max_gap_bars: int = 12,
    max_window_bars: int = 7,
    p_dir_min: float = 0.80,
    confirm_body_min: float = 0.35,
    apex_prominence_atr: float = 0.15,
    require_ma_interact: bool = False,
) -> list[dict[str, Any]]:
    """扫描严格因果的复合分型序列：先顶再连底 (+1) / 先底再连顶 (-1)。"""
    if len(bars) < 25:
        return []

    raw_fractals = scan_fractal(
        bars,
        symbol,
        max_window_bars=max_window_bars,
        p_dir_min=p_dir_min,
        confirm_body_min=confirm_body_min,
        apex_prominence_atr=apex_prominence_atr,
        require_ma_interact=False,
    )
    if not raw_fractals:
        return []

    prep = prepare_kline_arrays(bars) if require_ma_interact else None

    by_bar: dict[int, dict[int, dict[str, Any]]] = defaultdict(dict)
    for f in raw_fractals:
        by_bar[int(f["sig_idx"])][int(f["side"])] = f

    out: list[dict[str, Any]] = []
    last_idx: int | None = None
    last_by_side: dict[int, dict[str, Any]] = {}

    for t in sorted(by_bar.keys()):
        cur_map = by_bar[t]
        for side in (1, -1):
            cur = cur_map.get(side)
            if cur is None:
                continue
            if (
                last_idx is not None
                and 1 <= (t - last_idx) <= max_gap_bars
                and (-side in last_by_side)
                and (side not in last_by_side)
            ):
                if prep is not None:
                    kma = check_ma_cross_and_turn(prep, t, int(cur["start_idx"]), side)
                    if kma["cross_count"] < 1 and kma["turn_count"] < 1:
                        continue
                prev = last_by_side[-side]
                seq_start = min(int(prev["start_idx"]), int(cur["start_idx"]))
                box_low = min(float(prev["box_low"]), float(cur["box_low"]))
                box_high = max(float(prev["box_high"]), float(cur["box_high"]))
                gap_bars = t - last_idx
                lbl = "先顶再连底" if side == 1 else "先底再连顶"
                trig = "TopThenBottom" if side == 1 else "BottomThenTop"
                out.append({
                    "sig_idx": t,
                    "start_idx": seq_start,
                    "prev_sig_idx": last_idx,
                    "box_low": box_low,
                    "box_high": box_high,
                    "box_label": lbl,
                    "side": side,
                    "ref_price": float(cur["ref_price"]),
                    "sl_price": float(cur["sl_price"]),
                    "trig": trig,
                    "note": f"{lbl}(间隔{gap_bars}K · 总跨{t - seq_start + 1}K) | {cur['note']}",
                })
        last_idx = t
        last_by_side = cur_map

    return out
