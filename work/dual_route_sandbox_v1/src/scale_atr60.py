"""Component 2: STRICT_SINGLE_CONTRACT_OWN_BARS ATR60 scale, mirror symmetry, scale invariance,
and exact geometric contraction vs ATR denominator decomposition.

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

from contracts import Bar, SchemaViolationError, is_finite_number


@dataclass(frozen=True)
class ATRResult:
    period: int
    value: Optional[float]
    valid: bool
    missing_reason: str
    n_valid_tr: int
    contract: str
    continuity_id: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "period": self.period,
            "value": self.value,
            "valid": self.valid,
            "missing_reason": self.missing_reason,
            "n_valid_tr": self.n_valid_tr,
            "contract": self.contract,
            "continuity_id": self.continuity_id,
        }


@dataclass(frozen=True)
class MirrorResult:
    bars: Tuple[Bar, ...]
    side: int
    anchor_close: float
    positive_domain_valid: bool
    missing_reason: str
    min_mirrored_low: float


@dataclass(frozen=True)
class ContractionDecomposition:
    g_prev: float
    g_curr: float
    a_prev: float
    a_curr: float
    fast_delta: float
    mid_delta: float
    delta_norm: float
    geom_term: float
    denom_term: float
    identity_error: float
    is_rail_break: bool
    is_geometric_contraction: bool
    denom_only_false_contraction: bool
    cause_class: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "g_prev": self.g_prev,
            "g_curr": self.g_curr,
            "a_prev": self.a_prev,
            "a_curr": self.a_curr,
            "fast_delta": self.fast_delta,
            "mid_delta": self.mid_delta,
            "delta_norm": self.delta_norm,
            "geom_term": self.geom_term,
            "denom_term": self.denom_term,
            "identity_error": self.identity_error,
            "is_rail_break": self.is_rail_break,
            "is_geometric_contraction": self.is_geometric_contraction,
            "denom_only_false_contraction": self.denom_only_false_contraction,
            "cause_class": self.cause_class,
        }


def validate_bar_ohlc(bar: Bar, require_positive_price: bool = False) -> Tuple[bool, str]:
    vals = (bar.o, bar.h, bar.l, bar.c)
    if not all(is_finite_number(v) for v in vals):
        return False, "NON_FINITE_OHLC"
    o, h, l, c = float(bar.o), float(bar.h), float(bar.l), float(bar.c)
    if h < l or o < l or o > h or c < l or c > h:
        return False, "INVALID_OHLC"
    if require_positive_price and l <= 0.0:
        return False, "MIRROR_NONPOSITIVE_PRICE_DOMAIN"
    return True, "NONE"


def safe_div(num: float, den: float, zero_reason: str = "ZERO_ATR") -> Tuple[Optional[float], str]:
    if not (is_finite_number(num) and is_finite_number(den)):
        return None, "NON_FINITE_ATR"
    if float(den) <= 0.0:
        return None, zero_reason
    out = float(num) / float(den)
    if not math.isfinite(out):
        return None, "NON_FINITE_ATR"
    return out, "NONE"


def safe_log_ratio(num: float, den: float) -> Tuple[Optional[float], str]:
    ratio, reason = safe_div(num, den, zero_reason="ZERO_ATR")
    if ratio is None:
        return None, reason
    if ratio <= 0.0:
        return None, "ZERO_ATR"
    out = math.log(ratio)
    if not math.isfinite(out):
        return None, "NON_FINITE_ATR"
    return out, "NONE"


def compute_tr_series(
    bars: Sequence[Bar],
    strict_single_contract: bool = True,
) -> List[Tuple[Optional[float], str]]:
    """Compute True Range series strictly within each continuous single-contract segment.

    TR_i = max(H_i - L_i, |H_i - prevC|, |L_i - prevC|).
    Bar 0 (no prior close) and first bar after any contract/continuity break have undefined TR.
    """
    out: List[Tuple[Optional[float], str]] = []
    for i, bar in enumerate(bars):
        ok, reason = validate_bar_ohlc(bar)
        if not ok:
            out.append((None, reason))
            continue
        if i == 0:
            out.append((None, "PREWARM_INSUFFICIENT"))
            continue
        prev = bars[i - 1]
        prev_ok, prev_reason = validate_bar_ohlc(prev)
        if not prev_ok:
            out.append((None, prev_reason))
            continue
        if strict_single_contract:
            if bar.contract != prev.contract:
                out.append((None, "CONTRACT_BREAK"))
                continue
            if bar.continuity_id != prev.continuity_id:
                out.append((None, "GAP_BREAK"))
                continue
        tr = max(
            float(bar.h) - float(bar.l),
            abs(float(bar.h) - float(prev.c)),
            abs(float(bar.l) - float(prev.c)),
        )
        if not math.isfinite(tr):
            out.append((None, "NON_FINITE_OHLC"))
        else:
            out.append((tr, "NONE"))
    return out


def compute_atr_at(
    bars: Sequence[Bar],
    t_idx: int,
    period: int = 60,
    strict_single_contract: bool = True,
) -> ATRResult:
    """Compute arithmetic mean of `period` consecutive valid own-bar TRs ending at t_idx.

    Requires valid prior close and `period` consecutive valid TRs in the same contract & continuity segment
    (minimum period + 1 bars). Never borrows across contract roll or gap break.
    """
    if period <= 0:
        raise SchemaViolationError("INVALID_ATR_PERIOD", f"ATR period must be > 0, got {period}")
    if t_idx < 0 or t_idx >= len(bars):
        raise SchemaViolationError("BAR_INDEX_OUT_OF_RANGE", f"t_idx={t_idx} out of range for len={len(bars)}")

    curr = bars[t_idx]
    ok, reason = validate_bar_ohlc(curr)
    if not ok:
        return ATRResult(period, None, False, reason, 0, curr.contract, curr.continuity_id)

    tr_series = compute_tr_series(bars[: t_idx + 1], strict_single_contract=strict_single_contract)
    start_tr_idx = t_idx - period + 1
    if start_tr_idx < 1:
        # Count contiguous valid TRs ending at t_idx
        n_valid = 0
        for j in range(t_idx, 0, -1):
            if tr_series[j][0] is not None:
                n_valid += 1
            else:
                break
        return ATRResult(period, None, False, "PREWARM_INSUFFICIENT", n_valid, curr.contract, curr.continuity_id)

    tr_vals: List[float] = []
    first_break_reason: Optional[str] = None
    for j in range(t_idx, start_tr_idx - 1, -1):
        val, r = tr_series[j]
        if val is None:
            first_break_reason = r
            break
        if strict_single_contract and (
            bars[j].contract != curr.contract or bars[j].continuity_id != curr.continuity_id
        ):
            first_break_reason = "CONTRACT_BREAK" if bars[j].contract != curr.contract else "GAP_BREAK"
            break
        tr_vals.append(val)

    if len(tr_vals) < period:
        return ATRResult(
            period=period,
            value=None,
            valid=False,
            missing_reason=first_break_reason or "PREWARM_INSUFFICIENT",
            n_valid_tr=len(tr_vals),
            contract=curr.contract,
            continuity_id=curr.continuity_id,
        )

    atr_val = math.fsum(tr_vals) / float(period)
    if not math.isfinite(atr_val):
        return ATRResult(period, None, False, "NON_FINITE_ATR", period, curr.contract, curr.continuity_id)
    if atr_val <= 0.0:
        return ATRResult(period, None, False, "ZERO_ATR", period, curr.contract, curr.continuity_id)
    return ATRResult(period, atr_val, True, "NONE", period, curr.contract, curr.continuity_id)


def compute_sma_at(
    bars: Sequence[Bar],
    t_idx: int,
    period: int,
    strict_single_contract: bool = True,
) -> Tuple[Optional[float], str]:
    if period <= 0:
        raise SchemaViolationError("INVALID_MA_PERIOD", f"MA period must be > 0, got {period}")
    if t_idx < 0 or t_idx >= len(bars):
        raise SchemaViolationError("BAR_INDEX_OUT_OF_RANGE", f"t_idx={t_idx} out of range")
    if t_idx - period + 1 < 0:
        return None, "PREWARM_INSUFFICIENT"
    curr = bars[t_idx]
    closes: List[float] = []
    for j in range(t_idx - period + 1, t_idx + 1):
        b = bars[j]
        ok, reason = validate_bar_ohlc(b)
        if not ok:
            return None, reason
        if strict_single_contract and (b.contract != curr.contract or b.continuity_id != curr.continuity_id):
            return None, "CONTRACT_BREAK" if b.contract != curr.contract else "GAP_BREAK"
        closes.append(float(b.c))
    val = math.fsum(closes) / float(period)
    if not math.isfinite(val):
        return None, "NON_FINITE_OHLC"
    return val, "NONE"


def mirror_bars_around_close(
    bars: Sequence[Bar],
    t_idx: int,
    side: int,
) -> MirrorResult:
    """Exact local OHLC mirroring centered at C_t per LC5-RC2 §3.3.2.

    O' = 2*C_t - O, C' = 2*C_t - C, H' = 2*C_t - L, L' = 2*C_t - H, side' = -side.
    Never clamps non-positive prices to zero; explicitly flags MIRROR_NONPOSITIVE_PRICE_DOMAIN.
    """
    if side not in (-1, 1):
        raise SchemaViolationError("INVALID_SIDE", f"side must be +1 or -1, got {side}")
    if t_idx < 0 or t_idx >= len(bars):
        raise SchemaViolationError("BAR_INDEX_OUT_OF_RANGE", f"t_idx={t_idx} out of range")

    anchor = float(bars[t_idx].c)
    two_c = 2.0 * anchor
    mirrored: List[Bar] = []
    min_low = float("inf")
    for b in bars:
        o_m = two_c - float(b.o)
        c_m = two_c - float(b.c)
        h_m = two_c - float(b.l)
        l_m = two_c - float(b.h)
        if l_m < min_low:
            min_low = l_m
        mirrored.append(
            Bar(
                bar_idx=b.bar_idx,
                open_ts=b.open_ts,
                close_ts=b.close_ts,
                available_at=b.available_at,
                o=o_m,
                h=h_m,
                l=l_m,
                c=c_m,
                contract=b.contract,
                continuity_id=b.continuity_id,
                tradable=b.tradable,
                event_seq=b.event_seq,
            )
        )
    pos_valid = min_low > 0.0
    reason = "NONE" if pos_valid else "MIRROR_NONPOSITIVE_PRICE_DOMAIN"
    return MirrorResult(
        bars=tuple(mirrored),
        side=-side,
        anchor_close=anchor,
        positive_domain_valid=pos_valid,
        missing_reason=reason,
        min_mirrored_low=min_low,
    )


def scale_bars_and_cost(
    bars: Sequence[Bar],
    cost_price: float,
    tick_size: float,
    scale_factor: float,
) -> Tuple[Tuple[Bar, ...], float, float]:
    """Scale OHLC, price-denominated cost, and tick_size by a strictly positive constant."""
    if not is_finite_number(scale_factor) or scale_factor <= 0.0:
        raise SchemaViolationError("INVALID_SCALE_FACTOR", f"scale_factor must be > 0, got {scale_factor}")
    k = float(scale_factor)
    scaled = tuple(
        Bar(
            bar_idx=b.bar_idx,
            open_ts=b.open_ts,
            close_ts=b.close_ts,
            available_at=b.available_at,
            o=float(b.o) * k,
            h=float(b.h) * k,
            l=float(b.l) * k,
            c=float(b.c) * k,
            contract=b.contract,
            continuity_id=b.continuity_id,
            tradable=b.tradable,
            event_seq=b.event_seq,
        )
        for b in bars
    )
    return scaled, float(cost_price) * k, float(tick_size) * k


def decompose_contraction(
    g_prev: float,
    g_curr: float,
    a_prev: float,
    a_curr: float,
    fast_delta: float,
    mid_delta: float,
    eps: float = 1e-12,
) -> ContractionDecomposition:
    """Exact contraction decomposition per LC5-RC2 §3.3.3.

    Delta(g/A) = (g_t - g_{t-1})/A_t + g_{t-1}*(1/A_t - 1/A_{t-1}).
    Separates pure geometric contraction from ATR denominator expansion, and separates
    fast-line stall/pullback from mid-line catch-up.
    """
    if not all(is_finite_number(v) for v in (g_prev, g_curr, a_prev, a_curr, fast_delta, mid_delta)):
        raise SchemaViolationError("NON_FINITE_DECOMP_INPUT", "All contraction decomposition inputs must be finite.")
    if a_prev <= 0.0 or a_curr <= 0.0:
        raise SchemaViolationError("ZERO_OR_NEG_ATR", "ATR values must be strictly positive.")

    delta_norm = (g_curr / a_curr) - (g_prev / a_prev)
    geom_term = (g_curr - g_prev) / a_curr
    denom_term = g_prev * ((1.0 / a_curr) - (1.0 / a_prev))
    identity_error = abs(delta_norm - (geom_term + denom_term))

    is_rail_break = (g_prev > 0.0 and g_curr <= 0.0) or (g_prev < 0.0 and g_curr >= 0.0)
    geom_diff = g_curr - g_prev
    is_geom_contract = (not is_rail_break) and (g_prev > 0.0) and (geom_diff < -eps)
    denom_only_false = (not is_rail_break) and (abs(geom_diff) <= eps) and (delta_norm < -eps)

    if is_rail_break:
        cause = "RAIL_BREAK"
    elif abs(geom_diff) <= eps:
        cause = "DENOM_ONLY_ATR_EXPANSION" if delta_norm < -eps else "FLAT_NO_CONTRACTION"
    elif geom_diff > eps:
        cause = "EXPANSION"
    else:
        # True geometric contraction: g_curr < g_prev
        if fast_delta > eps and mid_delta > eps:
            cause = "BOTH_POS_MID_CATCHUP"
        elif fast_delta < -eps and mid_delta < -eps:
            cause = "BOTH_NEG_FAST_DROP"
        elif abs(fast_delta) <= eps and mid_delta > eps:
            cause = "FAST_STALL_MID_CATCHUP"
        elif fast_delta < -eps and abs(mid_delta) <= eps:
            cause = "FAST_PULLBACK_MID_FLAT"
        else:
            cause = "STRADDLE_ZERO"

    return ContractionDecomposition(
        g_prev=float(g_prev),
        g_curr=float(g_curr),
        a_prev=float(a_prev),
        a_curr=float(a_curr),
        fast_delta=float(fast_delta),
        mid_delta=float(mid_delta),
        delta_norm=float(delta_norm),
        geom_term=float(geom_term),
        denom_term=float(denom_term),
        identity_error=float(identity_error),
        is_rail_break=is_rail_break,
        is_geometric_contraction=is_geom_contract,
        denom_only_false_contraction=denom_only_false,
        cause_class=cause,
    )


def extract_geometry_snapshot(
    bars: Sequence[Bar],
    t_idx: int,
    side: int,
    fast_p: int = 10,
    mid_p: int = 20,
    slow_p: int = 35,
    strict_single_contract: bool = True,
) -> Dict[str, Any]:
    """Compute dimensionless, mirror-symmetric, scale-invariant geometry snapshot at bar t_idx."""
    if side not in (-1, 1):
        raise SchemaViolationError("INVALID_SIDE", f"side must be +1 or -1, got {side}")

    atr60 = compute_atr_at(bars, t_idx, period=60, strict_single_contract=strict_single_contract)
    atr14 = compute_atr_at(bars, t_idx, period=14, strict_single_contract=strict_single_contract)
    atr60_prev = (
        compute_atr_at(bars, t_idx - 1, period=60, strict_single_contract=strict_single_contract)
        if t_idx >= 1
        else ATRResult(60, None, False, "PREWARM_INSUFFICIENT", 0, bars[t_idx].contract, bars[t_idx].continuity_id)
    )

    if not atr60.valid or atr60.value is None:
        return {
            "valid": False,
            "missing_reason": atr60.missing_reason,
            "atr60": atr60.to_dict(),
            "atr14": atr14.to_dict(),
            "features": {},
            "role": "UNAVAILABLE",
        }

    A = atr60.value
    s = float(side)
    curr = bars[t_idx]
    prev = bars[t_idx - 1] if t_idx >= 1 else curr

    # Arithmetic MAs at t, t-1, t-2
    ma_f_0, r_f0 = compute_sma_at(bars, t_idx, fast_p, strict_single_contract)
    ma_f_1, r_f1 = compute_sma_at(bars, t_idx - 1, fast_p, strict_single_contract) if t_idx >= 1 else (None, "PREWARM_INSUFFICIENT")
    ma_f_2, r_f2 = compute_sma_at(bars, t_idx - 2, fast_p, strict_single_contract) if t_idx >= 2 else (None, "PREWARM_INSUFFICIENT")

    ma_m_0, r_m0 = compute_sma_at(bars, t_idx, mid_p, strict_single_contract)
    ma_m_1, r_m1 = compute_sma_at(bars, t_idx - 1, mid_p, strict_single_contract) if t_idx >= 1 else (None, "PREWARM_INSUFFICIENT")
    ma_m_2, r_m2 = compute_sma_at(bars, t_idx - 2, mid_p, strict_single_contract) if t_idx >= 2 else (None, "PREWARM_INSUFFICIENT")

    ma_s_0, r_s0 = compute_sma_at(bars, t_idx, slow_p, strict_single_contract)
    ma_s_1, r_s1 = compute_sma_at(bars, t_idx - 1, slow_p, strict_single_contract) if t_idx >= 1 else (None, "PREWARM_INSUFFICIENT")

    if any(v is None for v in (ma_f_0, ma_f_1, ma_f_2, ma_m_0, ma_m_1, ma_m_2, ma_s_0, ma_s_1)):
        first_err = next(
            r for v, r in (
                (ma_f_0, r_f0), (ma_f_1, r_f1), (ma_f_2, r_f2),
                (ma_m_0, r_m0), (ma_m_1, r_m1), (ma_m_2, r_m2),
                (ma_s_0, r_s0), (ma_s_1, r_s1),
            ) if v is None
        )
        return {
            "valid": False,
            "missing_reason": first_err,
            "atr60": atr60.to_dict(),
            "atr14": atr14.to_dict(),
            "features": {},
            "role": "UNAVAILABLE",
        }

    # Kinematics per §3.3.2
    vel_fast = s * (ma_f_0 - ma_f_1) / A * math.sqrt(fast_p / 20.0)
    acc_fast = s * ((ma_f_0 - ma_f_1) - (ma_f_1 - ma_f_2)) / A * math.sqrt(fast_p / 20.0)
    vel_mid = s * (ma_m_0 - ma_m_1) / A * math.sqrt(mid_p / 20.0)
    acc_mid = s * ((ma_m_0 - ma_m_1) - (ma_m_1 - ma_m_2)) / A * math.sqrt(mid_p / 20.0)
    vel_slow = s * (ma_s_0 - ma_s_1) / A * math.sqrt(slow_p / 20.0)

    g_curr = s * (ma_f_0 - ma_m_0)
    g_prev = s * (ma_f_1 - ma_m_1)
    h_curr = s * (ma_m_0 - ma_s_0)

    opening_fm_fixed = g_curr / A
    opening_fm_cross = g_curr / (A * math.sqrt(max(fast_p, mid_p) / 20.0))
    opening_ms_fixed = h_curr / A
    opening_ms_cross = h_curr / (A * math.sqrt(max(mid_p, slow_p) / 20.0))

    # Price-only bar features (pure OHLC, mirror-invariant & scale-invariant)
    bar_range = float(curr.h) - float(curr.l)
    body_dir = s * (float(curr.c) - float(curr.o)) / A
    ret1_dir = s * (float(curr.c) - float(prev.c)) / A
    range_norm = bar_range / A
    if bar_range > 0.0:
        # Mirror check: for long, lower_wick - upper_wick = (min(O,C)-L) - (H-max(O,C));
        # under O'=2C_t-O, H'=2C_t-L, L'=2C_t-H, lower' = upper and upper' = lower, so multiplying by s flips sign back!
        lower_w = min(float(curr.o), float(curr.c)) - float(curr.l)
        upper_w = float(curr.h) - max(float(curr.o), float(curr.c))
        wick_asym_dir = s * (lower_w - upper_w) / bar_range
    else:
        wick_asym_dir = 0.0

    # Role classification (mirror-symmetric because g_curr and h_curr already include side s)
    if g_curr > 0.0 and h_curr > 0.0:
        role = "ALIGNED_TREND"
    elif g_curr <= 0.0 and h_curr > 0.0:
        role = "INNER_BREAK_OUTER_INTACT"
    elif g_curr > 0.0 and h_curr <= 0.0:
        role = "FAST_RECLAIM"
    else:
        role = "COUNTER_OR_TANGLED"

    decomp_dict: Optional[Dict[str, Any]] = None
    if atr60_prev.valid and atr60_prev.value is not None:
        decomp = decompose_contraction(
            g_prev=g_prev,
            g_curr=g_curr,
            a_prev=atr60_prev.value,
            a_curr=A,
            fast_delta=s * (ma_f_0 - ma_f_1),
            mid_delta=s * (ma_m_0 - ma_m_1),
        )
        decomp_dict = decomp.to_dict()

    q_val, q_reason = safe_log_ratio(atr14.value, A) if (atr14.valid and atr14.value is not None) else (None, atr14.missing_reason)

    return {
        "valid": True,
        "missing_reason": "NONE",
        "atr60": atr60.to_dict(),
        "atr14": atr14.to_dict(),
        "q_log_atr14_over_atr60": q_val,
        "q_reason": q_reason,
        "role": role,
        "features": {
            "vel_fast": vel_fast,
            "acc_fast": acc_fast,
            "vel_mid": vel_mid,
            "acc_mid": acc_mid,
            "vel_slow": vel_slow,
            "opening_fm_fixed": opening_fm_fixed,
            "opening_fm_cross": opening_fm_cross,
            "opening_ms_fixed": opening_ms_fixed,
            "opening_ms_cross": opening_ms_cross,
            "body_dir": body_dir,
            "ret1_dir": ret1_dir,
            "range_norm": range_norm,
            "wick_asym_dir": wick_asym_dir,
        },
        "raw_spreads": {
            "g_curr": g_curr,
            "g_prev": g_prev,
            "h_curr": h_curr,
        },
        "contraction_decomp": decomp_dict,
    }
