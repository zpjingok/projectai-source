"""Component 1: Public contracts, domain/clock isolation, primary keys, and feature DAG ablation.

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
Strictly S-domain synthetic engineering; zero production imports, zero real data access.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

ALLOWED_E00_DOMAINS: frozenset = frozenset({"S"})
ALL_KNOWN_DOMAINS: frozenset = frozenset(
    {"S", "D", "P", "A24", "T5", "OOT_2025", "VAULT_2026", "MT4"}
)

PROJECT_SHANGHAI_WALL_SEC = "PROJECT_SHANGHAI_WALL_SEC"
D_CUTOFF_TS = 1704067200  # 2024-01-01 00:00:00 Shanghai wall-clock seconds
P_CUTOFF_TS = 1577836800  # 2020-01-01 00:00:00 Shanghai wall-clock seconds

FORBIDDEN_WORLD_ACCOUNT_FIELDS: frozenset = frozenset(
    {
        "position",
        "positions",
        "lots",
        "entry_fill",
        "entry_price",
        "entry_risk",
        "unrealized",
        "unrealized_pnl",
        "realized_pnl",
        "realized_r",
        "equity",
        "cash",
        "margin",
        "available",
        "open_risk",
        "stop_in_force",
        "protected_at",
        "risk_slot",
        "snapshot_id",
        "account_equity",
        "cum_realized_loss_abs",
        "segment_risk_budget",
    }
)

FORBIDDEN_ID_FEATURES: frozenset = frozenset(
    {
        "symbol_id",
        "contract_id",
        "event_id",
        "segment_id",
        "market_event_id",
        "wave_id",
        "overlap_group_id",
        "decision_id",
        "trade_id",
        "order_id",
    }
)

FORBIDDEN_CALENDAR_ENTRY_FIELDS: frozenset = frozenset(
    {
        "clock_hour",
        "hour_of_day",
        "minute_of_day",
        "day_of_week",
        "weekday",
        "calendar_date",
        "month_of_year",
        "day_of_month",
        "session_name",
        "is_night_session",
    }
)

FORBIDDEN_FUTURE_FIELDS: frozenset = frozenset(
    {
        "future_return",
        "future_close",
        "future_high",
        "future_low",
        "wave_total_len",
        "wave_end_ts",
        "future_signal_count",
        "maturity_at",
        "first_event",
        "r_h",
        "y_label",
        "y_primary",
        "exit_at",
        "mfe_future",
        "mae_future",
    }
)

VALID_MISSING_REASONS: frozenset = frozenset(
    {
        "NONE",
        "PREWARM_INSUFFICIENT",
        "ZERO_ATR",
        "NON_FINITE_ATR",
        "NON_FINITE_OHLC",
        "INVALID_OHLC",
        "CONTRACT_BREAK",
        "GAP_BREAK",
        "RIGHT_CENSORED",
        "TRUNCATED_HORIZON",
        "CROSS_FOLD_CUTOFF_CENSORED",
        "CONTRACT_ROLL_CENSORED",
        "DATA_GAP_CENSORED",
        "UNFILLED_ENTRY",
        "COST_AT_OR_ABOVE_WALL_AT_ENTRY",
        "MIRROR_NONPOSITIVE_PRICE_DOMAIN",
        "ABLATED_DEPENDENCY",
        "UNCLOSED_HTF_BAR",
        "ZERO_RANGE_BAR",
        "ZERO_PATH_LENGTH",
        "HISTORY_240_INSUFFICIENT",
        "ABSTAIN_NO_COMPETITOR",
    }
)


class ContractViolationError(ValueError):
    """Base error for hard contract violations in E00."""

    def __init__(self, code: str, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(f"[{code}] {message}")
        self.code = code
        self.message = message
        self.details = details or {}


class DomainCutoffViolationError(ContractViolationError):
    pass


class FutureAccessError(ContractViolationError):
    pass


class WorldLayerContaminationError(ContractViolationError):
    pass


class DuplicateKeyError(ContractViolationError):
    pass


class SchemaViolationError(ContractViolationError):
    pass


class LeakageViolationError(ContractViolationError):
    pass


def canonical_json(obj: Any) -> str:
    """Deterministic JSON encoding for hashing and comparison."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def canonical_hash(obj: Any) -> str:
    """SHA-256 hex digest of canonical JSON representation."""
    return hashlib.sha256(canonical_json(obj).encode("utf-8")).hexdigest()


def is_finite_number(val: Any) -> bool:
    return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(float(val))


@dataclass(frozen=True)
class ClockSpec:
    name: str
    cutoff_ts: int
    tz_offset_sec: int = 28800
    day_split_rule: str = "SYNTH_TRADING_DAY"

    def validate(self) -> None:
        if not self.name or not isinstance(self.name, str):
            raise SchemaViolationError("MISSING_CLOCK", "Clock name must be a non-empty string.")
        if not isinstance(self.cutoff_ts, int) or self.cutoff_ts <= 0:
            raise SchemaViolationError("INVALID_CLOCK_CUTOFF", f"Invalid cutoff_ts={self.cutoff_ts}.")


@dataclass(frozen=True)
class Bar:
    bar_idx: int
    open_ts: int
    close_ts: int
    available_at: int
    o: float
    h: float
    l: float
    c: float
    contract: str
    continuity_id: str
    tradable: bool = True
    event_seq: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "bar_idx": self.bar_idx,
            "open_ts": self.open_ts,
            "close_ts": self.close_ts,
            "available_at": self.available_at,
            "o": self.o,
            "h": self.h,
            "l": self.l,
            "c": self.c,
            "contract": self.contract,
            "continuity_id": self.continuity_id,
            "tradable": self.tradable,
            "event_seq": self.event_seq,
        }


@dataclass(frozen=True)
class HTFBar:
    htf_tf: str
    open_ts: int
    close_ts: int
    available_at: int
    o: float
    h: float
    l: float
    c: float
    closed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "htf_tf": self.htf_tf,
            "open_ts": self.open_ts,
            "close_ts": self.close_ts,
            "available_at": self.available_at,
            "o": self.o,
            "h": self.h,
            "l": self.l,
            "c": self.c,
            "closed": self.closed,
        }


@dataclass(frozen=True)
class SeriesSegment:
    segment_id: str
    domain: str
    symbol: str
    contract: str
    tf: str
    bar_period_sec: int
    clock: ClockSpec
    bars: Tuple[Bar, ...]
    active_from_ts: int
    active_to_ts: int
    continuity_id: str
    source_hash: str
    tick_size: float = 1.0
    cost_version: str = "SYNTH_COST_V1"
    subbar_version: str = "SYNTH_SUBBAR_V1"

    def validate(self) -> None:
        if not self.segment_id:
            raise SchemaViolationError("MISSING_FIELD", "segment_id is required.")
        if self.domain not in ALL_KNOWN_DOMAINS:
            raise DomainCutoffViolationError("UNKNOWN_DOMAIN", f"Unknown domain: {self.domain}")
        if self.clock is None:
            raise SchemaViolationError("MISSING_CLOCK", "SeriesSegment requires explicit ClockSpec.")
        self.clock.validate()
        if self.bar_period_sec <= 0:
            raise SchemaViolationError("INVALID_BAR_PERIOD", f"bar_period_sec={self.bar_period_sec}")
        if not is_finite_number(self.tick_size) or self.tick_size <= 0:
            raise SchemaViolationError("INVALID_TICK_SIZE", f"tick_size={self.tick_size}")


@dataclass(frozen=True)
class BarPrefix:
    """Strictly causal view of bars [0..t_idx] and closed HTF bars up to signal_close."""

    segment_id: str
    domain: str
    symbol: str
    contract: str
    tf: str
    clock: ClockSpec
    t_idx: int
    signal_close: int
    available_at: int
    bars: Tuple[Bar, ...]
    htf_bars: Tuple[HTFBar, ...]
    rejected_htf_count: int
    prefix_hash: str

    def get_bar(self, idx: int) -> Bar:
        if idx > self.t_idx or idx >= len(self.bars):
            raise FutureAccessError(
                "FUTURE_BAR_ACCESS_DENIED",
                f"Attempted access to bar idx={idx} beyond causal t_idx={self.t_idx}.",
                {"requested_idx": idx, "t_idx": self.t_idx},
            )
        if idx < 0:
            raise SchemaViolationError("NEGATIVE_BAR_INDEX", f"Negative bar index {idx} disallowed.")
        return self.bars[idx]

    @property
    def current_bar(self) -> Bar:
        return self.bars[self.t_idx]


@dataclass(frozen=True)
class Endpoint:
    event_id: str
    market_event_id: str
    segment_id: str
    domain: str
    symbol: str
    contract: str
    tf: str
    bar_idx: int
    side: int
    source_family: str
    signal_close: int
    available_at: int
    decision_at: int
    feature_start: int
    feature_end: int
    prefix_hash: str
    role_at_t: Optional[str] = None
    eligibility: bool = True
    exclude_reason: str = "NONE"

    def validate(self, cutoff_ts: Optional[int] = None) -> None:
        if self.side not in (-1, 1):
            raise SchemaViolationError("INVALID_SIDE", f"side must be +1 or -1, got {self.side}")
        if self.exclude_reason not in VALID_MISSING_REASONS:
            raise SchemaViolationError(
                "INVALID_MISSING_REASON", f"Unregistered exclude_reason={self.exclude_reason}"
            )
        validate_time_chain(
            feature_end=self.feature_end,
            signal_close=self.signal_close,
            available_at=self.available_at,
            decision_at=self.decision_at,
        )
        if cutoff_ts is not None:
            for label, ts in (
                ("signal_close", self.signal_close),
                ("available_at", self.available_at),
                ("decision_at", self.decision_at),
            ):
                if ts >= cutoff_ts:
                    raise DomainCutoffViolationError(
                        "POST_CUTOFF_ENDPOINT",
                        f"Endpoint {self.event_id} has {label}={ts} >= cutoff_ts={cutoff_ts}.",
                        {"event_id": self.event_id, "field": label, "ts": ts, "cutoff_ts": cutoff_ts},
                    )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "event_id": self.event_id,
            "market_event_id": self.market_event_id,
            "segment_id": self.segment_id,
            "domain": self.domain,
            "symbol": self.symbol,
            "contract": self.contract,
            "tf": self.tf,
            "bar_idx": self.bar_idx,
            "side": self.side,
            "source_family": self.source_family,
            "signal_close": self.signal_close,
            "available_at": self.available_at,
            "decision_at": self.decision_at,
            "feature_start": self.feature_start,
            "feature_end": self.feature_end,
            "prefix_hash": self.prefix_hash,
            "role_at_t": self.role_at_t,
            "eligibility": self.eligibility,
            "exclude_reason": self.exclude_reason,
        }


@dataclass(frozen=True)
class FeatureSpec:
    name: str
    parents: Tuple[str, ...]
    category: str
    is_role: bool = False
    is_filter: bool = False
    is_mask: bool = False
    window: int = 0
    scale_id: str = "ATR60"


@dataclass(frozen=True)
class FeatureView:
    event_id: str
    view_version: str
    names: Tuple[str, ...]
    values: Dict[str, Optional[float]]
    valid_mask: Dict[str, bool]
    missing_reason: Dict[str, str]
    parents_hash: str
    window: int
    scale_id: str
    source_span: Tuple[int, int]
    fit_fold: Optional[str] = None
    roles: Dict[str, Optional[str]] = field(default_factory=dict)
    filters: Dict[str, bool] = field(default_factory=dict)


def make_event_id(
    domain: str,
    symbol: str,
    contract: str,
    tf: str,
    bar_idx: int,
    signal_close: int,
    side: int,
    source_family: str,
    clock_name: str,
    version: str = "v1",
) -> str:
    payload = {
        "domain": domain,
        "symbol": symbol,
        "contract": contract,
        "tf": tf,
        "bar_idx": int(bar_idx),
        "signal_close": int(signal_close),
        "side": int(side),
        "source_family": source_family,
        "clock": clock_name,
        "version": version,
    }
    return f"EVT_{canonical_hash(payload)[:16]}"


def make_market_event_id(
    domain: str,
    symbol: str,
    contract: str,
    tf: str,
    bar_idx: int,
    signal_close: int,
    side: int,
    clock_name: str,
) -> str:
    payload = {
        "domain": domain,
        "symbol": symbol,
        "contract": contract,
        "tf": tf,
        "bar_idx": int(bar_idx),
        "signal_close": int(signal_close),
        "side": int(side),
        "clock": clock_name,
    }
    return f"MKT_{canonical_hash(payload)[:16]}"


def validate_time_chain(
    feature_end: int,
    signal_close: int,
    available_at: int,
    decision_at: int,
    order_at: Optional[int] = None,
    fill_at: Optional[int] = None,
    seqs: Optional[Dict[str, int]] = None,
) -> None:
    """Enforce feature_end <= signal_close <= available_at <= decision_at <= order_at <= fill_at."""
    chain: List[Tuple[str, int]] = [
        ("feature_end", feature_end),
        ("signal_close", signal_close),
        ("available_at", available_at),
        ("decision_at", decision_at),
    ]
    if order_at is not None:
        chain.append(("order_at", order_at))
    if fill_at is not None:
        chain.append(("fill_at", fill_at))

    for idx in range(len(chain) - 1):
        n1, t1 = chain[idx]
        n2, t2 = chain[idx + 1]
        if t1 > t2:
            raise FutureAccessError(
                "TIME_CHAIN_VIOLATION",
                f"Time invariant violated: {n1}({t1}) > {n2}({t2}).",
                {"earlier_field": n1, "earlier_ts": t1, "later_field": n2, "later_ts": t2},
            )
        if t1 == t2 and seqs is not None and n1 in seqs and n2 in seqs:
            if seqs[n1] > seqs[n2]:
                raise FutureAccessError(
                    "SAME_SECOND_SEQ_VIOLATION",
                    f"Same-second sequence order violated: {n1}.seq({seqs[n1]}) > {n2}.seq({seqs[n2]}).",
                    {"earlier_field": n1, "later_field": n2, "seqs": seqs},
                )


def admit(
    segments: Sequence[SeriesSegment],
    allowed_domains: Iterable[str] = ALLOWED_E00_DOMAINS,
    cutoff_ts: Optional[int] = None,
    symbol_whitelist: Optional[Iterable[str]] = None,
) -> List[SeriesSegment]:
    """Admit segments ONLY after pre-load domain, whitelist, clock, and cutoff enforcement."""
    allowed_set = set(allowed_domains)
    wl_set = set(symbol_whitelist) if symbol_whitelist is not None else None
    admitted: List[SeriesSegment] = []
    seen_seg_ids: Set[str] = set()

    for seg in segments:
        seg.validate()
        if seg.segment_id in seen_seg_ids:
            raise DuplicateKeyError(
                "DUPLICATE_SEGMENT_ID",
                f"Duplicate segment_id detected: {seg.segment_id}",
                {"segment_id": seg.segment_id},
            )
        seen_seg_ids.add(seg.segment_id)

        if seg.domain not in allowed_set:
            raise DomainCutoffViolationError(
                "FORBIDDEN_DOMAIN_ACCESS",
                f"Segment {seg.segment_id} belongs to disallowed domain '{seg.domain}' (allowed={sorted(allowed_set)}).",
                {"segment_id": seg.segment_id, "domain": seg.domain, "allowed": sorted(allowed_set)},
            )
        if wl_set is not None and seg.symbol not in wl_set:
            raise DomainCutoffViolationError(
                "SYMBOL_NOT_IN_WHITELIST",
                f"Segment {seg.segment_id} symbol '{seg.symbol}' not in whitelist.",
                {"segment_id": seg.segment_id, "symbol": seg.symbol},
            )
        eff_cutoff = cutoff_ts if cutoff_ts is not None else seg.clock.cutoff_ts
        if seg.active_to_ts >= eff_cutoff:
            raise DomainCutoffViolationError(
                "SEGMENT_EXCEEDS_CUTOFF",
                f"Segment {seg.segment_id} active_to_ts={seg.active_to_ts} >= cutoff_ts={eff_cutoff}.",
                {"segment_id": seg.segment_id, "active_to_ts": seg.active_to_ts, "cutoff_ts": eff_cutoff},
            )
        for b in seg.bars:
            if b.close_ts >= eff_cutoff or b.available_at >= eff_cutoff:
                raise DomainCutoffViolationError(
                    "BAR_EXCEEDS_CUTOFF",
                    f"Bar idx={b.bar_idx} in {seg.segment_id} exceeds cutoff_ts={eff_cutoff}.",
                    {"segment_id": seg.segment_id, "bar_idx": b.bar_idx, "close_ts": b.close_ts, "cutoff_ts": eff_cutoff},
                )
        admitted.append(seg)
    return admitted


def prefix(
    segment: SeriesSegment,
    t_idx: int,
    htf_bars: Optional[Sequence[HTFBar]] = None,
    reject_unclosed_htf: bool = False,
) -> BarPrefix:
    """Create a strictly causal BarPrefix up to t_idx (inclusive).

    Unclosed HTF bars or HTF bars with close_ts > signal_close or available_at > signal_close
    are physically excluded (or raise FutureAccessError when reject_unclosed_htf=True).
    """
    segment.validate()
    if t_idx < 0 or t_idx >= len(segment.bars):
        raise SchemaViolationError(
            "BAR_INDEX_OUT_OF_RANGE",
            f"t_idx={t_idx} out of range for segment {segment.segment_id} (len={len(segment.bars)}).",
        )
    causal_bars = tuple(copy.deepcopy(b) for b in segment.bars[: t_idx + 1])
    curr = causal_bars[-1]
    sig_close = curr.close_ts
    avail_at = curr.available_at
    if avail_at < sig_close:
        raise FutureAccessError(
            "BAR_AVAILABLE_BEFORE_CLOSE",
            f"Bar idx={t_idx} available_at={avail_at} < close_ts={sig_close}.",
        )

    admitted_htf: List[HTFBar] = []
    rejected_htf = 0
    if htf_bars:
        for hb in htf_bars:
            is_causal_closed = bool(hb.closed) and (hb.close_ts <= sig_close) and (hb.available_at <= avail_at)
            if not is_causal_closed:
                rejected_htf += 1
                if reject_unclosed_htf:
                    raise FutureAccessError(
                        "UNCLOSED_OR_FUTURE_HTF_BAR",
                        f"HTF bar ({hb.htf_tf}, close={hb.close_ts}, closed={hb.closed}) not closed/available at signal_close={sig_close}.",
                        {"htf_bar": hb.to_dict(), "signal_close": sig_close},
                    )
                continue
            admitted_htf.append(copy.deepcopy(hb))

    prefix_payload = {
        "segment_id": segment.segment_id,
        "t_idx": t_idx,
        "bars": [b.to_dict() for b in causal_bars],
        "htf_bars": [hb.to_dict() for hb in admitted_htf],
    }
    return BarPrefix(
        segment_id=segment.segment_id,
        domain=segment.domain,
        symbol=segment.symbol,
        contract=segment.contract,
        tf=segment.tf,
        clock=segment.clock,
        t_idx=t_idx,
        signal_close=sig_close,
        available_at=avail_at,
        bars=causal_bars,
        htf_bars=tuple(admitted_htf),
        rejected_htf_count=rejected_htf,
        prefix_hash=canonical_hash(prefix_payload),
    )


def validate_world_feature_names(
    feature_names: Iterable[str],
    allow_d75_risk_fields: bool = False,
) -> None:
    """Physically reject account/position, ID, future, or D-75 calendar fields in world/entry layer."""
    for raw_name in feature_names:
        low = str(raw_name).strip().lower()
        if low in FORBIDDEN_WORLD_ACCOUNT_FIELDS or any(
            low.startswith(pref) for pref in ("pos_", "account_", "equity_", "margin_", "pnl_")
        ):
            raise WorldLayerContaminationError(
                "FORBIDDEN_ACCOUNT_FIELD_IN_WORLD_LAYER",
                f"Account/position field '{raw_name}' is physically forbidden in world/feature layer.",
                {"field": raw_name},
            )
        if low in FORBIDDEN_ID_FEATURES or low.endswith("_id"):
            raise WorldLayerContaminationError(
                "FORBIDDEN_ID_FEATURE",
                f"Identifier field '{raw_name}' cannot be used as a directional/world feature.",
                {"field": raw_name},
            )
        if low in FORBIDDEN_FUTURE_FIELDS or low.startswith("future_"):
            raise FutureAccessError(
                "FORBIDDEN_FUTURE_FIELD",
                f"Future/label field '{raw_name}' is physically forbidden in world/feature layer.",
                {"field": raw_name},
            )
        if not allow_d75_risk_fields and (
            low in FORBIDDEN_CALENDAR_ENTRY_FIELDS
            or any(low.startswith(pref) for pref in ("clock_", "weekday_", "calendar_"))
        ):
            raise WorldLayerContaminationError(
                "FORBIDDEN_D75_CALENDAR_FEATURE",
                f"Calendar/clock field '{raw_name}' violates D-75 bar-order-only entry rule.",
                {"field": raw_name},
            )


def validate_world_payload(payload: Dict[str, Any]) -> None:
    """Reject any dict containing account/position/ID/future/calendar keys or non-finite numbers."""
    validate_world_feature_names(payload.keys())
    for k, v in payload.items():
        if v is None:
            continue
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            if not math.isfinite(float(v)):
                raise SchemaViolationError(
                    "NON_FINITE_VALUE",
                    f"Feature '{k}' has non-finite value {v}.",
                    {"field": k, "value": str(v)},
                )


def remove_feature_roots_transitive(
    specs: Sequence[FeatureSpec],
    removed_roots: Iterable[str],
) -> Tuple[List[FeatureSpec], List[FeatureSpec], Dict[str, List[str]]]:
    """Transitively remove root nodes (e.g., 'F', 'H', 'W1') and ALL dependent derivatives, roles, filters, masks.

    Returns (kept_specs, removed_specs, removal_reasons_by_name).
    """
    removed_set: Set[str] = set(removed_roots)
    spec_map: Dict[str, FeatureSpec] = {}
    for sp in specs:
        if sp.name in spec_map:
            raise DuplicateKeyError("DUPLICATE_FEATURE_SPEC", f"Duplicate FeatureSpec name: {sp.name}")
        spec_map[sp.name] = sp

    # Fixed-point transitive closure over parent links
    removal_trace: Dict[str, List[str]] = {}
    changed = True
    while changed:
        changed = False
        for sp in specs:
            if sp.name in removed_set:
                if sp.name not in removal_trace:
                    removal_trace[sp.name] = ["EXPLICIT_REMOVED_ROOT"]
                continue
            hit_parents = [p for p in sp.parents if p in removed_set]
            if hit_parents:
                removed_set.add(sp.name)
                removal_trace[sp.name] = [f"DESCENDANT_OF:{p}" for p in sorted(hit_parents)]
                changed = True

    kept: List[FeatureSpec] = []
    removed: List[FeatureSpec] = []
    for sp in specs:
        if sp.name in removed_set:
            removed.append(sp)
        else:
            kept.append(sp)

    # Hard post-condition assertion: no kept spec may retain any parent in removed_set
    for sp in kept:
        leaked = [p for p in sp.parents if p in removed_set]
        if leaked:
            raise ContractViolationError(
                "TRANSITIVE_ABLATION_LEAK",
                f"Kept feature '{sp.name}' still references removed parents {leaked}.",
            )
    return kept, removed, removal_trace


def build_feature_view(
    endpoint: Endpoint,
    specs: Sequence[FeatureSpec],
    raw_values: Dict[str, Optional[float]],
    raw_missing_reasons: Optional[Dict[str, str]] = None,
    raw_roles: Optional[Dict[str, Optional[str]]] = None,
    raw_filters: Optional[Dict[str, bool]] = None,
    removed_roots: Iterable[str] = (),
    view_version: str = "E00_VIEW_V1",
    fit_fold: Optional[str] = None,
) -> Tuple[FeatureView, Dict[str, List[str]]]:
    """Construct a validated FeatureView after transitive ablation and world-layer checks."""
    validate_world_feature_names(raw_values.keys())
    if raw_roles:
        validate_world_feature_names(raw_roles.keys())
    if raw_filters:
        validate_world_feature_names(raw_filters.keys())

    kept_specs, _, removal_trace = remove_feature_roots_transitive(specs, removed_roots)
    validate_world_feature_names([sp.name for sp in kept_specs])

    values: Dict[str, Optional[float]] = {}
    valid_mask: Dict[str, bool] = {}
    missing_reason: Dict[str, str] = {}
    roles: Dict[str, Optional[str]] = {}
    filters: Dict[str, bool] = {}
    max_window = 0
    scale_id = "ATR60"

    reasons_in = raw_missing_reasons or {}
    roles_in = raw_roles or {}
    filters_in = raw_filters or {}

    for sp in kept_specs:
        max_window = max(max_window, sp.window)
        scale_id = sp.scale_id
        if sp.is_role:
            roles[sp.name] = roles_in.get(sp.name)
            continue
        if sp.is_filter:
            filters[sp.name] = bool(filters_in.get(sp.name, True))
            continue
        val = raw_values.get(sp.name)
        if val is None:
            values[sp.name] = None
            valid_mask[sp.name] = False
            reason = reasons_in.get(sp.name, "PREWARM_INSUFFICIENT")
            if reason not in VALID_MISSING_REASONS:
                raise SchemaViolationError("INVALID_MISSING_REASON", f"Invalid reason '{reason}' for {sp.name}")
            missing_reason[sp.name] = reason
        else:
            if not is_finite_number(val):
                raise SchemaViolationError(
                    "NON_FINITE_VALUE",
                    f"Non-finite value {val} for feature '{sp.name}'.",
                    {"feature": sp.name},
                )
            values[sp.name] = float(val)
            valid_mask[sp.name] = True
            missing_reason[sp.name] = "NONE"

    parents_graph = {sp.name: list(sp.parents) for sp in kept_specs}
    view = FeatureView(
        event_id=endpoint.event_id,
        view_version=view_version,
        names=tuple(values.keys()),
        values=values,
        valid_mask=valid_mask,
        missing_reason=missing_reason,
        parents_hash=canonical_hash(parents_graph),
        window=max_window,
        scale_id=scale_id,
        source_span=(endpoint.feature_start, endpoint.feature_end),
        fit_fold=fit_fold,
        roles=roles,
        filters=filters,
    )
    return view, removal_trace


def enumerate_u_allbar_endpoints(
    bar_prefixes: Sequence[BarPrefix],
    feature_start_lookback: int = 60,
    extra_context: Optional[Dict[str, Any]] = None,
) -> List[Endpoint]:
    """Enumerate all-bar U endpoints (+/-1 per valid bar).

    Physically rejects any account/position contamination in extra_context and guarantees
    the U roster is invariant to H/F/W1 ablation.
    """
    if extra_context is not None:
        validate_world_payload(extra_context)

    endpoints: List[Endpoint] = []
    for bp in bar_prefixes:
        curr = bp.current_bar
        f_start_idx = max(0, bp.t_idx - feature_start_lookback)
        f_start_ts = bp.bars[f_start_idx].open_ts
        for side in (1, -1):
            eid = make_event_id(
                domain=bp.domain,
                symbol=bp.symbol,
                contract=bp.contract,
                tf=bp.tf,
                bar_idx=curr.bar_idx,
                signal_close=curr.close_ts,
                side=side,
                source_family="U_ALLBAR",
                clock_name=bp.clock.name,
            )
            meid = make_market_event_id(
                domain=bp.domain,
                symbol=bp.symbol,
                contract=bp.contract,
                tf=bp.tf,
                bar_idx=curr.bar_idx,
                signal_close=curr.close_ts,
                side=side,
                clock_name=bp.clock.name,
            )
            ep = Endpoint(
                event_id=eid,
                market_event_id=meid,
                segment_id=bp.segment_id,
                domain=bp.domain,
                symbol=bp.symbol,
                contract=bp.contract,
                tf=bp.tf,
                bar_idx=curr.bar_idx,
                side=side,
                source_family="U_ALLBAR",
                signal_close=curr.close_ts,
                available_at=curr.available_at,
                decision_at=curr.available_at,
                feature_start=f_start_ts,
                feature_end=curr.close_ts,
                prefix_hash=bp.prefix_hash,
                role_at_t=None,
                eligibility=True,
                exclude_reason="NONE",
            )
            ep.validate(cutoff_ts=bp.clock.cutoff_ts)
            endpoints.append(ep)
    return endpoints


def check_unique_keys(
    records: Sequence[Any],
    key_fn: Callable[[Any], Any],
    table_name: str,
) -> None:
    """Assert zero duplicate keys even when row count matches expected length."""
    seen: Dict[Any, int] = {}
    duplicates: List[Any] = []
    for idx, rec in enumerate(records):
        k = key_fn(rec)
        if k in seen:
            duplicates.append({"key": str(k), "first_idx": seen[k], "dup_idx": idx})
        else:
            seen[k] = idx
    if duplicates:
        raise DuplicateKeyError(
            "DUPLICATE_PRIMARY_KEY",
            f"Table '{table_name}' contains {len(duplicates)} duplicate primary key(s).",
            {"table": table_name, "duplicates": duplicates[:10]},
        )
