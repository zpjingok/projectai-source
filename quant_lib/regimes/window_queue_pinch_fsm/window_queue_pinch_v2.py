r"""Scale-Decoupled & Virgin-Wave0-Aware SMA Window-Dropout Queue Pinch State Machine
(`window_queue_pinch_v2.py` · `D-72 / D-75 / D-78 / D-80`).

Evolves `window_queue_pinch_v1.py` (`363ef1e1ef0a`, kept 100% frozen) to fix two Class I
structural mechanism-coupling bugs exposed by `STR-V2-0012/S-0790` (`KQ.i@CZCE.SH 5m 1796205000`
short) while keeping `0` false positives on terminal fake-turn traps (`SHFE.br 10m 1793703000`):

  1. **Class I Fix A — Carrier-Scale Decoupling for `(f, m)` S-Curves (Eliminating Waist Self-Lock)**:
     By mathematical definition of an `(f, m)` S-curve (`(5, 10)` or `(10, 20)`), Stage 1 opens
     a peak gap `g_peak(f, m) >= theta_pk` and Stage 2 pulls back toward `MA_m` (`ret_ratio <= 0.55`),
     leaving Stage-1 peak closes in `C_{i-f .. i-f+2}` (`Q_pre(f) <= 0`). Checking same-scale
     `WQP(f, m)` against an `(f, m)` S-curve self-locks on its own healthy waist!
     In `v2`, an `(f, m)` S-curve checks ONLY its **outer carrier pair**:
       - `(5, 10)` S-curve -> checks outer carrier `WQP(10, 20)` (never `WQP(5, 10)`);
       - `(10, 20)` S-curve -> checks outer carrier `WQP(20, 35)` (never `WQP(10, 20)`);
       - `(20, 35)` / `(35, 50)` S-curve -> unvetoed by micro-window queue pinch.

  2. **Class I Fix B — Virgin First-Pullback Exemption (`TYV dip_ord == 0` + `20-35` Orbit + `10-20-35` Fan)**:
     For fast non-S micro-turns (`ICR` / `SCS` where `carrier_pair = None`), `WQP(5, 10)` is
     exempted when ALL three hold simultaneously:
       - `TYV` (`POOL_20_35_50` or `POOL_35_50_60`) is in **`TYV_F3_VIRGINWAVE0_NOCOIL`**
         (`dip_ord == 0` first virgin wave, firm unbroken 3-line spine, active vigor, non-coil);
       - **`MA20-35` orbit + `10-20-35` pro-trend fan** hold (`g(10,20) > 0`, `g(20,35) > 0`,
         `u_bar_10 > 0`, `u_bar_20 > 0`, `u_bar_35 > 0`); AND
       - Outer carrier `WQP(10, 20)` is healthy (`not is_exhausted(10, 20)`).
     Note: Terminal fake turns like `SHFE.br 10m 1793703000` have `dip_ord == 1` (`!= 0`), so
     they remain `100%` vetoed!

Three Competing Formulations (`D-68`):
  - `WQP2_F1_FlatPairUnion_V1Ref`: Exact `v1` indiscriminate `WQP(5,10) | WQP(10,20)` veto.
  - `WQP2_F2_CarrierDecoupled_VirginWave0Exempt` (Main `v2`): Carrier-decoupled S-curve veto +
    `TYV dip_ord == 0` & `10-20-35` fan exemption on `WQP(5, 10)`.
  - `WQP2_F3_Carrier1020Only_No510`: Drops `WQP(5, 10)` entry veto completely (`WQP(10, 20)` only).

Hard Constitutional Locks (`AGENTS.md` & `D-72 / D-75 / D-78 / D-80`):
  - Pure `regimes/` state machine: ZERO stop-loss, ZERO exit, ZERO sizing, ZERO `entries/` or
    `exits/` imports, ZERO `pandas`, ZERO calendar-time/gap parameters (`D-75`).
  - Origin-shifted `p0 = C_0` coordinates: bit-exact affine mirror symmetry (`P' = K - P`,
    `sgn -> -sgn`), positive scale invariance (`P' = alpha * P`), and strict causality (`t <= j`).
"""
from __future__ import annotations

from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import precompute_box_ma_comp_context
from quant_lib.regimes.ma_primitives import ensure_period, precompute_ma_primitives_context
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
    POOL_20_35_50,
    POOL_35_50_60,
    TYV_F3_VIRGINWAVE0_NOCOIL,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v1 import (
    ALL_WQP_PAIRS,
    PAIR_5_10,
    PAIR_10_20,
    PAIR_20_35,
    WQP_F2_QUEUE_PINCH_CHAR1V2,
    precompute_window_queue_pinch_context,
    scan_window_queue_pinch_for_side,
)

VERSION = "2.0.0-window-queue-pinch-decoupled"

WQP2_F1_FLAT_V1REF = "WQP2_F1_FlatPairUnion_V1Ref"
WQP2_F2_CARRIER_VIRGIN0_EXEMPT = "WQP2_F2_CarrierDecoupled_VirginWave0Exempt"
WQP2_F3_CARRIER1020_ONLY = "WQP2_F3_Carrier1020Only_No510"
ALL_WQP2_FORMULATIONS: Tuple[str, ...] = (
    WQP2_F1_FLAT_V1REF,
    WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    WQP2_F3_CARRIER1020_ONLY,
)


def _compute_virgin_wave0_fan_mask(
    pctx: Dict[str, Any],
    tyv_ctx: Dict[str, Any],
    sgn: int,
) -> np.ndarray:
    """True when `TYV dip_ord == 0` virgin vigor holds alongside `10-20-35` pro-trend orbit fan."""
    fsgn = float(sgn)
    atr = pctx["atr"]
    atr_safe = np.where(np.isfinite(atr) & (atr > 1e-12), atr, np.nan)

    k10 = ensure_period(pctx, 10)
    k20 = ensure_period(pctx, 20)
    k35 = ensure_period(pctx, 35)

    g10_20 = fsgn * (k10["ma_rel"] - k20["ma_rel"]) / atr_safe
    g20_35 = fsgn * (k20["ma_rel"] - k35["ma_rel"]) / atr_safe
    u10 = fsgn * k10["v_bar"]
    u20 = fsgn * k20["v_bar"]
    u35 = fsgn * k35["v_bar"]

    v0_20 = scan_trend_youth_vigor_for_side(
        tyv_ctx, sgn, scale=POOL_20_35_50, formulation=TYV_F3_VIRGINWAVE0_NOCOIL
    )["is_youth_vigor"]
    v0_35 = scan_trend_youth_vigor_for_side(
        tyv_ctx, sgn, scale=POOL_35_50_60, formulation=TYV_F3_VIRGINWAVE0_NOCOIL
    )["is_youth_vigor"]

    eps = 1e-7
    fan_ok = (
        np.isfinite(atr_safe)
        & (g10_20 > eps)
        & (g20_35 > eps)
        & (u10 > eps)
        & (u20 > eps)
        & (u35 > eps)
    )
    return (v0_20 | v0_35) & fan_ok


def precompute_window_queue_pinch_v2_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
    shared_tyv_ctx: Optional[Dict[str, Any]] = None,
    shared_wqp_v1_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute `v2` carrier-decoupled and virgin-wave0-exempted `window_queue_pinch` context."""
    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            opens, highs, lows, closes, periods=(3, 5, 10, 20, 35, 50, 60, 120)
        )
    )
    for p in (3, 5, 10, 20, 35, 50, 60):
        ensure_period(pctx, p)

    bctx = (
        shared_box_ctx
        if shared_box_ctx is not None
        else precompute_box_ma_comp_context(opens, highs, lows, closes, shared_prim_ctx=pctx)
    )
    tyv_ctx = (
        shared_tyv_ctx
        if shared_tyv_ctx is not None
        else precompute_trend_youth_vigor_context(
            opens, highs, lows, closes, shared_prim_ctx=pctx, shared_box_ctx=bctx
        )
    )
    wqp_v1 = (
        shared_wqp_v1_ctx
        if shared_wqp_v1_ctx is not None
        else precompute_window_queue_pinch_context(
            opens, highs, lows, closes, pairs=ALL_WQP_PAIRS, shared_prim_ctx=pctx
        )
    )

    virgin_fan_by_side = {
        1: _compute_virgin_wave0_fan_mask(pctx, tyv_ctx, 1),
        -1: _compute_virgin_wave0_fan_mask(pctx, tyv_ctx, -1),
    }

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "box_ctx": bctx,
        "tyv_ctx": tyv_ctx,
        "wqp_v1_ctx": wqp_v1,
        "virgin_fan_by_side": virgin_fan_by_side,
    }


def scan_wqp_veto_v2_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    carrier_pair: Optional[Tuple[int, int]] = None,
    formulation: str = WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
) -> Dict[str, np.ndarray]:
    """Return causal veto masks (`is_vetoed`, `virgin_exempted`, raw `ex_5_10/10_20/20_35`).

    Parameters
    ----------
    carrier_pair:
      - `None`: Fast micro-turn / steep-corridor mode (`ICR` / `SCS`).
      - `(f, m)` tuple (e.g. `(5, 10)`, `(10, 20)`): S-curve mode (`EVO3`), checking ONLY the
        outer carrier scale so `(f, m)` S-curves never self-lock on their own waist pinch.
    """
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_WQP2_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")

    w1 = ctx["wqp_v1_ctx"]
    ex5 = scan_window_queue_pinch_for_side(w1, sgn, pair=PAIR_5_10, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)[
        "is_exhausted"
    ]
    ex10 = scan_window_queue_pinch_for_side(w1, sgn, pair=PAIR_10_20, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)[
        "is_exhausted"
    ]
    ex20 = scan_window_queue_pinch_for_side(w1, sgn, pair=PAIR_20_35, formulation=WQP_F2_QUEUE_PINCH_CHAR1V2)[
        "is_exhausted"
    ]
    virgin_fan = ctx["virgin_fan_by_side"][int(sgn)]
    n = int(ctx["n"])

    if formulation == WQP2_F1_FLAT_V1REF:
        veto = ex5 | ex10
        exempt = np.zeros(n, dtype=bool)
    elif formulation == WQP2_F3_CARRIER1020_ONLY:
        if carrier_pair is not None and int(carrier_pair[0]) >= 10:
            veto = ex20 if int(carrier_pair[0]) == 10 else np.zeros(n, dtype=bool)
        else:
            veto = ex10
        exempt = ex5 & (~veto)
    else:
        # Main WQP2_F2: Carrier-decoupled for S-curves + Virgin-Wave0 fan exemption for micro-turns
        if carrier_pair is not None:
            pf = int(carrier_pair[0])
            if pf == 5:
                veto = ex10
            elif pf == 10:
                veto = ex20
            else:
                veto = np.zeros(n, dtype=bool)
            exempt = ex5 & (~veto)
        else:
            exempt = ex5 & virgin_fan & (~ex10)
            veto = (ex5 & (~virgin_fan)) | ex10

    return {
        "is_vetoed": veto,
        "virgin_exempted": exempt,
        "ex_5_10": ex5,
        "ex_10_20": ex10,
        "ex_20_35": ex20,
        "virgin_fan": virgin_fan,
    }


def evaluate_bar_wqp_veto_v2(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    carrier_pair: Optional[Tuple[int, int]] = None,
    formulation: str = WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_wqp_veto_v2_for_side(ctx, sgn, carrier_pair=carrier_pair, formulation=formulation)
    return {
        "is_vetoed": bool(d["is_vetoed"][j]),
        "virgin_exempted": bool(d["virgin_exempted"][j]),
        "ex_5_10": bool(d["ex_5_10"][j]),
        "ex_10_20": bool(d["ex_10_20"][j]),
        "ex_20_35": bool(d["ex_20_35"][j]),
        "virgin_fan": bool(d["virgin_fan"][j]),
    }


def make_window_queue_pinch_v2_veto_gate(
    *,
    carrier_pair: Optional[Tuple[int, int]] = None,
    formulation: str = WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    """Return True (PASS / NOT vetoed) when `is_vetoed` is False."""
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
            ctx = precompute_window_queue_pinch_v2_context(o, h, l, c)
            memo[sig] = ctx
        d = scan_wqp_veto_v2_for_side(ctx, side, carrier_pair=carrier_pair, formulation=formulation)
        return not bool(d["is_vetoed"][bar_index])

    return _gate


REGIME_FN = precompute_window_queue_pinch_v2_context
