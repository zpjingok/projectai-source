"""Component 3: World first-passage targets, physical adverse wall vs cost separation (P1-02),
open-gap / subbar dual-touch arbitration, right-censoring, sensitivity bounds, post-exit world path,
and synthetic trade-fill parity.

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from contracts import Bar, SchemaViolationError, is_finite_number
from scale_atr60 import validate_bar_ohlc

ORIGIN_WORLD_CLOSE = "WORLD_CLOSE"
ORIGIN_R2_NEXT_NET = "R2_NEXT_NET"
ORIGIN_TRADE_FILL = "TRADE_FILL"
VALID_ORIGIN_CONTRACTS = frozenset({ORIGIN_WORLD_CLOSE, ORIGIN_R2_NEXT_NET, ORIGIN_TRADE_FILL})

STATE_CLEAN_ADVANCE = "CLEAN_ADVANCE"
STATE_EARLY_BREAKDOWN = "EARLY_BREAKDOWN"
STATE_AMBIGUOUS_SAME_BAR = "AMBIGUOUS_SAME_BAR"
STATE_UNRESOLVED_DRIFT = "UNRESOLVED_DRIFT"
STATE_RIGHT_CENSORED = "RIGHT_CENSORED"
STATE_UNFILLED_ENTRY = "UNFILLED_ENTRY"


@dataclass(frozen=True)
class SubBar:
    open_ts: int
    close_ts: int
    o: float
    h: float
    l: float
    c: float

    def validate_within_parent(self, parent: Bar) -> None:
        if not all(is_finite_number(v) for v in (self.o, self.h, self.l, self.c)):
            raise SchemaViolationError("NON_FINITE_SUBBAR", "Subbar contains non-finite OHLC.")
        if self.h < self.l or self.o < self.l or self.o > self.h or self.c < self.l or self.c > self.h:
            raise SchemaViolationError("INVALID_SUBBAR_OHLC", "Subbar OHLC order invalid.")
        if self.open_ts < parent.open_ts or self.close_ts > parent.close_ts or self.close_ts < self.open_ts:
            raise SchemaViolationError(
                "SUBBAR_OUTSIDE_PARENT_SPAN",
                f"Subbar [{self.open_ts},{self.close_ts}] outside parent [{parent.open_ts},{parent.close_ts}].",
            )


@dataclass(frozen=True)
class FirstPassageOutcome:
    origin_contract: str
    side: int
    origin_price: float
    atr60: float
    cost_price: float
    cost_ratio: float
    horizon: int
    up_thr: float
    down_thr: float
    state: str
    y_primary: Optional[int]
    first_event_bar: Optional[int]
    first_up_bar: Optional[int]
    first_down_bar: Optional[int]
    resolution_source: str
    cost_at_or_above_wall_at_entry: bool
    cost_stress_ge_0_5a: bool
    max_u_net: Optional[float]
    max_d_price: Optional[float]
    max_d_net_diag: Optional[float]
    mfe_price_a: Optional[float]
    mfe_net_a: Optional[float]
    mae_price_a: Optional[float]
    mae_net_a_diag: Optional[float]
    r_h: Optional[float]
    clip_r_h: Optional[float]
    right_censored: bool
    censor_reason: str
    observed_bars: int
    observed_first_event: Optional[str]
    maturity_at: Optional[int]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "origin_contract": self.origin_contract,
            "side": self.side,
            "origin_price": self.origin_price,
            "atr60": self.atr60,
            "cost_price": self.cost_price,
            "cost_ratio": self.cost_ratio,
            "horizon": self.horizon,
            "up_thr": self.up_thr,
            "down_thr": self.down_thr,
            "state": self.state,
            "y_primary": self.y_primary,
            "first_event_bar": self.first_event_bar,
            "first_up_bar": self.first_up_bar,
            "first_down_bar": self.first_down_bar,
            "resolution_source": self.resolution_source,
            "cost_at_or_above_wall_at_entry": self.cost_at_or_above_wall_at_entry,
            "cost_stress_ge_0_5a": self.cost_stress_ge_0_5a,
            "max_u_net": self.max_u_net,
            "max_d_price": self.max_d_price,
            "max_d_net_diag": self.max_d_net_diag,
            "mfe_price_a": self.mfe_price_a,
            "mfe_net_a": self.mfe_net_a,
            "mae_price_a": self.mae_price_a,
            "mae_net_a_diag": self.mae_net_a_diag,
            "r_h": self.r_h,
            "clip_r_h": self.clip_r_h,
            "right_censored": self.right_censored,
            "censor_reason": self.censor_reason,
            "observed_bars": self.observed_bars,
            "observed_first_event": self.observed_first_event,
            "maturity_at": self.maturity_at,
        }


def _resolve_same_bar_dual_touch(
    bar: Bar,
    side: int,
    origin_price: float,
    atr60: float,
    cost_price: float,
    up_thr: float,
    down_thr: float,
    subbars: Optional[Sequence[SubBar]],
) -> Tuple[str, str]:
    """Arbitrate same-bar dual touch via opening gap first, then legal subbars, else AMBIGUOUS_SAME_BAR."""
    s = float(side)
    # 1. Opening gap check: mutually exclusive because c >= 0 and A > 0
    u_open = (s * (float(bar.o) - origin_price) - cost_price) / atr60
    d_open = s * (origin_price - float(bar.o)) / atr60
    if u_open >= up_thr:
        return STATE_CLEAN_ADVANCE, "OPEN_GAP_UP"
    if d_open >= down_thr:
        return STATE_EARLY_BREAKDOWN, "OPEN_GAP_DOWN"

    # 2. Subbar chronological arbitration (strictly validated within parent bar span)
    if subbars:
        prev_close = -1
        for sb in subbars:
            sb.validate_within_parent(bar)
            if sb.open_ts < prev_close:
                raise SchemaViolationError("UNORDERED_SUBBARS", "Subbars must be chronologically ordered.")
            prev_close = sb.close_ts

            sb_u_open = (s * (float(sb.o) - origin_price) - cost_price) / atr60
            sb_d_open = s * (origin_price - float(sb.o)) / atr60
            if sb_u_open >= up_thr:
                return STATE_CLEAN_ADVANCE, "SUBBAR_RESOLVED_UP"
            if sb_d_open >= down_thr:
                return STATE_EARLY_BREAKDOWN, "SUBBAR_RESOLVED_DOWN"

            f_sb = float(sb.h) if side == 1 else float(sb.l)
            d_sb = float(sb.l) if side == 1 else float(sb.h)
            hit_u = ((s * (f_sb - origin_price) - cost_price) / atr60) >= up_thr
            hit_d = (s * (origin_price - d_sb) / atr60) >= down_thr
            if hit_u and not hit_d:
                return STATE_CLEAN_ADVANCE, "SUBBAR_RESOLVED_UP"
            if hit_d and not hit_u:
                return STATE_EARLY_BREAKDOWN, "SUBBAR_RESOLVED_DOWN"
            if hit_u and hit_d:
                return STATE_AMBIGUOUS_SAME_BAR, "SUBBAR_STILL_AMBIGUOUS"

    return STATE_AMBIGUOUS_SAME_BAR, "NO_SUBBAR_AMBIGUOUS"


def evaluate_first_passage(
    origin_contract: str,
    side: int,
    origin_price: float,
    atr60: float,
    future_bars: Sequence[Bar],
    horizon: int = 32,
    cost_price: float = 0.0,
    up_thr: float = 1.5,
    down_thr: float = 1.0,
    subbars_by_bar_idx: Optional[Dict[int, Sequence[SubBar]]] = None,
    origin_contract_id: Optional[str] = None,
    origin_continuity_id: Optional[str] = None,
    cutoff_ts: Optional[int] = None,
    next_bar_tradable: bool = True,
) -> FirstPassageOutcome:
    """Evaluate first-passage four-state label and continuous excursions per LC5-RC2 §3.3.4–6 & P1-02.

    Hard rules:
    - WORLD_CLOSE forces cost_price == 0.0.
    - Physical adverse wall d_price_j = s*(P - D_j)/A NEVER adds cost_price.
    - Favorable net excursion u_j = [s*(F_j - P) - c]/A deducts roundtrip cost ONCE.
    - Diagnostic net adverse d_net_j = d_price_j + c/A is reported separately, NEVER used for wall ordering.
    - Right-censored paths (H-1 truncation, cross-fold cutoff, cross-contract roll, gap break) yield
      state=RIGHT_CENSORED and y_primary=None (NEVER coerced to 0).
    """
    if origin_contract not in VALID_ORIGIN_CONTRACTS:
        raise SchemaViolationError("INVALID_ORIGIN_CONTRACT", f"Unknown origin_contract={origin_contract}")
    if side not in (-1, 1):
        raise SchemaViolationError("INVALID_SIDE", f"side must be +1 or -1, got {side}")
    if not is_finite_number(origin_price) or not is_finite_number(atr60) or atr60 <= 0.0:
        raise SchemaViolationError("INVALID_ORIGIN_OR_ATR", f"origin_price={origin_price}, atr60={atr60}")
    if not is_finite_number(cost_price) or cost_price < 0.0:
        raise SchemaViolationError("INVALID_COST_PRICE", f"cost_price must be >= 0, got {cost_price}")
    if origin_contract == ORIGIN_WORLD_CLOSE and cost_price != 0.0:
        raise SchemaViolationError(
            "WORLD_CLOSE_NONZERO_COST",
            f"WORLD_CLOSE contract strictly requires cost_price=0.0, got {cost_price}.",
        )
    if horizon <= 0:
        raise SchemaViolationError("INVALID_HORIZON", f"horizon must be > 0, got {horizon}")

    c = float(cost_price)
    A = float(atr60)
    P = float(origin_price)
    s = float(side)
    cost_ratio = c / A
    cost_at_wall = cost_ratio >= down_thr
    cost_stress_half = cost_ratio >= 0.5

    if origin_contract == ORIGIN_R2_NEXT_NET and not next_bar_tradable:
        return FirstPassageOutcome(
            origin_contract=origin_contract,
            side=side,
            origin_price=P,
            atr60=A,
            cost_price=c,
            cost_ratio=cost_ratio,
            horizon=horizon,
            up_thr=up_thr,
            down_thr=down_thr,
            state=STATE_UNFILLED_ENTRY,
            y_primary=None,
            first_event_bar=None,
            first_up_bar=None,
            first_down_bar=None,
            resolution_source="UNFILLED_ENTRY",
            cost_at_or_above_wall_at_entry=cost_at_wall,
            cost_stress_ge_0_5a=cost_stress_half,
            max_u_net=None,
            max_d_price=None,
            max_d_net_diag=None,
            mfe_price_a=None,
            mfe_net_a=None,
            mae_price_a=None,
            mae_net_a_diag=None,
            r_h=None,
            clip_r_h=None,
            right_censored=False,
            censor_reason="UNFILLED_ENTRY",
            observed_bars=0,
            observed_first_event=None,
            maturity_at=None,
        )

    sub_map = subbars_by_bar_idx or {}
    censor_reason = "NONE"
    valid_bars: List[Bar] = []

    for j in range(min(horizon, len(future_bars))):
        b = future_bars[j]
        ok, bar_err = validate_bar_ohlc(b)
        if not ok:
            censor_reason = "DATA_GAP_CENSORED"
            break
        if origin_contract_id is not None and b.contract != origin_contract_id:
            censor_reason = "CONTRACT_ROLL_CENSORED"
            break
        if origin_continuity_id is not None and b.continuity_id != origin_continuity_id:
            censor_reason = "DATA_GAP_CENSORED"
            break
        if cutoff_ts is not None and (b.close_ts >= cutoff_ts or b.available_at >= cutoff_ts):
            censor_reason = "CROSS_FOLD_CUTOFF_CENSORED"
            break
        valid_bars.append(b)

    if censor_reason == "NONE" and len(valid_bars) < horizon:
        censor_reason = "TRUNCATED_HORIZON"

    is_censored = censor_reason != "NONE"

    first_event_state: Optional[str] = None
    first_event_bar: Optional[int] = None
    first_up_bar: Optional[int] = None
    first_down_bar: Optional[int] = None
    resolution_source = "UNRESOLVED"

    max_u_net: Optional[float] = None
    max_d_price: Optional[float] = None
    max_fav_price_raw = 0.0
    max_adv_price_raw = 0.0

    for idx_0, b in enumerate(valid_bars):
        j = idx_0 + 1  # 1-indexed future bar counter
        f_j = float(b.h) if side == 1 else float(b.l)
        d_j = float(b.l) if side == 1 else float(b.h)

        fav_raw = s * (f_j - P)
        adv_raw = s * (P - d_j)
        if fav_raw > max_fav_price_raw:
            max_fav_price_raw = fav_raw
        if adv_raw > max_adv_price_raw:
            max_adv_price_raw = adv_raw

        u_j = (fav_raw - c) / A
        d_price_j = adv_raw / A

        if max_u_net is None or u_j > max_u_net:
            max_u_net = u_j
        if max_d_price is None or d_price_j > max_d_price:
            max_d_price = d_price_j

        hit_u = u_j >= up_thr
        hit_d = d_price_j >= down_thr

        if hit_u and first_up_bar is None:
            first_up_bar = j
        if hit_d and first_down_bar is None:
            first_down_bar = j

        if first_event_state is None and (hit_u or hit_d):
            first_event_bar = j
            if hit_u and not hit_d:
                first_event_state = STATE_CLEAN_ADVANCE
                resolution_source = "SINGLE_TOUCH_UP"
            elif hit_d and not hit_u:
                first_event_state = STATE_EARLY_BREAKDOWN
                resolution_source = "SINGLE_TOUCH_DOWN"
            else:
                # Dual touch on same bar j
                first_event_state, resolution_source = _resolve_same_bar_dual_touch(
                    bar=b,
                    side=side,
                    origin_price=P,
                    atr60=A,
                    cost_price=c,
                    up_thr=up_thr,
                    down_thr=down_thr,
                    subbars=sub_map.get(b.bar_idx),
                )

    observed_bars = len(valid_bars)
    mfe_price_a = (max_fav_price_raw / A) if observed_bars > 0 else None
    mfe_net_a = ((max_fav_price_raw - c) / A) if observed_bars > 0 else None
    mae_price_a = (max_adv_price_raw / A) if observed_bars > 0 else None
    mae_net_a_diag = (mae_price_a + cost_ratio) if mae_price_a is not None else None
    max_d_net_diag = (max_d_price + cost_ratio) if max_d_price is not None else None

    if is_censored:
        return FirstPassageOutcome(
            origin_contract=origin_contract,
            side=side,
            origin_price=P,
            atr60=A,
            cost_price=c,
            cost_ratio=cost_ratio,
            horizon=horizon,
            up_thr=up_thr,
            down_thr=down_thr,
            state=STATE_RIGHT_CENSORED,
            y_primary=None,
            first_event_bar=first_event_bar,
            first_up_bar=first_up_bar,
            first_down_bar=first_down_bar,
            resolution_source="CENSORED",
            cost_at_or_above_wall_at_entry=cost_at_wall,
            cost_stress_ge_0_5a=cost_stress_half,
            max_u_net=max_u_net,
            max_d_price=max_d_price,
            max_d_net_diag=max_d_net_diag,
            mfe_price_a=mfe_price_a,
            mfe_net_a=mfe_net_a,
            mae_price_a=mae_price_a,
            mae_net_a_diag=mae_net_a_diag,
            r_h=None,
            clip_r_h=None,
            right_censored=True,
            censor_reason=censor_reason,
            observed_bars=observed_bars,
            observed_first_event=first_event_state,
            maturity_at=None,
        )

    final_state = first_event_state if first_event_state is not None else STATE_UNRESOLVED_DRIFT
    y_primary = 1 if final_state == STATE_CLEAN_ADVANCE else 0
    end_bar = valid_bars[-1]
    r_h = (s * (float(end_bar.c) - P) - c) / A
    clip_r_h = min(8.0, max(-3.0, r_h))

    return FirstPassageOutcome(
        origin_contract=origin_contract,
        side=side,
        origin_price=P,
        atr60=A,
        cost_price=c,
        cost_ratio=cost_ratio,
        horizon=horizon,
        up_thr=up_thr,
        down_thr=down_thr,
        state=final_state,
        y_primary=y_primary,
        first_event_bar=first_event_bar,
        first_up_bar=first_up_bar,
        first_down_bar=first_down_bar,
        resolution_source=resolution_source,
        cost_at_or_above_wall_at_entry=cost_at_wall,
        cost_stress_ge_0_5a=cost_stress_half,
        max_u_net=max_u_net,
        max_d_price=max_d_price,
        max_d_net_diag=max_d_net_diag,
        mfe_price_a=mfe_price_a,
        mfe_net_a=mfe_net_a,
        mae_price_a=mae_price_a,
        mae_net_a_diag=mae_net_a_diag,
        r_h=r_h,
        clip_r_h=clip_r_h,
        right_censored=False,
        censor_reason="NONE",
        observed_bars=observed_bars,
        observed_first_event=final_state,
        maturity_at=end_bar.close_ts,
    )


def build_sensitivity_table(outcomes: Sequence[FirstPassageOutcome]) -> Dict[str, Any]:
    """Reconstruct exact four-state counts and ambiguity sensitivity bounds per LC5-RC2 §3.3.6."""
    counts = {
        STATE_CLEAN_ADVANCE: 0,
        STATE_EARLY_BREAKDOWN: 0,
        STATE_AMBIGUOUS_SAME_BAR: 0,
        STATE_UNRESOLVED_DRIFT: 0,
        STATE_RIGHT_CENSORED: 0,
        STATE_UNFILLED_ENTRY: 0,
    }
    for o in outcomes:
        counts[o.state] = counts.get(o.state, 0) + 1

    n_up = counts[STATE_CLEAN_ADVANCE]
    n_dn = counts[STATE_EARLY_BREAKDOWN]
    n_amb = counts[STATE_AMBIGUOUS_SAME_BAR]
    n_unres = counts[STATE_UNRESOLVED_DRIFT]
    n_complete = n_up + n_dn + n_amb + n_unres
    n_no_amb = n_up + n_dn + n_unres
    n_resolved = n_up + n_dn

    return {
        "state_counts": counts,
        "n_total": len(outcomes),
        "n_complete_uncensored": n_complete,
        "primary_rate": (n_up / n_complete) if n_complete > 0 else None,
        "drop_ambiguous_rate": (n_up / n_no_amb) if n_no_amb > 0 else None,
        "ambiguous_all_up_upper_bound": ((n_up + n_amb) / n_complete) if n_complete > 0 else None,
        "ambiguous_all_down_lower_bound": (n_up / n_complete) if n_complete > 0 else None,
        "resolved_only_rate": (n_up / n_resolved) if n_resolved > 0 else None,
    }


def evaluate_post_exit_world_continuation(
    origin_contract: str,
    side: int,
    origin_price: float,
    atr60: float,
    future_bars: Sequence[Bar],
    simulated_exit_bar_j: int,
    horizon: int = 32,
    cost_price: float = 0.0,
    origin_contract_id: Optional[str] = None,
    cutoff_ts: Optional[int] = None,
) -> Dict[str, Any]:
    """Verify that an early strategy exit (e.g., E1 at bar j) NEVER truncates the world path.

    Also computes the post-exit fresh-anchor continuation path from bar j+1 onward.
    """
    world_full = evaluate_first_passage(
        origin_contract=origin_contract,
        side=side,
        origin_price=origin_price,
        atr60=atr60,
        future_bars=future_bars,
        horizon=horizon,
        cost_price=cost_price,
        origin_contract_id=origin_contract_id,
        cutoff_ts=cutoff_ts,
    )
    reached_after_exit = (
        world_full.state == STATE_CLEAN_ADVANCE
        and world_full.first_event_bar is not None
        and world_full.first_event_bar > simulated_exit_bar_j
    )
    post_bars = future_bars[simulated_exit_bar_j:]
    post_exit_anchor_px = float(post_bars[0].o) if post_bars else origin_price
    post_mfe_a = None
    if post_bars:
        s = float(side)
        max_fav = max(
            0.0,
            max(s * ((float(b.h) if side == 1 else float(b.l)) - post_exit_anchor_px) for b in post_bars[:horizon]),
        )
        post_mfe_a = max_fav / float(atr60)

    return {
        "simulated_exit_bar_j": simulated_exit_bar_j,
        "world_truncated_at_exit": False,
        "world_full_outcome": world_full.to_dict(),
        "reached_up_after_exit": reached_after_exit,
        "post_exit_anchor_price": post_exit_anchor_px,
        "post_exit_observed_bars": len(post_bars),
        "post_exit_mfe_a": post_mfe_a,
    }


def evaluate_trade_fill_parity(
    side: int,
    entry_fill_px: float,
    exit_fill_px: float,
    entry_fee_px: float,
    exit_fee_px: float,
    entry_slip_px: float,
    exit_slip_px: float,
    atr60: float,
) -> Dict[str, Any]:
    """Synthetic leg-by-leg TRADE_FILL parity helper (never double-charges roundtrip cost c)."""
    if side not in (-1, 1):
        raise SchemaViolationError("INVALID_SIDE", f"side must be +1 or -1, got {side}")
    if atr60 <= 0.0:
        raise SchemaViolationError("ZERO_OR_NEG_ATR", f"atr60 must be > 0, got {atr60}")
    if any(v < 0.0 for v in (entry_fee_px, exit_fee_px, entry_slip_px, exit_slip_px)):
        raise SchemaViolationError("NEGATIVE_LEG_COST", "Leg fees and slippages must be non-negative.")

    s = float(side)
    # Effective realized fill prices already include adverse leg slippage; fees deducted per leg once.
    gross_px = s * (float(exit_fill_px) - float(entry_fill_px))
    total_fee_px = float(entry_fee_px) + float(exit_fee_px)
    total_slip_px = float(entry_slip_px) + float(exit_slip_px)
    total_cost_px = total_fee_px + total_slip_px
    net_px = gross_px - total_cost_px
    return {
        "origin_contract": ORIGIN_TRADE_FILL,
        "side": side,
        "gross_px": gross_px,
        "total_fee_px": total_fee_px,
        "total_slip_px": total_slip_px,
        "total_cost_px": total_cost_px,
        "net_px": net_px,
        "net_atr60": net_px / float(atr60),
        "double_charged_roundtrip_c": False,
    }


def freeze_right_tail_waves(
    wave_first_endpoint_mfe: Dict[str, float],
    top_fraction: float = 0.10,
) -> List[str]:
    """Freeze top-10% right-tail wave identities deterministically (MFE desc, wave_id asc)."""
    if not wave_first_endpoint_mfe:
        return []
    ordered = sorted(wave_first_endpoint_mfe.items(), key=lambda kv: (-float(kv[1]), str(kv[0])))
    k = max(1, int(math.ceil(len(ordered) * float(top_fraction))))
    return [wid for wid, _ in ordered[:k]]


def evaluate_tail_recall(
    frozen_tail_wave_ids: Iterable[str],
    wave_alarm_bar: Dict[str, Optional[int]],
    wave_first_hit_bar: Dict[str, Optional[int]],
) -> Dict[str, Any]:
    """Count tail wave as recalled ONLY if an alarm fired strictly before first barrier hit."""
    tail_set = list(frozen_tail_wave_ids)
    recalled: List[str] = []
    missed: List[str] = []
    late_alarm: List[str] = []
    for wid in tail_set:
        a_bar = wave_alarm_bar.get(wid)
        h_bar = wave_first_hit_bar.get(wid)
        if a_bar is not None and (h_bar is None or a_bar < h_bar):
            recalled.append(wid)
        elif a_bar is not None and h_bar is not None and a_bar >= h_bar:
            late_alarm.append(wid)
            missed.append(wid)
        else:
            missed.append(wid)
    n = len(tail_set)
    return {
        "n_tail_waves": n,
        "n_recalled": len(recalled),
        "n_missed": len(missed),
        "n_late_alarm_not_counted": len(late_alarm),
        "recall_rate": (len(recalled) / n) if n > 0 else None,
        "recalled_ids": recalled,
        "missed_ids": missed,
    }
