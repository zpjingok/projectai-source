r"""Trend Youth & Pullback Dip-Order Vigor State Machine
(`trend_youth_vigor_v1.py` · `D-72 / D-75 / D-78 / D-80`).

Physical Phenomenon Modeled (Distilled from `#1` Forward Shadow Champion `NR-P1_B3B`, `Run 135`,
`+103.83R` on `225` forward trades; `INE.sc 5m 1796037600`, `SHFE.sn 10m 1795516800`, `S-0584/0585/0599`):
  Existing corridor modules (`ma355060_orbit_fsm`, `ma2035_orbit_fsm`) measure instantaneous
  parallel alignment without distinguishing whether a trend is in its **young Wave-1 / first
  pullback vigorous expansion** or an **aged Wave-3/4+ fish-tail** (`Run 256/ABCD+M` showed
  fish-tails account for `34.4%` of trades at `-3.57R` vs `+122.45R` non-fishtail).

  This zero-magic-number state machine tracks two isomorphic pool scales on `p0`-shifted pure
  continuous-bar SMAs:
    - `POOL_35_50_60`: `(p_sub=5, p_anchor=20, p_spine=35, p_slow=50, p_outer=60)` (Exact `Pool 1`)
    - `POOL_20_35_50`: `(p_sub=5, p_anchor=10, p_spine=20, p_slow=35, p_outer=50)` (Fast mid-pool)

  Once `MA_spine > MA_slow` (directional) and fast MAs (`MA3`, `MA_sub`) establish on the trend
  side of `MA_spine`, it counts discrete excursions `dip_ord` where `MA_sub` dips across
  `MA_anchor`, tracks whether fast MAs ever breached `MA_spine` (`deep_broke_spine`, cleared only
  after closing past the pre-breach wave peak with restored alignment), and checks natural
  `p_sub`-step spine vigor (`expand_step` OR `accel_spine`).

5-State Causal Lifecycle (`TYV0..TYV4` per polarity `sgn in {+1, -1}`):
  - `TYV0_INACTIVE` (`0`): `MA_spine <= MA_slow` (directional).
  - `TYV1_ESTABLISHING` (`1`): `MA_spine > MA_slow` but fast MAs not yet established or 3-line
    spine slopes not all positive.
  - `TYV2_YOUTH_VIGOR` (`2`): Firm 3-line spine + unbroken spine + young wave + active vigor
    (prime high-win-rate permission window).
  - `TYV3_MATURE_HOLD` (`3`): Firm 3-line spine (`TYV_F1`), but aged (`dip_ord > max_dip`) or
    vigor stalled (aged / fish-tail caution zone).
  - `TYV4_SPINE_DAMAGED` (`4`): `MA_spine > MA_slow` still holds, but `deep_broke_spine` is active
    or spine slopes stalled after establishment.

Three Competing Zero-Constant Formulations (`D-68`):
  - `TYV_F1_HoldSpine_AnyAge` (Control): Firm 3-line spine (`dm_sp > 0, dm_sl > 0, dm_out > 0`,
    `C > MA_sp`, unbroken spine) with NO `dip_ord` or vigor cap — isolates the exact value of
    blocking aged fish-tails (`F1 \ F2`).
  - `TYV_F2_YouthDip1_Vigor` (Main · Exact `Run 135` Youth Law): `TYV_F1` + `dip_ord <= 1` +
    (`expand_step` OR `accel_spine`).
  - `TYV_F3_VirginWave0_NoCoil` (Strict Virgin Leg): `TYV_F2` restricted to `dip_ord == 0`
    (zero anchor cross yet) + `not is_active_coil`.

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

VERSION = "1.0.0-trend-youth-vigor"

TYV0_INACTIVE = 0
TYV1_ESTABLISHING = 1
TYV2_YOUTH_VIGOR = 2
TYV3_MATURE_HOLD = 3
TYV4_SPINE_DAMAGED = 4

TYV_STATE_NAMES: Dict[int, str] = {
    TYV0_INACTIVE: "TYV0_INACTIVE",
    TYV1_ESTABLISHING: "TYV1_ESTABLISHING",
    TYV2_YOUTH_VIGOR: "TYV2_YOUTH_VIGOR",
    TYV3_MATURE_HOLD: "TYV3_MATURE_HOLD",
    TYV4_SPINE_DAMAGED: "TYV4_SPINE_DAMAGED",
}

POOL_35_50_60 = "POOL_35_50_60"
POOL_20_35_50 = "POOL_20_35_50"
ALL_TYV_SCALES: Tuple[str, ...] = (POOL_35_50_60, POOL_20_35_50)

SCALE_SPECS: Dict[str, Tuple[int, int, int, int, int]] = {
    POOL_35_50_60: (5, 20, 35, 50, 60),
    POOL_20_35_50: (5, 10, 20, 35, 50),
}

TYV_F1_HOLDSPINE_ANYAGE = "TYV_F1_HoldSpine_AnyAge"
TYV_F2_YOUTHDIP1_VIGOR = "TYV_F2_YouthDip1_Vigor"
TYV_F3_VIRGINWAVE0_NOCOIL = "TYV_F3_VirginWave0_NoCoil"
ALL_TYV_FORMULATIONS: Tuple[str, ...] = (
    TYV_F1_HOLDSPINE_ANYAGE,
    TYV_F2_YOUTHDIP1_VIGOR,
    TYV_F3_VIRGINWAVE0_NOCOIL,
)


def _scan_scale_side(
    pctx: Dict[str, Any],
    is_coil: np.ndarray,
    sgn: int,
    scale: str,
) -> Dict[str, Dict[str, np.ndarray]]:
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if scale not in SCALE_SPECS:
        raise ValueError(f"Unknown scale {scale!r}")

    p_sub, p_anc, p_sp, p_sl, p_out = SCALE_SPECS[scale]
    n = int(pctx["n"])
    c_rel: np.ndarray = pctx["c_rel"]
    atr: np.ndarray = pctx["atr"]
    fsgn = float(sgn)

    m3 = ensure_period(pctx, 3)["ma_rel"]
    m_sub = ensure_period(pctx, p_sub)["ma_rel"]
    m_anc = ensure_period(pctx, p_anc)["ma_rel"]
    m_sp = ensure_period(pctx, p_sp)["ma_rel"]
    m_sl = ensure_period(pctx, p_sl)["ma_rel"]
    m_out = ensure_period(pctx, p_out)["ma_rel"]

    k_step = p_sub
    start_idx = p_out + k_step + 1

    dip_ord_arr = np.zeros(n, dtype=np.int32)
    age_sp_arr = np.zeros(n, dtype=np.int32)
    broke_arr = np.zeros(n, dtype=bool)
    firm_arr = np.zeros(n, dtype=bool)
    vigor_arr = np.zeros(n, dtype=bool)

    st_f1 = np.zeros(n, dtype=np.int8)
    st_f2 = np.zeros(n, dtype=np.int8)
    st_f3 = np.zeros(n, dtype=np.int8)

    age_sp = 0
    dip_ord = 0
    in_dip = False
    established = False
    deep_active = False
    deep_broke = False
    wave_peak_c = -np.inf

    for i in range(start_idx, n):
        msp = float(m_sp[i])
        msl = float(m_sl[i])
        mout = float(m_out[i])
        atri = float(atr[i])
        if not (np.isfinite(mout) and np.isfinite(m_out[i - k_step]) and np.isfinite(atri) and atri > 1e-12):
            age_sp = 0
            dip_ord = 0
            in_dip = False
            established = False
            deep_active = False
            deep_broke = False
            wave_peak_c = -np.inf
            continue

        eps = 1e-7 * atri
        if fsgn * (msp - msl) <= eps:
            age_sp = 0
            dip_ord = 0
            in_dip = False
            established = False
            deep_active = False
            deep_broke = False
            wave_peak_c = -np.inf
            continue

        age_sp += 1
        m3i = float(m3[i])
        msubi = float(m_sub[i])
        manci = float(m_anc[i])
        ci_dir = fsgn * float(c_rel[i])

        if (fsgn * (m3i - msp) > eps) and (fsgn * (msubi - msp) > eps):
            established = True

        if not established:
            st_f1[i] = TYV1_ESTABLISHING
            st_f2[i] = TYV1_ESTABLISHING
            st_f3[i] = TYV1_ESTABLISHING
            age_sp_arr[i] = age_sp
            continue

        if fsgn * (msubi - manci) < -eps:
            if not in_dip:
                dip_ord += 1
                in_dip = True
        elif fsgn * (msubi - manci) > eps:
            in_dip = False

        dm_anc = fsgn * (manci - float(m_anc[i - 1]))
        dm_sp = fsgn * (msp - float(m_sp[i - 1]))
        dm_sl = fsgn * (msl - float(m_sl[i - 1]))
        dm_out = fsgn * (mout - float(m_out[i - 1]))

        aligned_ok = (fsgn * (msubi - manci) > eps) and (fsgn * (manci - msp) > eps)
        if deep_broke and (not deep_active) and (ci_dir > wave_peak_c + eps) and aligned_ok and (dm_anc > eps):
            deep_broke = False

        if (not deep_active) and (fsgn * (m3i - manci) > eps) and (fsgn * (msubi - manci) > eps):
            if ci_dir > wave_peak_c:
                wave_peak_c = ci_dir

        if not deep_active:
            if ((fsgn * (m3i - manci) < -eps) or (fsgn * (msubi - manci) < -eps)) and (dm_sp > eps):
                deep_active = True
                if (fsgn * (m3i - msp) <= eps) or (fsgn * (msubi - msp) <= eps):
                    deep_broke = True
        else:
            if (fsgn * (m3i - msp) <= eps) or (fsgn * (msubi - msp) <= eps):
                deep_broke = True
            if (
                (fsgn * (m3i - manci) > eps)
                and (fsgn * (msubi - manci) > eps)
                and (fsgn * (float(m3[i - 1]) - float(m_anc[i - 1])) > eps)
                and (fsgn * (float(m_sub[i - 1]) - float(m_anc[i - 1])) > eps)
            ):
                deep_active = False

        firm_now = (
            (dm_sp > eps)
            and (dm_sl > eps)
            and (dm_out > eps)
            and (fsgn * (float(c_rel[i]) - msp) > eps)
        )
        expand_step = (
            fsgn * (msp - mout) - fsgn * (float(m_sp[i - k_step]) - float(m_out[i - k_step]))
        ) > eps
        accel_sp = (dm_sp - fsgn * (float(m_sp[i - k_step]) - float(m_sp[i - k_step - 1]))) > eps
        vigor_now = expand_step or accel_sp

        dip_ord_arr[i] = dip_ord
        age_sp_arr[i] = age_sp
        broke_arr[i] = deep_broke
        firm_arr[i] = firm_now
        vigor_arr[i] = vigor_now

        if (not firm_now) or deep_broke:
            st_f1[i] = TYV4_SPINE_DAMAGED
            st_f2[i] = TYV4_SPINE_DAMAGED
            st_f3[i] = TYV4_SPINE_DAMAGED
        else:
            st_f1[i] = TYV2_YOUTH_VIGOR
            if (dip_ord <= 1) and vigor_now:
                st_f2[i] = TYV2_YOUTH_VIGOR
            else:
                st_f2[i] = TYV3_MATURE_HOLD

            if (dip_ord == 0) and vigor_now and (not is_coil[i]):
                st_f3[i] = TYV2_YOUTH_VIGOR
            else:
                st_f3[i] = TYV3_MATURE_HOLD

    out: Dict[str, Dict[str, np.ndarray]] = {}
    for fm, st_arr in (
        (TYV_F1_HOLDSPINE_ANYAGE, st_f1),
        (TYV_F2_YOUTHDIP1_VIGOR, st_f2),
        (TYV_F3_VIRGINWAVE0_NOCOIL, st_f3),
    ):
        yv = st_arr == TYV2_YOUTH_VIGOR
        onset = np.zeros(n, dtype=bool)
        onset[0] = bool(yv[0])
        if n > 1:
            onset[1:] = yv[1:] & (~yv[:-1])
        out[fm] = {
            "state": st_arr,
            "is_youth_vigor": yv,
            "is_youth_onset": onset,
            "is_mature_hold": st_arr == TYV3_MATURE_HOLD,
            "is_spine_damaged": st_arr == TYV4_SPINE_DAMAGED,
            "dip_ord": dip_ord_arr,
            "age_sp": age_sp_arr,
            "deep_broke_spine": broke_arr,
            "firm_spine": firm_arr,
            "vigor_spine": vigor_arr,
        }
    return out


def precompute_trend_youth_vigor_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    scales: Sequence[str] = ALL_TYV_SCALES,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
    shared_box_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute causal `trend_youth_vigor` arrays across scales, formulations, and sides."""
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
    is_coil = scan_box_ma_comp(bctx, formulation="F2_ConvergingRope_ClearBreak")["is_active_coil"]

    cache: Dict[Tuple[int, str], Dict[str, Dict[str, np.ndarray]]] = {}
    for sc in scales:
        for sd in (1, -1):
            cache[(sd, sc)] = _scan_scale_side(pctx, is_coil, sd, sc)

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "prim_ctx": pctx,
        "box_ctx": bctx,
        "is_coil": is_coil,
        "cache": cache,
    }


def scan_trend_youth_vigor_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    scale: str = POOL_35_50_60,
    formulation: str = TYV_F2_YOUTHDIP1_VIGOR,
) -> Dict[str, np.ndarray]:
    if formulation not in ALL_TYV_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}")
    key = (int(sgn), scale)
    by_fm = ctx["cache"].get(key)
    if by_fm is None:
        by_fm = _scan_scale_side(ctx["prim_ctx"], ctx["is_coil"], int(sgn), scale)
        ctx["cache"][key] = by_fm
    return by_fm[formulation]


def evaluate_bar_trend_youth_vigor(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    scale: str = POOL_35_50_60,
    formulation: str = TYV_F2_YOUTHDIP1_VIGOR,
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_trend_youth_vigor_for_side(ctx, sgn, scale=scale, formulation=formulation)
    st = int(d["state"][j])
    return {
        "state": st,
        "state_name": TYV_STATE_NAMES[st],
        "is_youth_vigor": bool(d["is_youth_vigor"][j]),
        "is_mature_hold": bool(d["is_mature_hold"][j]),
        "dip_ord": int(d["dip_ord"][j]),
        "age_sp": int(d["age_sp"][j]),
        "deep_broke_spine": bool(d["deep_broke_spine"][j]),
    }


def make_trend_youth_vigor_gate(
    *,
    scale: str = POOL_35_50_60,
    formulation: str = TYV_F2_YOUTHDIP1_VIGOR,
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
            ctx = precompute_trend_youth_vigor_context(o, h, l, c, scales=(scale,))
            memo[sig] = ctx
        d = scan_trend_youth_vigor_for_side(ctx, side, scale=scale, formulation=formulation)
        return bool(d["is_youth_vigor"][bar_index])

    return _gate


REGIME_FN = precompute_trend_youth_vigor_context
