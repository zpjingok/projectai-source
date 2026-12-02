r"""Thin Macro-Trend Background Aggregator (`macro_trend_bg_v1.py` · `D-68 / D-72 / D-75 / D-80`).

Zero-magic-number thin aggregator that mounts four frozen/verified atomic `regimes/` modules on a
single shared `ma_primitives` context (zero duplicated MA computation, zero edits to any atomic
module):
  1. `flag_msa_f3`: `macro_slow_arc_v1` (`MSA_F3_Resonance_Both`: `MA120->MA168` sequential arc &
     `MA50/168` Stage-1 arc, verified in Run 268 on Swing `60m..240m`).
  2. `flag_bridge_60120`: `ma60120_bridge_v1` (`F2_ConfirmedFan_ZeroBraid` bridge active).
  3. `flag_floor_5060`: `twin_ma_floor_fsm/v1` `(50, 60)` steady cruise floor (`state >= 2`).
  4. `flag_floor_120168`: `twin_ma_floor_fsm/v1` `(120, 168)` steady cruise floor (`state >= 2`).

Unified Macro Tier (`tier in {0, 1, 2}`):
  - `MTB2_DUAL_FLOOR (2)`: `flag_floor_5060 & flag_floor_120168` (mature dual slender rails).
  - `MTB1_EARLY_MACRO (1)`: `(flag_msa_f3 | flag_bridge_60120)` when not `MTB2`.
  - `MTB0_NONE (0)`: otherwise.

All individual boolean flags are returned alongside `tier` so downstream `entries/` and `exits/`
can run strict single-variable ablations without rewriting any regime code.
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Sequence

import numpy as np

from quant_lib.regimes.ma60120_corridor_bridge_fsm.ma60120_bridge_v1 import (
    precompute_ma60120_bridge_context,
    scan_ma60120_bridge_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context
from quant_lib.regimes.macro_slow_arc_fsm.macro_slow_arc_v1 import (
    MSA_F3_RESONANCE_BOTH,
    precompute_macro_slow_arc_v1_context,
    scan_macro_slow_arc_v1_for_side,
)
from quant_lib.regimes.twin_ma_floor_fsm.v1 import (
    precompute_twin_floor_context,
    scan_twin_floor_for_side,
)

VERSION = "1.0.0-macro-trend-bg-thin-aggregator"

MTB0_NONE = 0
MTB1_EARLY_MACRO = 1
MTB2_DUAL_FLOOR = 2

MTB_STATE_NAMES: Dict[int, str] = {
    MTB0_NONE: "MTB0_NONE",
    MTB1_EARLY_MACRO: "MTB1_EARLY_MACRO",
    MTB2_DUAL_FLOOR: "MTB2_DUAL_FLOOR",
}


def precompute_macro_trend_bg_v1_context(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute all four atomic regime contexts sharing one `ma_primitives` context."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            opens, highs, lows, closes, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168)
        )
    )
    msa_ctx = precompute_macro_slow_arc_v1_context(opens, highs, lows, closes, shared_prim_ctx=pctx)
    br_ctx = precompute_ma60120_bridge_context(opens, highs, lows, closes, shared_prim_ctx=pctx)
    fl5060_ctx = precompute_twin_floor_context(
        opens, highs, lows, closes, pair=(50, 60), shared_prim_ctx=pctx
    )
    fl120168_ctx = precompute_twin_floor_context(
        opens, highs, lows, closes, pair=(120, 168), shared_prim_ctx=pctx
    )
    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "msa_ctx": msa_ctx,
        "br_ctx": br_ctx,
        "fl5060_ctx": fl5060_ctx,
        "fl120168_ctx": fl120168_ctx,
        "_side_cache": {},
    }


def scan_macro_trend_bg_v1_for_side(
    ctx: Dict[str, Any],
    sgn: int,
) -> Dict[str, np.ndarray]:
    """Causal vectorized aggregation of atomic macro-background flags for `sgn in {+1, -1}`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")

    cache = ctx.setdefault("_side_cache", {})
    key = int(sgn)
    if key in cache:
        return cache[key]

    n = int(ctx["n"])
    msa = scan_macro_slow_arc_v1_for_side(ctx["msa_ctx"], sgn, formulation=MSA_F3_RESONANCE_BOTH)
    br = scan_ma60120_bridge_for_side(ctx["br_ctx"], sgn)
    fl5060 = scan_twin_floor_for_side(ctx["fl5060_ctx"], sgn)
    fl120168 = scan_twin_floor_for_side(ctx["fl120168_ctx"], sgn)

    flag_msa_f3 = np.asarray(msa["is_active"], dtype=bool)
    br_key = "bridge_active" if "bridge_active" in br else ("is_active" if "is_active" in br else "state")
    br_arr = br[br_key]
    flag_bridge_60120 = np.asarray(br_arr >= 1, dtype=bool) if br_arr.dtype != bool else np.asarray(br_arr, dtype=bool)
    flag_floor_5060 = np.asarray(fl5060["state"] >= 2, dtype=bool)
    flag_floor_120168 = np.asarray(fl120168["state"] >= 2, dtype=bool)

    is_dual_floor = flag_floor_5060 & flag_floor_120168
    is_early_macro = (flag_msa_f3 | flag_bridge_60120) & (~is_dual_floor)

    tier = np.zeros(n, dtype=np.int8)
    tier = np.where(is_early_macro, np.int8(MTB1_EARLY_MACRO), tier)
    tier = np.where(is_dual_floor, np.int8(MTB2_DUAL_FLOOR), tier)

    out = {
        "tier": tier,
        "is_any_macro": tier >= 1,
        "is_early_macro": is_early_macro,
        "is_dual_floor": is_dual_floor,
        "flag_msa_f3": flag_msa_f3,
        "flag_bridge_60120": flag_bridge_60120,
        "flag_floor_5060": flag_floor_5060,
        "flag_floor_120168": flag_floor_120168,
    }
    cache[key] = out
    return out


def evaluate_bar_macro_trend_bg_v1(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
) -> Dict[str, Any]:
    """Point-in-time macro background evaluation at bar index `j`."""
    res = scan_macro_trend_bg_v1_for_side(ctx, sgn)
    t = int(res["tier"][j])
    return {
        "bar_idx": int(j),
        "side": "long" if sgn == 1 else "short",
        "tier": t,
        "tier_name": MTB_STATE_NAMES[t],
        "is_any_macro": bool(res["is_any_macro"][j]),
        "flag_msa_f3": bool(res["flag_msa_f3"][j]),
        "flag_bridge_60120": bool(res["flag_bridge_60120"][j]),
        "flag_floor_5060": bool(res["flag_floor_5060"][j]),
        "flag_floor_120168": bool(res["flag_floor_120168"][j]),
    }


def make_macro_trend_bg_v1_gate(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    min_tier: int = 1,
) -> Callable[[int], bool]:
    """Build a causal boolean gate `gate(j) -> bool` requiring `tier >= min_tier`."""
    tier = scan_macro_trend_bg_v1_for_side(ctx, sgn)["tier"]
    return lambda j: bool(int(tier[int(j)]) >= int(min_tier))


REGIME_FN = scan_macro_trend_bg_v1_for_side
