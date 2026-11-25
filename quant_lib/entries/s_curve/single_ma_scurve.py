"""Atomic Lego 3 (`D-59`): Scale-invariant Single-MA S-Curve detector (`single_ma_scurve.py`).

Exact Mathematical Formulation (for arbitrary integer period `p >= 3`, no `f <= 10` cap):
  An S-curve on a single moving average `SMA_p` is composed of `[Line ->] NegArc (A_cap) + PosArc (A_cup)`
  in normalized directional velocity space `u_p(t) = side * (SMA_p(t) - SMA_p(t-1)) / ATR_14(t)`:
    1. Inflection turn at bar `j`:
         `u_p[j] > 0.005`
       and velocity valley `i_min = argmin(u_p[lo_val : j])` within `r_max = max(3, round(0.50 * p))`
       satisfies recovery impulse:
         `(u_p[j] - u_min) * sqrt(p) >= 0.14`
       plus anti-window-drop-echo price guard:
         `not (s_c[j] < s_ma[j] and s_c[j] <= s_c[i_min])`
    2. Stage-1 velocity peak `i_max = argmax(u_p[i_min - d_max : i_min - d_min + 1])`
       with `d_min = max(2, floor(0.45 * p))`, `d_max = max(6, ceil(1.55 * p))`:
         `u_max * sqrt(p) >= 0.85`                        (random-walk normalized impulse threshold)
         `rho_v = u_min / u_max in [-0.65, +0.22]`       (unifies Flat/Micro-Dip/Deep-Dip S in velocity space)
    3. Total duration & anti-V-reversal guards:
       Walk back `i_t0` from `i_max` while `u_p > 0.05 / sqrt(p)` (bounded by `ceil(1.50 * p)`):
         `tot = j - i_t0 in [max(5, floor(1.05 * p)), max(12, ceil(2.95 * p))]`
       And MA position retracement strictly `< 35%` of Stage-1 gain (`ma_gain > 0.15 * ATR_14[j]`):
         `ma_ret = (ma_pk - ma_dip) / ma_gain < 0.35`   (rejects V-reversals; handed to `arc.py` instead)
    4. Continuous subtype split (for downstream route separation `D-76`):
         `SHALLOW_S` if `(rho_v > -0.12 and ma_ret <= 0.04)` else `DEEP_S`
    5. Structure stop loss (pure OHLC swing over `[i_max .. j]` +/- `0.10 * ATR_14[j]`,
       exact under `P' = K - P` affine mirror).

Plain-Chinese meaning & failure boundary:
  - 在看什么：任意一条均线 `MA(p)`（`5/10/20/35/60` 通用）自己走完“直线蓄速 -> 减速凹谷 -> 拐头再起”的完整 S 弯确认点。
  - 怎么算：用速度谷 `rho_v = u_min / u_max` 统一抓住浅 S（均线不翻负）和深 S（均线真实回凹 10%~20%），再用 `rho_v` 标出 `SHALLOW_S` 与 `DEEP_S` 供上层分路。
  - 什么时候会错：退窗回声导致价格死横盘而均线微翘（靠价格突破/站上均线过滤）；深度回撤 >=35% 属于圆弧反转而非顺势 S（已被 `ma_ret < 0.35` 踢给 `arc.py`）。
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Sequence

import numpy as np

from quant_lib.regimes.ma_primitives import (
    ensure_period,
    precompute_ma_primitives_context,
)


def evaluate_bar_scurve(
    ctx: Dict[str, Any], p: int, j: int, side: int
) -> Dict[str, Any] | None:
    """Evaluate single-MA S-curve inflection trigger on bar `j` for period `p` and direction `side`."""
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    p_int = int(p)
    n = int(ctx["n"])
    if j < p_int + 6 or j >= n:
        return None

    kin = ensure_period(ctx, p_int)
    atr: np.ndarray = ctx["atr"]
    v: np.ndarray = kin["v"]
    ma_rel: np.ndarray = kin["ma_rel"]
    c_rel: np.ndarray = ctx["c_rel"]
    h_rel: np.ndarray = ctx["h_rel"]
    l_rel: np.ndarray = ctx["l_rel"]

    if not (np.isfinite(v[j]) and np.isfinite(ma_rel[j]) and np.isfinite(atr[j]) and atr[j] > 0.0):
        return None

    sgn = float(side)
    u = sgn * v
    u_j = float(u[j])
    if u_j <= 0.005:
        return None

    s_ma = sgn * ma_rel
    s_c = sgn * c_rel
    s_l = l_rel if side == 1 else -h_rel
    sp = float(kin["sqrt_p"])

    # 1. Velocity valley strictly before j
    r_max = max(3, int(round(0.50 * float(p_int))))
    lo_val = max(p_int + 2, j - r_max)
    seg_val = u[lo_val:j]
    if len(seg_val) == 0 or np.all(np.isnan(seg_val)):
        return None
    i_min = lo_val + int(np.nanargmin(seg_val))
    u_min = float(u[i_min])

    if (u_j - u_min) * sp < 0.14:
        return None
    # Anti-window-drop-echo guard: price cannot still be below both MA_p and valley close
    if float(s_c[j]) < float(s_ma[j]) and float(s_c[j]) <= float(s_c[i_min]):
        return None

    # 2. Stage-1 velocity peak
    d_min = max(2, int(math.floor(0.45 * float(p_int))))
    d_max = max(6, int(math.ceil(1.55 * float(p_int))))
    lo_pk = max(p_int + 1, i_min - d_max)
    hi_pk = i_min - d_min + 1
    if hi_pk <= lo_pk:
        return None
    seg_pk = u[lo_pk:hi_pk]
    if np.all(np.isnan(seg_pk)):
        return None
    i_max = lo_pk + int(np.nanargmax(seg_pk))
    u_max = float(u[i_max])

    if u_max * sp < 0.85:
        return None

    rho_v = u_min / u_max
    if rho_v > 0.22 or rho_v < -0.65:
        return None

    # 3. Stage-1 launch start t0 & total duration bounds
    i_t0 = i_max
    max_up = max(5, int(math.ceil(1.50 * float(p_int))))
    thr_t0 = 0.05 / sp
    while (
        i_t0 > p_int + 1
        and (i_max - i_t0) < max_up
        and np.isfinite(u[i_t0 - 1])
        and float(u[i_t0 - 1]) > thr_t0
    ):
        i_t0 -= 1

    tot = j - i_t0
    tot_min = max(5, int(math.floor(1.05 * float(p_int))))
    tot_max = max(12, int(math.ceil(2.95 * float(p_int))))
    if tot < tot_min or tot > tot_max:
        return None

    # 4. Anti-V-reversal MA retracement guard
    ma_t0 = float(s_ma[i_t0])
    i_mapk = i_t0 + int(np.nanargmax(s_ma[i_t0 : i_min + 2]))
    ma_pk = float(s_ma[i_mapk])
    ma_dip = float(np.nanmin(s_ma[i_mapk : j + 1]))
    ma_gain = ma_pk - ma_t0
    atr_j = float(atr[j])
    if ma_gain <= 0.15 * atr_j:
        return None
    ma_ret = max(0.0, (ma_pk - ma_dip) / ma_gain)
    if ma_ret >= 0.35:
        return None

    subtype = "SHALLOW_S" if (rho_v > -0.12 and ma_ret <= 0.04) else "DEEP_S"
    sl_rel = float(np.min(s_l[i_max : j + 1])) - 0.10 * atr_j
    p0 = float(ctx["p0"])
    sl_price = (p0 + sl_rel) if side == 1 else (p0 - sl_rel)

    return {
        "j": int(j),
        "sig_idx": int(j),
        "side": int(side),
        "p": p_int,
        "t0": int(i_t0),
        "i_max": int(i_max),
        "i_min": int(i_min),
        "tot": int(tot),
        "dn": int(i_min - i_max),
        "re": int(j - i_min),
        "u_max": round(u_max, 4),
        "u_min": round(u_min, 4),
        "u_j": round(u_j, 4),
        "rho_v": round(rho_v, 3),
        "ma_ret": round(ma_ret, 4),
        "subtype": subtype,
        "sl_price": float(sl_price),
    }


def scan_single_ma_scurve(
    ctx: Dict[str, Any],
    p: int,
    side: int | None = None,
    *,
    dedup_same_valley: bool = True,
) -> List[Dict[str, Any]]:
    """Scan causal single-MA S-curve inflection triggers across `[0 .. n-1]` for period `p`."""
    p_int = int(p)
    ensure_period(ctx, p_int)
    n = int(ctx["n"])
    sides = (1, -1) if side is None else (int(side),)
    cooldown = max(2, p_int // 4)
    val_tol = max(1, p_int // 4)

    events: List[Dict[str, Any]] = []
    for sgn in sides:
        last_imax = -999999
        last_imin = -999999
        last_j = -999999
        for j in range(p_int + 6, n):
            ev = evaluate_bar_scurve(ctx, p_int, j, sgn)
            if ev is None:
                continue
            if dedup_same_valley:
                if (
                    int(ev["i_max"]) == last_imax
                    or abs(int(ev["i_min"]) - last_imin) <= val_tol
                    or (j - last_j) < cooldown
                ):
                    continue
                last_imax = int(ev["i_max"])
                last_imin = int(ev["i_min"])
                last_j = j
            events.append(ev)

    events.sort(key=lambda x: (x["j"], -x["side"]))
    return events


def detect_signals(
    bars: Sequence[Dict[str, Any]],
    *,
    p: int = 20,
    side: int | None = None,
    dedup_same_valley: bool = True,
) -> List[Dict[str, Any]]:
    """Standalone wrapper building context from `bars` and returning `scan_single_ma_scurve` hits."""
    o = [float(b["open"]) for b in bars]
    h = [float(b["high"]) for b in bars]
    l = [float(b["low"]) for b in bars]
    c = [float(b["close"]) for b in bars]
    ctx = precompute_ma_primitives_context(o, h, l, c, periods=(int(p),))
    return scan_single_ma_scurve(ctx, int(p), side=side, dedup_same_valley=dedup_same_valley)


__all__ = ["evaluate_bar_scurve", "scan_single_ma_scurve", "detect_signals"]
