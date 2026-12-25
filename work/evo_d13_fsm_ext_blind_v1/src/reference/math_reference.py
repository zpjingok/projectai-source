"""Independent naive brute-force mathematical reference oracle for cross-checking EXT modules & X01-X21.

Pure Python 3.9+ standard library only. Deliberately avoids prefix sums, monotonic deques, or bisect
so every fast production algorithm is cross-verified against a completely independent closed-form oracle.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple


def ref_flat_price_projected_ma(closes_int: Sequence[int], period: int, horizon: int) -> Optional[float]:
    """Simulate flat-price forward rollout by literally appending `horizon` copies of C_t and averaging last `period`."""
    p = int(period)
    k = int(horizon)
    if len(closes_int) < p:
        return None
    ct = int(closes_int[-1])
    extended = list(closes_int[-p:]) + [ct] * k
    return float(sum(extended[-p:])) / float(p)


def ref_deduction_threshold(
    closes_int: Sequence[int],
    period: int,
    horizon: int,
    direction: int,
    atr60_scaled: Optional[float],
) -> Optional[float]:
    p = int(period)
    k = int(horizon)
    if k > p or len(closes_int) < p or atr60_scaled is None or atr60_scaled <= 0.0:
        return None
    rollout = closes_int[-p : len(closes_int) - p + k]
    c_out_bar = float(sum(rollout)) / float(k)
    return float(direction) * (c_out_bar - float(closes_int[-1])) / float(atr60_scaled)


def ref_price_path_window(
    highs_int: Sequence[int],
    lows_int: Sequence[int],
    closes_int: Sequence[int],
    w: int,
    direction: int,
    atr60_scaled: Optional[float],
) -> Dict[str, Optional[float]]:
    """Naive O(W) brute-force reference for CORE.PRICE_PATH_EXTENDED window W."""
    st = len(closes_int)
    if st < w + 1:
        return {k: None for k in ("disp", "plen", "er", "mae", "dd", "rec", "ret_dur")}
    s = int(direction)
    ci = int(closes_int[-1])
    net_int = s * (ci - int(closes_int[st - 1 - w]))
    path_int = sum(abs(int(closes_int[j]) - int(closes_int[j - 1])) for j in range(st - w, st))
    er = 0.0 if path_int == 0 else (float(abs(net_int)) / float(path_int))

    ws = st - w
    if s == 1:
        fav_ext = int(highs_int[ws])
        fav_pos = ws
        adv_ext = int(lows_int[ws])
        for j in range(ws + 1, st):
            if int(highs_int[j]) >= fav_ext:
                fav_ext = int(highs_int[j])
                fav_pos = j
            if int(lows_int[j]) < adv_ext:
                adv_ext = int(lows_int[j])
        dd_i = max(0, fav_ext - ci)
        rec_i = max(0, ci - adv_ext)
        mae_i = max(0, int(closes_int[ws]) - adv_ext)
    else:
        fav_ext = int(lows_int[ws])
        fav_pos = ws
        adv_ext = int(highs_int[ws])
        for j in range(ws + 1, st):
            if int(lows_int[j]) <= fav_ext:
                fav_ext = int(lows_int[j])
                fav_pos = j
            if int(highs_int[j]) > adv_ext:
                adv_ext = int(highs_int[j])
        dd_i = max(0, ci - fav_ext)
        rec_i = max(0, adv_ext - ci)
        mae_i = max(0, adv_ext - int(closes_int[ws]))

    ret_dur = (st - 1) - fav_pos
    if atr60_scaled is not None and atr60_scaled > 0.0:
        return {
            "disp": float(net_int) / float(atr60_scaled),
            "plen": float(path_int) / float(atr60_scaled),
            "er": er,
            "mae": float(mae_i) / float(atr60_scaled),
            "dd": float(dd_i) / float(atr60_scaled),
            "rec": float(rec_i) / float(atr60_scaled),
            "ret_dur": float(ret_dur),
        }
    return {"disp": None, "plen": None, "er": er, "mae": None, "dd": None, "rec": None, "ret_dur": float(ret_dur)}


def ref_kendall_tau_a(ma_vals: Dict[int, float], direction: int) -> Optional[float]:
    ps = sorted(ma_vals.keys())
    m = len(ps)
    if m < 2:
        return None
    tot = 0
    for i in range(m):
        for j in range(i + 1, m):
            diff = float(direction) * (ma_vals[ps[i]] - ma_vals[ps[j]])
            if diff > 0.0:
                tot += 1
            elif diff < 0.0:
                tot -= 1
    return float(tot) / float(m * (m - 1) // 2)


def build_analytical_linear_history(
    *,
    length: int,
    base_price_int: int = 10000000,
    slope_per_bar_int: int = 1000,
) -> List[int]:
    """Deterministic closed-form linear history C[i] = base + i * slope for fast MA120-600 X17-X21 verification.

    Exact theoretical MA_p at index t (t >= p - 1) is C[t] - (p - 1) * slope / 2.
    """
    return [int(base_price_int) + i * int(slope_per_bar_int) for i in range(int(length))]


def theoretical_linear_ma(base_price_int: int, slope_per_bar_int: int, t: int, period: int) -> float:
    return float(base_price_int + t * slope_per_bar_int) - 0.5 * float(period - 1) * float(slope_per_bar_int)
