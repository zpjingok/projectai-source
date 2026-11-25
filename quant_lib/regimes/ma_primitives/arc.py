"""Atomic Lego 2 (`D-59`): Single-MA Signed Arc & `ARC_TO_LINE` transition detector (`arc.py`).

Exact Mathematical Formulation (for arbitrary integer period `p >= 3`):
  Uses the shared smoothed scale-invariant velocity `v_bar_p` and chord curvature
  `a_tilde_p` over step `h_p = max(2, floor(0.25 * p))`.

  For direction `sgn = +1` (bottom/bullish concave-up arc A_cup) or `sgn = -1` (top/bearish
  concave-down arc A_cap), define directional velocity `u_bar = sgn * v_bar_p` and curvature
  `alpha = sgn * a_tilde_p`:
    1. Signed arc primitive (`arc_dir`):
         `alpha[i] >= 0.32  AND  u_bar[i] > u_bar[i - h_p]`
       - `arc_up`   (`sgn=+1`): concave-up curving (`A_cup`, decelerating drop or accelerating rally).
       - `arc_dn`   (`sgn=-1`): concave-down curving (`A_cap`, decelerating rally or accelerating drop).
    2. Reversal arc (`rev_arc_dir`, full dome/bottom turn across `v=0`):
       Over lookback `past = u_bar[max(0, i - L_rev) : i - h_p + 1]` where `L_rev = max(6, round(1.35 * p))`:
         - Prior opposite trend existed: `opp_min = min(past) <= -0.25`
         - Sustained curving in `sgn`:  `alpha[i] >= 0.25`
         - Reached/crossed apex zone:   `u_bar[i] >= -0.15  AND  (u_bar[i] - opp_min) >= 0.30`
       Sub-phases during `rev_arc_dir`:
         - `PRE_APEX_DECEL`: `u_bar[i] < -0.03`
         - `APEX_CROSS`:     `-0.03 <= u_bar[i] <= 0.18`
         - `POST_APEX_ACCEL`:`u_bar[i] > 0.18`
    3. `ARC_TO_LINE` (`arc_to_line_dir`):
       Once `rev_arc_dir` crosses `u_bar >= -0.02`, record `last_rev_idx = i` (cleared if an
       opposite strong line `line_opp & u_bar < -0.35` fires). While `(i - last_rev_idx) <= round(max_age_p * p)`
       AND `line_same[i]` is True, `arc_to_line_dir[i] = True` — capturing "just completed reversal arc
       and launched straight line" (e.g., ZPJ's `MA60(arc -> line)`).

Plain-Chinese meaning & failure boundary:
  - 在看什么：单根均线是否正在画正圆弧 `A_∪` / 反圆弧 `A_∩`，是否正在走底顶翻转圆弧，以及是否刚走完“圆弧→直线”。
  - 怎么算：慢线（如 `MA50/60`）在弧顶附近会出现 5~7 次 `v=0` 微幅毛刺（已由 `S-0732` 实测暴露），本模块靠按 `p` 缩放步长 `h_p` 与平滑 `v_bar` 抗毛刺。
  - 什么时候会错：盘中处于 `PRE_APEX_DECEL` 半弧阶段时，单根均线无法区分它最终是“翻转圆弧”还是“同向 S 弯前半段”，必须等穿过零轴或配合快线确认，不能单凭半弧猜顶/抄底。
"""
from __future__ import annotations

from typing import Any, Dict, Tuple

import numpy as np

from . import ensure_period
from .line import scan_ma_line

_PHASE_NONE = 0
_PHASE_PRE_APEX = 1
_PHASE_APEX_CROSS = 2
_PHASE_POST_APEX = 3
_PHASE_NAMES = {
    _PHASE_NONE: "NONE",
    _PHASE_PRE_APEX: "PRE_APEX_DECEL",
    _PHASE_APEX_CROSS: "APEX_CROSS",
    _PHASE_POST_APEX: "POST_APEX_ACCEL",
}


def _scan_directional_arc(
    v_bar: np.ndarray,
    a_tilde: np.ndarray,
    line_same: np.ndarray,
    line_opp: np.ndarray,
    p: int,
    h_p: int,
    max_age_p: float,
    sgn: int,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Identical bull (`sgn=+1`) / bear (`sgn=-1`) arc scanner ensuring bit-exact mirror symmetry."""
    n = len(v_bar)
    u_bar = float(sgn) * v_bar
    alpha = float(sgn) * a_tilde

    l_rev = max(6, int(round(1.35 * float(p))))
    max_age_bars = max(8, int(round(float(max_age_p) * float(p))))

    arc_dir = np.zeros(n, dtype=bool)
    rev_arc_dir = np.zeros(n, dtype=bool)
    arc_to_line_dir = np.zeros(n, dtype=bool)
    bars_since_rev = np.full(n, -1, dtype=np.int32)
    phase_code = np.zeros(n, dtype=np.int8)

    last_rev_idx = -999999
    in_post_line = False
    for i in range(n):
        ub = float(u_bar[i])
        al = float(alpha[i])
        if not (np.isfinite(ub) and np.isfinite(al)):
            continue

        if (line_opp[i] and ub < -0.35) or ub < -0.25:
            last_rev_idx = -999999
            in_post_line = False

        if i >= h_p:
            ub_prev = float(u_bar[i - h_p])
            if np.isfinite(ub_prev) and al >= 0.32 and ub > ub_prev:
                arc_dir[i] = True

            w0 = max(0, i - l_rev)
            past = u_bar[w0 : i - h_p + 1]
            valid_past = past[np.isfinite(past)]
            if len(valid_past) > 0 and not in_post_line:
                opp_min = float(np.min(valid_past))
                if (
                    opp_min <= -0.25
                    and al >= 0.25
                    and ub >= -0.15
                    and (ub - opp_min) >= 0.30
                ):
                    rev_arc_dir[i] = True
                    if ub < -0.03:
                        phase_code[i] = _PHASE_PRE_APEX
                    elif ub <= 0.18:
                        phase_code[i] = _PHASE_APEX_CROSS
                    else:
                        phase_code[i] = _PHASE_POST_APEX
                    if -0.05 <= ub <= 0.45 and last_rev_idx < (i - h_p):
                        last_rev_idx = i
                    elif last_rev_idx < 0 and ub >= -0.02:
                        last_rev_idx = i

        if line_same[i] and last_rev_idx >= 0 and (i - last_rev_idx) >= max(2, h_p):
            in_post_line = True

        if last_rev_idx >= 0:
            age = i - last_rev_idx
            if age <= max_age_bars:
                bars_since_rev[i] = age
                if line_same[i]:
                    arc_to_line_dir[i] = True

    return arc_dir, rev_arc_dir, arc_to_line_dir, bars_since_rev, phase_code


def scan_ma_arc(
    ctx: Dict[str, Any], p: int, *, max_age_p: float = 1.50
) -> Dict[str, np.ndarray]:
    """Scan causal signed-arc and `ARC_TO_LINE` arrays for single MA period `p`."""
    p_int = int(p)
    cache_key = (p_int, round(float(max_age_p), 4))
    cached = ctx["arc_cache"].get(cache_key)
    if cached is not None:
        return cached

    kin = ensure_period(ctx, p_int)
    line_res = scan_ma_line(ctx, p_int)
    v_bar: np.ndarray = kin["v_bar"]
    a_tilde: np.ndarray = kin["a_tilde"]
    h_p = int(kin["h_p"])

    arc_up, rev_up, a2l_up, bsr_up, ph_up = _scan_directional_arc(
        v_bar, a_tilde, line_res["line_up"], line_res["line_dn"], p_int, h_p, max_age_p, 1
    )
    arc_dn, rev_dn, a2l_dn, bsr_dn, ph_dn = _scan_directional_arc(
        v_bar, a_tilde, line_res["line_dn"], line_res["line_up"], p_int, h_p, max_age_p, -1
    )

    res = {
        "arc_up": arc_up,
        "arc_dn": arc_dn,
        "rev_arc_up": rev_up,
        "rev_arc_dn": rev_dn,
        "arc_to_line_up": a2l_up,
        "arc_to_line_dn": a2l_dn,
        "bars_since_rev_up": bsr_up,
        "bars_since_rev_dn": bsr_dn,
        "phase_up": ph_up,
        "phase_dn": ph_dn,
    }
    ctx["arc_cache"][cache_key] = res
    return res


def evaluate_bar_arc(
    ctx: Dict[str, Any], p: int, j: int, side: int | None = None, *, max_age_p: float = 1.50
) -> Dict[str, Any]:
    """Evaluate arc & `ARC_TO_LINE` primitive on bar `j` for MA period `p`."""
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    if side is not None and side not in (1, -1):
        raise ValueError(f"side must be 1, -1, or None, got {side!r}")

    res = scan_ma_arc(ctx, int(p), max_age_p=max_age_p)
    is_arc_up = bool(res["arc_up"][j])
    is_arc_dn = bool(res["arc_dn"][j])
    is_rev_up = bool(res["rev_arc_up"][j])
    is_rev_dn = bool(res["rev_arc_dn"][j])
    is_a2l_up = bool(res["arc_to_line_up"][j])
    is_a2l_dn = bool(res["arc_to_line_dn"][j])

    if is_arc_up and not is_arc_dn:
        arc_type = "ARC_UP"
    elif is_arc_dn and not is_arc_up:
        arc_type = "ARC_DOWN"
    else:
        arc_type = "NONE"

    if side == 1:
        is_arc_dir = is_arc_up
        is_rev_dir = is_rev_up
        is_a2l_dir = is_a2l_up
        bsr_dir = int(res["bars_since_rev_up"][j])
        phase = _PHASE_NAMES[int(res["phase_up"][j])]
    elif side == -1:
        is_arc_dir = is_arc_dn
        is_rev_dir = is_rev_dn
        is_a2l_dir = is_a2l_dn
        bsr_dir = int(res["bars_since_rev_dn"][j])
        phase = _PHASE_NAMES[int(res["phase_dn"][j])]
    else:
        is_arc_dir = is_arc_up or is_arc_dn
        is_rev_dir = is_rev_up or is_rev_dn
        is_a2l_dir = is_a2l_up or is_a2l_dn
        bsr_dir = max(int(res["bars_since_rev_up"][j]), int(res["bars_since_rev_dn"][j]))
        ph_code = int(res["phase_up"][j]) or int(res["phase_dn"][j])
        phase = _PHASE_NAMES[ph_code]

    return {
        "p": int(p),
        "j": int(j),
        "arc_type": arc_type,
        "phase": phase,
        "is_arc_dir": is_arc_dir,
        "is_rev_arc_dir": is_rev_dir,
        "is_arc_to_line_dir": is_a2l_dir,
        "bars_since_rev": bsr_dir,
        "rev_arc_up": is_rev_up,
        "rev_arc_dn": is_rev_dn,
        "arc_to_line_up": is_a2l_up,
        "arc_to_line_dn": is_a2l_dn,
    }


def is_arc_to_line_recent(
    ctx: Dict[str, Any], p: int, j: int, side: int, *, max_age_p: float = 1.50
) -> bool:
    """Convenience boolean predicate: MA_p recently transitioned from reversal arc into directional line."""
    return bool(evaluate_bar_arc(ctx, p, j, side=side, max_age_p=max_age_p)["is_arc_to_line_dir"])


__all__ = ["scan_ma_arc", "evaluate_bar_arc", "is_arc_to_line_recent"]
