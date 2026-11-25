"""S弯快进快出 / R4低效区收紧止盈解耦出场引擎 (`v1`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  设方向镜像投影（做多 +P，做空 -P）与原点偏移价 c0_m = side * (c - c[0]):
    - ma3_0 = SMA(c0_m, 3), ma5_0 = SMA(c0_m, 5), atr_eff = ATR_eff(h0_m, l0_m, c0_m)
    - opp_ts_sweep[t] = 反向 Turtle Soup 20K 假破收回单棒信号（做多取 bear_sweep，做空取 bull_sweep）
    - compute_pro_river_mask: MA120 > MA168 > MA300 且 MA20 > MA120 且 MA35 > MA168 且 s120 >= -0.02（与 core_v1 顺大河一致）
  7 档独立出场策略（在保持原入场信号与原止损 R 不变下，严格先查止损再查止盈）:
    0. Base              : 原基线 StepBE_No48 / Wait3R_No48（无48K强平，+1.4R抬-0.35R / +2R保本 / >=3R 3ATR吊灯）
    1. X1_FixTP15        : 固定 +1.5R 触价止盈（不追求肥尾，搏高胜率）
    2. X2_FixTP20        : 固定 +2.0R 触价止盈
    3. X3_HalfTP15_BE    : 浮盈触 +1.5R 先平半仓并从下一根起把剩余半仓止损移至保本净位，其余跟 Base 吊灯
    4. X4_MA3CrossMA5_Prof: 曾经浮盈 >= +0.8R 且当前收盘仍盈利时，MA3 反向穿破 MA5 立刻收盘全平
    5. X5_TSoup_Prof     : 曾经浮盈 >= +0.8R 且当前收盘仍盈利时，出现反向 Turtle Soup 假突破收回立刻全平
    6. X6_FastCombo      : X2(+2.0R固定止盈) 与 X4(MA3反穿MA5) 与 X5(反向Turtle Soup) 三者先到先走
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Dict, Tuple

import numpy as np

from quant_lib.exits.parabolic_danger_k import v1 as pdk
from quant_lib.regimes.turtle_soup_state import v1 as tsoup

VERSION = "1.0.0-fse"

FAST_EXIT_POLICIES: Tuple[str, ...] = (
    "Base",
    "X1_FixTP15",
    "X2_FixTP20",
    "X3_HalfTP15_BE",
    "X4_MA3CrossMA5_Prof",
    "X5_TSoup_Prof",
    "X6_FastCombo",
)


def compute_pro_river_mask(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
) -> np.ndarray:
    """Causal affine-mirror-invariant pro-river mask matching `core_v1` river state."""
    _ = o
    n = len(c)
    mask = np.zeros(n, dtype=bool)
    if n < 300:
        return mask

    p0 = float(c[0])
    s = float(side)
    c0 = c.astype(np.float64) - p0
    atr = pdk.compute_atr14(h.astype(np.float64) - p0, l.astype(np.float64) - p0, c0)

    m20 = s * pdk.compute_sma(c0, 20)
    m35 = s * pdk.compute_sma(c0, 35)
    m120 = s * pdk.compute_sma(c0, 120)
    m168 = s * pdk.compute_sma(c0, 168)
    m300 = s * pdk.compute_sma(c0, 300)

    s120 = np.zeros(n, dtype=np.float64)
    valid_s120 = (
        np.isfinite(m120[3:])
        & np.isfinite(m120[:-3])
        & np.isfinite(atr[3:])
        & (atr[3:] > 0.0)
    )
    with np.errstate(divide="ignore", invalid="ignore"):
        s120_slice = (m120[3:] - m120[:-3]) / np.where(atr[3:] > 0.0, atr[3:], np.nan)
    s120[3:] = np.where(valid_s120, s120_slice, 0.0)

    valid = (
        (np.arange(n) >= 60)
        & np.isfinite(atr)
        & (atr > 0.0)
        & np.isfinite(m20)
        & np.isfinite(m35)
        & np.isfinite(m120)
        & np.isfinite(m168)
        & np.isfinite(m300)
    )
    pro_order = (m120 > m168) & (m168 > m300)
    above_river = (m20 > m120) & (m35 > m168)
    mask[valid] = pro_order[valid] & above_river[valid] & (s120[valid] >= -0.02)
    return mask


def precompute_fast_exit_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
    *,
    ts_masks: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """Precompute mirror-invariant OHLC arrays, MA3/MA5, ATR_eff, and opposite Turtle Soup sweeps."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side}")

    o_f = o.astype(np.float64)
    h_f = h.astype(np.float64)
    l_f = l.astype(np.float64)
    c_f = c.astype(np.float64)
    p0 = float(c_f[0]) if len(c_f) > 0 else 0.0

    if side == 1:
        o_mir, h_mir, l_mir, c_mir = o_f, h_f, l_f, c_f
        o0_m, h0_m, l0_m, c0_m = o_f - p0, h_f - p0, l_f - p0, c_f - p0
    else:
        o_mir, h_mir, l_mir, c_mir = -o_f, -l_f, -h_f, -c_f
        o0_m, h0_m, l0_m, c0_m = p0 - o_f, p0 - l_f, p0 - h_f, p0 - c_f

    atr_eff = pdk.compute_atr_eff(h0_m, l0_m, c0_m)
    ma3_0 = pdk.compute_sma(c0_m, 3)
    ma5_0 = pdk.compute_sma(c0_m, 5)

    tm = ts_masks if ts_masks is not None else tsoup.precompute_turtle_soup_masks(o_f, h_f, l_f, c_f)
    opp_ts_sweep = tm["bear_sweep"] if side == 1 else tm["bull_sweep"]

    return {
        "side": int(side),
        "p0": p0,
        "o_mir": o_mir,
        "h_mir": h_mir,
        "l_mir": l_mir,
        "c_mir": c_mir,
        "o0_m": o0_m,
        "h0_m": h0_m,
        "l0_m": l0_m,
        "c0_m": c0_m,
        "atr_eff": atr_eff,
        "ma3_0": ma3_0,
        "ma5_0": ma5_0,
        "opp_ts_sweep": opp_ts_sweep,
    }


def simulate_fast_scalp_exit_causal(
    fctx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    policy: str = "Base",
    base_exit_mode: str = "StepBE_No48",
) -> Dict[str, Any]:
    """Strictly causal fast-scalp / tight-TP exit simulator."""
    if policy not in FAST_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy}; expected one of {FAST_EXIT_POLICIES}")

    o_mir = fctx["o_mir"]
    h_mir = fctx["h_mir"]
    l_mir = fctx["l_mir"]
    c_mir = fctx["c_mir"]
    h0_m = fctx["h0_m"]
    c0_m = fctx["c0_m"]
    atr_eff = fctx["atr_eff"]
    ma3_0 = fctx["ma3_0"]
    ma5_0 = fctx["ma5_0"]
    opp_ts_sweep = fctx["opp_ts_sweep"]

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c_mir[j_entry])
    entry_p0 = float(c0_m[j_entry])
    atr_j = float(atr_eff[j_entry]) if np.isfinite(atr_eff[j_entry]) and atr_eff[j_entry] > 0.0 else 1.0

    sl_p = float(sl_price) if side == 1 else -float(sl_price)
    be_net = entry_p + max(0.15 * r_denom, 2.0 * tick)

    use_stepbe = base_exit_mode == "StepBE_No48"
    best_fav = 0.0
    final_p = entry_p
    final_i = j_entry
    be_i: int | None = None
    leg1_done = False
    leg1_r = 0.0
    reason = "end_horizon"
    end_lim = min(j_entry + 9999, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_mir[cur_i])
        hm = float(h_mir[cur_i])
        lm = float(l_mir[cur_i])
        cm = float(c_mir[cur_i])
        hm0 = float(h0_m[cur_i])
        cm0 = float(c0_m[cur_i])
        at_cur = float(atr_eff[cur_i]) if np.isfinite(atr_eff[cur_i]) and atr_eff[cur_i] > 0.0 else atr_j

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        fav = hm0 - entry_p0
        if fav > best_fav:
            best_fav = fav
        final_p, final_i = cm, cur_i

        # Intrabar fixed TP checks (conservatively checked AFTER stop checks on same bar)
        if policy == "X1_FixTP15" and fav >= 1.5 * r_denom:
            final_p, final_i, reason = entry_p + 1.5 * r_denom, cur_i, "fix_tp_15"
            break
        if policy in ("X2_FixTP20", "X6_FastCombo") and fav >= 2.0 * r_denom:
            final_p, final_i, reason = entry_p + 2.0 * r_denom, cur_i, "fix_tp_20"
            break
        if policy == "X3_HalfTP15_BE" and (not leg1_done) and fav >= 1.5 * r_denom:
            leg1_done = True
            leg1_r = 1.5
            if be_net > sl_p:
                sl_p = be_net
            if be_i is None:
                be_i = cur_i

        # Base StepBE / Chandelier ratchet (effective NEXT bar)
        if use_stepbe:
            if best_fav >= 2.0 * r_denom:
                if be_net > sl_p:
                    sl_p = be_net
                    if be_i is None:
                        be_i = cur_i
            elif best_fav >= 1.4 * r_denom:
                cand_half = entry_p - 0.35 * r_denom
                if cand_half > sl_p:
                    sl_p = cand_half

        if best_fav >= 3.0 * r_denom:
            cand_sl = (entry_p + best_fav) - 3.0 * at_cur
            if cand_sl > sl_p:
                sl_p = cand_sl
                if be_i is None and sl_p >= entry_p:
                    be_i = cur_i

        if policy in ("X4_MA3CrossMA5_Prof", "X5_TSoup_Prof", "X6_FastCombo"):
            if best_fav >= 0.8 * r_denom and (cm0 - entry_p0) > 0.0:
                hit_ma35 = (
                    policy in ("X4_MA3CrossMA5_Prof", "X6_FastCombo")
                    and math.isfinite(float(ma3_0[cur_i]))
                    and math.isfinite(float(ma5_0[cur_i]))
                    and float(ma3_0[cur_i]) < float(ma5_0[cur_i])
                )
                hit_ts = (
                    policy in ("X5_TSoup_Prof", "X6_FastCombo")
                    and bool(opp_ts_sweep[cur_i])
                )
                if hit_ts:
                    final_p, final_i, reason = cm, cur_i, "tsoup_prof"
                    break
                if hit_ma35:
                    final_p, final_i, reason = cm, cur_i, "ma3_x_ma5_prof"
                    break

    leg2_r = (final_p - entry_p) / r_denom
    gross_r = (0.5 * leg1_r + 0.5 * leg2_r) if leg1_done else leg2_r
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": int(be_i) if be_i is not None else None,
        "breakeven_close_ts": int(times_c[be_i]) if be_i is not None else None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": "half15+" + reason if leg1_done else reason,
        "mfe_r": float(best_fav / r_denom),
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
    }
