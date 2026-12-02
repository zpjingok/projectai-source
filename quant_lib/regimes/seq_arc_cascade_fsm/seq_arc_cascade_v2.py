r"""Sequential & Overarching-Dome Multi-MA Reversal-Arc Wave-Propagation State Machine
(`seq_arc_cascade_v2.py` · `D-72 / D-75 / D-78 / D-80`).

Evolves `seq_arc_cascade_v1.py` (`ae339db64be6`, kept 100% frozen) to resolve the Class I
topology omission exposed by `STR-V2-0012/S-0790` (`KQ.i@CZCE.SH 5m 1796205000` short):
  1. **Branch A — Inner-First Bottom/Top Initiation (`v1` `SAC_F2` exact)**:
     `MA20 -> MA35 -> MA50` complete directional reversal arcs in monotonic order
     `bsr_20 >= bsr_35 >= bsr_50 >= 0` (`INE.sc 5m 1796133300` & `1796037600`, `S-0732`).
  2. **Branch B — Overarching `MA35` Dome/Bowl Cap + `(10, 20, 35)` Co-Directional Arc Fan (`S-0790`)**:
     When `MA35` smoothly domes/bowls over first (`bsr_35 > bsr_20 >= 0`, `(bsr_35 - bsr_20) <= 35`)
     and `MA50` follows (`bsr_35 >= bsr_50 >= 0`, `(bsr_35 - bsr_50) <= 50`, `bsr_50 <= 50`),
     `MA10` and `MA20` form a nested secondary reversal arc underneath `MA35` (`bsr_10 >= 0`,
     `bsr_20 >= 0`, `|bsr_10 - bsr_20| <= 20`) with full `(10, 20, 35)` directional fan alignment
     (`g(10, 20) > 0`, `g(20, 35) > 0`, `c_to_10 > 0`, `u_bar_10 >= u_bar_20 > 0`,
     `u_bar_35 > 0`, `(u_bar_35 > u_bar_50) | (g(35, 50) > 0)`).

Three Competing Formulations (`D-68`, zero ad-hoc magic constants):
  - `SAC2_F1_StrictInnerOrder_V1Ref`: Exact `seq_arc_cascade_v1` `SAC_F2_OrderedFan_NoCoil`
    single-variable baseline (`bsr_20 >= bsr_35 >= bsr_50 >= 0` only).
  - `SAC2_F2_DualRelay_Dome35_102035Fan` (Main `v2`): `SAC2_F1` OR Overarching `MA35` Dome +
    `(10, 20, 35)` Co-Directional Arc Fan + `MA35 -> MA50` arrival (`~is_active_coil`).
  - `SAC2_F3_Pure102035_ArcFan_No50`: Pure `(10, 20, 35)` 3-line co-directional arc fan
    (`bsr_10 >= 0, bsr_20 >= 0, bsr_35 >= 0, max_bsr <= 52`, `g(10,20) > 0, g(20,35) > 0`,
    `u_bar_10 >= u_bar_20 > 0, u_bar_35 > 0, ~is_active_coil`) without requiring `MA50` arc arrival.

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
from quant_lib.regimes.seq_arc_cascade_fsm.seq_arc_cascade_v1 import (
    SAC0_IDLE,
    SAC1_LEAD20_ARC,
    SAC2_MID35_RELAY,
    SAC3_WAVE12_CASCADE,
    SAC4_MATURE_POST_ARC,
    SAC_STATE_NAMES,
)

VERSION = "2.0.0-seq-arc-cascade-dual-relay"

SAC2_F1_INNER_V1REF = "SAC2_F1_StrictInnerOrder_V1Ref"
SAC2_F2_DUAL_DOME35_FAN = "SAC2_F2_DualRelay_Dome35_102035Fan"
SAC2_F3_PURE_102035_ARCFAN = "SAC2_F3_Pure102035_ArcFan_No50"
ALL_SAC2_FORMULATIONS: Tuple[str, ...] = (
    SAC2_F1_INNER_V1REF,
    SAC2_F2_DUAL_DOME35_FAN,
    SAC2_F3_PURE_102035_ARCFAN,
)


def _scan_side_formulation_v2(
    pctx: Dict[str, Any],
    is_coil: np.ndarray,
    sgn: int,
    formulation: str,
) -> Dict[str, np.ndarray]:
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_SAC2_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")

    n = int(pctx["n"])
    c_rel: np.ndarray = pctx["c_rel"]
    atr: np.ndarray = pctx["atr"]
    atr_safe = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)
    fsgn = float(sgn)

    bsr_key = "bars_since_rev_up" if sgn == 1 else "bars_since_rev_dn"

    k10 = ensure_period(pctx, 10)
    k20 = ensure_period(pctx, 20)
    k35 = ensure_period(pctx, 35)
    k50 = ensure_period(pctx, 50)
    k60 = ensure_period(pctx, 60)

    a10 = scan_ma_arc(pctx, 10, max_age_p=1.50)
    a20 = scan_ma_arc(pctx, 20, max_age_p=1.50)
    a35 = scan_ma_arc(pctx, 35, max_age_p=1.50)
    a50 = scan_ma_arc(pctx, 50, max_age_p=1.50)
    a60 = scan_ma_arc(pctx, 60, max_age_p=1.50)

    bsr10 = a10[bsr_key]
    bsr20 = a20[bsr_key]
    bsr35 = a35[bsr_key]
    bsr50 = a50[bsr_key]
    bsr60 = a60[bsr_key]

    u10 = fsgn * k10["v_bar"]
    u20 = fsgn * k20["v_bar"]
    u35 = fsgn * k35["v_bar"]
    u50 = fsgn * k50["v_bar"]
    u60 = fsgn * k60["v_bar"]

    m10 = k10["ma_rel"]
    m20 = k20["ma_rel"]
    m35 = k35["ma_rel"]
    m50 = k50["ma_rel"]

    g10_20 = fsgn * (m10 - m20) / atr_safe
    g20_35 = fsgn * (m20 - m35) / atr_safe
    g35_50 = fsgn * (m35 - m50) / atr_safe
    c_to_10 = fsgn * (c_rel - m10) / atr_safe
    c_to_20 = fsgn * (c_rel - m20) / atr_safe

    eps = 1e-7
    valid = (
        np.isfinite(atr_safe)
        & np.isfinite(u10)
        & np.isfinite(u20)
        & np.isfinite(u35)
        & np.isfinite(u50)
        & np.isfinite(u60)
    )

    lead20 = valid & (bsr20 >= 0) & (u20 > eps)
    mid35_inner = lead20 & (bsr35 >= 0) & (bsr20 >= bsr35) & (g20_35 > eps) & (u35 > eps)

    # Branch A: Inner-first 20 -> 35 -> 50 sequential cascade (`v1` exact `SAC_F2`)
    branch_inner_v1 = (
        mid35_inner
        & (bsr50 >= 0)
        & (bsr35 >= bsr50)
        & ((bsr20 - bsr35) <= 35)
        & ((bsr35 - bsr50) <= 50)
        & (bsr50 <= 50)
        & (u50 > eps)
        & (c_to_20 > eps)
        & (u20 >= u35 - eps)
        & ((u35 > u50 + eps) | (g35_50 > eps))
        & (~is_coil)
    )

    # Branch B: Overarching MA35 dome cap (`bsr35 > bsr20`) + `(10, 20, 35)` co-directional arc fan + MA50 follow
    fan_102035 = (
        valid
        & (bsr10 >= 0)
        & (bsr20 >= 0)
        & (bsr35 >= 0)
        & (g10_20 > eps)
        & (g20_35 > eps)
        & (c_to_10 > eps)
        & (u10 >= u20 - eps)
        & (u20 > eps)
        & (u35 > eps)
        & (~is_coil)
    )
    branch_dome35_fan = (
        fan_102035
        & (bsr35 > bsr20)
        & ((bsr35 - bsr20) <= 35)
        & (np.abs(bsr10 - bsr20) <= 20)
        & (bsr50 >= 0)
        & (bsr35 >= bsr50)
        & ((bsr35 - bsr50) <= 50)
        & (bsr50 <= 50)
        & (u50 > eps)
        & ((u35 > u50 + eps) | (g35_50 > eps))
    )

    mid35_any = mid35_inner | (fan_102035 & (bsr35 > bsr20) & ((bsr35 - bsr20) <= 35))

    if formulation == SAC2_F1_INNER_V1REF:
        sac3_raw = branch_inner_v1
        mid_mask = mid35_inner
    elif formulation == SAC2_F2_DUAL_DOME35_FAN:
        sac3_raw = branch_inner_v1 | branch_dome35_fan
        mid_mask = mid35_any
    else:
        max_bsr_3 = np.maximum(np.maximum(bsr10, bsr20), bsr35)
        sac3_raw = fan_102035 & (max_bsr_3 <= 52)
        mid_mask = mid35_any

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
        elif had_sac3 and (g20_35[i] > eps) and (u35[i] > eps) and (not is_coil[i]):
            state[i] = SAC4_MATURE_POST_ARC
            cur_age = 0
        else:
            had_sac3 = False
            cur_age = 0
            if mid_mask[i]:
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
        "is_inner_branch": branch_inner_v1,
        "is_dome35_branch": branch_dome35_fan,
        "cascade_age": cascade_age,
        "bsr10": bsr10,
        "bsr20": bsr20,
        "bsr35": bsr35,
        "bsr50": bsr50,
        "bsr60": bsr60,
        "g10_20": g10_20,
        "g20_35": g20_35,
        "g35_50": g35_50,
    }


def precompute_seq_arc_cascade_v2_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    formulations: Sequence[str] = ALL_SAC2_FORMULATIONS,
) -> Dict[str, Any]:
    """Precompute causal `seq_arc_cascade_v2` arrays across formulations and sides."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            opens, highs, lows, closes, periods=(5, 10, 20, 35, 50, 60, 120)
        )
    )
    for p in (10, 20, 35, 50, 60):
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
            cache[(sd, fm)] = _scan_side_formulation_v2(pctx, is_coil, sd, fm)

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "box_ctx": bctx,
        "is_coil": is_coil,
        "cache": cache,
    }


def scan_seq_arc_cascade_v2_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    formulation: str = SAC2_F2_DUAL_DOME35_FAN,
) -> Dict[str, np.ndarray]:
    key = (int(sgn), formulation)
    cached = ctx["cache"].get(key)
    if cached is None:
        cached = _scan_side_formulation_v2(ctx["prim_ctx"], ctx["is_coil"], int(sgn), formulation)
        ctx["cache"][key] = cached
    return cached


def evaluate_bar_seq_arc_cascade_v2(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    formulation: str = SAC2_F2_DUAL_DOME35_FAN,
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_seq_arc_cascade_v2_for_side(ctx, sgn, formulation=formulation)
    st = int(d["state"][j])
    return {
        "state": st,
        "state_name": SAC_STATE_NAMES[st],
        "is_wave12_cascade": bool(d["is_wave12_cascade"][j]),
        "is_inner_branch": bool(d["is_inner_branch"][j]),
        "is_dome35_branch": bool(d["is_dome35_branch"][j]),
        "cascade_age": int(d["cascade_age"][j]),
        "bsr10": int(d["bsr10"][j]),
        "bsr20": int(d["bsr20"][j]),
        "bsr35": int(d["bsr35"][j]),
        "bsr50": int(d["bsr50"][j]),
        "bsr60": int(d["bsr60"][j]),
    }


def make_seq_arc_cascade_v2_gate(
    *,
    formulation: str = SAC2_F2_DUAL_DOME35_FAN,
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
            ctx = precompute_seq_arc_cascade_v2_context(o, h, l, c, formulations=(formulation,))
            memo[sig] = ctx
        d = scan_seq_arc_cascade_v2_for_side(ctx, side, formulation=formulation)
        if bool(d["is_wave12_cascade"][bar_index]):
            return True
        if allow_mature and bool(d["is_mature_post_arc"][bar_index]):
            return True
        return False

    return _gate


REGIME_FN = precompute_seq_arc_cascade_v2_context
