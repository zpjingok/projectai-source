"""均值回归目标止盈解耦出场引擎 (`v1`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  针对超伸反抽入场，每根先查初始止损（om <= sl_p -> sl_gap, lm <= sl_p -> sl_normal），
  未破止损再查动态均值目标或固定目标，最多持仓 max_hold_bars = 12 根强制收盘平仓 (`time_12b`)。
  4 档出场策略 (`MEANREV_EXIT_POLICIES`):
    1. M1_TP_MA10 : 目标价 = 上一根已收盘完成的 MA10[cur_i - 1]（严格无当根前视），且须优于入场价
    2. M2_TP_MA20 : 目标价 = 上一根已收盘完成的 MA20[cur_i - 1]
    3. M3_Fix10R  : 固定 +1.0R 触价止盈
    4. M4_Fix15R  : 固定 +1.5R 触价止盈
"""
from __future__ import annotations

import datetime as dt
import math
from typing import Any, Dict, Tuple

import numpy as np

from quant_lib.exits.parabolic_danger_k import v1 as pdk

VERSION = "1.0.0-mrt"

MEANREV_EXIT_POLICIES: Tuple[str, ...] = (
    "M1_TP_MA10",
    "M2_TP_MA20",
    "M3_Fix10R",
    "M4_Fix15R",
)


def precompute_meanrev_exit_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    side: int,
) -> Dict[str, Any]:
    """Precompute mirror-invariant OHLC and SMA10/SMA20 arrays for mean-reversion exits."""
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
        "ma10_0": pdk.compute_sma(c0_m, 10),
        "ma20_0": pdk.compute_sma(c0_m, 20),
    }


def simulate_meanrev_exit_causal(
    mctx: Dict[str, Any],
    j_entry: int,
    max_idx: int,
    side: int,
    sl_price: float,
    risk_denom: float,
    cost_info: Dict[str, float],
    times_c: np.ndarray,
    *,
    policy: str = "M1_TP_MA10",
    max_hold_bars: int = 12,
) -> Dict[str, Any]:
    """Strictly causal mean-reversion target / fixed-R / time-stop exit simulator."""
    if policy not in MEANREV_EXIT_POLICIES:
        raise ValueError(f"Unsupported policy={policy}; expected one of {MEANREV_EXIT_POLICIES}")

    o_mir = mctx["o_mir"]
    h_mir = mctx["h_mir"]
    l_mir = mctx["l_mir"]
    c_mir = mctx["c_mir"]
    o0_m = mctx["o0_m"]
    h0_m = mctx["h0_m"]
    c0_m = mctx["c0_m"]
    ma10_0 = mctx["ma10_0"]
    ma20_0 = mctx["ma20_0"]

    tick = float(cost_info["tick"])
    r_denom = max(float(risk_denom), tick)
    entry_p = float(c_mir[j_entry])
    entry_p0 = float(c0_m[j_entry])
    sl_p = float(sl_price) if side == 1 else -float(sl_price)

    final_p = entry_p
    final_i = j_entry
    reason = "end_horizon"
    end_lim = min(j_entry + max_hold_bars, max_idx)

    for cur_i in range(j_entry + 1, end_lim + 1):
        om = float(o_mir[cur_i])
        lm = float(l_mir[cur_i])
        cm = float(c_mir[cur_i])
        om0 = float(o0_m[cur_i])
        hm0 = float(h0_m[cur_i])

        if om <= sl_p:
            final_p, final_i, reason = om, cur_i, "sl_gap"
            break
        if lm <= sl_p:
            final_p, final_i, reason = sl_p, cur_i, "sl_normal"
            break

        if policy in ("M1_TP_MA10", "M2_TP_MA20"):
            tgt0 = float(ma10_0[cur_i - 1] if policy == "M1_TP_MA10" else ma20_0[cur_i - 1])
            lbl = "tp_ma10" if policy == "M1_TP_MA10" else "tp_ma20"
            if math.isfinite(tgt0) and tgt0 > entry_p0:
                if om0 >= tgt0:
                    final_p, final_i, reason = om, cur_i, f"{lbl}_gap"
                    break
                if hm0 >= tgt0:
                    final_p, final_i, reason = entry_p + (tgt0 - entry_p0), cur_i, lbl
                    break
        elif policy == "M3_Fix10R":
            if hm0 >= entry_p0 + 1.0 * r_denom:
                final_p, final_i, reason = entry_p + 1.0 * r_denom, cur_i, "tp_fix_10r"
                break
        elif policy == "M4_Fix15R":
            if hm0 >= entry_p0 + 1.5 * r_denom:
                final_p, final_i, reason = entry_p + 1.5 * r_denom, cur_i, "tp_fix_15r"
                break

        final_p, final_i = cm, cur_i
        if (cur_i - j_entry) >= max_hold_bars:
            reason = f"time_{max_hold_bars}b"
            break

    gross_r = (final_p - entry_p) / r_denom
    c_1t_r = float(cost_info["pure_1t_price"]) / r_denom
    c_2t_r = float(cost_info["pure_2t_price"]) / r_denom
    d_e = dt.datetime.fromtimestamp(int(times_c[j_entry]), tz=dt.timezone.utc).date()
    d_x = dt.datetime.fromtimestamp(int(times_c[final_i]), tz=dt.timezone.utc).date()
    c_d57_r = float(cost_info["d57_price"] if d_e == d_x else cost_info["d57_on_price"]) / r_denom

    return {
        "exit_idx": int(final_i),
        "exit_close_ts": int(times_c[final_i]),
        "breakeven_idx": None,
        "breakeven_close_ts": None,
        "bars_held": int(final_i - j_entry),
        "exit_reason": reason,
        "gross_r": float(gross_r),
        "net_1t_r": float(gross_r - c_1t_r),
        "net_2t_r": float(gross_r - c_2t_r),
        "net_d57_r": float(gross_r - c_d57_r),
    }
