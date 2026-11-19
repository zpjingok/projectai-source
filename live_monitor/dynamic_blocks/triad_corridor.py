"""积木 2：跨尺度零魔法数字三线走廊算子 T(f, m, s) 与渗透深度 N*(t)."""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence, Tuple

TRIADS: Tuple[Tuple[int, int, int], ...] = (
    (5, 10, 20),
    (10, 20, 35),
    (20, 35, 60),
    (35, 60, 120),
)
CARRIER_LADDER: Tuple[int, ...] = (10, 20, 35, 60, 120)

STAGE_PRIORITY: Tuple[str, ...] = (
    "Stage3_Buy1_CorridorTurn",
    "Stage3_Buy2_ReCrossResume",
    "Stage2_CorridorPullback",
    "Stage1_ImpulseExpand",
    "Stage4_CruiseOrbit",
    "Stage4_SecondExpDecay",
    "Stage2_MidPause",
)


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
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": 0, "stage": "INSUFFICIENT_DATA"}

    ma_f, ma_m, ma_s = smas[f], smas[m], smas[s]
    ema_s = emas[s]
    ma_3, ma_5 = smas[3], smas[5]

    if math.isnan(ma_s[idx - 15]) or math.isnan(ema_s[idx - 15]):
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": 0, "stage": "INSUFFICIENT_DATA"}

    dma_s_now = ma_s[idx] - ma_s[idx - 1]
    dema_s_now = ema_s[idx] - ema_s[idx - 1]
    dma_f_now = ma_f[idx] - ma_f[idx - 1]
    dma_m_now = ma_m[idx] - ma_m[idx - 1]
    dma_3_now = ma_3[idx] - ma_3[idx - 1]
    dma_5_now = ma_5[idx] - ma_5[idx - 1]

    if dma_s_now > 0 and dema_s_now > 0 and ma_f[idx] > ma_s[idx]:
        side = 1
    elif dma_s_now < 0 and dema_s_now < 0 and ma_f[idx] < ma_s[idx]:
        side = -1
    else:
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": 0, "stage": "NO_CARRIER"}

    carrier_unbroken_5 = all(
        side * (ma_s[k] - ma_s[k - 1]) > 0
        and side * (ema_s[k] - ema_s[k - 1]) > 0
        and side * (ma_f[k] - ma_s[k]) > 0
        for k in range(idx - 4, idx + 1)
    )
    if not carrier_unbroken_5:
        return {"triad": f"{f}-{m}-{s}", "f": f, "m": m, "s": s, "side": side, "stage": "CARRIER_WAVERING"}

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

    curr_exp_3 = side * (ma_f[idx] - ma_f[idx - 3])
    prev_exp_peak = max(side * (ma_f[k] - ma_f[k - 3]) for k in range(idx - 18, idx - 3))

    if f_pulling_back_now or in_corridor_now:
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
        all_5_slopes_aligned = (
            side * dma_3_now > 0
            and side * dma_5_now > 0
            and side * dma_f_now > 0
            and side * dma_m_now > 0
            and side * dma_s_now > 0
        )
        if all_5_slopes_aligned and (had_pb_5 or had_corridor_12) and gap_fm_now > gap_fm_prev:
            stage = "Stage4_SecondExpDecay" if (curr_exp_3 < prev_exp_peak and gap_fs_now <= gap_fs_prev) else "Stage3_Buy2_ReCrossResume"
        elif all_5_slopes_aligned and gap_fs_now > gap_fs_prev and gap_ms_now > 0:
            stage = "Stage1_ImpulseExpand"
        elif side * dma_f_now > 0 and side * dma_m_now > 0 and gap_ms_now > 0:
            stage = "Stage4_SecondExpDecay" if (curr_exp_3 < prev_exp_peak and gap_fm_now < gap_fm_prev) else "Stage4_CruiseOrbit"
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


def compute_macro_and_penetration(
    smas: Dict[int, Sequence[float]],
    emas: Dict[int, Sequence[float]],
    idx: int,
) -> Tuple[int, int]:
    """返回 (macro_side, penetration_depth_N_star)."""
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

    penetration_depth = 0
    if macro_side != 0:
        for p in CARRIER_LADDER:
            dma_p = smas[p][idx] - smas[p][idx - 1]
            dema_p = emas[p][idx] - emas[p][idx - 1]
            if macro_side * dma_p <= 0 or macro_side * dema_p <= 0:
                penetration_depth = p
    return macro_side, penetration_depth
