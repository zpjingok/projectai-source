r"""Sequential Multi-MA Reversal-Arc Wave-Propagation State Machine
(`seq_arc_cascade_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon Modeled (`INE.sc 5m` `1796037600` & `1796133300`, `STR-V2-0012/S-0732`, `S-0728`):
  When a genuine bottom or top reversal propagates into a fresh Wave-1 / Wave-2 primary trend,
  medium-to-slow simple moving averages (`MA20 -> MA35 -> MA50 [-> MA60]`) complete directional
  reversal arcs (`rev_arc`) in strict monotonic phase order:
    `tau_20 <= tau_35 <= tau_50 [<= tau_60] <= i`
  Equivalently, measured via frozen `arc.py`'s causal `bars_since_rev_dir(p)`:
    `bsr_20[i] >= bsr_35[i] >= bsr_50[i] [>= bsr_60[i]] >= 0`
  Simultaneously, `MA20` has already crossed to the pro-trend side of `MA35` (`g(20, 35) > 0`),
  `C_i` holds on the pro-trend side of `MA20`, and the scale-invariant velocities fan out in
  trend direction (`u_bar_20[i] >= u_bar_35[i] > u_bar_50[i] > 0`, or `g(35, 50) > 0` once crossed).

  Why NOT require `MA35 > MA50` unconditionally at the exact ignition bar?
    At the exact Wave-1 -> Wave-2 nest (`INE.sc 5m 1796133300`, `+10.00R`), `MA20` (`bsr=14`,
    `u_bar=+1.95`) has crossed above `MA35`, while `MA35` (`bsr=8, u_bar=+0.83`) and `MA50`
    (`bsr=5, u_bar=+0.40`) have both completed bottom arcs with `u_bar_35 > u_bar_50 > 0` closing
    their last `0.25 ATR` crossing gap. Requiring `u_bar_35 > u_bar_50 > 0` (or `g_35_50 > 0`)
    captures both the exact bottom-arc nest and the post-cross expansion with zero magic numbers.

5-State Causal Lifecycle (`SAC0..SAC4` per polarity `sgn in {+1, -1}`):
  - `SAC0_IDLE` (`0`): `MA20` has no active reversal-arc wave (`bsr_20 < 0` or `u_bar_20 <= 0`).
  - `SAC1_LEAD20_ARC` (`1`): `MA20` reversal arc active (`bsr_20 >= 0, u_bar_20 > 0`), awaiting `MA35`.
  - `SAC2_MID35_RELAY` (`2`): `bsr_20 >= bsr_35 >= 0` & `g(20, 35) > 0` & `u_bar_35 > 0`, awaiting `MA50`.
  - `SAC3_WAVE12_CASCADE` (`3`): Full sequential `20 -> 35 -> 50` (or `-> 60` in `F3`) cascade active
    inside the fresh Wave-1/2 window (`bsr_50 <= 50`).
  - `SAC4_MATURE_POST_ARC` (`4`): Prior `SAC3` aged past the fresh `p_50` window while `g(20, 35) > 0`
    and `u_bar_35 > 0` remain intact.

Three Competing Formulations (`D-68`, zero ad-hoc patches):
  - `SAC_F1_PhaseOrder_Core`: `bsr_20 >= bsr_35 >= bsr_50 >= 0` (`max_age_p=2.0`), `g(20,35) > 0`,
    `c_to_20 > 0`, and `u_bar_20 > 0, u_bar_35 > 0, u_bar_50 > 0`.
  - `SAC_F2_OrderedFan_NoCoil` (Main): `SAC_F1` (`max_age_p=1.50`) + natural inter-layer lag bounds
    `(bsr_20 - bsr_35) <= 35` & `(bsr_35 - bsr_50) <= 50` + velocity/spread fan
    `(u_bar_20 >= u_bar_35) & ((u_bar_35 > u_bar_50) | (g_35_50 > 0))` + zero unbroken compression
    box (`not is_active_coil`).
  - `SAC_F3_FourLine_With60`: `SAC_F2` + 4th-layer `MA60` sequential arc arrival
    `bsr_50 >= bsr_60 >= 0`, `(bsr_50 - bsr_60) <= 60`, `u_bar_60 > 0`, and
    `((u_bar_50 > u_bar_60) | (g_50_60 > 0))`.

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `regimes/` state machine: ZERO stop-loss, ZERO exit, ZERO sizing, ZERO `entries/` or
    `exits/` imports, ZERO `pandas`, ZERO calendar-time/gap parameters (`D-75`).
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `sgn -> -sgn`), positive scale invariance (`P' = alpha * P`), and strict causality (`t <= j`).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.ma_primitives.arc import scan_ma_arc

VERSION = "1.0.0-seq-arc-cascade"

SAC0_IDLE = 0
SAC1_LEAD20_ARC = 1
SAC2_MID35_RELAY = 2
SAC3_WAVE12_CASCADE = 3
SAC4_MATURE_POST_ARC = 4

SAC_STATE_NAMES: Dict[int, str] = {
    SAC0_IDLE: "SAC0_IDLE",
    SAC1_LEAD20_ARC: "SAC1_LEAD20_ARC",
    SAC2_MID35_RELAY: "SAC2_MID35_RELAY",
    SAC3_WAVE12_CASCADE: "SAC3_WAVE12_CASCADE",
    SAC4_MATURE_POST_ARC: "SAC4_MATURE_POST_ARC",
}

SAC_F1_PHASE_ORDER_CORE = "SAC_F1_PhaseOrder_Core"
SAC_F2_ORDERED_FAN_NOCOIL = "SAC_F2_OrderedFan_NoCoil"
SAC_F3_FOURLINE_WITH60 = "SAC_F3_FourLine_With60"
ALL_SAC_FORMULATIONS: Tuple[str, ...] = (
    SAC_F1_PHASE_ORDER_CORE,
    SAC_F2_ORDERED_FAN_NOCOIL,
    SAC_F3_FOURLINE_WITH60,
)


def _scan_side_formulation(
    pctx: Dict[str, Any],
    is_coil: np.ndarray,
    sgn: int,
    formulation: str,
) -> Dict[str, np.ndarray]:
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_SAC_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")

    n = int(pctx["n"])
    c_rel: np.ndarray = pctx["c_rel"]
    atr: np.ndarray = pctx["atr"]
    atr_safe = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)
    fsgn = float(sgn)

    max_age_p = 2.00 if formulation == SAC_F1_PHASE_ORDER_CORE else 1.50
    bsr_key = "bars_since_rev_up" if sgn == 1 else "bars_since_rev_dn"

    k20 = ensure_period(pctx, 20)
    k35 = ensure_period(pctx, 35)
    k50 = ensure_period(pctx, 50)
    k60 = ensure_period(pctx, 60)

    a20 = scan_ma_arc(pctx, 20, max_age_p=max_age_p)
    a35 = scan_ma_arc(pctx, 35, max_age_p=max_age_p)
    a50 = scan_ma_arc(pctx, 50, max_age_p=max_age_p)
    a60 = scan_ma_arc(pctx, 60, max_age_p=max_age_p)

    bsr20 = a20[bsr_key]
    bsr35 = a35[bsr_key]
    bsr50 = a50[bsr_key]
    bsr60 = a60[bsr_key]

    u20 = fsgn * k20["v_bar"]
    u35 = fsgn * k35["v_bar"]
    u50 = fsgn * k50["v_bar"]
    u60 = fsgn * k60["v_bar"]

    m20 = k20["ma_rel"]
    m35 = k35["ma_rel"]
    m50 = k50["ma_rel"]
    m60 = k60["ma_rel"]

    g20_35 = fsgn * (m20 - m35) / atr_safe
    g35_50 = fsgn * (m35 - m50) / atr_safe
    g50_60 = fsgn * (m50 - m60) / atr_safe
    c_to_20 = fsgn * (c_rel - m20) / atr_safe

    valid = (
        np.isfinite(atr_safe)
        & np.isfinite(u20)
        & np.isfinite(u35)
        & np.isfinite(u50)
        & np.isfinite(u60)
    )

    lead20 = valid & (bsr20 >= 0) & (u20 > 0.0)
    mid35 = lead20 & (bsr35 >= 0) & (bsr20 >= bsr35) & (g20_35 > 0.0) & (u35 > 0.0)

    base_3line = (
        mid35
        & (bsr50 >= 0)
        & (bsr35 >= bsr50)
        & (u50 > 0.0)
        & (c_to_20 > 0.0)
    )

    if formulation == SAC_F1_PHASE_ORDER_CORE:
        sac3_raw = base_3line
    elif formulation == SAC_F2_ORDERED_FAN_NOCOIL:
        lag_ok = ((bsr20 - bsr35) <= 35) & ((bsr35 - bsr50) <= 50) & (bsr50 <= 50)
        fan_ok = (u20 >= u35) & ((u35 > u50) | (g35_50 > 0.0))
        sac3_raw = base_3line & lag_ok & fan_ok & (~is_coil)
    else:
        lag_ok = (
            ((bsr20 - bsr35) <= 35)
            & ((bsr35 - bsr50) <= 50)
            & ((bsr50 - bsr60) <= 60)
            & (bsr50 <= 50)
        )
        fan_ok = (
            (u20 >= u35)
            & ((u35 > u50) | (g35_50 > 0.0))
            & (bsr60 >= 0)
            & (bsr50 >= bsr60)
            & (u60 > 0.0)
            & ((u50 > u60) | (g50_60 > 0.0))
        )
        sac3_raw = base_3line & lag_ok & fan_ok & (~is_coil)

    state = np.zeros(n, dtype=np.int8)
    onset = np.zeros(n, dtype=bool)
    cascade_age = np.zeros(n, dtype=np.int32)

    had_sac3 = False
    cur_age = 0
    for i in range(n):
        if not valid[i]:
            had_sac3 = False
            cur_age = 0
            continue
        if sac3_raw[i]:
            if state[i - 1] != SAC3_WAVE12_CASCADE if i > 0 else True:
                onset[i] = True
                cur_age = 1
            else:
                cur_age += 1
            state[i] = SAC3_WAVE12_CASCADE
            cascade_age[i] = cur_age
            had_sac3 = True
        elif had_sac3 and (g20_35[i] > 0.0) and (u35[i] > 0.0) and (not is_coil[i]):
            state[i] = SAC4_MATURE_POST_ARC
            cur_age = 0
        else:
            had_sac3 = False
            cur_age = 0
            if mid35[i]:
                state[i] = SAC2_MID35_RELAY
            elif lead20[i]:
                state[i] = SAC1_LEAD20_ARC
            else:
                state[i] = SAC0_IDLE

    return {
        "state": state,
        "is_wave12_cascade": state == SAC3_WAVE12_CASCADE,
        "is_cascade_onset": onset,
        "is_mature_post_arc": state == SAC4_MATURE_POST_ARC,
        "cascade_age": cascade_age,
        "bsr20": bsr20,
        "bsr35": bsr35,
        "bsr50": bsr50,
        "bsr60": bsr60,
        "g20_35": g20_35,
        "g35_50": g35_50,
    }


def precompute_seq_arc_cascade_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    formulations: Sequence[str] = ALL_SAC_FORMULATIONS,
) -> Dict[str, Any]:
    """Precompute causal `seq_arc_cascade` arrays across requested formulations and sides."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            opens, highs, lows, closes, periods=(5, 10, 20, 35, 50, 60, 120)
        )
    )
    for p in (20, 35, 50, 60):
        ensure_period(pctx, p)

    bctx = (
        shared_box_ctx
        if shared_box_ctx is not None
        else precompute_box_ma_comp_context(opens, highs, lows, closes, shared_prim_ctx=pctx)
    )
    is_coil = scan_box_ma_comp(bctx, formulation="F2_ConvergingRope_ClearBreak")["is_active_coil"]

    cache: Dict[Tuple[int, str], Dict[str, np.ndarray]] = {}
    for fm in formulations:
        for sd in (1, -1):
            cache[(sd, fm)] = _scan_side_formulation(pctx, is_coil, sd, fm)

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "box_ctx": bctx,
        "is_coil": is_coil,
        "cache": cache,
    }


def scan_seq_arc_cascade_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    formulation: str = SAC_F2_ORDERED_FAN_NOCOIL,
) -> Dict[str, np.ndarray]:
    key = (int(sgn), formulation)
    cached = ctx["cache"].get(key)
    if cached is None:
        cached = _scan_side_formulation(ctx["prim_ctx"], ctx["is_coil"], int(sgn), formulation)
        ctx["cache"][key] = cached
    return cached


def evaluate_bar_seq_arc_cascade(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    formulation: str = SAC_F2_ORDERED_FAN_NOCOIL,
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_seq_arc_cascade_for_side(ctx, sgn, formulation=formulation)
    st = int(d["state"][j])
    return {
        "state": st,
        "state_name": SAC_STATE_NAMES[st],
        "is_wave12_cascade": bool(d["is_wave12_cascade"][j]),
        "is_cascade_onset": bool(d["is_cascade_onset"][j]),
        "cascade_age": int(d["cascade_age"][j]),
        "bsr20": int(d["bsr20"][j]),
        "bsr35": int(d["bsr35"][j]),
        "bsr50": int(d["bsr50"][j]),
        "bsr60": int(d["bsr60"][j]),
    }


def make_seq_arc_cascade_gate(
    *,
    formulation: str = SAC_F2_ORDERED_FAN_NOCOIL,
    allow_mature: bool = False,
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    memo: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        if bar_index < 0 or bar_index >= len(bars):
            return False
        sig = (len(bars), int(bars[-1]["time"]), float(bars[-1]["close"]))
        ctx = memo.get(sig)
        if ctx is None:
            memo.clear()
            o = [float(b["open"]) for b in bars]
            h = [float(b["high"]) for b in bars]
            l = [float(b["low"]) for b in bars]
            c = [float(b["close"]) for b in bars]
            ctx = precompute_seq_arc_cascade_context(o, h, l, c, formulations=(formulation,))
            memo[sig] = ctx
        d = scan_seq_arc_cascade_for_side(ctx, side, formulation=formulation)
        if bool(d["is_wave12_cascade"][bar_index]):
            return True
        if allow_mature and bool(d["is_mature_post_arc"][bar_index]):
            return True
        return False

    return _gate


REGIME_FN = precompute_seq_arc_cascade_context
