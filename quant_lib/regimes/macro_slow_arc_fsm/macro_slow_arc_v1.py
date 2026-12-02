r"""Macro Slow-MA Sequential Reversal-Arc (`MA120 -> MA168`) & `MA50 / MA168` Stage-1 State Machine
(`macro_slow_arc_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Atomic macro-background regime module designed for thin-aggregator mounting (`entries/` exemption /
grading & `exits/` dynamic rail selection) without modifying any frozen `regimes/` modules.

Origin sample: `STR-V2-0012/S-0794` (`KQ.i@DCE.p 15m 2026-11-26 14:45 ~ 2026-12-02 14:30`, anchor
`12-02 13:30` `ts=1796218200` long):
  - `MA120` forms a bottom reversal arc first (`11-26 14:45`), followed by `MA168` bottom reversal
    arc (`11-30 14:00`) and golden cross (`11-30 14:45`);
  - `MA50` crosses above `MA168` (`11-27 13:45`) and forms a fresh Stage-1 bottom arc (`12-02 09:00`
    through `S-0794`), even while `MA50` and `MA60` briefly cross by a few ticks.

Mathematical Definitions (direction `sgn in {+1, -1}`, pure OHLC SMA, origin-shifted `p0 = C_0`):
  Let `bsr_p[j]` be `bars_since_rev_up[j]` (`sgn=+1`) or `bars_since_rev_dn[j]` (`sgn=-1`) from
  frozen `ma_primitives/arc.py` (`scan_ma_arc(pctx, p, max_age_p=1.50)`),
  `u_p[j] = sgn * v_bar_p[j]` (ATR-normalized MA velocity),
  `g(a, b)[j] = sgn * (MA_a[j] - MA_b[j]) / ATR14[j]`,
  `c_to_p[j] = sgn * (C[j] - MA_p[j]) / ATR14[j]`.

  1. `MSA_F1_Arc120_168_Relay` (Sequential `MA120 -> MA168` reversal-arc relay):
       - `bsr_120 >= 0` and `bsr_168 >= 0`
       - `bsr_120 >= bsr_168` and `(bsr_120 - bsr_168) <= 168`
       - `u_120 > 0` and `u_168 > 0`
       - `(g(120, 168) > 0) or (u_120 > u_168)`
       - `c_to_168 > 0`
  2. `MSA_F2_MA50_168_Stage1` (`MA50` above/below `MA168` fresh Stage-1 arc):
       - `g(50, 168) > 0`
       - `0 <= bsr_50 <= 50` and `u_50 > 0`
       - `(u_168 > 0) or (bsr_168 >= 0)`
       - `c_to_50 > 0`
  3. `MSA_F3_Resonance_Both`: `MSA_F1 & MSA_F2` (strict dual confirmation).
  4. `MSA_F4_Union_Any`: `MSA_F1 | MSA_F2` (broad macro slow-arc backdrop).

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `regimes/` state machine: ZERO stop-loss, ZERO exit, ZERO sizing, ZERO `entries/` or
    `exits/` imports, ZERO `pandas`, ZERO calendar-time/gap parameters (`D-75`).
  - Bit-exact affine mirror symmetry (`P' = K - P`, `sgn -> -sgn`), positive scale invariance
    (`P' = alpha * P`), and strict causality (`t <= j`).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc

VERSION = "1.0.0-macro-slow-arc-fsm"

MSA0_IDLE = 0
MSA1_ARC120_168_ONLY = 1
MSA2_MA50_168_STAGE1_ONLY = 2
MSA3_RESONANCE_BOTH = 3

MSA_STATE_NAMES: Dict[int, str] = {
    MSA0_IDLE: "MSA0_IDLE",
    MSA1_ARC120_168_ONLY: "MSA1_ARC120_168_ONLY",
    MSA2_MA50_168_STAGE1_ONLY: "MSA2_MA50_168_STAGE1_ONLY",
    MSA3_RESONANCE_BOTH: "MSA3_RESONANCE_BOTH",
}

MSA_F1_ARC120_168_RELAY = "MSA_F1_Arc120_168_Relay"
MSA_F2_MA50_168_STAGE1 = "MSA_F2_MA50_168_Stage1"
MSA_F3_RESONANCE_BOTH = "MSA_F3_Resonance_Both"
MSA_F4_UNION_ANY = "MSA_F4_Union_Any"

ALL_MSA_FORMULATIONS: Tuple[str, ...] = (
    MSA_F1_ARC120_168_RELAY,
    MSA_F2_MA50_168_STAGE1,
    MSA_F3_RESONANCE_BOTH,
    MSA_F4_UNION_ANY,
)


def precompute_macro_slow_arc_v1_context(
    opens: Sequence[float],
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute shared `ma_primitives` context for `macro_slow_arc_v1`."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(opens, highs, lows, closes)
    )
    # Pre-warm required slow periods
    for p in (50, 120, 168):
        ensure_period(pctx, p)
    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "_side_cache": {},
    }


def scan_macro_slow_arc_v1_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    formulation: str = MSA_F3_RESONANCE_BOTH,
) -> Dict[str, np.ndarray]:
    """Vectorized causal scan of `macro_slow_arc_v1` for one direction (`sgn in {+1, -1}`)."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_MSA_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")

    cache = ctx.setdefault("_side_cache", {})
    base_key = int(sgn)
    if base_key not in cache:
        pctx = ctx["prim_ctx"]
        n = int(pctx["n"])
        c_rel: np.ndarray = pctx["c_rel"]
        atr: np.ndarray = pctx["atr"]
        atr_safe = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)
        fsgn = float(sgn)
        bsr_key = "bars_since_rev_up" if sgn == 1 else "bars_since_rev_dn"

        k50 = ensure_period(pctx, 50)
        k120 = ensure_period(pctx, 120)
        k168 = ensure_period(pctx, 168)

        a50 = scan_ma_arc(pctx, 50, max_age_p=1.50)
        a120 = scan_ma_arc(pctx, 120, max_age_p=1.50)
        a168 = scan_ma_arc(pctx, 168, max_age_p=1.50)

        bsr50 = a50[bsr_key]
        bsr120 = a120[bsr_key]
        bsr168 = a168[bsr_key]

        u50 = fsgn * k50["v_bar"]
        vt50 = fsgn * k50["v_tilde"]
        u120 = fsgn * k120["v_bar"]
        u168 = fsgn * k168["v_bar"]

        m50 = k50["ma_rel"]
        m120 = k120["ma_rel"]
        m168 = k168["ma_rel"]

        g50_168 = fsgn * (m50 - m168) / atr_safe
        g120_168 = fsgn * (m120 - m168) / atr_safe
        c_to_50 = fsgn * (c_rel - m50) / atr_safe
        c_to_168 = fsgn * (c_rel - m168) / atr_safe

        eps = 1e-7
        valid = (
            np.isfinite(atr_safe)
            & np.isfinite(u50)
            & np.isfinite(vt50)
            & np.isfinite(u120)
            & np.isfinite(u168)
            & np.isfinite(g50_168)
            & np.isfinite(g120_168)
        )

        f1_arc120_168 = (
            valid
            & (bsr120 >= 0)
            & (bsr168 >= 0)
            & (bsr120 >= bsr168)
            & ((bsr120 - bsr168) <= 168)
            & (u120 > eps)
            & (u168 > eps)
            & ((g120_168 > eps) | (u120 > u168 + eps))
            & (c_to_168 > eps)
        )

        f2_ma50_168 = (
            valid
            & (g50_168 > eps)
            & (bsr50 >= 0)
            & (bsr50 <= 50)
            & (vt50 > eps)
            & ((u168 > eps) | (bsr168 >= 0))
            & (c_to_50 > eps)
        )

        f3_both = f1_arc120_168 & f2_ma50_168
        f4_union = f1_arc120_168 | f2_ma50_168

        state = np.zeros(n, dtype=np.int8)
        state = np.where(f1_arc120_168 & (~f2_ma50_168), np.int8(MSA1_ARC120_168_ONLY), state)
        state = np.where((~f1_arc120_168) & f2_ma50_168, np.int8(MSA2_MA50_168_STAGE1_ONLY), state)
        state = np.where(f3_both, np.int8(MSA3_RESONANCE_BOTH), state)

        cache[base_key] = {
            "state": state,
            "is_f1_arc120_168": f1_arc120_168,
            "is_f2_ma50_168": f2_ma50_168,
            "is_f3_both": f3_both,
            "is_f4_union": f4_union,
            "bsr50": bsr50,
            "bsr120": bsr120,
            "bsr168": bsr168,
            "u50": u50,
            "u120": u120,
            "u168": u168,
            "g50_168": g50_168,
            "g120_168": g120_168,
        }

    base = cache[base_key]
    if formulation == MSA_F1_ARC120_168_RELAY:
        active = base["is_f1_arc120_168"]
    elif formulation == MSA_F2_MA50_168_STAGE1:
        active = base["is_f2_ma50_168"]
    elif formulation == MSA_F3_RESONANCE_BOTH:
        active = base["is_f3_both"]
    else:
        active = base["is_f4_union"]

    prev_active = np.zeros_like(active, dtype=bool)
    if len(active) > 1:
        prev_active[1:] = active[:-1]
    is_onset = active & (~prev_active)

    out = dict(base)
    out["is_active"] = active
    out["is_onset"] = is_onset
    return out


def evaluate_bar_macro_slow_arc_v1(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    formulation: str = MSA_F3_RESONANCE_BOTH,
) -> Dict[str, Any]:
    """Point-in-time evaluation at bar index `j`."""
    res = scan_macro_slow_arc_v1_for_side(ctx, sgn, formulation=formulation)
    st = int(res["state"][j])
    return {
        "bar_idx": int(j),
        "side": "long" if sgn == 1 else "short",
        "formulation": formulation,
        "state": st,
        "state_name": MSA_STATE_NAMES[st],
        "is_active": bool(res["is_active"][j]),
        "is_onset": bool(res["is_onset"][j]),
        "is_f1_arc120_168": bool(res["is_f1_arc120_168"][j]),
        "is_f2_ma50_168": bool(res["is_f2_ma50_168"][j]),
        "bsr50": int(res["bsr50"][j]),
        "bsr120": int(res["bsr120"][j]),
        "bsr168": int(res["bsr168"][j]),
    }


def make_macro_slow_arc_v1_gate(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    formulation: str = MSA_F3_RESONANCE_BOTH,
) -> Callable[[int], bool]:
    """Build a causal boolean gate `gate(j) -> bool` for thin-aggregator mounting."""
    active = scan_macro_slow_arc_v1_for_side(ctx, sgn, formulation=formulation)["is_active"]
    return lambda j: bool(active[int(j)])


REGIME_FN = scan_macro_slow_arc_v1_for_side
