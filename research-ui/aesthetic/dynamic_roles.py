"""Causal MA role interpretation shared by queue items and frozen captures."""
from __future__ import annotations

from copy import deepcopy
from typing import Any

from .features import MA_LADDER, prepare

INTERPRETATION_ID = "dynamic-ma-roles/v1"
S_PERIODS = (3, 5, 10, 20, 35, 50)


def standard_display_ma_config() -> dict[str, Any]:
    from data_adapter import MA_COLORS, MA_PERIODS, MA_WIDTHS
    return {"mas": [{"period": p, "color": c, "width": w}
                     for p, c, w in zip(MA_PERIODS, MA_COLORS, MA_WIDTHS)]}


def _leq(a: Any, b: Any) -> bool:
    try:
        return float(a) <= float(b)
    except (TypeError, ValueError):
        return str(a) <= str(b)


def causal_prefix(rows: list[dict[str, Any]], cutoff: Any) -> list[dict[str, Any]]:
    """Return only rows at or before cutoff; never let later bars affect roles."""
    return [r for r in rows if isinstance(r, dict) and r.get("time") is not None and _leq(r["time"], cutoff)]


def _time_index(prep: dict[str, Any], time: Any) -> int | None:
    for i, value in enumerate(prep.get("time", [])):
        if str(value) == str(time):
            return i
    return None


def roles_for(candidate: dict[str, Any], rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute dynamic role periods and machine annotation points from a causal prefix."""
    s = candidate.get("s_period")
    if isinstance(s, bool) or not isinstance(s, int) or s not in S_PERIODS:
        s = None
    prefix = causal_prefix(rows, candidate.get("time"))
    try:
        prep = prepare(prefix)
        idx = _time_index(prep, candidate.get("time"))
    except Exception:
        prep, idx = None, None
    cross = candidate.get("cross_period")
    if isinstance(cross, bool) or not isinstance(cross, int) or cross not in MA_LADDER or (s is not None and cross >= s):
        cross = None
    trend: list[int] = []
    if prep is not None and idx is not None and s is not None:
        d = 1 if candidate.get("direction") == "long" else -1
        if candidate.get("direction") in ("long", "short"):
            for period in MA_LADDER:
                series = prep["ma"].get(period)
                if (period > s and idx >= 3 and series is not None and series[idx] is not None
                        and series[idx - 3] is not None and d * (series[idx] - series[idx - 3]) > 0):
                    trend.append(period)
    selected = []
    for period in (s, cross, *trend):
        if period is not None and period in MA_LADDER and period not in selected:
            selected.append(period)
    ma_points = []
    segments = []
    if prep is not None and idx is not None:
        start = max(0, idx - 249)
        for period in selected:
            points = [{"time": prefix[i].get("time"), "value": prep["ma"][period][i]}
                      for i in range(start, idx + 1) if prep["ma"][period][i] is not None]
            if not points:
                continue
            ma_points.append({"period": period, "points": points})
            role = "pullback_end_evidence" if period == s else "trend_context" if period in trend else None
            if role:
                segments.append({"id": f"dynamic-{period}", "period": period,
                                 "start_time": points[0]["time"], "end_time": points[-1]["time"],
                                 "semantic_role": role, "note": "因果动态角色；仅使用决策柱及此前完成行情"})
    return {"roles": {"s_period": s, "cross_period": cross, "trend_periods": trend},
            "machine_annotations": {"direction": candidate.get("direction"),
                                    "main_judgment_time": candidate.get("time"),
                                    "entry_time": candidate.get("time"), "ma_segments": segments,
                                    "ma_config": standard_display_ma_config()},
            "machine_ma_points": ma_points}


def enrich_k_candidate(candidate: dict[str, Any], dataset: dict[str, Any], project: Any = None,
                       bundle: dict[str, Any] | None = None,
                       context: Any = None) -> dict[str, Any]:
    """Attach the current K-evidence template result to a candidate copy."""
    output = deepcopy(candidate)
    from . import k_evidence
    bundle = bundle or k_evidence.templates_for(project)
    output = k_evidence.enrich_candidate(output, dataset, bundle, context=context)
    output["k_provenance"] = {"template_version": bundle["version"], "source": "current"}
    return output


def enrich_k_payload(candidate: dict[str, Any], dataset: dict[str, Any], project: Any = None) -> dict[str, Any]:
    enriched = enrich_k_candidate(candidate, dataset, project)
    return k_payload(enriched)


def k_payload(enriched: dict[str, Any]) -> dict[str, Any]:
    return {"k_match": enriched.get("k_match"), "k_similarity": enriched.get("k_similarity"),
            "support_similarity": enriched.get("support_similarity", 0.0),
            "k_direction": enriched.get("k_direction"),
            "k_match_reason": enriched.get("k_match_reason"), "k_status": enriched.get("k_status"),
            "k_bars": enriched.get("k_bars"), "k_template_id": enriched.get("k_template_id"),
            "k_template_version": enriched.get("k_template_version"),
            "k_provenance": enriched.get("k_provenance")}
