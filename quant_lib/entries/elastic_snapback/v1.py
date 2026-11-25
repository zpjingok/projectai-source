"""独立均值回归 / 极拉橡胶带超伸反抽入场模块 (`v1`, D-72 / D-75 / D-77).

数学公式与白话含义（纯 OHLC、连续 K 线棒序、零自然时间参数、严格因果与仿射镜像不变）:
  完全独立于 S 弯趋势家族的另一类高胜率物种——在价格脱离短期均值极限拉扯并出现衰减首 K 时反向介入。
  初始止损（固定 3 棒极值外 1 tick，最小止损 min_stop_ticks = 8.0）:
    - 做多止损 sl = min(l[j-2 : j+1]) - tick；做空止损 sl = max(h[j-2 : j+1]) + tick；risk = |c[j] - sl|。
  3 种对比入场口径 (`MR_VARIANTS`):
    1. MR1_PDK_Snapback:
       直接复用冻结 `quant_lib/exits/parabolic_danger_k/v1.py` (`F1_ElasticSnapback`, cooldown=4)，
       在极拉高潮破层流首 K 反手入场（原高潮多 -> 开空，原高潮空 -> 开多）。
    2. MR2_ZScore_Rej:
       20 棒收盘标准差偏移 |c[j] - SMA20[j]| / STD20[j] >= 2.2，且当根出现反向实体或 >= 35% 反向长影线拒绝，
       同方向冷却 4 棒（不依赖 PDK 规则的纯统计均值回归对照）。
    3. MR3_PDK_WithMacroRiver:
       仅保留与宏观大河同向的 `MR1_PDK_Snapback`（`compute_pro_river_mask(o, h, l, c, entry_side) == True`），
       专抓“顺大势背景下的逆大河急冲反抽”回归主趋势。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.exits.fast_scalp_exit.v1 import compute_pro_river_mask
from quant_lib.exits.parabolic_danger_k import v1 as pdk

VERSION = "1.0.0-mr"

MR_VARIANTS: Tuple[str, ...] = (
    "MR1_PDK_Snapback",
    "MR2_ZScore_Rej",
    "MR3_PDK_WithMacroRiver",
)


def _compute_rolling_std(arr: np.ndarray, p: int) -> np.ndarray:
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if n >= p:
        win = sliding_window_view(arr.astype(np.float64), window_shape=p)
        out[p - 1 :] = np.std(win, axis=1)
    return out


def _build_entry_record(
    j: int,
    entry_side: int,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    tick: float,
    min_stop_ticks: float,
    variant: str,
) -> Dict[str, Any] | None:
    lo_idx = max(0, j - 2)
    entry_p = float(c[j])
    if entry_side == 1:
        sl_p = float(np.min(l[lo_idx : j + 1])) - tick
        risk = entry_p - sl_p
    else:
        sl_p = float(np.max(h[lo_idx : j + 1])) + tick
        risk = sl_p - entry_p

    if not (math.isfinite(sl_p) and sl_p > 0.0 and math.isfinite(risk) and risk >= 2.0 * tick):
        return None
    if (risk / tick) + 1e-9 < float(min_stop_ticks):
        return None
    return {
        "sig_idx": int(j),
        "entry_idx": int(j),
        "side": int(entry_side),
        "entry_p": entry_p,
        "sl_price": sl_p,
        "risk": risk,
        "stop_ticks": round(risk / tick, 2),
        "variant": variant,
    }


def scan_elastic_snapback(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
    *,
    tick: float = 1.0,
    min_stop_ticks: float = 8.0,
    variant: str = "MR1_PDK_Snapback",
    min_j: int = 0,
) -> List[Dict[str, Any]]:
    """Strictly causal, affine-mirror-invariant mean-reversion entry scanner."""
    if variant not in MR_VARIANTS:
        raise ValueError(f"Unsupported variant={variant}; expected one of {MR_VARIANTS}")

    n = len(c)
    if n < 30 or not (math.isfinite(tick) and tick > 0.0):
        return []

    out: List[Dict[str, Any]] = []
    if variant in ("MR1_PDK_Snapback", "MR3_PDK_WithMacroRiver"):
        pro_by_side = (
            {sd: compute_pro_river_mask(o, h, l, c, sd) for sd in (1, -1)}
            if variant == "MR3_PDK_WithMacroRiver"
            else None
        )
        for climax_side in (1, -1):
            entry_side = -climax_side
            pdk_hits = pdk.scan_parabolic_danger_k(
                o, h, l, c, climax_side,
                tick=tick, min_atr_ticks=6.0, variant="F1_ElasticSnapback", cooldown=4, min_j=min_j,
            )
            for hit in pdk_hits:
                j = int(hit["sig_idx"])
                if j >= n - 1:
                    continue
                if pro_by_side is not None and not bool(pro_by_side[entry_side][j]):
                    continue
                rec = _build_entry_record(j, entry_side, h, l, c, tick, min_stop_ticks, variant)
                if rec is not None:
                    out.append(rec)
    else:
        p0 = float(c[0])
        o0 = o.astype(np.float64) - p0
        h0 = h.astype(np.float64) - p0
        l0 = l.astype(np.float64) - p0
        c0 = c.astype(np.float64) - p0
        ma20 = pdk.compute_sma(c0, 20)
        std20 = _compute_rolling_std(c0, 20)
        last_j = {1: -999, -1: -999}
        start_j = max(25, int(min_j))
        for j in range(start_j, n - 1):
            sd_v = float(std20[j])
            m_v = float(ma20[j])
            if not (math.isfinite(sd_v) and sd_v > 1e-9 and math.isfinite(m_v)):
                continue
            z_val = (float(c0[j]) - m_v) / sd_v
            rng = max(float(h0[j] - l0[j]), 1e-12)
            upper_wick = float(h0[j] - max(o0[j], c0[j])) / rng
            lower_wick = float(min(o0[j], c0[j]) - l0[j]) / rng

            if z_val >= 2.2 and ((c0[j] < o0[j]) or (upper_wick >= 0.35)):
                if (j - last_j[-1]) > 4:
                    rec = _build_entry_record(j, -1, h, l, c, tick, min_stop_ticks, variant)
                    if rec is not None:
                        out.append(rec)
                        last_j[-1] = j
            if z_val <= -2.2 and ((c0[j] > o0[j]) or (lower_wick >= 0.35)):
                if (j - last_j[1]) > 4:
                    rec = _build_entry_record(j, 1, h, l, c, tick, min_stop_ticks, variant)
                    if rec is not None:
                        out.append(rec)
                        last_j[1] = j

    out.sort(key=lambda r: (int(r["sig_idx"]), int(r["side"])))
    return out
