r"""`ma102035_rel_5060_accel_v1` — `10-20-35` 相对 `50/60` 无奇点角差与加速分级状态机（`D-68 / D-72 / D-75 / D-77 / D-78 / D-80`）.

大白话含义（看什么 · 怎么算 · 什么时候会错）：
- **在看什么**：当底层慢轨 `50/60` 向上（或向下）托底时，中前层 `10-20-35` 相对 `50/60` 究竟处于哪种相对加速状态——
  是正在「减速向慢轨靠拢（`ACC1`）」、温和「匀速平行推进（`ACC2`）」、刚甩开慢轨的「加速度起爆扇形（`ACC3`）」，还是已经过度陡峭脱节的「极端过热超伸（`ACC4`）」。
- **怎么算（零分母奇点 · 100% 纯 `SMA` + 连续 OHLC 棒序）**：
  1. 原点平移 $c_0[t]=C_t-C_0$，因果 $\text{ATR}_{14}(t)=\text{SMA}_{14}(\text{TR}_t)$，计算 `SMA_{10,20,35,50,60}` 的 5 棒无量纲位移除以 $\text{ATR}_{14}$：
     $$v_p^{(\sigma)}(t) = \sigma\frac{\text{SMA}_p(t) - \text{SMA}_p(t-5)}{\text{ATR}_{14}(t)} = 5\,s_p^{(\sigma)}(t), \qquad v_{5060}^{(\sigma)}(t) = \frac{1}{2}\big(v_{50}^{(\sigma)}(t) + v_{60}^{(\sigma)}(t)\big)$$
  2. 为彻底消除裸除 $s_{50} \to 0$ 的奇点爆炸，提供三种零奇点竞争数学刻画（`D-68`）：
     - **`ACC_F1_AngleDiff_Bounded`（主推 · 有界反正切角差）**：
       $\theta_p = \frac{180}{\pi}\arctan(v_p^{(\sigma)}) \in (-90^\circ, 90^\circ)$，
       $\Delta\theta_{10} = \theta_{10} - \theta_{5060}$，$\Delta\theta_{20} = \theta_{20} - \theta_{5060}$；
       底座 `50/60` 双斜率同向且允许微吻（$g_{50,60} \ge -0.15\text{ ATR}$）+ 内层 `10>20` 双斜率顺推时，按角差与离轨距 $d_{20,5060}$ 互斥划分为 `ACC1..ACC4`。
     - **`ACC_F2_DiffVelocity_Linear`（线性无奇点速度差分对照）**：
       $\delta_{10} = v_{10} - v_{5060}$，$\delta_{20} = v_{20} - v_{5060}$，检验线性差分 vs 饱和角差表现。
     - **`ACC_F3_AnglePlus35Relay_StrictFloor`（严格 `50>60` 零微吻 + 叠 `MA35` 顺推对照）**：
       在 `F1` 基础上取消 `50/60` `-0.15A` 微吻容忍（要求 $g_{50,60} > 0$）并强制 $g_{20,35} > 0 \land v_{35} > 0$。
- **什么时候会判错**：
  1. 在成熟匀速大趋势中，各均线稳态原始斜率相等（$s_{10}=s_{20}=s_{50}$），此时 $\Delta\theta \to 0^\circ$ 会自然落入 `ACC2_STEADY_CRUISE` 或 `ACC1_DECEL_CONVERGE`——本状态机刻画的是「脱离慢轨的加速度起爆段」，不可将 `ACC2` 当作震荡过滤掉。
  2. 极端单根消息暴拉会把 `5` 棒位移瞬间拉高进 `ACC4_CLIMAX_OVERSTEEP`，需用 Gate 2 数据实证区分“高动量续势”与“过热回吐”。

硬约束：纯 `stdlib + numpy`、零 `entries/`/`exits/` 导入、零日历/自然时间参数（`D-75`）、严格因果、精确仿射镜像与正比例缩放不变。
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

VERSION = "1.0.0-ma102035-rel-5060-accel"

ACC0_IDLE: int = 0
ACC1_DECEL_CONVERGE: int = 1
ACC2_STEADY_CRUISE: int = 2
ACC3_LAUNCH_FAN: int = 3
ACC4_CLIMAX_OVERSTEEP: int = 4

STATE_NAMES: Dict[int, str] = {
    ACC0_IDLE: "ACC0_IDLE",
    ACC1_DECEL_CONVERGE: "ACC1_DECEL_CONVERGE",
    ACC2_STEADY_CRUISE: "ACC2_STEADY_CRUISE",
    ACC3_LAUNCH_FAN: "ACC3_LAUNCH_FAN",
    ACC4_CLIMAX_OVERSTEEP: "ACC4_CLIMAX_OVERSTEEP",
}

ACC_F1_ANGLEDIFF_BOUNDED: str = "ACC_F1_AngleDiff_Bounded"
ACC_F2_DIFFVEL_LINEAR: str = "ACC_F2_DiffVelocity_Linear"
ACC_F3_ANGLE_35RELAY_STRICT: str = "ACC_F3_AnglePlus35Relay_StrictFloor"

ALL_ACC_FORMULATIONS: Tuple[str, ...] = (
    ACC_F1_ANGLEDIFF_BOUNDED,
    ACC_F2_DIFFVEL_LINEAR,
    ACC_F3_ANGLE_35RELAY_STRICT,
)

REQUIRED_PERIODS: Tuple[int, ...] = (10, 20, 35, 50, 60)
RAD_TO_DEG: float = 180.0 / math.pi


@dataclass(frozen=True)
class AccelRel5060Params:
    slope_step: int = 5
    atr_period: int = 14
    micro_kiss_floor_atr: float = -0.15
    # F1 / F3 angular thresholds (degrees)
    launch_dtheta10_min_deg: float = 20.0
    launch_dtheta20_min_deg: float = 6.0
    climax_dtheta10_deg: float = 55.0
    # F2 linear 5-bar displacement excess thresholds (ATR units)
    launch_dv10_min: float = 0.50
    launch_dv20_min: float = 0.15
    climax_dv10: float = 2.50
    # Distance overextension threshold between MA20 and MA50/60 midpoint (ATR)
    climax_dist20_5060_atr: float = 4.50


DEFAULT_PARAMS = AccelRel5060Params()


def _compute_sma(arr: np.ndarray, period: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n < period or period <= 0:
        return out
    cs = np.empty(n + 1, dtype=np.float64)
    cs[0] = 0.0
    np.cumsum(arr, out=cs[1:])
    out[period - 1 :] = (cs[period:] - cs[:-period]) / float(period)
    return out


def _compute_atr_sma(h0: np.ndarray, l0: np.ndarray, c0: np.ndarray, period: int = 14) -> np.ndarray:
    n = len(c0)
    if n == 0:
        return np.zeros(0, dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = h0[0] - l0[0]
    if n > 1:
        pc = c0[:-1]
        tr[1:] = np.maximum(
            h0[1:] - l0[1:],
            np.maximum(np.abs(h0[1:] - pc), np.abs(l0[1:] - pc)),
        )
    return _compute_sma(tr, period)


def precompute_ma102035_rel_5060_accel_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    params: AccelRel5060Params = DEFAULT_PARAMS,
) -> Dict[str, Any]:
    """Precompute strictly causal, mirror- & scale-invariant kinematics for `(10,20,35)` vs `(50,60)`."""
    _ = opens
    h = np.asarray(highs, dtype=np.float64)
    l = np.asarray(lows, dtype=np.float64)
    c = np.asarray(closes, dtype=np.float64)
    n = len(c)
    if n == 0:
        empty = np.zeros(0, dtype=np.float64)
        return {
            "n": 0,
            "version": VERSION,
            "params": params,
            "atr": empty,
            "ma0": {p: empty for p in REQUIRED_PERIODS},
            "v5_pos": {p: empty for p in REQUIRED_PERIODS},
            "v5_5060_pos": empty,
            "g10_20_pos": empty,
            "g20_35_pos": empty,
            "g50_60_pos": empty,
            "d_c20_pos": empty,
            "dist20_5060_pos": empty,
            "by_form": {},
        }

    p0 = float(c[0])
    h0 = h - p0
    l0 = l - p0
    c0 = c - p0

    atr = _compute_atr_sma(h0, l0, c0, period=params.atr_period)
    atr_safe = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)

    ma0: Dict[int, np.ndarray] = {p: _compute_sma(c0, p) for p in REQUIRED_PERIODS}
    h_step = int(params.slope_step)
    v5_pos: Dict[int, np.ndarray] = {}
    for p in REQUIRED_PERIODS:
        arr = np.full(n, np.nan, dtype=np.float64)
        if n > h_step:
            with np.errstate(divide="ignore", invalid="ignore"):
                arr[h_step:] = (ma0[p][h_step:] - ma0[p][:-h_step]) / atr_safe[h_step:]
        v5_pos[p] = arr

    v5_5060_pos = 0.5 * (v5_pos[50] + v5_pos[60])
    m5060_mid = 0.5 * (ma0[50] + ma0[60])

    with np.errstate(divide="ignore", invalid="ignore"):
        g10_20_pos = (ma0[10] - ma0[20]) / atr_safe
        g20_35_pos = (ma0[20] - ma0[35]) / atr_safe
        g50_60_pos = (ma0[50] - ma0[60]) / atr_safe
        d_c20_pos = (c0 - ma0[20]) / atr_safe
        dist20_5060_pos = (ma0[20] - m5060_mid) / atr_safe

    ctx: Dict[str, Any] = {
        "n": int(n),
        "version": VERSION,
        "params": params,
        "atr": atr,
        "ma0": ma0,
        "v5_pos": v5_pos,
        "v5_5060_pos": v5_5060_pos,
        "g10_20_pos": g10_20_pos,
        "g20_35_pos": g20_35_pos,
        "g50_60_pos": g50_60_pos,
        "d_c20_pos": d_c20_pos,
        "dist20_5060_pos": dist20_5060_pos,
        "by_form": {},
    }

    for fm in ALL_ACC_FORMULATIONS:
        ctx["by_form"][fm] = {
            1: _scan_side(ctx, 1, fm),
            -1: _scan_side(ctx, -1, fm),
        }
    return ctx


def _scan_side(ctx: Dict[str, Any], sgn: int, formulation: str) -> Dict[str, np.ndarray]:
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    if formulation not in ALL_ACC_FORMULATIONS:
        raise ValueError(f"Unknown formulation: {formulation}")

    n = int(ctx["n"])
    params: AccelRel5060Params = ctx["params"]
    fs = float(sgn)

    v10 = fs * ctx["v5_pos"][10]
    v20 = fs * ctx["v5_pos"][20]
    v35 = fs * ctx["v5_pos"][35]
    v50 = fs * ctx["v5_pos"][50]
    v60 = fs * ctx["v5_pos"][60]
    v5060 = fs * ctx["v5_5060_pos"]

    g10_20 = fs * ctx["g10_20_pos"]
    g20_35 = fs * ctx["g20_35_pos"]
    g50_60 = fs * ctx["g50_60_pos"]
    d_c20 = fs * ctx["d_c20_pos"]
    dist20_5060 = fs * ctx["dist20_5060_pos"]

    valid = (
        np.isfinite(v10)
        & np.isfinite(v20)
        & np.isfinite(v35)
        & np.isfinite(v50)
        & np.isfinite(v60)
        & np.isfinite(g10_20)
        & np.isfinite(g20_35)
        & np.isfinite(g50_60)
        & np.isfinite(d_c20)
        & np.isfinite(dist20_5060)
    )

    # Bounded arctan angles in degrees (-90, +90), strictly singularity-free
    with np.errstate(invalid="ignore"):
        th10 = np.arctan(v10) * RAD_TO_DEG
        th20 = np.arctan(v20) * RAD_TO_DEG
        th35 = np.arctan(v35) * RAD_TO_DEG
        th5060 = np.arctan(v5060) * RAD_TO_DEG
        dth10 = th10 - th5060
        dth20 = th20 - th5060
        dth35 = th35 - th5060

    dv10 = v10 - v5060
    dv20 = v20 - v5060
    dv35 = v35 - v5060

    eps = 1e-12
    # Base eligibility: slow floor rising + inner 10>20 aligned & rising + close on trend side of MA20
    if formulation == ACC_F3_ANGLE_35RELAY_STRICT:
        floor_ok = valid & (v50 > eps) & (v60 > eps) & (g50_60 > eps)
        inner_ok = (g10_20 > eps) & (g20_35 > eps) & (v10 > eps) & (v20 > eps) & (v35 > eps) & (d_c20 > eps)
    else:
        floor_ok = valid & (v50 > eps) & (v60 > eps) & (g50_60 >= params.micro_kiss_floor_atr)
        inner_ok = (g10_20 > eps) & (v10 > eps) & (v20 > eps) & (d_c20 > eps)

    base_active = floor_ok & inner_ok

    state = np.full(n, ACC0_IDLE, dtype=np.int8)

    if formulation in (ACC_F1_ANGLEDIFF_BOUNDED, ACC_F3_ANGLE_35RELAY_STRICT):
        is_decel = base_active & ((dth10 <= eps) | (dth20 <= eps))
        is_pos_div = base_active & (dth10 > eps) & (dth20 > eps)
        fan_order = (dth10 > dth20 + eps) & (dth10 >= params.launch_dtheta10_min_deg) & (dth20 >= params.launch_dtheta20_min_deg)
        oversteep = is_pos_div & ((dth10 >= params.climax_dtheta10_deg) | (dist20_5060 > params.climax_dist20_5060_atr))
        launch = is_pos_div & fan_order & (~oversteep)
        steady = is_pos_div & (~launch) & (~oversteep)
    else:
        # ACC_F2_DIFFVEL_LINEAR
        is_decel = base_active & ((dv10 <= eps) | (dv20 <= eps))
        is_pos_div = base_active & (dv10 > eps) & (dv20 > eps)
        fan_order = (dv10 > dv20 + eps) & (dv10 >= params.launch_dv10_min) & (dv20 >= params.launch_dv20_min)
        oversteep = is_pos_div & ((dv10 >= params.climax_dv10) | (dist20_5060 > params.climax_dist20_5060_atr))
        launch = is_pos_div & fan_order & (~oversteep)
        steady = is_pos_div & (~launch) & (~oversteep)

    state[is_decel] = ACC1_DECEL_CONVERGE
    state[steady] = ACC2_STEADY_CRUISE
    state[launch] = ACC3_LAUNCH_FAN
    state[oversteep] = ACC4_CLIMAX_OVERSTEEP

    is_launch = state == ACC3_LAUNCH_FAN
    is_launch_onset = np.zeros(n, dtype=bool)
    if n > 0:
        is_launch_onset[0] = bool(is_launch[0])
        if n > 1:
            is_launch_onset[1:] = is_launch[1:] & (~is_launch[:-1])

    is_accel_or_steady = (state == ACC2_STEADY_CRUISE) | (state == ACC3_LAUNCH_FAN)

    return {
        "state": state,
        "base_active": base_active,
        "is_launch_fan": is_launch,
        "is_launch_onset": is_launch_onset,
        "is_accel_or_steady": is_accel_or_steady,
        "is_decel_converge": state == ACC1_DECEL_CONVERGE,
        "is_climax_oversteep": state == ACC4_CLIMAX_OVERSTEEP,
        "dtheta_10_deg": dth10,
        "dtheta_20_deg": dth20,
        "dtheta_35_deg": dth35,
        "dv5_10": dv10,
        "dv5_20": dv20,
        "dv5_35": dv35,
        "dist20_5060": dist20_5060,
        "g50_60": g50_60,
    }


def scan_ma102035_rel_5060_accel_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    formulation: str = ACC_F1_ANGLEDIFF_BOUNDED,
) -> Dict[str, np.ndarray]:
    if formulation not in ctx["by_form"]:
        raise ValueError(f"Unknown formulation: {formulation}")
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    return ctx["by_form"][formulation][sgn]


def evaluate_bar_ma102035_rel_5060_accel(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    formulation: str = ACC_F1_ANGLEDIFF_BOUNDED,
) -> Dict[str, Any]:
    res = scan_ma102035_rel_5060_accel_for_side(ctx, sgn, formulation=formulation)
    st = int(res["state"][j])
    return {
        "state": st,
        "state_name": STATE_NAMES[st],
        "is_launch_fan": bool(res["is_launch_fan"][j]),
        "is_launch_onset": bool(res["is_launch_onset"][j]),
        "dtheta_10_deg": float(res["dtheta_10_deg"][j]),
        "dtheta_20_deg": float(res["dtheta_20_deg"][j]),
        "dtheta_35_deg": float(res["dtheta_35_deg"][j]),
        "dv5_10": float(res["dv5_10"][j]),
        "dv5_20": float(res["dv5_20"][j]),
        "dist20_5060": float(res["dist20_5060"][j]),
        "g50_60": float(res["g50_60"][j]),
    }


def make_ma102035_rel_5060_accel_gate(
    ctx: Dict[str, Any],
    *,
    formulation: str = ACC_F1_ANGLEDIFF_BOUNDED,
    allowed_states: Tuple[int, ...] = (ACC3_LAUNCH_FAN,),
) -> Callable[[int, int], bool]:
    allowed = set(int(x) for x in allowed_states)
    by_s = {
        1: scan_ma102035_rel_5060_accel_for_side(ctx, 1, formulation=formulation)["state"],
        -1: scan_ma102035_rel_5060_accel_for_side(ctx, -1, formulation=formulation)["state"],
    }

    def _gate(j: int, sgn: int) -> bool:
        return int(by_s[sgn][j]) in allowed

    return _gate


def REGIME_FN(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    formulation: str = ACC_F1_ANGLEDIFF_BOUNDED,
    params: AccelRel5060Params = DEFAULT_PARAMS,
) -> Dict[str, Any]:
    ctx = precompute_ma102035_rel_5060_accel_context(opens, highs, lows, closes, params=params)
    return {
        "version": VERSION,
        "formulation": formulation,
        "long": scan_ma102035_rel_5060_accel_for_side(ctx, 1, formulation=formulation),
        "short": scan_ma102035_rel_5060_accel_for_side(ctx, -1, formulation=formulation),
        "ctx": ctx,
    }
