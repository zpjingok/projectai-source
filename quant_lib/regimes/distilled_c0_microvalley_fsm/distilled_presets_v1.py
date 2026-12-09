r"""Distilled Pure-Pre2025 White-Box Canonical Regime Presets (`distilled_presets_v1.py`).

Constitutional Positioning (`CANONICAL_10_CATALOG.md` + `AGENTS.md` Iron Rules 1–6):
  1. **Zero 12th Base FSM Sprawl**: Thin composite regime layer mounting existing canonical base
     modules (`FSM_01`, `FSM_03`, `FSM_04`, `FSM_05`, `FSM_06`, `FSM_07`, `FSM_09`, `FSM_10`) on
     ONE shared `ma_primitives` context (`pctx`), with exact origin-shifted dimensionless kinematics.
  2. **Strict Module Separation (Zero Entry `OR` Mixing — Iron Rule 5)**:
     - **Guard G (`BoxPinchGuard`)**: Shared counterexample shield combining `FSM_09` (`BC1_ACTIVE_COIL`
       unbroken sideways multi-MA rope box) + `FSM_05` (`WQP2_F2` carrier-scale decoupled window-dropout
       queue pinch so `(5,10)` / `(10,20)` turns check outer carrier `(10,20)` / `(20,35)` without waist
       self-lock) + soft down-weight warning (`risk_mult=0.5`, never hard ban) on counter-MA120
       macro-wall black-hole (`WB_BLACKHOLE_GUARD`) and `FSM_10` climax shock.
     - **Preset A (`SwingC0CompressedFanFSM`)**: Medium/Large-TF (`60m/120m` domestic `All_15` /
       `60m/240m` MT4) `C0` compressed-base fan-aligned strong-open 5-state machine (`<= 5` core free
       parameters). Anchored on cross-market `Q1_CORE_GOLDMINE` `C0` (`All_15 60m+120m` `2t=+0.3134R`,
       MT4 `2t=+0.0759R`) rather than domestic-overfitted high-extension `WB_SWING_01` (kept only as
       explicit ablation control `SC0_F3` with MT4 `-0.0731R` warning).
     - **Preset B (`ShortMicroValleyFSM`)**: Short-TF (`5m/10m`) `(5, 10, 20)` strong-carrier low-speed
       micro-valley 5-state machine (`<= 5` core free parameters), distilled from `2021–2024` `1m`-locked
       real contracts (`WB_SHORT_5M10M_02` `2t=+0.3079R`, `Winsorized_95%=+17.14R` & `01` `2t=+0.1008R`).
       Pure-OHLC scanner stays 100% symbol-agnostic (`D-75`), while `check_short_microvalley_execution_gate`
       decouples the mandatory `LowCost6 + stop >= 14t + cost_1t_r <= 18%` execution precondition.
  3. **Bit-Exact Mathematical Invariants**:
     - Pure OHLC (`opens, highs, lows, closes` only; zero volume/OI, zero calendar clock `D-75`).
     - Strict causality (`t <= j`, zero future bar dependency).
     - Exact affine mirror symmetry (`P' = K - P, sgn' = -sgn`, max diff `< 1e-10`).
     - Exact positive scale invariance (`P' = alpha * P, alpha > 0`, max diff `< 1e-10`).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional, Sequence, Tuple

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from quant_lib.regimes.box_ma_compression_fsm.box_ma_comp_v1 import (
    precompute_box_ma_comp_context,
    scan_box_ma_comp,
)
from quant_lib.regimes.climax_orbit_fsm.v2 import (
    precompute_climax_orbit_v2_context,
    scan_climax_orbit_v2_for_side,
)
from quant_lib.regimes.ma2035_orbit_fsm.ma2035_orbit_v2 import (
    precompute_ma2035_orbit_v2_context,
    scan_ma2035_orbit_v2_for_side,
)
from quant_lib.regimes.ma_primitives import precompute_ma_primitives_context
from quant_lib.regimes.ma_puff_shrink_fsm.v1 import (
    precompute_ma_puff_shrink_context,
    scan_ma_puff_shrink_for_side,
)
from quant_lib.regimes.macro_trend_bg_fsm.macro_trend_bg_v1 import (
    precompute_macro_trend_bg_v1_context,
    scan_macro_trend_bg_v1_for_side,
)
from quant_lib.regimes.single_ma_s_fsm.v1 import (
    precompute_s_fsm_context,
    scan_single_ma_s_fsm,
)
from quant_lib.regimes.trend_youth_vigor_fsm.trend_youth_vigor_v1 import (
    POOL_20_35_50,
    TYV_F2_YOUTHDIP1_VIGOR,
    precompute_trend_youth_vigor_context,
    scan_trend_youth_vigor_for_side,
)
from quant_lib.regimes.window_queue_pinch_fsm.window_queue_pinch_v2 import (
    WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    precompute_window_queue_pinch_v2_context,
    scan_wqp_veto_v2_for_side,
)

VERSION = "1.0.0-distilled-c0-microvalley-presets-v603"

# Decoupled execution/friction universe metadata for ShortMicroValleyFSM (never used inside OHLC math)
LOWCOST6_CANONICAL_SYMBOLS: Tuple[str, ...] = (
    "CFFEX.IM",
    "GFEX.lc",
    "INE.sc",
    "SHFE.br",
    "SHFE.ni",
    "SHFE.sn",
)
SMV_REQUIRED_EXIT_PAIRING = "STEP_PROFIT_LOCK_ONLY"

# ---------------- Guard G States (Box + Queue-Pinch + Soft Caution) ----------------
BPG0_CLEAR = 0
BPG1_SOFT_CAUTION = 1
BPG2_PINCH_VETO = 2
BPG3_COIL_BOX_VETO = 3

BPG_STATE_NAMES: Dict[int, str] = {
    BPG0_CLEAR: "BPG0_CLEAR",
    BPG1_SOFT_CAUTION: "BPG1_SOFT_CAUTION",
    BPG2_PINCH_VETO: "BPG2_PINCH_VETO",
    BPG3_COIL_BOX_VETO: "BPG3_COIL_BOX_VETO",
}

# ---------------- Preset A States (Swing 60m/120m C0 Compressed Fan) ----------------
SC0_0_INACTIVE = 0
SC0_1_BASE_COILING = 1
SC0_2_ARMED_FAN = 2
SC0_3_ACTIVE_GOLDMINE = 3
SC0_4_OVEREXT_OR_VETOED = 4

SC0_STATE_NAMES: Dict[int, str] = {
    SC0_0_INACTIVE: "SC0_0_INACTIVE",
    SC0_1_BASE_COILING: "SC0_1_BASE_COILING",
    SC0_2_ARMED_FAN: "SC0_2_ARMED_FAN",
    SC0_3_ACTIVE_GOLDMINE: "SC0_3_ACTIVE_GOLDMINE",
    SC0_4_OVEREXT_OR_VETOED: "SC0_4_OVEREXT_OR_VETOED",
}

SC0_F1_CROSSMARKET_COMPRESSEDFAN = "SC0_F1_CrossMarket_CompressedFan"
SC0_F2_STRICTMACRO_COMPRESSEDFAN = "SC0_F2_StrictMacroFloor_CompressedFan"
SC0_F3_DOMESTIC_HIGHEXT_CONTROL = "SC0_F3_DomesticHighExt_Control"
ALL_SC0_FORMULATIONS: Tuple[str, ...] = (
    SC0_F1_CROSSMARKET_COMPRESSEDFAN,
    SC0_F2_STRICTMACRO_COMPRESSEDFAN,
    SC0_F3_DOMESTIC_HIGHEXT_CONTROL,
)

# ---------------- Preset B States (Short 5m/10m LowCost6 Micro-Valley) ----------------
SMV_0_NO_CARRIER = 0
SMV_1_CHASING_SPIKE = 1
SMV_2_VALLEY_DECEL = 2
SMV_3_VALLEY_ACTIVE = 3
SMV_4_OVERHEAT_OR_VETOED = 4

SMV_STATE_NAMES: Dict[int, str] = {
    SMV_0_NO_CARRIER: "SMV_0_NO_CARRIER",
    SMV_1_CHASING_SPIKE: "SMV_1_CHASING_SPIKE",
    SMV_2_VALLEY_DECEL: "SMV_2_VALLEY_DECEL",
    SMV_3_VALLEY_ACTIVE: "SMV_3_VALLEY_ACTIVE",
    SMV_4_OVERHEAT_OR_VETOED: "SMV_4_OVERHEAT_OR_VETOED",
}

SMV_F1_STRICT_PRERIVERFLIP_02 = "SMV_F1_StrictPreRiverFlip_02"
SMV_F2_NONOVERHEATED_YOUTH_VALLEY = "SMV_F2_NonOverheated_YouthValley"
ALL_SMV_FORMULATIONS: Tuple[str, ...] = (
    SMV_F1_STRICT_PRERIVERFLIP_02,
    SMV_F2_NONOVERHEATED_YOUTH_VALLEY,
)

# ---------------- Preset C States (Swing 60m/120m Pro-River Shallow-Squat Arc) ----------------
SRS_0_NO_RIVER = 0
SRS_1_WIDE_CRUISE = 1
SRS_2_SQUAT_DIPPING = 2
SRS_3_SQUAT_ARC_ACTIVE = 3
SRS_4_DEEP_BREAK_OR_VETOED = 4

SRS_STATE_NAMES: Dict[int, str] = {
    SRS_0_NO_RIVER: "SRS_0_NO_RIVER",
    SRS_1_WIDE_CRUISE: "SRS_1_WIDE_CRUISE",
    SRS_2_SQUAT_DIPPING: "SRS_2_SQUAT_DIPPING",
    SRS_3_SQUAT_ARC_ACTIVE: "SRS_3_SQUAT_ARC_ACTIVE",
    SRS_4_DEEP_BREAK_OR_VETOED: "SRS_4_DEEP_BREAK_OR_VETOED",
}

SRS_F1_CROSSMARKET_RIVERSQUAT = "SRS_F1_CrossMarket_RiverSquat"
SRS_F2_STRICT_YOUTH_MACRO_SQUAT = "SRS_F2_StrictYouthMacro_RiverSquat"
ALL_SRS_FORMULATIONS: Tuple[str, ...] = (
    SRS_F1_CROSSMARKET_RIVERSQUAT,
    SRS_F2_STRICT_YOUTH_MACRO_SQUAT,
)


# ---------------- Explicit Free-Parameter Accounting (Iron Rule 4: <= 5 per module) ----------------
@dataclass(frozen=True)
class BoxPinchGuardParams:
    """Explicit parameters for Guard G (`4` parameters <= 5).

    `blackhole_ext_max` & `blackhole_wall_min` trigger ONLY soft risk down-weight (`risk_mult=0.5`),
    never a static hard ban (`KF-11`).
    """

    enable_box_coil_veto: bool = True
    enable_wqp_carrier_veto: bool = True
    blackhole_ext_max: float = -0.27
    blackhole_wall_min: float = 2.63


@dataclass(frozen=True)
class SwingC0Params:
    """Explicit dimensionless parameters for Preset A (`5` core free parameters <= 5).

    Note: Over-extension is gated via local fast-mid gap `max_fm_gap_norm` + `FSM_10` climax/shock
    rather than `(C - MA120)/ATR60`, because normal steady trends saturate `C - MA120` at `+6.0`
    (`C0` centroid `+4.21`), whereas `fm_gap_norm` (`C0` centroid `+0.24`, IQR `0.53`) directly
    isolates non-exploded orbit onset from parabolic climax blow-offs.
    """

    min_pre_break_comp_ratio: float = 0.05
    min_fan_order_score: float = 0.55
    min_fm_gap_norm: float = 0.05
    max_fm_gap_norm: float = 2.20
    min_htf1_align: float = 0.00


@dataclass(frozen=True)
class ShortMicroValleyParams:
    """Explicit dimensionless parameters for Preset B (`5` core free parameters <= 5)."""

    min_fan_order_score: float = 2.03
    max_f_slope_norm: float = 0.083
    max_f_curv_norm: float = 0.0624
    max_htf2_align_strict: float = -1.7821
    min_fm_gap_norm: float = -0.20


@dataclass(frozen=True)
class SwingRiverSquatParams:
    """Explicit dimensionless parameters for Preset C (`5` core free parameters <= 5).

    Anchored 100% on pure `<= 2024-12-31` pro-river shallow-squat `P3` subspace (`0` post-2024 bits).
    Upper fast-mid gap bound is fixed at physical zero `fm_gap_norm <= 0.0` (`MA_f <= MA_m`),
    guaranteeing exact 0% same-ladder overlap with Preset A (`fm_gap_norm >= 0.05`).
    """

    min_htf2_align: float = 0.50
    min_fan_order_score: float = 0.10
    min_fm_gap_norm: float = -1.00
    max_f_slope_norm: float = 0.15
    max_k_trigger_quality: float = 0.80


def normalize_canonical_symbol_code(symbol: str) -> str:
    """Normalize `tianqin:KQ.i@CFFEX.IM` or `KQ.m@SHFE.ni` or `SHFE.ni2405` to `EXCHANGE.root`."""
    s = str(symbol or "").strip()
    if ":" in s:
        s = s.split(":", 1)[1]
    if "@" in s:
        s = s.split("@", 1)[1]
    if "." not in s:
        return s
    exch, rest = s.split(".", 1)
    letters = "".join(ch for ch in rest if ch.isalpha())
    return f"{exch}.{letters}" if letters else f"{exch}.{rest}"


def check_short_microvalley_execution_gate(
    symbol: str,
    timeframe: str,
    stop_ticks: float,
    cost_1t_r: float,
    *,
    min_stop_ticks: float = 14.0,
    max_cost_1t_r: float = 0.18,
    allowed_symbols: Sequence[str] = LOWCOST6_CANONICAL_SYMBOLS,
    allowed_timeframes: Sequence[str] = ("3m", "5m", "10m"),
) -> Dict[str, Any]:
    """Decoupled execution/friction precondition gate for `ShortMicroValleyFSM` (`KF-02 / D-82 / KF-29`).

    Kept strictly outside the pure-OHLC `regimes/` bar scanner so OHLC geometry remains 100%
    symbol- and market-agnostic (`D-75`), while preventing misuse on high-friction `Other_9` symbols.
    """
    norm_sym = normalize_canonical_symbol_code(symbol)
    tf_clean = str(timeframe or "").strip().lower()
    sym_ok = norm_sym in set(allowed_symbols)
    tf_ok = tf_clean in {t.lower() for t in allowed_timeframes}
    stop_ok = float(stop_ticks) >= float(min_stop_ticks) - 1e-12
    cost_ok = float(cost_1t_r) <= float(max_cost_1t_r) + 1e-12
    passed = bool(sym_ok and tf_ok and stop_ok and cost_ok)
    return {
        "passed": passed,
        "normalized_symbol": norm_sym,
        "symbol_in_lowcost6": sym_ok,
        "timeframe_ok": tf_ok,
        "stop_ticks_ok": stop_ok,
        "cost_ratio_ok": cost_ok,
        "required_exit_pairing": SMV_REQUIRED_EXIT_PAIRING,
    }


# ---------------- Exact Causal Rolling Mean & True Range (Zero Cumsum Drift) ----------------
def _exact_rolling_mean_1d(arr: np.ndarray, period: int) -> np.ndarray:
    x = np.asarray(arr, dtype=np.float64)
    n = x.shape[0]
    p = int(period)
    out = np.full(n, np.nan, dtype=np.float64)
    if p <= 0 or n == 0:
        return out
    if p == 1:
        return x.copy()
    if n >= p:
        out[p - 1 :] = np.mean(sliding_window_view(x, p), axis=-1)
    lim = min(n, p - 1)
    for i in range(lim):
        out[i] = float(np.mean(x[: i + 1]))
    return out


def _compute_tr_1d(h_rel: np.ndarray, l_rel: np.ndarray, c_rel: np.ndarray) -> np.ndarray:
    n = c_rel.shape[0]
    if n == 0:
        return np.empty(0, dtype=np.float64)
    tr = np.empty(n, dtype=np.float64)
    tr[0] = max(0.0, float(h_rel[0] - l_rel[0]))
    if n > 1:
        hl = h_rel[1:] - l_rel[1:]
        hc = np.abs(h_rel[1:] - c_rel[:-1])
        lc = np.abs(l_rel[1:] - c_rel[:-1])
        tr[1:] = np.maximum(hl, np.maximum(hc, lc))
    return tr


def _compute_triad_observables_for_side(
    kin_cache: Dict[str, Any],
    fms: Tuple[int, int, int],
    sgn: int,
) -> Dict[str, np.ndarray]:
    """Compute strictly-causal dimensionless geometric arrays matching `v6.0.3` 18D definitions to `<1e-12`."""
    d = float(1 if int(sgn) > 0 else -1)
    c_rel: np.ndarray = kin_cache["c_rel"]
    n = int(c_rel.shape[0])
    if n == 0:
        empty = np.empty(0, dtype=np.float64)
        return {
            k: empty
            for k in (
                "f_slope_norm",
                "f_curv_norm",
                "fm_gap_norm",
                "fan_order_score",
                "k_trigger_quality",
                "pre_break_comp_ratio",
                "htf1_trend_align",
                "htf2_trend_align",
                "dist_to_macro_ma_wall_atr",
                "htf_extension_z",
            )
        }

    o_rel: np.ndarray = kin_cache["o_rel"]
    h_rel: np.ndarray = kin_cache["h_rel"]
    l_rel: np.ndarray = kin_cache["l_rel"]
    atr14_raw: np.ndarray = kin_cache["atr14_sma"]
    atr60_raw: np.ndarray = kin_cache["atr60_sma"]
    smas: Dict[int, np.ndarray] = kin_cache["smas_exact"]

    fp, mp, sp = int(fms[0]), int(fms[1]), int(fms[2])
    for p_req in (fp, mp, sp, 60, 120, 168, 250):
        if p_req not in smas:
            smas[p_req] = _exact_rolling_mean_1d(c_rel, p_req)

    mf = d * smas[fp]
    mm = d * smas[mp]
    ms = d * smas[sp]
    m60 = d * smas[60]
    m120 = d * smas[120]
    m168 = d * smas[168]
    m250 = d * smas[250]
    c_s = d * c_rel

    # Safe causal ATR14 fallback on zero-range prefixes (scale-invariant)
    a_safe = atr14_raw.copy()
    bad_a = (~np.isfinite(a_safe)) | (a_safe <= 0.0)
    if bool(np.any(bad_a)):
        for i in np.flatnonzero(bad_a):
            med_prefix = float(np.nanmedian(atr14_raw[: i + 1]))
            a_safe[i] = med_prefix if (np.isfinite(med_prefix) and med_prefix > 0.0) else 1e-12

    a_eps = np.maximum(1e-12 * a_safe, 1e-30)
    tie_tol = 1e-10 * a_safe

    idx = np.arange(n, dtype=np.int64)
    idx_m1 = np.maximum(0, idx - 1)
    idx_m2 = np.maximum(0, idx - 2)
    idx_m3 = np.maximum(0, idx - 3)
    idx_m10 = np.maximum(0, idx - 10)
    idx_m20 = np.maximum(0, idx - 20)

    f_slope = np.clip((mf - mf[idx_m1]) / a_safe, -6.0, 6.0)
    f_curv = np.clip(((mf - mf[idx_m1]) - (mf[idx_m2] - mf[idx_m3])) / a_safe, -6.0, 6.0)
    fm_gap = np.clip((mf - mm) / a_safe, -6.0, 6.0)
    fan_order = np.clip(
        (mm - ms) / a_safe + 0.5 * ((mm - mm[idx_m3]) + (ms - ms[idx_m3])) / (3.0 * a_safe),
        -6.0,
        6.0,
    )

    htf1 = np.clip((m60 - m120) / a_safe + 0.5 * (m60 - m60[idx_m10]) / a_safe, -6.0, 6.0)
    htf2 = np.clip((m120 - m250) / a_safe + 0.5 * (m168 - m168[idx_m20]) / a_safe, -6.0, 6.0)
    atr60_safe = np.maximum(atr60_raw, a_eps)
    htf_ext = np.clip((c_s - m120) / atr60_safe, -6.0, 6.0)

    # Bit-exact vectorized `k_trigger_quality` matching `wide_context_features._directed_candle_score`
    o_s = d * o_rel
    if int(sgn) > 0:
        h_s = h_rel
        l_s = l_rel
    else:
        h_s = -l_rel
        l_s = -h_rel
    body_clip = np.clip((c_s - o_s) / a_safe, -2.0, 2.0)
    rng_s = h_s - l_s
    flat_rng = rng_s <= (1e-12 * a_safe)
    safe_rng = np.where(flat_rng, 1.0, rng_s)
    p_dir = np.where(flat_rng, 0.5, np.clip((c_s - l_s) / safe_rng, 0.0, 1.0))
    w_rej = np.where(flat_rng, 0.0, np.clip((np.minimum(o_s, c_s) - l_s) / safe_rng, 0.0, 1.0))
    k_trig = np.clip(0.5 * body_clip + 1.0 * (p_dir - 0.5) + 0.5 * w_rej, -6.0, 6.0)

    # Vectorized dist_to_macro_ma_wall_atr in [0.0, 8.0]
    macro_stack = np.vstack([m60, m120, m168, m250])  # (4, n)
    ahead_mask = macro_stack > (c_s[None, :] + tie_tol[None, :])
    dists = np.where(ahead_mask, (macro_stack - c_s[None, :]) / a_safe[None, :], np.inf)
    min_dist = np.min(dists, axis=0)
    dist_wall = np.where(np.isfinite(min_dist), np.clip(min_dist, 0.0, 8.0), 8.0)

    # Strictly causal trend_age `l_age` (capped at 200) and `pre_break_comp_ratio`
    # Notice `band_raw` is polarity-invariant (`|mf - ms| + |mm - ms|`).
    band_raw = np.abs(smas[fp] - smas[sp]) + np.abs(smas[mp] - smas[sp])
    csum_band = np.empty(n + 1, dtype=np.float64)
    csum_band[0] = 0.0
    csum_band[1:] = np.cumsum(band_raw, dtype=np.float64)
    csum_atr = np.empty(n + 1, dtype=np.float64)
    csum_atr[0] = 0.0
    csum_atr[1:] = np.cumsum(atr14_raw, dtype=np.float64)

    mm_gt_ms = (mm - ms) > tie_tol
    pre_comp = np.zeros(n, dtype=np.float64)
    l_age_arr = np.zeros(n, dtype=np.int32)
    run_age = 0
    for t in range(n):
        if bool(mm_gt_ms[t]):
            run_age = min(200, run_age + 1)
        else:
            run_age = 0
        l_age_arr[t] = run_age

        ratio_now = float(band_raw[t]) / float(a_safe[t])
        if run_age <= 80:
            t_start = max(0, t - run_age)
            pre_hi = t_start
            pre_lo = max(0, t_start - 30)
            if pre_hi <= pre_lo:
                pre_lo = max(0, t - 30)
                pre_hi = max(pre_lo + 1, t)
        else:
            pre_lo = max(0, t - 90)
            pre_hi = max(pre_lo + 1, t - 30)

        # Direct slice mean (avoids float cumsum cancellation on 100k-bar series for <1e-13 invariance)
        if pre_hi > pre_lo:
            band_pre_mean = float(np.mean(band_raw[pre_lo:pre_hi]))
            a_pre_mean = max(float(np.mean(atr14_raw[pre_lo:pre_hi])), float(a_eps[t]))
        else:
            band_pre_mean = float(band_raw[0])
            a_pre_mean = float(a_safe[t])
        ratio_pre = band_pre_mean / a_pre_mean
        val = float(np.log(max(ratio_now, 1e-6) / (ratio_pre + 0.1)))
        pre_comp[t] = -6.0 if val < -6.0 else (6.0 if val > 6.0 else val)

    return {
        "f_slope_norm": f_slope,
        "f_curv_norm": f_curv,
        "fm_gap_norm": fm_gap,
        "fan_order_score": fan_order,
        "k_trigger_quality": k_trig,
        "pre_break_comp_ratio": pre_comp,
        "htf1_trend_align": htf1,
        "htf2_trend_align": htf2,
        "dist_to_macro_ma_wall_atr": dist_wall,
        "htf_extension_z": htf_ext,
        "trend_age_bars": l_age_arr,
    }


def precompute_distilled_presets_v1_context(
    opens: Sequence[float] | np.ndarray,
    highs: Sequence[float] | np.ndarray,
    lows: Sequence[float] | np.ndarray,
    closes: Sequence[float] | np.ndarray,
    *,
    shared_prim_ctx: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Precompute ONE shared canonical regime context mounting `FSM_01/03/04/05/06/07/09/10`."""
    o_arr = np.asarray(opens, dtype=np.float64)
    h_arr = np.asarray(highs, dtype=np.float64)
    l_arr = np.asarray(lows, dtype=np.float64)
    c_arr = np.asarray(closes, dtype=np.float64)

    pctx = (
        shared_prim_ctx
        if shared_prim_ctx is not None
        else precompute_ma_primitives_context(
            o_arr, h_arr, l_arr, c_arr, periods=(3, 5, 10, 20, 35, 50, 60, 120, 168)
        )
    )
    box_ctx = precompute_box_ma_comp_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    box_scan = scan_box_ma_comp(box_ctx)
    wqp_ctx = precompute_window_queue_pinch_v2_context(
        o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx, shared_box_ctx=box_ctx
    )
    tyv_ctx = precompute_trend_youth_vigor_context(
        o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx, shared_box_ctx=box_ctx
    )
    sfsm_ctx = precompute_s_fsm_context(o_arr, h_arr, l_arr, c_arr, periods=(5, 10, 20, 35))
    orb2035_ctx = precompute_ma2035_orbit_v2_context(
        o_arr, h_arr, l_arr, c_arr, pair=(20, 35), shared_prim_ctx=pctx, shared_sfsm_ctx=sfsm_ctx
    )
    mbg_ctx = precompute_macro_trend_bg_v1_context(o_arr, h_arr, l_arr, c_arr, shared_prim_ctx=pctx)
    puf_ctx = precompute_ma_puff_shrink_context(o_arr, h_arr, l_arr, c_arr, periods=(5, 10, 20, 35, 50, 60))
    clm_ctx = precompute_climax_orbit_v2_context(o_arr, h_arr, l_arr, c_arr)

    c_rel = pctx["c_rel"]
    h_rel = pctx["h_rel"]
    l_rel = pctx["l_rel"]
    c0_origin = float(c_arr[0]) if c_arr.size > 0 else 0.0
    o_rel = o_arr - c0_origin
    tr = _compute_tr_1d(h_rel, l_rel, c_rel)
    atr14_sma = _exact_rolling_mean_1d(tr, 14)
    atr60_sma = _exact_rolling_mean_1d(tr, 60)
    # Dimensionless scale-invariant & affine-mirror-invariant singular limit-lock / zero-ATR shield (0 free params):
    # blocks 2022-03-10 SHFE.ni-style multi-bar limit-locked zero-range stalls from being misread as narrow compression.
    bar_rng = np.maximum(h_rel - l_rel, 0.0)
    flat_bar = bar_rng <= (1e-9 * np.maximum(atr60_sma, 0.0))
    flat_cs = np.concatenate([[0], np.cumsum(flat_bar.astype(np.int32))])
    n_b = int(c_arr.size)
    flat_win14 = np.zeros(n_b, dtype=np.int32)
    if n_b > 0:
        lo_idx = np.maximum(0, np.arange(n_b) - 13)
        flat_win14 = flat_cs[1:] - flat_cs[lo_idx]
    atr_collapsed = (atr14_sma <= 0.0) | ((atr60_sma > 0.0) & (atr14_sma <= 0.15 * atr60_sma))
    is_singular_flat_veto = flat_bar | (flat_win14 >= 4) | atr_collapsed
    smas_exact: Dict[int, np.ndarray] = {
        p: _exact_rolling_mean_1d(c_rel, p) for p in (5, 10, 20, 35, 50, 60, 120, 168, 250)
    }

    kin_cache = {
        "o_rel": o_rel,
        "h_rel": h_rel,
        "l_rel": l_rel,
        "c_rel": c_rel,
        "atr14_sma": atr14_sma,
        "atr60_sma": atr60_sma,
        "is_singular_flat_veto": is_singular_flat_veto,
        "smas_exact": smas_exact,
        "obs_memo": {},
    }

    return {
        "version": VERSION,
        "n": int(pctx["n"]),
        "pctx": pctx,
        "box_ctx": box_ctx,
        "box_scan": box_scan,
        "wqp_ctx": wqp_ctx,
        "tyv_ctx": tyv_ctx,
        "sfsm_ctx": sfsm_ctx,
        "orb2035_ctx": orb2035_ctx,
        "mbg_ctx": mbg_ctx,
        "puf_ctx": puf_ctx,
        "clm_ctx": clm_ctx,
        "kin_cache": kin_cache,
        "guard_memo": {},
        "sc0_memo": {},
        "smv_memo": {},
        "srs_memo": {},
    }


def _get_observables(ctx: Dict[str, Any], fms: Tuple[int, int, int], sgn: int) -> Dict[str, np.ndarray]:
    s_i = 1 if int(sgn) > 0 else -1
    key = (int(fms[0]), int(fms[1]), int(fms[2]), s_i)
    memo: Dict[Any, Dict[str, np.ndarray]] = ctx["kin_cache"]["obs_memo"]
    res = memo.get(key)
    if res is None:
        res = _compute_triad_observables_for_side(ctx["kin_cache"], (key[0], key[1], key[2]), s_i)
        memo[key] = res
    return res


# ==============================================================================
# 1. Guard G: BoxPinchGuard (`FSM_09` Rope-Box + `FSM_05` Carrier Pinch + Soft Caution)
# ==============================================================================
def scan_box_pinch_guard_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    carrier_pair: Optional[Tuple[int, int]] = (10, 20),
    params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, np.ndarray]:
    """Scan causal 4-state `BoxPinchGuard` across all bars for polarity `sgn in {+1, -1}`.

    Note on mechanism decoupling (`window_queue_pinch_v2`):
      Passing `carrier_pair=(5, 10)` checks outer carrier `WQP(10, 20)`; passing `carrier_pair=(10, 20)`
      checks outer carrier `WQP(20, 35)`, preventing an `(f, m)` valley/S-curve from self-locking on
      its own waist pullback.
    """
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    cp_norm = (int(carrier_pair[0]), int(carrier_pair[1])) if carrier_pair is not None else None
    m_key = (int(sgn), cp_norm, params)
    cached = ctx["guard_memo"].get(m_key)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    box_scan = ctx["box_scan"]
    coil_raw = np.asarray(box_scan["is_active_coil"], dtype=bool)
    box_brk = np.asarray(
        box_scan["is_box_breakout_bull"] if sgn == 1 else box_scan["is_box_breakout_bear"],
        dtype=bool,
    )
    coil_veto = (coil_raw & (~box_brk)) if params.enable_box_coil_veto else np.zeros(n, dtype=bool)

    wqp_d = scan_wqp_veto_v2_for_side(
        ctx["wqp_ctx"],
        sgn,
        carrier_pair=cp_norm,
        formulation=WQP2_F2_CARRIER_VIRGIN0_EXEMPT,
    )
    pinch_veto = np.asarray(wqp_d["is_vetoed"], dtype=bool) if params.enable_wqp_carrier_veto else np.zeros(n, dtype=bool)

    # Soft caution flags (risk_mult = 0.5 recommendation, NEVER hard ban — respects KF-11)
    obs = _get_observables(ctx, (10, 20, 35), sgn)
    blackhole_warn = (obs["htf_extension_z"] <= float(params.blackhole_ext_max)) & (
        obs["dist_to_macro_ma_wall_atr"] > float(params.blackhole_wall_min)
    )
    clm_side = scan_climax_orbit_v2_for_side(ctx["clm_ctx"], sgn, triad=(10, 20, 35))
    climax_warn = np.asarray(clm_side["climax_onset"], dtype=bool) | np.asarray(
        clm_side["shock_flag"], dtype=bool
    )
    soft_caution = blackhole_warn | climax_warn

    singular_flat_veto = np.asarray(ctx["kin_cache"]["is_singular_flat_veto"], dtype=bool)
    hard_veto = coil_veto | pinch_veto | singular_flat_veto
    allow = ~hard_veto

    state = np.full(n, BPG0_CLEAR, dtype=np.int32)
    state[soft_caution & allow] = BPG1_SOFT_CAUTION
    state[(pinch_veto | singular_flat_veto) & (~coil_veto)] = BPG2_PINCH_VETO
    state[coil_veto] = BPG3_COIL_BOX_VETO

    risk_mult = np.where(~allow, 0.0, np.where(soft_caution, 0.5, 1.0))

    res = {
        "state": state,
        "allow": allow,
        "is_hard_veto": hard_veto,
        "is_coil_box_veto": coil_veto,
        "is_box_breakout": box_brk,
        "is_wqp_pinch_veto": pinch_veto,
        "is_singular_flat_veto": singular_flat_veto,
        "virgin_exempted": np.asarray(wqp_d["virgin_exempted"], dtype=bool),
        "is_blackhole_soft_warn": blackhole_warn,
        "is_climax_soft_warn": climax_warn,
        "recommended_risk_mult": risk_mult,
    }
    ctx["guard_memo"][m_key] = res
    return res


def evaluate_bar_box_pinch_guard(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    carrier_pair: Optional[Tuple[int, int]] = (10, 20),
    params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_box_pinch_guard_for_side(ctx, sgn, carrier_pair=carrier_pair, params=params)
    st = int(d["state"][j])
    return {
        "state": st,
        "state_name": BPG_STATE_NAMES[st],
        "allow": bool(d["allow"][j]),
        "is_hard_veto": bool(d["is_hard_veto"][j]),
        "is_coil_box_veto": bool(d["is_coil_box_veto"][j]),
        "is_box_breakout": bool(d["is_box_breakout"][j]),
        "is_wqp_pinch_veto": bool(d["is_wqp_pinch_veto"][j]),
        "is_singular_flat_veto": bool(d["is_singular_flat_veto"][j]),
        "virgin_exempted": bool(d["virgin_exempted"][j]),
        "is_blackhole_soft_warn": bool(d["is_blackhole_soft_warn"][j]),
        "is_climax_soft_warn": bool(d["is_climax_soft_warn"][j]),
        "recommended_risk_mult": float(d["recommended_risk_mult"][j]),
    }


# ==============================================================================
# 2. Preset A: SwingC0CompressedFanFSM (`60m/120m` C0 Compressed-Base Fan-Aligned)
# ==============================================================================
def scan_swing_c0_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    fms: Tuple[int, int, int] = (10, 20, 35),
    formulation: str = SC0_F1_CROSSMARKET_COMPRESSEDFAN,
    params: SwingC0Params = SwingC0Params(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, np.ndarray]:
    """Scan causal 5-state `SwingC0CompressedFanFSM` across all bars for polarity `sgn in {+1, -1}`."""
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_SC0_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}; expected one of {ALL_SC0_FORMULATIONS}")

    fms_t = (int(fms[0]), int(fms[1]), int(fms[2]))
    m_key = (int(sgn), fms_t, formulation, params, guard_params)
    cached = ctx["sc0_memo"].get(m_key)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    obs = _get_observables(ctx, fms_t, sgn)
    guard = scan_box_pinch_guard_for_side(
        ctx, sgn, carrier_pair=(fms_t[0], fms_t[1]), params=guard_params
    )

    # Canonical base module flags (`FSM_03` orbit, `FSM_06` puff-shrink, `FSM_04` macro tier)
    orb_d = scan_ma2035_orbit_v2_for_side(ctx["orb2035_ctx"], sgn)
    fsm03_orbit = np.asarray(orb_d["active"], dtype=bool) | np.asarray(orb_d["is_cruise"], dtype=bool)

    p_pair = (fms_t[0], fms_t[1]) if (fms_t[0] in (5, 10, 20) and fms_t[1] in (10, 20, 35, 50)) else (10, 20)
    puf_d = scan_ma_puff_shrink_for_side(ctx["puf_ctx"], sgn, pair=p_pair)
    fsm06_healthy = np.isin(puf_d["state_b"], [1, 2]) | np.isin(puf_d["state_a"], [1, 2])

    mbg_d = scan_macro_trend_bg_v1_for_side(ctx["mbg_ctx"], sgn)
    fsm04_macro = np.asarray(mbg_d["tier"], dtype=np.int32) >= 1

    fan = obs["fan_order_score"]
    comp = obs["pre_break_comp_ratio"]
    fm_gap = obs["fm_gap_norm"]
    htf1 = obs["htf1_trend_align"]
    htf2 = obs["htf2_trend_align"]
    ext_z = obs["htf_extension_z"]

    if formulation == SC0_F3_DOMESTIC_HIGHEXT_CONTROL:
        # Reference control ONLY: WB_SWING_01 (domestic +0.2251R, MT4 -0.0731R counterexample)
        armed_core = (htf2 > 0.4636) & (fan <= 1.3800) & (fan > 0.0)
        ext_ok = ext_z > 1.3024
        core_ready = armed_core & ext_ok
        overext = np.zeros(n, dtype=bool)
    else:
        # Cross-market C0 compressed-base fan-aligned strong-open law
        comp_ok = comp >= float(params.min_pre_break_comp_ratio)
        fan_ok = fan >= float(params.min_fan_order_score)
        gap_floor_ok = fm_gap >= float(params.min_fm_gap_norm)
        htf1_ok = htf1 >= float(params.min_htf1_align)
        overext = (fm_gap > float(params.max_fm_gap_norm)) | guard["is_climax_soft_warn"]

        # Requires either FSM_03 parallel orbit, FSM_06 healthy puff expansion, or fresh box breakout
        canonical_struct_ok = fsm03_orbit | fsm06_healthy | guard["is_box_breakout"]
        armed_core = comp_ok & fan_ok
        core_ready = armed_core & gap_floor_ok & htf1_ok & (~overext) & canonical_struct_ok
        if formulation == SC0_F2_STRICTMACRO_COMPRESSEDFAN:
            core_ready = core_ready & fsm04_macro

    active = core_ready & guard["allow"]

    state = np.full(n, SC0_0_INACTIVE, dtype=np.int32)
    # 1. Base coiling: inside FSM_09 compression box or pre-break narrow band before fan opens
    is_coiling = guard["is_coil_box_veto"] | ((fan > -0.25) & (fan < float(params.min_fan_order_score)) & (comp < float(params.min_pre_break_comp_ratio)))
    state[is_coiling] = SC0_1_BASE_COILING
    # 2. Armed fan: compressed-base memory + fan order met, waiting for full alignment/open
    state[armed_core & (~active)] = SC0_2_ARMED_FAN
    # 4. Over-extended or vetoed after fan formed
    vetoed_or_overext = (fan >= float(params.min_fan_order_score)) & (overext | guard["is_hard_veto"])
    state[vetoed_or_overext] = SC0_4_OVEREXT_OR_VETOED
    # 3. Active cross-market C0 goldmine
    state[active] = SC0_3_ACTIVE_GOLDMINE

    res = {
        "state": state,
        "is_active": active,
        "is_armed": armed_core,
        "is_overextended": overext,
        "guard_allow": guard["allow"],
        "guard_state": guard["state"],
        "recommended_risk_mult": np.where(active, guard["recommended_risk_mult"], 0.0),
        "fsm03_orbit": fsm03_orbit,
        "fsm04_macro": fsm04_macro,
        "fsm06_healthy_puff": fsm06_healthy,
        "pre_break_comp_ratio": comp,
        "fan_order_score": fan,
        "fm_gap_norm": fm_gap,
        "htf1_trend_align": htf1,
        "htf_extension_z": ext_z,
    }
    ctx["sc0_memo"][m_key] = res
    return res


def evaluate_bar_swing_c0(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    fms: Tuple[int, int, int] = (10, 20, 35),
    formulation: str = SC0_F1_CROSSMARKET_COMPRESSEDFAN,
    params: SwingC0Params = SwingC0Params(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_swing_c0_for_side(
        ctx, sgn, fms=fms, formulation=formulation, params=params, guard_params=guard_params
    )
    st = int(d["state"][j])
    gst = int(d["guard_state"][j])
    return {
        "state": st,
        "state_name": SC0_STATE_NAMES[st],
        "is_active": bool(d["is_active"][j]),
        "is_armed": bool(d["is_armed"][j]),
        "is_overextended": bool(d["is_overextended"][j]),
        "guard_allow": bool(d["guard_allow"][j]),
        "guard_state": gst,
        "guard_state_name": BPG_STATE_NAMES[gst],
        "recommended_risk_mult": float(d["recommended_risk_mult"][j]),
        "fsm03_orbit": bool(d["fsm03_orbit"][j]),
        "fsm04_macro": bool(d["fsm04_macro"][j]),
        "fsm06_healthy_puff": bool(d["fsm06_healthy_puff"][j]),
        "pre_break_comp_ratio": float(d["pre_break_comp_ratio"][j]),
        "fan_order_score": float(d["fan_order_score"][j]),
        "fm_gap_norm": float(d["fm_gap_norm"][j]),
        "htf1_trend_align": float(d["htf1_trend_align"][j]),
        "htf_extension_z": float(d["htf_extension_z"][j]),
    }


# ==============================================================================
# 3. Preset B: ShortMicroValleyFSM (`5m/10m` Strong-Carrier Low-Speed Micro-Valley)
# ==============================================================================
def scan_short_microvalley_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    fms: Tuple[int, int, int] = (5, 10, 20),
    formulation: str = SMV_F1_STRICT_PRERIVERFLIP_02,
    params: ShortMicroValleyParams = ShortMicroValleyParams(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, np.ndarray]:
    """Scan causal 5-state `ShortMicroValleyFSM` across all bars for polarity `sgn in {+1, -1}`.

    Pure-OHLC geometric scanner (`D-75`). Callers in `entries/` / `backtests/` MUST pair this with
    `check_short_microvalley_execution_gate` (`LowCost6`, `stop >= 14t`, `cost_1t_r <= 0.18`) and
    step profit-lock exit (`SMV_REQUIRED_EXIT_PAIRING`).
    """
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_SMV_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}; expected one of {ALL_SMV_FORMULATIONS}")

    fms_t = (int(fms[0]), int(fms[1]), int(fms[2]))
    m_key = (int(sgn), fms_t, formulation, params, guard_params)
    cached = ctx["smv_memo"].get(m_key)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    obs = _get_observables(ctx, fms_t, sgn)
    # Carrier-decoupled guard: (5, 10) valley checks outer carrier (10, 20) WQP!
    guard = scan_box_pinch_guard_for_side(
        ctx, sgn, carrier_pair=(fms_t[0], fms_t[1]), params=guard_params
    )

    # Canonical FSM_01 (youth vigor vs fishtail) & FSM_07 (single-MA S-curve / turn pocket)
    tyv_d = scan_trend_youth_vigor_for_side(
        ctx["tyv_ctx"], sgn, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR
    )
    fsm01_fishtail = (np.asarray(tyv_d["dip_ord"], dtype=np.int32) >= 3) | np.asarray(
        tyv_d["deep_broke_spine"], dtype=bool
    )
    fsm01_youth = np.asarray(tyv_d["is_youth_vigor"], dtype=bool)

    p_fast = fms_t[0] if fms_t[0] in (5, 10, 20, 35) else 5
    sf_d = scan_single_ma_s_fsm(ctx["sfsm_ctx"], p_fast)[int(sgn)]
    fsm07_pocket = np.asarray(sf_d["state"], dtype=np.int32) >= 1

    fan = obs["fan_order_score"]
    f_slope = obs["f_slope_norm"]
    f_curv = obs["f_curv_norm"]
    fm_gap = obs["fm_gap_norm"]
    htf2 = obs["htf2_trend_align"]

    carrier_ok = fan > float(params.min_fan_order_score)
    gap_floor_ok = fm_gap >= float(params.min_fm_gap_norm)

    if formulation == SMV_F1_STRICT_PRERIVERFLIP_02:
        # Exact WB_SHORT_5M10M_02 high-purity early-reversal valley (+0.3079R 2t, Winsor95 +17.14R)
        valley_kin_ok = (f_slope <= float(params.max_f_slope_norm)) & gap_floor_ok
        macro_ok = htf2 <= float(params.max_htf2_align_strict)
        spine_ok = ~np.asarray(tyv_d["deep_broke_spine"], dtype=bool)
    else:
        # SMV_F2: Single-mechanism non-overheated youth micro-valley (merges 01 & 02 kinematics cleanly without OR)
        valley_kin_ok = (
            (f_slope <= max(float(params.max_f_slope_norm), 0.10))
            & (f_curv <= float(params.max_f_curv_norm))
            & gap_floor_ok
        )
        macro_ok = htf2 <= 1.50
        spine_ok = ~fsm01_fishtail

    valley_armed = carrier_ok & valley_kin_ok
    active = valley_armed & macro_ok & spine_ok & guard["allow"]

    state = np.full(n, SMV_0_NO_CARRIER, dtype=np.int32)
    # 1. Carrier strong, but MA5 is already spiking fast (chasing high speed/curvature)
    state[carrier_ok & (~valley_kin_ok)] = SMV_1_CHASING_SPIKE
    # 2. Carrier strong + MA5 decelerated into low-speed micro-valley pocket
    state[valley_armed & (~active)] = SMV_2_VALLEY_DECEL
    # 4. Valley geometry present, but macro river overheated, fishtail, or hard vetoed by Box/WQP(10,20)
    overheat_or_veto = valley_armed & ((~macro_ok) | (~spine_ok) | guard["is_hard_veto"])
    state[overheat_or_veto] = SMV_4_OVERHEAT_OR_VETOED
    # 3. Active micro-valley
    state[active] = SMV_3_VALLEY_ACTIVE

    res = {
        "state": state,
        "is_active": active,
        "is_valley_armed": valley_armed,
        "guard_allow": guard["allow"],
        "guard_state": guard["state"],
        "recommended_risk_mult": np.where(active, guard["recommended_risk_mult"], 0.0),
        "fsm01_youth": fsm01_youth,
        "fsm01_fishtail": fsm01_fishtail,
        "fsm07_pocket": fsm07_pocket,
        "fan_order_score": fan,
        "f_slope_norm": f_slope,
        "f_curv_norm": f_curv,
        "fm_gap_norm": fm_gap,
        "htf2_trend_align": htf2,
    }
    ctx["smv_memo"][m_key] = res
    return res


def evaluate_bar_short_microvalley(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    fms: Tuple[int, int, int] = (5, 10, 20),
    formulation: str = SMV_F1_STRICT_PRERIVERFLIP_02,
    params: ShortMicroValleyParams = ShortMicroValleyParams(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_short_microvalley_for_side(
        ctx, sgn, fms=fms, formulation=formulation, params=params, guard_params=guard_params
    )
    st = int(d["state"][j])
    gst = int(d["guard_state"][j])
    return {
        "state": st,
        "state_name": SMV_STATE_NAMES[st],
        "is_active": bool(d["is_active"][j]),
        "is_valley_armed": bool(d["is_valley_armed"][j]),
        "guard_allow": bool(d["guard_allow"][j]),
        "guard_state": gst,
        "guard_state_name": BPG_STATE_NAMES[gst],
        "recommended_risk_mult": float(d["recommended_risk_mult"][j]),
        "fsm01_youth": bool(d["fsm01_youth"][j]),
        "fsm01_fishtail": bool(d["fsm01_fishtail"][j]),
        "fsm07_pocket": bool(d["fsm07_pocket"][j]),
        "fan_order_score": float(d["fan_order_score"][j]),
        "f_slope_norm": float(d["f_slope_norm"][j]),
        "f_curv_norm": float(d["f_curv_norm"][j]),
        "fm_gap_norm": float(d["fm_gap_norm"][j]),
        "htf2_trend_align": float(d["htf2_trend_align"][j]),
        "required_exit_pairing": SMV_REQUIRED_EXIT_PAIRING,
    }


# ==============================================================================
# 4. Preset C: SwingRiverSquatArcFSM (`60m/120m` & MT4 `60m/240m` Pro-River Squat Arc)
# ==============================================================================
def scan_swing_river_squat_for_side(
    ctx: Dict[str, Any],
    sgn: int,
    *,
    fms: Tuple[int, int, int] = (20, 35, 50),
    formulation: str = SRS_F1_CROSSMARKET_RIVERSQUAT,
    params: SwingRiverSquatParams = SwingRiverSquatParams(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, np.ndarray]:
    """Scan causal 5-state `SwingRiverSquatArcFSM` across all bars for polarity `sgn in {+1, -1}`.

    Orthogonal Complement to Preset A (`SwingC0CompressedFanFSM`):
      - Preset A fires ONLY when fast-MA has already expanded above mid-MA (`fm_gap_norm >= 0.05`).
      - Preset C fires ONLY when macro river (`htf2 >= min_htf2_align`) and mid-slow carrier rail
        (`fan_order >= min_fan_order_score`) hold intact while fast-MA has squatted to/below mid-MA
        (`min_fm_gap_norm <= fm_gap_norm <= 0.0`) and begins curving back at low speed (`0 < f_slope <= max_f_slope`)
        without chasing a giant breakout bar (`k_trigger_quality <= max_k_trigger_quality`).
      - Exact 0% same-ladder active-bar overlap with Preset A.
    """
    if sgn not in (1, -1):
        raise ValueError(f"sgn must be 1 or -1, got {sgn!r}")
    if formulation not in ALL_SRS_FORMULATIONS:
        raise ValueError(f"Unknown formulation {formulation!r}; expected one of {ALL_SRS_FORMULATIONS}")

    fms_t = (int(fms[0]), int(fms[1]), int(fms[2]))
    m_key = (int(sgn), fms_t, formulation, params, guard_params)
    cached = ctx["srs_memo"].get(m_key)
    if cached is not None:
        return cached

    n = int(ctx["n"])
    obs = _get_observables(ctx, fms_t, sgn)
    guard = scan_box_pinch_guard_for_side(
        ctx, sgn, carrier_pair=(fms_t[0], fms_t[1]), params=guard_params
    )

    # Canonical base state machine flags (`FSM_01` spine integrity, `FSM_04` macro tier, `FSM_07` S-turn)
    tyv_d = scan_trend_youth_vigor_for_side(
        ctx["tyv_ctx"], sgn, scale=POOL_20_35_50, formulation=TYV_F2_YOUTHDIP1_VIGOR
    )
    fsm01_broken_spine = np.asarray(tyv_d["deep_broke_spine"], dtype=bool)
    fsm01_fishtail = (np.asarray(tyv_d["dip_ord"], dtype=np.int32) >= 3) | fsm01_broken_spine

    mbg_d = scan_macro_trend_bg_v1_for_side(ctx["mbg_ctx"], sgn)
    fsm04_macro = np.asarray(mbg_d["tier"], dtype=np.int32) >= 1

    p_fast = fms_t[0] if fms_t[0] in (5, 10, 20, 35) else 20
    sf_d = scan_single_ma_s_fsm(ctx["sfsm_ctx"], p_fast)[int(sgn)]
    fsm07_pocket = np.asarray(sf_d["state"], dtype=np.int32) >= 1

    htf1 = obs["htf1_trend_align"]
    htf2 = obs["htf2_trend_align"]
    fan = obs["fan_order_score"]
    fm_gap = obs["fm_gap_norm"]
    f_slope = obs["f_slope_norm"]
    f_curv = obs["f_curv_norm"]
    k_trig = obs["k_trigger_quality"]

    river_carrier_ok = (htf2 >= float(params.min_htf2_align)) & (fan >= float(params.min_fan_order_score))
    in_squat_pocket = (fm_gap <= 0.0) & (fm_gap >= float(params.min_fm_gap_norm))
    deep_break = fm_gap < float(params.min_fm_gap_norm)

    # Rounded turn onset: fast-MA has stopped falling and started turning forward at gentle speed,
    # without chasing an overextended spike bar or climax shock.
    # CRITICAL MECHANISM NOTE (Class-I Self-Lock Prevention, verified 2026-12-08):
    # Unlike Preset A (which trades wide-open breakouts `fm_gap >= +0.05` and therefore vetoes
    # unbroken `BC1_ACTIVE_COIL` narrow bands), Preset C explicitly enters INSIDE converged
    # shallow squats (`-1.0 <= fm_gap <= 0.0`, `k_trigger <= 0.80`) BEFORE a breakout bar expands
    # the band, and often on `(20, 35, 50)` where `MA20 <= MA35` triggers `TYV(20,35,50).deep_broke_spine`.
    # Applying `BC1_ACTIVE_COIL` or `TYV(20,35,50)` hard vetoes onto `SRS_F1` self-locks and kills
    # the highest-expectancy converged squats (MT4 `+0.66R/trade`, Domestic `+0.25R/trade`).
    # Therefore `SRS_F1` remains the pure 5-parameter geometric state machine (zero coil/spine self-lock),
    # while `SRS_F2` retains `BoxPinchGuard + FSM_01` hard vetoes strictly as an ablation control.
    turn_kin_ok = (
        (f_slope > 0.0)
        & (f_slope <= float(params.max_f_slope_norm))
        & (k_trig <= float(params.max_k_trigger_quality))
        & (~guard["is_climax_soft_warn"])
    )

    if formulation == SRS_F2_STRICT_YOUTH_MACRO_SQUAT:
        core_ready = (
            river_carrier_ok
            & (htf1 >= 0.0)
            & in_squat_pocket
            & turn_kin_ok
            & (f_curv >= 0.0)
            & (~fsm01_fishtail)
            & guard["allow"]
        )
        active = core_ready
    else:
        core_ready = river_carrier_ok & in_squat_pocket & turn_kin_ok
        active = core_ready

    state = np.full(n, SRS_0_NO_RIVER, dtype=np.int32)
    # 1. River & carrier intact, fast-MA already cruising above mid-MA (Preset A domain)
    state[river_carrier_ok & (fm_gap > 0.0)] = SRS_1_WIDE_CRUISE
    # 2. River & carrier intact, fast-MA dipped into shallow squat pocket, awaiting rounded turn
    state[river_carrier_ok & in_squat_pocket & (~active)] = SRS_2_SQUAT_DIPPING
    # 4. River & carrier present, but squat broke too deep or chased overextended trigger bar
    vetoed_or_broken = river_carrier_ok & (
        deep_break
        | (in_squat_pocket & ((k_trig > float(params.max_k_trigger_quality)) | guard["is_climax_soft_warn"]))
    )
    if formulation == SRS_F2_STRICT_YOUTH_MACRO_SQUAT:
        vetoed_or_broken = vetoed_or_broken | (river_carrier_ok & in_squat_pocket & (guard["is_hard_veto"] | fsm01_fishtail))
    state[vetoed_or_broken] = SRS_4_DEEP_BREAK_OR_VETOED
    # 3. Active river-squat rounded-arc latency setup
    state[active] = SRS_3_SQUAT_ARC_ACTIVE

    soft_risk = np.where(guard["is_blackhole_soft_warn"] | guard["is_climax_soft_warn"], 0.5, 1.0)
    res = {
        "state": state,
        "is_active": active,
        "is_squat_pocket": river_carrier_ok & in_squat_pocket,
        "guard_allow": guard["allow"],
        "guard_state": guard["state"],
        "recommended_risk_mult": np.where(active, soft_risk, 0.0),
        "fsm01_fishtail": fsm01_fishtail,
        "fsm04_macro": fsm04_macro,
        "fsm07_pocket": fsm07_pocket,
        "htf1_trend_align": htf1,
        "htf2_trend_align": htf2,
        "fan_order_score": fan,
        "fm_gap_norm": fm_gap,
        "f_slope_norm": f_slope,
        "f_curv_norm": f_curv,
        "k_trigger_quality": k_trig,
    }
    ctx["srs_memo"][m_key] = res
    return res


def evaluate_bar_swing_river_squat(
    ctx: Dict[str, Any],
    j: int,
    sgn: int,
    *,
    fms: Tuple[int, int, int] = (20, 35, 50),
    formulation: str = SRS_F1_CROSSMARKET_RIVERSQUAT,
    params: SwingRiverSquatParams = SwingRiverSquatParams(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Dict[str, Any]:
    n = int(ctx["n"])
    if j < 0 or j >= n:
        raise IndexError(f"Bar index j={j} out of bounds [0, {n})")
    d = scan_swing_river_squat_for_side(
        ctx, sgn, fms=fms, formulation=formulation, params=params, guard_params=guard_params
    )
    st = int(d["state"][j])
    gst = int(d["guard_state"][j])
    return {
        "state": st,
        "state_name": SRS_STATE_NAMES[st],
        "is_active": bool(d["is_active"][j]),
        "is_squat_pocket": bool(d["is_squat_pocket"][j]),
        "guard_allow": bool(d["guard_allow"][j]),
        "guard_state": gst,
        "guard_state_name": BPG_STATE_NAMES[gst],
        "recommended_risk_mult": float(d["recommended_risk_mult"][j]),
        "fsm01_fishtail": bool(d["fsm01_fishtail"][j]),
        "fsm04_macro": bool(d["fsm04_macro"][j]),
        "fsm07_pocket": bool(d["fsm07_pocket"][j]),
        "htf1_trend_align": float(d["htf1_trend_align"][j]),
        "htf2_trend_align": float(d["htf2_trend_align"][j]),
        "fan_order_score": float(d["fan_order_score"][j]),
        "fm_gap_norm": float(d["fm_gap_norm"][j]),
        "f_slope_norm": float(d["f_slope_norm"][j]),
        "f_curv_norm": float(d["f_curv_norm"][j]),
        "k_trigger_quality": float(d["k_trigger_quality"][j]),
    }


# ---------------- Standard `make_*_gate` Helpers for `entries/` & `strategies/` ----------------
def _memoized_bar_dict_ctx(
    memo: Dict[Tuple[int, int, float], Dict[str, Any]],
    bars: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    sig = (len(bars), int(bars[-1]["time"]), float(bars[-1]["close"]))
    ctx = memo.get(sig)
    if ctx is None:
        memo.clear()
        o = [float(b["open"]) for b in bars]
        h = [float(b["high"]) for b in bars]
        l = [float(b["low"]) for b in bars]
        c = [float(b["close"]) for b in bars]
        ctx = precompute_distilled_presets_v1_context(o, h, l, c)
        memo[sig] = ctx
    return ctx


def make_box_pinch_guard_gate(
    *,
    carrier_pair: Optional[Tuple[int, int]] = (10, 20),
    params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    memo: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        if bar_index < 0 or bar_index >= len(bars):
            return False
        ctx = _memoized_bar_dict_ctx(memo, bars)
        d = scan_box_pinch_guard_for_side(ctx, side, carrier_pair=carrier_pair, params=params)
        return bool(d["allow"][bar_index])

    return _gate


def make_swing_c0_gate(
    *,
    fms: Tuple[int, int, int] = (10, 20, 35),
    formulation: str = SC0_F1_CROSSMARKET_COMPRESSEDFAN,
    params: SwingC0Params = SwingC0Params(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    memo: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        if bar_index < 0 or bar_index >= len(bars):
            return False
        ctx = _memoized_bar_dict_ctx(memo, bars)
        d = scan_swing_c0_for_side(
            ctx, side, fms=fms, formulation=formulation, params=params, guard_params=guard_params
        )
        return bool(d["is_active"][bar_index])

    return _gate


def make_short_microvalley_gate(
    *,
    fms: Tuple[int, int, int] = (5, 10, 20),
    formulation: str = SMV_F1_STRICT_PRERIVERFLIP_02,
    params: ShortMicroValleyParams = ShortMicroValleyParams(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    memo: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        if bar_index < 0 or bar_index >= len(bars):
            return False
        ctx = _memoized_bar_dict_ctx(memo, bars)
        d = scan_short_microvalley_for_side(
            ctx, side, fms=fms, formulation=formulation, params=params, guard_params=guard_params
        )
        return bool(d["is_active"][bar_index])

    return _gate


def make_swing_river_squat_gate(
    *,
    fms: Tuple[int, int, int] = (20, 35, 50),
    formulation: str = SRS_F1_CROSSMARKET_RIVERSQUAT,
    params: SwingRiverSquatParams = SwingRiverSquatParams(),
    guard_params: BoxPinchGuardParams = BoxPinchGuardParams(),
) -> Callable[[Sequence[Dict[str, Any]], int, int], bool]:
    memo: Dict[Tuple[int, int, float], Dict[str, Any]] = {}

    def _gate(bars: Sequence[Dict[str, Any]], bar_index: int, side: int) -> bool:
        if bar_index < 0 or bar_index >= len(bars):
            return False
        ctx = _memoized_bar_dict_ctx(memo, bars)
        d = scan_swing_river_squat_for_side(
            ctx, side, fms=fms, formulation=formulation, params=params, guard_params=guard_params
        )
        return bool(d["is_active"][bar_index])

    return _gate


def check_swing_c0_execution_gate(
    atr14: float,
    tick_size: float,
    *,
    min_atr_ticks: float = 10.0,
) -> Dict[str, Any]:
    """Decoupled execution-layer volatility floor for SwingC0 (KF-02): blocks singular sub-10-tick ATR denominators."""
    t_sz = float(tick_size)
    a14 = float(atr14)
    atr_ticks = (a14 / t_sz) if (t_sz > 0.0 and np.isfinite(a14) and np.isfinite(t_sz)) else 0.0
    passed = bool(t_sz > 0.0 and np.isfinite(atr_ticks) and atr_ticks >= float(min_atr_ticks) - 1e-12)
    return {
        "passed": passed,
        "atr_ticks": float(atr_ticks),
        "min_atr_ticks": float(min_atr_ticks),
    }


REGIME_FN = precompute_distilled_presets_v1_context
