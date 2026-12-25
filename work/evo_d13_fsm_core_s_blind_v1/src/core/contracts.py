"""Shared causal input contracts, projection guards, exact integer price helpers, and mirror/scale transforms.

100% pure Python 3.9+ standard library only.
"""

from __future__ import annotations

import decimal
import math
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..binding import (
    AUTHORIZED_ADJACENT_PAIRS_10,
    CORE_MODULES_7,
    FORBIDDEN_INPUT_COLUMNS,
    LEGACY_FSM_IDS_12,
    MA_PERIODS_11,
    PRICE_PATH_HORIZONS_6,
    PRICE_SCALE,
    TIMEFRAME_PARITY_MINUTES,
)


class CoreContractError(ValueError):
    """Raised when input projection, causal clock, or namespace constraints are violated."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


def sgn_int(x: int) -> int:
    return 1 if x > 0 else (-1 if x < 0 else 0)


def scale_price_exact(val: float, price_scale: int = PRICE_SCALE, cache: Optional[Dict[float, int]] = None) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise CoreContractError("INVALID_PRICE_TYPE", type(val).__name__)
    fv = float(val)
    if cache is not None and fv in cache:
        return cache[fv]
    if not math.isfinite(fv) or fv <= 0.0:
        raise CoreContractError("NON_POSITIVE_OR_NON_FINITE_PRICE", repr(val))
    dec = decimal.Decimal(str(fv))
    scaled = dec * decimal.Decimal(price_scale)
    iv = int(scaled.to_integral_value(rounding=decimal.ROUND_HALF_EVEN))
    if decimal.Decimal(iv) != scaled:
        raise CoreContractError("NONZERO_ROUNDING_RESIDUAL", f"val={val!r},scale={price_scale}")
    if cache is not None:
        cache[fv] = iv
    return iv


def validate_namespace_disjoint(module_ids: Sequence[str]) -> None:
    legacy_set = set(LEGACY_FSM_IDS_12)
    core_set = set(CORE_MODULES_7)
    for mid in module_ids:
        if mid in legacy_set or mid.startswith("LEGACY.") or mid.startswith("FSM_"):
            raise CoreContractError("LEGACY_NAMESPACE_COLLISION", mid)
        if mid not in core_set:
            raise CoreContractError("UNREGISTERED_CORE_MODULE", mid)


def validate_input_projection(column_names: Iterable[str]) -> None:
    """Physically reject forbidden future/outcome/non-OHLC columns before entering core graph."""
    for col in column_names:
        c = str(col)
        low = c.lower()
        if c in FORBIDDEN_INPUT_COLUMNS or low in FORBIDDEN_INPUT_COLUMNS:
            raise CoreContractError("FORBIDDEN_INPUT_COLUMN", c)
        if low.startswith("future_") or low.startswith("real_y") or low.startswith("first_passage"):
            raise CoreContractError("FORBIDDEN_FUTURE_OR_Y_COLUMN", c)


@dataclass(frozen=True)
class VisibleBar:
    symbol: str
    contract_id: str
    segment_id: str
    bar_idx_in_segment: int
    timeframe_minutes: int
    open_ts: int
    close_ts: int
    available_at: int
    decision_at: int
    release_seq: str
    open_int: Optional[int]
    high_int: Optional[int]
    low_int: Optional[int]
    close_int: Optional[int]
    price_scale: int
    tick_size: float
    valid_ohlc: bool
    gap_break: bool
    is_placeholder_or_halt: bool
    active_mask: bool
    decision_eligible: bool
    bar_role: str
    atr14_raw: Optional[float] = None
    atr60_raw: Optional[float] = None
    tick_int: Optional[int] = None


@dataclass(frozen=True)
class CausalContext:
    direction_s: int = 1
    observation_start_idx: Optional[int] = None
    anchor_mode: str = "RUNNING_TROUGH_ASOF"  # RUNNING_TROUGH_ASOF | FIXED_CAUSAL_K
    fixed_k: int = 1
    fee_max_ticks: float = 0.0
    use_bar_atr60_override: bool = False  # True ONLY for short synthetic unit fixtures (<61 bars)

    def __post_init__(self) -> None:
        if self.direction_s not in (1, -1):
            raise CoreContractError("INVALID_DIRECTION_S", repr(self.direction_s))
        if self.anchor_mode not in ("RUNNING_TROUGH_ASOF", "FIXED_CAUSAL_K"):
            raise CoreContractError("INVALID_ANCHOR_MODE", repr(self.anchor_mode))
        if self.fixed_k < 1:
            raise CoreContractError("INVALID_FIXED_K", repr(self.fixed_k))


@dataclass(frozen=True)
class CoreConfig:
    ma_periods: Tuple[int, ...] = MA_PERIODS_11
    authorized_pairs: Tuple[Tuple[int, int], ...] = AUTHORIZED_ADJACENT_PAIRS_10
    price_horizons: Tuple[int, ...] = PRICE_PATH_HORIZONS_6
    vol_denom_period: int = 60
    timeframe_minutes: int = 30
    definition_version: str = "CORE_V1"

    def __post_init__(self) -> None:
        if tuple(self.ma_periods) != MA_PERIODS_11:
            raise CoreContractError("MA_SPECTRUM_DRIFT", f"expected={MA_PERIODS_11},got={self.ma_periods}")
        allowed = set(AUTHORIZED_ADJACENT_PAIRS_10)
        for pair in self.authorized_pairs:
            if tuple(pair) not in allowed:
                raise CoreContractError("UNAUTHORIZED_MA_PAIR", repr(pair))
        if tuple(self.authorized_pairs) != AUTHORIZED_ADJACENT_PAIRS_10:
            raise CoreContractError("AUTHORIZED_PAIRS_10_MISMATCH", repr(self.authorized_pairs))
        if self.vol_denom_period != 60:
            raise CoreContractError("PRIMARY_VOL_DENOM_DRIFT", repr(self.vol_denom_period))
        if self.timeframe_minutes not in TIMEFRAME_PARITY_MINUTES:
            raise CoreContractError("UNSUPPORTED_TIMEFRAME", repr(self.timeframe_minutes))


def validate_bar_causal_clock(bar: VisibleBar) -> None:
    if bar.open_ts >= bar.close_ts:
        raise CoreContractError("CLOCK_OPEN_GE_CLOSE", f"open={bar.open_ts},close={bar.close_ts}")
    if bar.available_at < bar.close_ts:
        raise CoreContractError("CLOCK_AVAIL_LT_CLOSE", f"avail={bar.available_at},close={bar.close_ts}")
    if bar.decision_at < bar.available_at:
        raise CoreContractError("CLOCK_DECISION_LT_AVAIL", f"dec={bar.decision_at},avail={bar.available_at}")
    if not isinstance(bar.release_seq, str) or not bar.release_seq:
        raise CoreContractError("INVALID_RELEASE_SEQ", repr(bar.release_seq))
    if bar.bar_role == "POST_MAIN_ROLLED_OUT" or bar.bar_role == "POST_MAIN":
        raise CoreContractError("POST_MAIN_FORBIDDEN_IN_CORE", bar.bar_role)
    if bar.price_scale <= 0:
        raise CoreContractError("INVALID_PRICE_SCALE", repr(bar.price_scale))
    if bar.tick_size <= 0.0 or not math.isfinite(bar.tick_size):
        raise CoreContractError("INVALID_TICK_SIZE", repr(bar.tick_size))


def is_bar_ohlc_usable(bar: VisibleBar) -> bool:
    if not bar.valid_ohlc or bar.is_placeholder_or_halt:
        return False
    if bar.open_int is None or bar.high_int is None or bar.low_int is None or bar.close_int is None:
        return False
    o, h, l, c = int(bar.open_int), int(bar.high_int), int(bar.low_int), int(bar.close_int)
    return (l <= o <= h) and (l <= c <= h) and (l <= h)


def additive_mirror_bars(bars: Sequence[VisibleBar], pivot_int: int) -> List[VisibleBar]:
    """Exact additive mirror O'=2P-O, H'=2P-L, L'=2P-H, C'=2P-C (positive domain preserved)."""
    two_p = 2 * int(pivot_int)
    out: List[VisibleBar] = []
    for b in bars:
        if b.open_int is None or b.high_int is None or b.low_int is None or b.close_int is None:
            out.append(b)
            continue
        mo = two_p - int(b.open_int)
        mh = two_p - int(b.low_int)
        ml = two_p - int(b.high_int)
        mc = two_p - int(b.close_int)
        if mo <= 0 or mh <= 0 or ml <= 0 or mc <= 0:
            raise CoreContractError("MIRROR_NON_POSITIVE", f"bar_idx={b.bar_idx_in_segment}")
        out.append(
            VisibleBar(
                symbol=b.symbol,
                contract_id=b.contract_id,
                segment_id=b.segment_id,
                bar_idx_in_segment=b.bar_idx_in_segment,
                timeframe_minutes=b.timeframe_minutes,
                open_ts=b.open_ts,
                close_ts=b.close_ts,
                available_at=b.available_at,
                decision_at=b.decision_at,
                release_seq=b.release_seq,
                open_int=mo,
                high_int=mh,
                low_int=ml,
                close_int=mc,
                price_scale=b.price_scale,
                tick_size=b.tick_size,
                valid_ohlc=b.valid_ohlc,
                gap_break=b.gap_break,
                is_placeholder_or_halt=b.is_placeholder_or_halt,
                active_mask=b.active_mask,
                decision_eligible=b.decision_eligible,
                bar_role=b.bar_role,
                atr14_raw=b.atr14_raw,
                atr60_raw=b.atr60_raw,
                tick_int=b.tick_int,
            )
        )
    return out


def scale_bars_exact(bars: Sequence[VisibleBar], factor: int) -> List[VisibleBar]:
    """Exact positive integer scaling of OHLC, tick_size, tick_int, and ATR overrides by factor > 0."""
    lam = int(factor)
    if lam <= 0:
        raise CoreContractError("INVALID_SCALE_FACTOR", repr(factor))
    out: List[VisibleBar] = []
    for b in bars:
        out.append(
            VisibleBar(
                symbol=b.symbol,
                contract_id=b.contract_id,
                segment_id=b.segment_id,
                bar_idx_in_segment=b.bar_idx_in_segment,
                timeframe_minutes=b.timeframe_minutes,
                open_ts=b.open_ts,
                close_ts=b.close_ts,
                available_at=b.available_at,
                decision_at=b.decision_at,
                release_seq=b.release_seq,
                open_int=(None if b.open_int is None else int(b.open_int) * lam),
                high_int=(None if b.high_int is None else int(b.high_int) * lam),
                low_int=(None if b.low_int is None else int(b.low_int) * lam),
                close_int=(None if b.close_int is None else int(b.close_int) * lam),
                price_scale=b.price_scale,
                tick_size=float(b.tick_size) * float(lam),
                valid_ohlc=b.valid_ohlc,
                gap_break=b.gap_break,
                is_placeholder_or_halt=b.is_placeholder_or_halt,
                active_mask=b.active_mask,
                decision_eligible=b.decision_eligible,
                bar_role=b.bar_role,
                atr14_raw=(None if b.atr14_raw is None else float(b.atr14_raw) * float(lam)),
                atr60_raw=(None if b.atr60_raw is None else float(b.atr60_raw) * float(lam)),
                tick_int=(None if b.tick_int is None else int(b.tick_int) * lam),
            )
        )
    return out
