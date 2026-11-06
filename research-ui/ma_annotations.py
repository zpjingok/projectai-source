"""Trusted reconstruction of human MA-attention segments from frozen bars.

The user supplies only identity, period, endpoints and note. All point values,
calculation labels and quality explanations are derived here from source bars.
"""
from __future__ import annotations

import math
from typing import Any

from schema import FOCUS_MA_PERIODS

DISPLAY_CALCULATION = "close_sma_display_v1"
RESEARCH_CALCULATION = "close_sma_completed_gap_reset_v1"
ENTRY_ROLES = ("trend_context", "pullback_end_evidence", "unclassified")
EXIT_ROLES = ("exit_warning", "exit_trigger", "exit_reference_leg", "post_entry_evolution", "entry_background", "unclassified")
SEMANTIC_ROLES = ("trend_context", "pullback_end_evidence", *EXIT_ROLES)
EVOLUTION_ROLES = ("evolution_trend_ma", "evolution_entry_ma", "evolution_exit_ma")


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _gap_before(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, str) and value.strip().lower() in ("true", "yes"):
        return True
    return _finite(value) and float(value) > 0


def _bar_time(row: dict[str, Any]) -> Any:
    return row.get("time") if row.get("time") is not None else row.get("source_time")


def validate_ma_segments(segments: Any, *, purpose: str, research_object: str | None) -> None:
    if not isinstance(segments, list) or len(segments) > 100:
        raise ValueError("ma_segments must contain at most 100 items")
    if segments and not (purpose == "evolution" or (purpose in ("entry", "exit") and research_object == "ma")):
        raise ValueError("ma_segments are only available for entry/exit MA research")
    seen: set[str] = set()
    for i, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise ValueError(f"invalid ma_segments[{i}]")
        ident = segment.get("id")
        if not isinstance(ident, str) or not ident.strip() or len(ident) > 200 or ident in seen:
            raise ValueError("MA annotation ids must be non-empty and unique")
        seen.add(ident)
        if type(segment.get("period")) is not int or segment["period"] not in FOCUS_MA_PERIODS:
            raise ValueError(f"invalid ma_segments[{i}].period")
        for key in ("start_time", "end_time"):
            if segment.get(key) in (None, ""):
                raise ValueError(f"invalid ma_segments[{i}].{key}")
        if not isinstance(segment.get("note", ""), str) or len(segment.get("note", "")) > 5000:
            raise ValueError(f"invalid ma_segments[{i}].note")
        if segment.get("annotation_role", "ma_attention") != "ma_attention":
            raise ValueError(f"invalid ma_segments[{i}].annotation_role")
        semantic_role = segment.get("semantic_role", "unclassified")
        if purpose == "evolution":
            if semantic_role not in EVOLUTION_ROLES:
                raise ValueError(f"ma_segments[{i}].semantic_role is only available for evolution MA research with an evolution role")
            continue
        if semantic_role not in SEMANTIC_ROLES:
            raise ValueError(f"invalid ma_segments[{i}].semantic_role")
        if semantic_role in ("trend_context", "pullback_end_evidence") and purpose != "entry":
            raise ValueError(f"classified ma_segments[{i}] are only available for entry MA research")
        if semantic_role in EXIT_ROLES and semantic_role != "unclassified" and purpose != "exit":
            raise ValueError(f"exit ma_segments[{i}] are only available for exit MA research")
        if semantic_role != "unclassified" and purpose not in ("entry", "exit"):
            raise ValueError(f"classified ma_segments[{i}] are only available for entry/exit MA research")


def compute_research_sma(rows: list[dict[str, Any]], period: int) -> list[float | None]:
    """Calculate strict completed-bar research SMA, resetting on gap/incomplete/invalid close."""
    research_window: list[float] = []
    research_values: list[float | None] = []
    for row in rows:
        close = row.get("close") if isinstance(row, dict) else None
        close_ok = _finite(close)
        gap = _gap_before(row.get("gap_before")) if isinstance(row, dict) else False
        complete = isinstance(row, dict) and row.get("is_complete") is True
        if gap or not complete or not close_ok:
            research_window = []
        if complete and close_ok:
            research_window.append(float(close))
            if len(research_window) > period:
                research_window.pop(0)
            research_values.append(sum(research_window) / period if len(research_window) == period else None)
        else:
            research_values.append(None)
    return research_values


def enrich_ma_segments(segments: Any, rows: list[dict[str, Any]], *, purpose: str,
                       research_object: str | None, main_judgment_time: Any = None) -> list[dict[str, Any]]:
    """Discard submitted derived fields and rebuild each segment from bars."""
    segments = [] if segments is None else segments
    validate_ma_segments(segments, purpose=purpose, research_object=research_object)
    if not segments:
        return []
    by_time: dict[str, tuple[int, dict[str, Any]]] = {}
    for idx, row in enumerate(rows):
        if isinstance(row, dict):
            for key in ("time", "source_time"):
                if row.get(key) is not None:
                    by_time[str(row[key])] = (idx, row)
    judgment = by_time.get(str(main_judgment_time)) if main_judgment_time not in (None, "") else None
    if main_judgment_time not in (None, "") and not judgment:
        raise ValueError("main_judgment_time must match a real bar")
    resolved = []
    period_ends: dict[int, int] = {}
    for seg_idx, raw in enumerate(segments):
        start = by_time.get(str(raw["start_time"]))
        end = by_time.get(str(raw["end_time"]))
        if not start or not end:
            raise ValueError(f"ma_segments[{seg_idx}] endpoints must match real bars")
        first, last = start[0], end[0]
        if first > last:
            raise ValueError(f"ma_segments[{seg_idx}] time range is invalid")
        period = raw["period"]
        semantic_role = raw.get("semantic_role", "unclassified")
        if start[1].get("is_complete") is not True or end[1].get("is_complete") is not True:
            raise ValueError(f"ma_segments[{seg_idx}] endpoints must be completed bars")
        for idx in range(first, last + 1):
            if not isinstance(rows[idx], dict) or rows[idx].get("is_complete") is not True:
                raise ValueError(f"ma_segments[{seg_idx}] contains an incomplete selected bar")
        resolved.append((seg_idx, raw, start, end, first, last, period))
        period_ends[period] = max(period_ends.get(period, -1), last)

    # Reuse each period's rolling series across all brushes. A busy topic with
    # many annotations at the same MA length therefore scans the frozen source
    # once for that period, independent of annotation count.
    series: dict[int, tuple[list[float | None], list[float | None]]] = {}
    for period, through in period_ends.items():
        display_window: list[float] = []
        display_sum = 0.0
        display_values: list[float | None] = []
        research_values = compute_research_sma(rows[:through + 1], period)
        for row in rows[:through + 1]:
            close = row.get("close") if isinstance(row, dict) else None
            close_ok = _finite(close)
            if close_ok:
                display_window.append(float(close)); display_sum += float(close)
                if len(display_window) > period:
                    display_sum -= display_window.pop(0)
                display_values.append(display_sum / period if len(display_window) == period else None)
            else:
                display_values.append(None)
        series[period] = (display_values, research_values)

    output = []
    for seg_idx, raw, start, end, first, last, period in resolved:
        display_values, research_values = series[period]
        if display_values[first] is None or display_values[last] is None:
            raise ValueError(f"ma_segments[{seg_idx}] endpoints require finite display MA values")
        for idx in range(first, last + 1):
            if display_values[idx] is None:
                raise ValueError(f"ma_segments[{seg_idx}] contains a bar without finite display MA")

        display_points = []
        research_points = []
        unavailable_reasons: set[str] = set()
        gap_count = 0
        incomplete_count = 0
        invalid_close_count = 0
        values_differ_count = 0
        for idx in range(first, last + 1):
            row = rows[idx]
            val = display_values[idx]
            gap_before = _gap_before(row.get("gap_before"))
            display_points.append({"time": _bar_time(row), "value": val, "gap_before": gap_before})
            research_value = research_values[idx]
            research_points.append({"time": _bar_time(row), "value": research_value})
            if research_value is None or val is None or not math.isclose(research_value, val, rel_tol=1e-12, abs_tol=1e-12):
                values_differ_count += 1
            if gap_before:
                gap_count += 1
                unavailable_reasons.add("gap_before resets the strict research SMA")
            if row.get("is_complete") is not True:
                incomplete_count += 1
                unavailable_reasons.add("incomplete bars reset the strict research SMA")
            if not _finite(row.get("close")):
                invalid_close_count += 1
                unavailable_reasons.add("missing or non-finite close resets the strict research SMA")
            if research_value is None:
                unavailable_reasons.add("insufficient completed bars after reset for the selected period")
        enriched = {
            "id": raw["id"], "period": period,
            "start_time": _bar_time(start[1]),
            "end_time": _bar_time(end[1]),
            "note": raw.get("note", ""), "annotation_role": "ma_attention",
            "display_points": display_points, "research_points": research_points,
            "calculation": {"display": DISPLAY_CALCULATION, "research": RESEARCH_CALCULATION},
            "quality": {
                "research_available_points": sum(p["value"] is not None for p in research_points),
                "research_unavailable_points": sum(p["value"] is None for p in research_points),
                "display_research_differing_points": values_differ_count,
                "gap_before_count": gap_count, "incomplete_bar_count": incomplete_count,
                "invalid_close_count": invalid_close_count,
                "research_explanation": "; ".join(sorted(unavailable_reasons)) if unavailable_reasons else "strict completed-bar SMA is available for every selected bar",
            },
        }
        # Keep absent fields absent for legacy samples. This prevents a no-op
        # edit from manufacturing a semantic-classification revision.
        semantic_role = raw.get("semantic_role", "unclassified")
        if "semantic_role" in raw:
            enriched["semantic_role"] = semantic_role
        # A classified segment may run past the judgment bar to record what the
        # user watched afterwards (hold / reduce / exit research).  Only the part
        # up to the judgment bar is entry evidence.  Fields appear only when the
        # segment actually extends past it, so older samples stay unchanged.
        if judgment and semantic_role != "unclassified" and last > judgment[0]:
            enriched["pre_judgment_end_time"] = _bar_time(judgment[1]) if first <= judgment[0] else None
            enriched["post_judgment_bar_count"] = last - max(judgment[0], first - 1)
        output.append(enriched)
    return output
