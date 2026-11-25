"""Atomic Lego 1 (`D-59`): Single-MA Straight-Line Cruise detector (`line.py`).

Exact Mathematical Formulation (for arbitrary integer period `p >= 3`):
  Let `v_tilde(t) = sqrt(p) * (SMA_p(t) - SMA_p(t-1)) / ATR_14(t)`,
  `v_bar(t) = SMA_{k_sm}(v_tilde)` with `k_sm = max(1, floor(0.10 * p))`,
  `a_tilde(t) = p * (v_bar(t) - v_bar(t - h_p)) / h_p` with `h_p = max(2, floor(0.25 * p))`.

  For direction `sgn in (+1, -1)` let `u_bar = sgn * v_bar`, `u_tilde = sgn * v_tilde`, `alpha = sgn * a_tilde`.
  A single MA `p` is in a directional straight cruise (`LINE_UP` / `LINE_DOWN`) at bar `i` iff:
    1. `u_bar[i] >= 0.22` and `u_tilde[i] >= 0.15`   (clear directional velocity above 1/sqrt(p) noise floor)
    2. `alpha[i] >= -1.20`                           (not curving sharply against trend direction)
    3. `u_bar[i] >= 0.45 * max(u_bar[max(0, i-h_p) : i+1])`  (sustained speed retention over chord h_p)

  Auxiliary flags:
    - `overfast`: `u_tilde[i] > 2.20` (rubber-band over-extension on that single MA)
    - `flat`:     `|v_bar[i]| < 0.12 and |a_tilde[i]| < 0.35`

Plain-Chinese meaning & failure boundary:
  - 在看什么：单根均线是否正沿着统一方向稳步“走直线”（既不躺平也不剧烈掉速弯曲）。
  - 怎么算：速度乘以 `sqrt(p)` 消除周期长短差异后，`u_bar >= 0.22` 且过去 `h_p` 根内没掉速超过 55%、向心负加速度不超过 `-1.20`。
  - 什么时候会错：刚经历极拉快线加速末段也会满足直线条件（故配合 `is_overfast` 警示，且不能单独替代 S 弯或反弧）。
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

import numpy as np

from . import ensure_period


def _scan_directional_line(
    v_bar: np.ndarray,
    v_tilde: np.ndarray,
    a_tilde: np.ndarray,
    h_p: int,
    sgn: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Identical bull (`sgn=+1`) / bear (`sgn=-1`) straight-line scanner ensuring bit-exact mirror symmetry."""
    n = len(v_bar)
    u_bar = float(sgn) * v_bar
    u_tilde = float(sgn) * v_tilde
    alpha = float(sgn) * a_tilde

    is_line = np.zeros(n, dtype=bool)
    run_bars = np.zeros(n, dtype=np.int32)
    overfast = np.zeros(n, dtype=bool)

    for i in range(n):
        ub = float(u_bar[i])
        ut = float(u_tilde[i])
        al = float(alpha[i])
        if not (np.isfinite(ub) and np.isfinite(ut) and np.isfinite(al)):
            continue
        overfast[i] = ut > 2.20
        w0 = max(0, i - h_p)
        pk = float(np.nanmax(u_bar[w0 : i + 1]))
        if ub >= 0.22 and ut >= 0.15 and al >= -1.20 and ub >= 0.45 * pk:
            is_line[i] = True
            run_bars[i] = (run_bars[i - 1] + 1) if i > 0 else 1

    return is_line, run_bars, overfast


def scan_ma_line(ctx: Dict[str, Any], p: int) -> Dict[str, np.ndarray]:
    """Scan causal straight-line states across all bars for single MA period `p`."""
    p_int = int(p)
    cached = ctx["line_cache"].get(p_int)
    if cached is not None:
        return cached

    kin = ensure_period(ctx, p_int)
    v_bar: np.ndarray = kin["v_bar"]
    v_tilde: np.ndarray = kin["v_tilde"]
    a_tilde: np.ndarray = kin["a_tilde"]
    h_p = int(kin["h_p"])

    line_up, up_bars, overfast_up = _scan_directional_line(v_bar, v_tilde, a_tilde, h_p, 1)
    line_dn, dn_bars, overfast_dn = _scan_directional_line(v_bar, v_tilde, a_tilde, h_p, -1)
    flat = (np.abs(v_bar) < 0.12) & (np.abs(a_tilde) < 0.35)

    res = {
        "line_up": line_up,
        "line_dn": line_dn,
        "up_bars": up_bars,
        "dn_bars": dn_bars,
        "overfast_up": overfast_up,
        "overfast_dn": overfast_dn,
        "flat": flat,
    }
    ctx["line_cache"][p_int] = res
    return res


def evaluate_bar_line(
    ctx: Dict[str, Any], p: int, j: int, side: int | None = None
) -> Dict[str, Any]:
    """Evaluate straight-line primitive on bar `j` for MA period `p`."""
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    if side is not None and side not in (1, -1):
        raise ValueError(f"side must be 1, -1, or None, got {side!r}")

    kin = ensure_period(ctx, int(p))
    res = scan_ma_line(ctx, int(p))
    is_up = bool(res["line_up"][j])
    is_dn = bool(res["line_dn"][j])
    is_flat = bool(res["flat"][j])

    if is_up and not is_dn:
        state = "LINE_UP"
    elif is_dn and not is_up:
        state = "LINE_DOWN"
    elif is_flat:
        state = "FLAT"
    else:
        state = "TRANSITION"

    is_dir = False
    dir_bars = 0
    is_overfast = False
    if side == 1:
        is_dir = is_up
        dir_bars = int(res["up_bars"][j])
        is_overfast = bool(res["overfast_up"][j])
    elif side == -1:
        is_dir = is_dn
        dir_bars = int(res["dn_bars"][j])
        is_overfast = bool(res["overfast_dn"][j])
    else:
        dir_bars = max(int(res["up_bars"][j]), int(res["dn_bars"][j]))
        is_overfast = bool(res["overfast_up"][j] or res["overfast_dn"][j])

    return {
        "p": int(p),
        "j": int(j),
        "state": state,
        "line_up": is_up,
        "line_dn": is_dn,
        "is_line_dir": is_dir,
        "line_bars": dir_bars,
        "is_overfast": is_overfast,
        "v_tilde": float(kin["v_tilde"][j]) if np.isfinite(kin["v_tilde"][j]) else float("nan"),
        "v_bar": float(kin["v_bar"][j]) if np.isfinite(kin["v_bar"][j]) else float("nan"),
        "a_tilde": float(kin["a_tilde"][j]) if np.isfinite(kin["a_tilde"][j]) else float("nan"),
    }


__all__ = ["scan_ma_line", "evaluate_bar_line"]
