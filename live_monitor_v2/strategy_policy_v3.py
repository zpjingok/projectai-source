"""Versioned role split shared by isolated research and V2 live polling.

Raw A/B detectors remain the frozen legacy implementation. This module changes
only admission to the action tier and the completed-higher-timeframe gate.
"""
from __future__ import annotations

import bisect
import math
import sys

sys.dont_write_bytecode = True
from e08_backtest.dual_engine import detect_frame as _legacy_detect_frame

POLICY_VERSION = "role_split_ma20_order_v1"
POLICY_ID = POLICY_VERSION
SMALL_TIMEFRAMES = frozenset(("5m", "10m", "15m", "30m"))
LARGE_TIMEFRAMES = frozenset(("60m", "120m", "240m", "1d", "2d", "4d", "5d", "8d", "20d", "1w", "2w", "1mo"))
HTF_MAP = {"5m": "60m", "10m": "60m", "15m": "240m", "30m": "240m"}
SLOPE_LAG = 3
MTF_POLICY = "completed_ma20_slope_ma20_ma35_ma60_order"


def detect_frame(dataset: dict, resources: dict, include_watch: bool = True) -> dict:
    frame = _legacy_detect_frame(dataset, resources, include_watch=include_watch)
    frame["policy_version"] = POLICY_VERSION
    return frame


def mtf_context(frame: dict, htf_frame: dict | None, index: int, side: int) -> dict:
    tf = frame["dataset"]["timeframe"]
    htf = HTF_MAP.get(tf)
    out = {"policy_version": POLICY_VERSION, "htf_timeframe": htf, "htf_aligned": False,
           "slope_lag": SLOPE_LAG, "requires_recent_aesthetic_signal": False,
           "requires_close_side": False, "status": "missing_or_unready_highway"}
    if htf is None:
        return {**out, "htf_aligned": True, "status": "not_required_large_timeframe" if tf in LARGE_TIMEFRAMES else "role_action_disabled"}
    close = frame["close_times"][index]
    out["small_close_time"] = close
    if not htf_frame or close is None:
        return {**out, "unavailable_reason": "missing_htf_or_small_close"}
    if htf_frame["dataset"].get("timeframe") != htf:
        return {**out, "unavailable_reason": "wrong_htf_timeframe"}
    pairs = htf_frame.get("_role_close_pairs")
    if pairs is None:
        pairs = sorted((c, i) for i, c in enumerate(htf_frame["close_times"]) if c is not None)
        htf_frame["_role_close_pairs"] = pairs
    pos = bisect.bisect_right(pairs, (close, 10**12)) - 1
    if pos < 0:
        return {**out, "unavailable_reason": "no_completed_htf"}
    known, j = pairs[pos]
    ds, prep = htf_frame["dataset"], htf_frame["prep"]
    out.update(htf_index=j, htf_close_time=known,
               htf_bar_close_method=ds["bars"][j].get("bar_close_method"))
    admitted = ds.get("research_admission", {}).get("allowed", False) and not ds.get("stale_parent_versions")
    if not admitted:
        return {**out, "unavailable_reason": "htf_dataset_not_admitted_or_stale"}
    if j < SLOPE_LAG or prep["contig_run"][j] < 60 or not prep["valid"][j]:
        return {**out, "unavailable_reason": "htf_requires_60_contiguous_valid_bars"}
    values = {p: prep["M"][p][j] for p in (20, 35, 60)}
    lag = prep["M"][20][j-SLOPE_LAG]
    if any(v is None or not math.isfinite(v) for v in (*values.values(), lag)):
        return {**out, "unavailable_reason": "missing_or_nonfinite_htf_ma"}
    slope = values[20] - lag
    ordered = side*(values[20]-values[35]) > 0 and side*(values[35]-values[60]) > 0
    aligned = bool(side*slope > 0 and ordered)
    direction = "long" if slope > 0 and values[20] > values[35] > values[60] else "short" if slope < 0 and values[20] < values[35] < values[60] else "neutral"
    return {**out, "htf_aligned": aligned, "status": "ready", "htf_trend_dir": direction,
            "htf_ma20": values[20], "htf_ma35": values[35], "htf_ma60": values[60],
            "htf_ma20_lag": lag, "htf_ma20_slope": slope, "ma20_slope_same": side*slope > 0,
            "ma_order_same": ordered, "contiguous_valid_bars": prep["contig_run"][j],
            "unavailable_reason": None if aligned else "htf_slope_or_ma_order_not_same_direction"}


def event_decision(frame: dict, event: dict, mtf: dict | None = None, *, apply_htf: bool = True) -> dict:
    tf = frame["dataset"]["timeframe"]
    aa, bb = bool(event.get("a_action")), bool(event.get("b_action"))
    source = "double_resonance" if aa and bb else "e08_adaptive" if bb else "aesthetic_sweet" if aa else event.get("engine_source", "aesthetic_sweet")
    role = "B" if tf in SMALL_TIMEFRAMES else "A" if tf in LARGE_TIMEFRAMES else "disabled_research_only"
    allowed = bb if role == "B" else aa if role == "A" else False
    reasons = [] if allowed else list(event.get("veto_reasons", []))
    if role == "B" and aa and not bb:
        reasons.append("role_small_timeframe_requires_b_trigger")
    elif role == "A" and bb and not aa:
        reasons.append("role_large_timeframe_requires_a_trigger")
    elif role == "disabled_research_only":
        reasons.append("timeframe_outside_role_action_scope")
    htf_ok = not apply_htf or tf not in SMALL_TIMEFRAMES or bool(mtf and mtf.get("htf_aligned"))
    if not htf_ok:
        reasons.append("htf_ma20_slope_or_ma_order_not_aligned")
    admitted = frame["dataset"].get("research_admission", {}).get("allowed", False) and not frame["dataset"].get("stale_parent_versions")
    if not admitted:
        reasons.append("dataset_not_admitted_or_stale")
    return {"policy_version": POLICY_VERSION, "actionable": bool(allowed and htf_ok and admitted),
            "role_allowed": bool(allowed), "primary_engine": role, "engine_source": source,
            "veto_reasons": sorted(set(reasons)), "apply_htf": apply_htf}


def apply_action_conflicts(signals: list[dict]) -> list[dict]:
    """Demote only role/HTF-eligible opposing actions on the same bar.

    Accepts either live rows (signal_time/direction/tier) or research decisions
    (t/s/actionable). Mutates and returns the same list for explicit reuse.
    """
    groups = {}
    for sig in signals:
        groups.setdefault(sig.get("signal_time", sig.get("t")), []).append(sig)
    for group in groups.values():
        eligible = [sig for sig in group if sig.get("actionable", sig.get("tier") == "tier1_action")]
        if len({sig.get("direction", sig.get("s")) for sig in eligible}) > 1:
            for sig in eligible:
                sig["actionable"] = False
                if "tier" in sig: sig["tier"] = "tier2_watch"
                reasons = sig.setdefault("veto_reasons", [])
                if "simultaneous_direction_conflict" not in reasons: reasons.append("simultaneous_direction_conflict")
    return signals
