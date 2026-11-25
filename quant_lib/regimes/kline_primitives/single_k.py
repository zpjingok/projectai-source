r"""单K（K1）中性几何识别积木（`quant_lib/regimes/kline_primitives/single_k.py`）。

数学公式（方向极性 $d \in \{+1, -1\}$，均基于连续 K 线棒序纯 OHLC）：
1. 波动幅度过滤：$R_t = H_t - L_t$，$\text{vol\_ratio} = R_t / \text{ATR}_{14}(t) \in [0.80, 4.00]$；
2. 方向收盘锁定率：$P_{\text{dir}}(t, d) \ge 0.85$，顺向影线占比 $w_{\text{fwd}} / R_t \le 0.08$；
3. 逆向试探影线与主导比（剔除光脚硬拉及上下影线接近的平衡柱）：
   $w_{\text{rev}} / R_t \ge 0.05$ 且 $w_{\text{rev}} \ge 2.0 \cdot w_{\text{fwd}}$；
4. 双子型或门：
   - 强实体子型 A：$d(C_t - O_t) / R_t \ge 0.55$；
   - 长影线吸收子型 B：$d(C_t - O_t) > 0$，$w_{\text{rev}} / R_t \ge 0.35$，且 $(d(C_t - O_t) + w_{\text{rev}}) / R_t \ge 0.78$；
5. MA 交互（可选 `require_ma_interact=True`）：当根触发至少 1 条 `MA(3,5,10,20,35,60)` 的穿越或零延迟拐头。

白话含义：先向反方向小幅试探（留下至少 5% 且 ≥2 倍顺影的反向影线），随后强力收回并牢牢收在目标方向极值端（顺影 ≤8%），且同根穿/拐均线。本身输出中性极性 `+1/-1`，顺势为好K、逆势为不好K。
"""
from __future__ import annotations

import math
from typing import Any

from .primitives import (
    _apply_first_confirmation_dicts,
    _fmt_kma_tag,
    bar_geometry,
    check_ma_cross_and_turn,
    prepare_kline_arrays,
    safe_tick_size,
)


def scan_single_k(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    p_dir_min: float = 0.85,
    body_ratio_min: float = 0.55,
    absorb_ratio_min: float = 0.78,
    rev_wick_min: float = 0.35,
    fwd_wick_max: float = 0.08,
    rev_wick_presence_min: float = 0.05,
    rev_to_fwd_wick_min: float = 2.0,
    atr_mult_min: float = 0.80,
    atr_mult_max: float = 4.00,
    require_ma_interact: bool = True,
) -> list[dict[str, Any]]:
    """扫描已完成 K 线序列中的单K（K1 强实体 / 长影线吸收）结构。"""
    if len(bars) < 25:
        return []
    prep = prepare_kline_arrays(bars)
    n = prep["n"]
    o0, h0, l0, c0 = prep["o0"], prep["h0"], prep["l0"], prep["c0"]
    h_raw, l_raw = prep["h"], prep["l"]
    atr = prep["atr"]
    ic = prep["ic"]
    tick = safe_tick_size(symbol)

    out: list[dict[str, Any]] = []
    for t in range(25, n):
        if not ic[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue
        for side in (1, -1):
            g = bar_geometry(float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t]), side)
            if not math.isfinite(g["p_dir"]):
                continue
            vol_ratio = g["range"] / atr_t
            if not (atr_mult_min <= vol_ratio <= atr_mult_max):
                continue
            if g["p_dir"] < p_dir_min or g["wick_fwd_ratio"] > fwd_wick_max:
                continue
            if g["wick_rev_ratio"] < rev_wick_presence_min:
                continue
            if g["wick_rev"] < rev_to_fwd_wick_min * g["wick_fwd"]:
                continue

            is_strong_body = g["body_ratio"] >= body_ratio_min
            absorb_ratio = (max(g["body_dir"], 0.0) + g["wick_rev"]) / max(g["range"], 1e-12)
            is_wick_absorb = (
                g["body_dir"] > 0.0
                and g["wick_rev_ratio"] >= rev_wick_min
                and absorb_ratio >= absorb_ratio_min
            )
            if not (is_strong_body or is_wick_absorb):
                continue

            kma = check_ma_cross_and_turn(prep, t, t, side)
            if require_ma_interact and (kma["cross_count"] < 1 and kma["turn_count"] < 1):
                continue

            sl_ref = round(float(l_raw[t] - tick) if side == 1 else float(h_raw[t] + tick), 6)
            subtype_lbl = "强实体K1" if is_strong_body else "长影吸收K1"
            kma_lbl = _fmt_kma_tag(kma)
            note = (
                f"{subtype_lbl} · P_dir={g['p_dir']:.2f} 实体={g['body_ratio']*100:.0f}% "
                f"幅={vol_ratio:.1f}A" + (f" · {kma_lbl}" if kma_lbl else "")
            )
            out.append({
                "sig_idx": t,
                "start_idx": t,
                "box_low": float(l_raw[t]),
                "box_high": float(h_raw[t]),
                "box_label": "单K1",
                "side": side,
                "ref_price": sl_ref,
                "sl_price": sl_ref,
                "trig": "K1_StrongBody" if is_strong_body else "K1_WickAbsorb",
                "note": note,
            })
    return _apply_first_confirmation_dicts(out)


scan_goodk_single_k1 = scan_single_k
