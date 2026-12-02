r"""零魔数 20-35 轨道领航再入场入场模块（`orbit2035_lead_reentry_v1` · Run 271 H4B）。

大白话定位：
  在 20/35 均线已经明确顺排且同步推进的中段主升/主跌轨道里，等一次短线回调（前一根 K 线 `MA3` 跌破/反穿 `MA5` 蓄力），
  一旦当前 K 线重新把 `MA3` 拉回 `MA5` 之上、带动 `MA5` 加速，且收盘强势收在双快线与 K 线中点之上，就在当前收盘顺势上车。
  全触发逻辑仅由 7 条纯序关系构成，零浮点魔数阈值。

完整数学公式（纯 OHLC + 纯 SMA，连续 K 线棒序，D-75，原点平移 `p0 = C_0`）：
  令 `s in {+1, -1}` 为方向符号（`+1` 多，`-1` 空）；`O_0, H_0, L_0, C_0` 为减去 `p0 = C[0]` 后的平移价格；
  `MA_k(t) = SMA_k(C_0)(t)`，`TR(t) = max(H_0(t)-L_0(t), |H_0(t)-C_0(t-1)|, |L_0(t)-C_0(t-1)|)`，`ATR14(t) = SMA_14(TR)(t)`。
  一阶速度：`v_k(t) = s * (MA_k(t) - MA_k(t-1))`。

  1. 3 态有限状态机（严格因果，逐棒推进 `t >= 36`）：
     - 轨道在轨判定：`in_orbit(t) := [s * (MA20(t) - MA35(t)) > 0] AND [v20(t) > 0] AND [v35(t) > 0]`。
     - 若 `not in_orbit(t)` 或窗口内存在 NaN：`state <- 0 (S0_OUT_OF_ORBIT)`。
     - 若 `in_orbit(t)` 且 `state == 0`：`state <- 1 (S1_ORBIT_CRUISE)`。
     - 回调蓄力上膛：若 `state == 1` 且 `s * (MA3(t-1) - MA5(t-1)) < 0`：`state <- 2 (S2_PULLBACK_ARMED)`。
  2. 零魔数 7 条纯序触发（`state == 2` 时检验）：
     - (1) `v3(t) > 0`（MA3 顺向抬头）
     - (2) `s * (MA3(t) - MA5(t)) > 0`（MA3 重新站回 MA5 顺侧）
     - (3) `v5(t) > v5(t-1)`（MA5 顺向加速）
     - (4) `s * (C_0(t) - MA3(t)) > 0`（收盘在 MA3 顺侧）
     - (5) `s * (C_0(t) - MA5(t)) > 0`（收盘在 MA5 顺侧）
     - (6) `s * (C_0(t) - O_0(t)) > 0`（顺向实体 K）
     - (7) `s * (2 * C_0(t) - H_0(t) - L_0(t)) > 0`（Signed CLV > 0，收盘强于高低中点）
     触发后状态复位为 `state <- 1`，等待下一次回调再上膛。
  3. 结构止损（纯 OHLC）：
     - 多单：`SL = p0 + min(min_{k in [t-3..t]} L_0(k), MA20(t)) - 1 * tick`
     - 空单：`SL = p0 + max(max_{k in [t-3..t]} H_0(k), MA20(t)) + 1 * tick`
     - 风险底线 `risk >= min_stop_ticks * tick`（默认 `8.0`），宽损过滤 `risk <= max_stop_atr * ATR14(t)`（默认 `2.80`）。

适用范围（Run 271 实证边界）：
  - 仅推荐波段周期 `60m, 120m, 240m, 1d`（独立 `Cap3`: `297t, D57 +80.85R / 2t +76.83R, DD 20.65R, MAR 1.941, 11/15` 品种正）。
  - 严禁直接铺到 `3m..30m` 短周期（震荡磨损严重）。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

import numpy as np


def _sma_causal(arr: np.ndarray, window: int) -> np.ndarray:
    """Strict causal simple moving average (NaN for indices < window - 1)."""
    n = len(arr)
    out = np.full(n, np.nan, dtype=np.float64)
    if window <= 0 or n < window:
        return out
    cs = np.cumsum(np.insert(arr.astype(np.float64), 0, 0.0))
    out[window - 1 :] = (cs[window:] - cs[:-window]) / float(window)
    return out


def precompute_orbit2035_lead_reentry_context(
    o: np.ndarray,
    h: np.ndarray,
    l: np.ndarray,
    c: np.ndarray,
) -> Dict[str, Any]:
    """Precompute origin-shifted OHLC, pure SMAs (3/5/20/35), and SMA14(TR) strictly causally."""
    n = len(c)
    o_f = np.asarray(o, dtype=np.float64)
    h_f = np.asarray(h, dtype=np.float64)
    l_f = np.asarray(l, dtype=np.float64)
    c_f = np.asarray(c, dtype=np.float64)
    p0 = float(c_f[0]) if n > 0 else 0.0
    o0 = o_f - p0
    h0 = h_f - p0
    l0 = l_f - p0
    c0 = c_f - p0

    tr = np.zeros(n, dtype=np.float64)
    if n > 0:
        tr[0] = h0[0] - l0[0]
    if n > 1:
        tr[1:] = np.maximum(
            h0[1:] - l0[1:],
            np.maximum(np.abs(h0[1:] - c0[:-1]), np.abs(l0[1:] - c0[:-1])),
        )
    sma14_tr = _sma_causal(tr, 14)
    mas = {p: _sma_causal(c0, p) for p in (3, 5, 20, 35)}

    return {
        "n": n,
        "p0": p0,
        "o0": o0,
        "h0": h0,
        "l0": l0,
        "c0": c0,
        "tr": tr,
        "sma14_tr": sma14_tr,
        "mas": mas,
    }


def scan_orbit2035_lead_reentry_v1(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    tick: float,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.80,
) -> List[Dict[str, Any]]:
    """Scan single-side (`sgn in {+1, -1}`) signals for `orbit2035_lead_reentry_v1`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be +1 or -1, got {sgn}")
    n = int(ctx["n"])
    if n < 40:
        return []

    s = float(sgn)
    p0 = float(ctx["p0"])
    o0, h0, l0, c0 = ctx["o0"], ctx["h0"], ctx["l0"], ctx["c0"]
    atr = ctx["sma14_tr"]
    m3, m5, m20, m35 = (ctx["mas"][p] for p in (3, 5, 20, 35))

    state = 0  # 0: S0_OUT_OF_ORBIT, 1: S1_ORBIT_CRUISE, 2: S2_PULLBACK_ARMED
    out: List[Dict[str, Any]] = []

    for t in range(36, n):
        if not (
            np.isfinite(m35[t])
            and np.isfinite(m35[t - 1])
            and np.isfinite(m5[t - 2])
            and np.isfinite(atr[t])
        ):
            state = 0
            continue
        v20 = s * (m20[t] - m20[t - 1])
        v35 = s * (m35[t] - m35[t - 1])
        in_orbit = (s * (m20[t] - m35[t]) > 0.0) and (v20 > 0.0) and (v35 > 0.0)
        if not in_orbit:
            state = 0
            continue
        if state == 0:
            state = 1
        if state == 1 and (s * (m3[t - 1] - m5[t - 1]) < 0.0):
            state = 2
        if state == 2:
            v3 = s * (m3[t] - m3[t - 1])
            v5_t = s * (m5[t] - m5[t - 1])
            v5_p = s * (m5[t - 1] - m5[t - 2])
            trig = (
                (v3 > 0.0)
                and (s * (m3[t] - m5[t]) > 0.0)
                and (v5_t > v5_p)
                and (s * (c0[t] - m3[t]) > 0.0)
                and (s * (c0[t] - m5[t]) > 0.0)
                and (s * (c0[t] - o0[t]) > 0.0)
                and (s * (2.0 * c0[t] - h0[t] - l0[t]) > 0.0)
            )
            if trig:
                state = 1
                at_j = float(atr[t])
                if at_j <= 0.0:
                    continue
                if sgn == 1:
                    sw_ext = float(np.min(l0[max(0, t - 3) : t + 1]))
                    rail_ext = min(sw_ext, float(m20[t])) - 1.0 * tick
                    entry_abs = p0 + float(c0[t])
                    sl_abs = p0 + rail_ext
                    rk = entry_abs - sl_abs
                else:
                    sw_ext = float(np.max(h0[max(0, t - 3) : t + 1]))
                    rail_ext = max(sw_ext, float(m20[t])) + 1.0 * tick
                    entry_abs = p0 + float(c0[t])
                    sl_abs = p0 + rail_ext
                    rk = sl_abs - entry_abs

                if rk < min_stop_ticks * tick:
                    rk = min_stop_ticks * tick
                    sl_abs = entry_abs - s * rk
                if rk > max_stop_atr * at_j:
                    continue

                out.append(
                    {
                        "j": int(t),
                        "side": int(sgn),
                        "scale_f": 20,
                        "scale_m": 35,
                        "sub_source": "ORBIT2035_REENTRY",
                        "entry_p": float(entry_abs),
                        "sl_p": float(sl_abs),
                        "risk": float(rk),
                    }
                )
    return out


def scan_orbit2035_lead_reentry_both_sides(
    ctx: Dict[str, Any],
    *,
    tick: float,
    min_stop_ticks: float = 8.0,
    max_stop_atr: float = 2.80,
) -> List[Dict[str, Any]]:
    """Scan both long (+1) and short (-1) signals sorted by `(j, side)`."""
    ev_l = scan_orbit2035_lead_reentry_v1(
        ctx, 1, tick=tick, min_stop_ticks=min_stop_ticks, max_stop_atr=max_stop_atr
    )
    ev_s = scan_orbit2035_lead_reentry_v1(
        ctx, -1, tick=tick, min_stop_ticks=min_stop_ticks, max_stop_atr=max_stop_atr
    )
    out = ev_l + ev_s
    out.sort(key=lambda x: (int(x["j"]), int(x["side"])))
    return out
