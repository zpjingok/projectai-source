"""Clean pure-OHLC `RiverContext` background regime module (`MA120 / MA168 / MA300` river + Tier 1..4).

Extracted losslessly from `run123_strend_3stage_and_standalone_accounts.py#L139` and
`run125_universal_spine_and_1to4_lots_explore.py#L160` (WO-02 / Route-B) with zero legacy-run
imports, strict causality, dimensionless ATR-normalized slope, and exact long/short mirror symmetry.
"""
from __future__ import annotations

from typing import Mapping, Sequence

import numpy as np

VERSION = "1.0.0-wo02-river-context"

RIVER_STATES: tuple[str, ...] = (
    "all_aligned_with_river",
    "inside_river_tangle",
    "counter_river_headwind",
)


def compute_river_state(
    m20: Sequence[float] | np.ndarray,
    m35: Sequence[float] | np.ndarray,
    m120: Sequence[float] | np.ndarray,
    m168: Sequence[float] | np.ndarray,
    m300: Sequence[float] | np.ndarray,
    atr_eff: Sequence[float] | np.ndarray,
    idx: int,
    side: int,
) -> str:
    """Classify causal `MA120/168/300` river background state at bar `idx` for `side in (+1, -1)`.

    Bit-exact mirror of `run123.compute_river_state_ch`:
      - `all_aligned_with_river`: `MA120 > MA168 > MA300` (long) and `MA20 > MA120` & `MA35 > MA168`
        and `side * (MA120[idx] - MA120[idx-3]) / atr_eff[idx] >= -0.02`.
      - `counter_river_headwind`: opposite river order (`MA120 < MA168 < MA300` for long) and
        (`MA20 < MA120` or `MA35 < MA168`) and `s120 <= 0.02`.
      - `inside_river_tangle`: otherwise (or during `< 40` / NaN warmup).
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    i = int(idx)
    if i < 40:
        return "inside_river_tangle"
    atr = float(atr_eff[i]) if np.isfinite(atr_eff[i]) and float(atr_eff[i]) > 0.0 else 0.0
    if atr <= 0.0:
        return "inside_river_tangle"
    v20, v35 = float(m20[i]), float(m35[i])
    v120, v168, v300 = float(m120[i]), float(m168[i]), float(m300[i])
    if not all(np.isfinite(x) for x in (v20, v35, v120, v168, v300)):
        return "inside_river_tangle"
    v120_3 = float(m120[i - 3])
    s120 = float(side) * (v120 - v120_3) / atr if (i >= 3 and np.isfinite(v120_3)) else 0.0

    if side > 0:
        pro_order = (v120 > v168) and (v168 > v300)
        con_order = (v120 < v168) and (v168 < v300)
        above_river = (v20 > v120) and (v35 > v168)
        below_river = (v20 < v120) or (v35 < v168)
    else:
        pro_order = (v120 < v168) and (v168 < v300)
        con_order = (v120 > v168) and (v168 > v300)
        above_river = (v20 < v120) and (v35 < v168)
        below_river = (v20 > v120) or (v35 > v168)

    if pro_order and above_river and s120 >= -0.02:
        return "all_aligned_with_river"
    if con_order and below_river and s120 <= 0.02:
        return "counter_river_headwind"
    return "inside_river_tangle"


def compute_river_state_from_ch(ch: Mapping[str, object], idx: int, side: int) -> str:
    """Convenience wrapper accepting a chart-arrays dict `ch` (`ch['ma']`, `ch['atr_eff']`)."""
    ma = ch["ma"]  # type: ignore[index]
    return compute_river_state(
        ma[20], ma[35], ma[120], ma[168], ma[300], ch["atr_eff"], idx, side  # type: ignore[arg-type,index]
    )


def classify_tier_1to4(
    close_arr: Sequence[float] | np.ndarray,
    ma_map: Mapping[int, Sequence[float] | np.ndarray],
    atr_eff: Sequence[float] | np.ndarray,
    idx: int,
    side: int,
) -> tuple[int, str]:
    """Classify bar `idx` into `Tier 1..4` (capped at `MA120`) + `MA168/300` river state.

    Bit-exact mirror of `run125.classify_tier_1to4`.
    """
    if side not in (1, -1):
        raise ValueError(f"side must be 1 or -1, got {side!r}")
    i = int(idx)
    rv = compute_river_state(
        ma_map[20], ma_map[35], ma_map[120], ma_map[168], ma_map[300], atr_eff, i, side
    )
    if i < 125:
        return 1, rv

    m30, m35, m50, m60, m120 = ma_map[30], ma_map[35], ma_map[50], ma_map[60], ma_map[120]
    vals = (m30[i], m35[i], m30[i - 1], m35[i - 1], m50[i], m60[i], m120[i], m120[i - 5])
    if not all(np.isfinite(x) for x in vals):
        return 1, rv

    d = float(side)
    t2 = (
        (d * (float(close_arr[i]) - float(m35[i])) > 0.0)
        and (d * (float(m30[i]) - float(m30[i - 1])) > 0.0)
        and (d * (float(m35[i]) - float(m35[i - 1])) > 0.0)
    )
    if not t2:
        return 1, rv

    t3 = (
        ((d * (float(m35[i]) - float(m50[i])) > 0.0) and (d * (float(m50[i]) - float(m50[i - 5])) > 0.0))
        or ((d * (float(m35[i]) - float(m60[i])) > 0.0) and (d * (float(m60[i]) - float(m60[i - 5])) > 0.0))
    )
    if not t3:
        return 2, rv

    t4 = (
        ((d * (float(m60[i]) - float(m120[i])) > 0.0) or (d * (float(m50[i]) - float(m120[i])) > 0.0))
        and (d * (float(m120[i]) - float(m120[i - 5])) > 0.0)
    )
    return (4 if t4 else 3), rv


def is_river_allowed(river_state: str) -> bool:
    """Default `S-B1_StepBE_W25` RiverContext gate: block strictly `counter_river_headwind`."""
    return str(river_state) != "counter_river_headwind"


__all__ = [
    "VERSION",
    "RIVER_STATES",
    "compute_river_state",
    "compute_river_state_from_ch",
    "classify_tier_1to4",
    "is_river_allowed",
]
