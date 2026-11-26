r"""双K反转与假破反包（2-Bar Reversal / Sweep-Reclaim）中性几何识别积木（`quant_lib/regimes/kline_primitives/two_bar_k.py`）。

数学公式（方向极性 $d \in \{+1, -1\}$，严格基于连续完成 K 线棒序纯 OHLC，$p_0 = C_0$ 原点平移，零自然时间参数，D-75）：
在完成柱 $(t-1, t)$（无缺口 `not gb[t]` 且 `ic[t-1] and ic[t]`，$\text{ATR}_{14}(t) > 0$）：
1. **基础双K反转箱体**：
   - 双K箱体：$L_{\text{box}} = \min(L_{t-1}, L_t)$，$H_{\text{box}} = \max(H_{t-1}, H_t)$，$R_{\text{box}} = H_{\text{box}} - L_{\text{box}}$；
   - 幅度门槛：$0.80 \le R_{\text{box}} / \text{ATR}_{14}(t) \le 4.50$；
   - 前柱逆势实体：$g_{t-1}.\text{body\_ratio} = d(C_{t-1} - O_{t-1}) / R_{t-1} \le -0.30$（逆向实体幅度 $B_{\text{prev}} = -d(C_{t-1} - O_{t-1}) > 0$）；
   - 末柱顺势实体：$g_t.\text{body\_dir} = d(C_t - O_t) > 0$ 且 $g_t.\text{body\_ratio} \ge 0.35$；
   - 双K收盘锁定率：$P_{\text{box}} = P_{\text{dir}}(C_t, L_{\text{box}}, H_{\text{box}}, d) \ge 2/3$。
2. **三种零补丁数学刻画（`TWO_BAR_MODES`）**：
   - **`TB1_StrictEngulf`（经典全吞没）**：
     $$d(C_t - O_{t-1}) > 0$$
   - **`TB2_SweepReclaim`（假破扫损深收回 · 主选）**：
     $$\text{swept\_adv} = \begin{cases} L_t < L_{t-1}, & d = +1 \\ H_t > H_{t-1}, & d = -1 \end{cases} \quad \land \quad \text{reclaim\_ratio} = \frac{d(C_t - C_{t-1})}{B_{\text{prev}}} \ge 0.75$$
   - **`TB3_OutsideBreak`（双极外包过中轴）**：
     $$(L_t < L_{t-1} \land H_t > H_{t-1}) \quad \land \quad d\!\left(C_t - \frac{H_{t-1} + L_{t-1}}{2}\right) > 0$$
3. **MA 交互（可选 `require_ma_interact`，默认 `False`）**：
   箱体 $[t-1, t]$ 至少触发 1 条 `MA(3,5,10,20,35,60)` 的穿越或当根零延迟拐头。

白话含义：
- **在看什么**：先走出一根实实在在的逆向 K 线（诱空或诱多），紧接着下一根直接刺破前一根极端点把止损扫掉并深幅收回（或直接全吞没前柱实体），两根合计完成一次“探头诱捕→反抽夺回控制权”。
- **什么时候会判错**：震荡箱体中央反复互吞但没有背景前提（`MX_CHOP`）时双 K 互吃信号极密且易左右挨打；因此仅输出中性极性 `+1/-1`，需配合大/本级前提（如 `W_PULLBACK` / `W_TREND`）或作为逆势持仓危险 K（`bad_k`）使用。
"""
from __future__ import annotations

import math
from typing import Any

from .primitives import (
    _apply_first_confirmation_dicts,
    _fmt_kma_tag,
    bar_geometry,
    calc_p_dir,
    check_ma_cross_and_turn,
    prepare_kline_arrays,
    safe_tick_size,
)

VERSION = "1.0.0-two-bar-k"

TWO_BAR_MODES: tuple[str, ...] = (
    "TB1_StrictEngulf",
    "TB2_SweepReclaim",
    "TB3_OutsideBreak",
)


def _match_two_bar_mode(
    mode: str,
    side: int,
    o_prev: float,
    h_prev: float,
    l_prev: float,
    c_prev: float,
    h_cur: float,
    l_cur: float,
    c_cur: float,
    prev_counter_body: float,
) -> tuple[bool, bool, float, str]:
    """Check whether pair `(t-1, t)` satisfies the specified 2-bar mode."""
    swept_adv = (l_cur < l_prev) if side == 1 else (h_cur > h_prev)
    reclaim_ratio = (side * (c_cur - c_prev)) / max(prev_counter_body, 1e-12)
    is_tb1 = (side * (c_cur - o_prev)) > 0.0
    is_tb2 = swept_adv and (reclaim_ratio >= 0.75)
    mid_prev = 0.5 * (h_prev + l_prev)
    is_tb3 = (l_cur < l_prev) and (h_cur > h_prev) and ((side * (c_cur - mid_prev)) > 0.0)

    if mode == "TB1_StrictEngulf":
        return is_tb1, swept_adv, reclaim_ratio, "TB1_StrictEngulf"
    if mode == "TB2_SweepReclaim":
        return is_tb2, swept_adv, reclaim_ratio, "TB2_SweepReclaim"
    if mode == "TB3_OutsideBreak":
        return is_tb3, swept_adv, reclaim_ratio, "TB3_OutsideBreak"
    if mode == "UNION":
        for name, flag in (
            ("TB2_SweepReclaim", is_tb2),
            ("TB1_StrictEngulf", is_tb1),
            ("TB3_OutsideBreak", is_tb3),
        ):
            if flag:
                return True, swept_adv, reclaim_ratio, name
        return False, swept_adv, reclaim_ratio, ""
    raise ValueError(f"Unsupported mode: {mode!r}. Expected one of {TWO_BAR_MODES} or 'UNION'.")


def scan_two_bar_k(
    bars: list[dict[str, Any]],
    symbol: str,
    *,
    mode: str = "TB2_SweepReclaim",
    atr_mult_min: float = 0.80,
    atr_mult_max: float = 4.50,
    prev_body_max: float = -0.30,
    cur_body_min: float = 0.35,
    box_p_dir_min: float = 2.0 / 3.0,
    require_ma_interact: bool = False,
    apply_cooldown: bool = True,
) -> list[dict[str, Any]]:
    """扫描已完成 K 线序列中的双K反转与假破反包（2-Bar Reversal）结构。"""
    if mode not in TWO_BAR_MODES and mode != "UNION":
        raise ValueError(f"Unsupported mode: {mode!r}. Expected one of {TWO_BAR_MODES} or 'UNION'.")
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
        if (not ic[t - 1]) or (not ic[t]) or gb[t]:
            continue
        atr_t = float(atr[t])
        if not (math.isfinite(atr_t) and atr_t > 0.0):
            continue

        o_prev, h_prev, l_prev, c_prev = float(o0[t - 1]), float(h0[t - 1]), float(l0[t - 1]), float(c0[t - 1])
        o_cur, h_cur, l_cur, c_cur = float(o0[t]), float(h0[t]), float(l0[t]), float(c0[t])

        box_low0 = min(l_prev, l_cur)
        box_high0 = max(h_prev, h_cur)
        r_box = box_high0 - box_low0
        if r_box <= 0.0:
            continue
        box_atr = r_box / atr_t
        if not (atr_mult_min <= box_atr <= atr_mult_max):
            continue

        raw_box_low = min(float(l_raw[t - 1]), float(l_raw[t]))
        raw_box_high = max(float(h_raw[t - 1]), float(h_raw[t]))

        for side in (1, -1):
            g_prev = bar_geometry(o_prev, h_prev, l_prev, c_prev, side)
            g_cur = bar_geometry(o_cur, h_cur, l_cur, c_cur, side)
            if not (math.isfinite(g_prev["p_dir"]) and math.isfinite(g_cur["p_dir"])):
                continue
            if g_prev["body_ratio"] > prev_body_max:
                continue
            if g_cur["body_dir"] <= 0.0 or g_cur["body_ratio"] < cur_body_min:
                continue

            p_box = calc_p_dir(c_cur, box_low0, box_high0, side)
            if (not math.isfinite(p_box)) or p_box < box_p_dir_min:
                continue

            prev_counter_body = -g_prev["body_dir"]
            if prev_counter_body <= 0.0:
                continue

            hit, swept_adv, reclaim_ratio, trig_name = _match_two_bar_mode(
                mode,
                side,
                o_prev,
                h_prev,
                l_prev,
                c_prev,
                h_cur,
                l_cur,
                c_cur,
                prev_counter_body,
            )
            if not hit:
                continue

            kma = check_ma_cross_and_turn(prep, t, t - 1, side)
            ma_interact = bool(kma["cross_count"] >= 1 or kma["turn_count"] >= 1)
            if require_ma_interact and not ma_interact:
                continue

            sl_ref = round(raw_box_low - tick if side == 1 else raw_box_high + tick, 6)
            kma_lbl = _fmt_kma_tag(kma)
            box_lbl = "底双K" if side == 1 else "顶双K"
            note = (
                f"{box_lbl}({trig_name}) · P_dir={p_box:.2f} 收回={reclaim_ratio:.2f} "
                f"箱幅={box_atr:.1f}A" + (f" · {kma_lbl}" if kma_lbl else "")
            )
            out.append(
                {
                    "sig_idx": t,
                    "start_idx": t - 1,
                    "box_low": raw_box_low,
                    "box_high": raw_box_high,
                    "box_label": box_lbl,
                    "side": side,
                    "ref_price": sl_ref,
                    "sl_price": sl_ref,
                    "trig": trig_name,
                    "reclaim_ratio": round(float(reclaim_ratio), 4),
                    "box_p_dir": round(float(p_box), 4),
                    "box_atr": round(float(box_atr), 4),
                    "swept_adv": bool(swept_adv),
                    "ma_interact": bool(ma_interact),
                    "note": note,
                }
            )

    return _apply_first_confirmation_dicts(out) if apply_cooldown else out
