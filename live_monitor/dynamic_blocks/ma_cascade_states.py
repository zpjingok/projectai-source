"""积木 3：“走一步看一步” MA10 × MA20 三类减缓传导关系判别器 (ZPJ 2026-11-19 定型).

独立拆分后，后续根据实盘采样微调状态 A/B/C 判别边界时，只需更新本积木或新增版本，绝不牵动走廊算子与路由层：
- STATE_A_FAST_SLOW_UP   (🟢 快缓慢升): MA10 减缓但 MA20 与慢载体稳定/加速上升 -> 一般良性
- STATE_B_SLOW_THEN_FAST (🟠 慢缓快冲): MA20 减缓后 MA10 快冲或 MA20 再加速但 10-20 缩口 -> 追单易撞最后一涨（待采样研究）
- STATE_C_CASCADE_DECEL  (🔴 三级减速): MA5 -> MA10 -> MA20 同步减缓 + 10-20 缩口 -> 高危空仓/快退
"""
from __future__ import annotations

import math
from typing import Any, Dict, Sequence


def evaluate_ma10_ma20_cascade(
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    idx: int,
    side: int,
) -> Dict[str, Any]:
    """评估第 idx 根已收盘 K 线的 MA10 × MA20 动态传导关系."""
    if side == 0 or idx < 25 or math.isnan(smas[20][idx - 2]) or math.isnan(emas[20][idx - 1]):
        return {"cascade_state": "NEUTRAL", "cascade_label": "常规", "slopes": {}}

    d3 = smas[3][idx] - smas[3][idx - 1]
    d5 = smas[5][idx] - smas[5][idx - 1]
    d10 = smas[10][idx] - smas[10][idx - 1]
    d20 = smas[20][idx] - smas[20][idx - 1]
    d10_prev = smas[10][idx - 1] - smas[10][idx - 2]
    d20_prev = smas[20][idx - 1] - smas[20][idx - 2]
    d2_10 = d10 - d10_prev
    d2_20 = d20 - d20_prev
    dema20 = emas[20][idx] - emas[20][idx - 1]

    g10_20 = smas[10][idx] - smas[20][idx]
    g10_20_prev = smas[10][idx - 1] - smas[20][idx - 1]
    d_gap10_20 = side * (g10_20 - g10_20_prev)

    eps_s20 = abs(d20) * 0.05
    eps_e20 = abs(dema20) * 0.05
    dema20_prev = emas[20][idx - 1] - emas[20][idx - 2] if not math.isnan(emas[20][idx - 2]) else dema20
    d2e20 = dema20 - dema20_prev
    ma20_decel_now = side * dema20 > 0 and side * d2e20 < -eps_e20 and side * d2_20 < -eps_s20

    has_ma35 = 35 in smas and idx >= 35 and not math.isnan(smas[35][idx])
    has_ma35_d2 = (
        35 in smas
        and 35 in emas
        and idx >= 37
        and not any(
            math.isnan(v)
            for v in (
                smas[35][idx], smas[35][idx - 1], smas[35][idx - 2],
                emas[35][idx], emas[35][idx - 1], emas[35][idx - 2],
            )
        )
    )
    has_ma60 = 60 in smas and idx >= 60 and not math.isnan(smas[60][idx]) and not math.isnan(smas[60][idx - 1])
    mature20_35 = (not has_ma35) or (side * (smas[20][idx] - smas[35][idx]) > 0)

    d35 = (smas[35][idx] - smas[35][idx - 1]) if has_ma35_d2 else 0.0
    d2_35 = (d35 - (smas[35][idx - 1] - smas[35][idx - 2])) if has_ma35_d2 else 0.0
    de35 = (emas[35][idx] - emas[35][idx - 1]) if has_ma35_d2 else 0.0
    d2e35 = (de35 - (emas[35][idx - 1] - emas[35][idx - 2])) if has_ma35_d2 else 0.0

    counter_side = -side
    ma35_decel_shift = has_ma35_d2 and (
        side * de35 <= 0 or side * d2_35 < -abs(d35) * 0.02 or side * d2e35 < -abs(de35) * 0.02
    )
    arc_failed_shift = (
        has_ma35_d2
        and has_ma60
        and side * (smas[20][idx] - smas[35][idx]) > 0
        and side * (smas[35][idx] - smas[60][idx]) > 0
        and side * d35 > 0
        and side * g10_20 < 0
        and counter_side * d20 > 0
        and counter_side * dema20 > 0
        and counter_side * d2_20 < -eps_s20
        and counter_side * d2e20 < -eps_e20
        and ma35_decel_shift
    )
    ma35_support_arc = has_ma35_d2 and (
        (side * d35 >= 0 and side * de35 >= 0)
        or (side * de35 > 0 and side * d2_35 > 0 and side * d2e35 > 0)
    )

    cascade_state = "NEUTRAL"
    cascade_label = "常规"

    if arc_failed_shift:
        cascade_state = "STATE_ARC_FAILED_SHIFT"
        cascade_label = "⚠️35缓成弧失败(转35-60或等35复归)"
    elif side * g10_20 > 0:
        if (
            has_ma35
            and side * (smas[20][idx] - smas[35][idx]) <= 0
            and side * d20 > 0
            and side * dema20 > 0
            and not ma20_decel_now
            and side * d2e20 >= -eps_e20
            and ma35_support_arc
        ):
            cascade_state = "STATE_ARC_BUILD"
            cascade_label = "🟣成弧蓄势(10拉20成弧)"
        elif (
            mature20_35
            and (side * d5 <= 0 or side * d3 < side * d5)
            and side * d2_10 < 0
            and side * d2_20 < -eps_s20
            and d_gap10_20 < 0
        ):
            cascade_state = "STATE_C_CASCADE_DECEL"
            cascade_label = "🔴三级减速(空仓/快退)"
        elif mature20_35 and (
            (side * d20 > 0 and side * d2_20 < -eps_s20 and side * d10 > side * d20)
            or (side * d20 > 0 and side * d2_20 > eps_s20 and d_gap10_20 < 0 and (side * d10 < side * d20 or side * d3 < side * d5))
        ):
            cascade_state = "STATE_B_SLOW_THEN_FAST"
            cascade_label = "🟠慢缓快冲(慎追防尾涨)"
        elif mature20_35 and (side * d10 <= 0 or side * d2_10 < 0) and side * d20 > 0 and side * dema20 > 0 and side * d2_20 >= -eps_s20:
            cascade_state = "STATE_A_FAST_SLOW_UP"
            cascade_label = "🟢快缓慢升(良性)"

    return {
        "cascade_state": cascade_state,
        "cascade_label": cascade_label,
        "slopes": {
            "d3": round(d3, 4),
            "d5": round(d5, 4),
            "d10": round(d10, 4),
            "d20": round(d20, 4),
            "d2_10": round(d2_10, 4),
            "d2_20": round(d2_20, 4),
            "d_gap10_20": round(d_gap10_20, 4),
        },
    }
