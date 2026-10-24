"""Leakage-safe descriptive evaluation for aesthetic lab experiments.

All functions measure human shape/timing judgments. None estimates trade
profitability, and incomplete human coverage produces unknown (null) metrics.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import defaultdict
from bisect import bisect_left, bisect_right
from typing import Any


def _digest(value: Any, prefix: str) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return prefix + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def contract_product_key(contract: Any) -> str:
    """Map concrete contracts and Tianqin continuous symbols to a product key."""
    value = str(contract or "unknown").casefold().split(":")[-1]
    if "@" in value:
        value = value.split("@", 1)[1]
    return re.sub(r"\d+$", "", value)


def group_overlapping_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Assign connected overlapping event windows to one leakage group.

    Timeframes of the same contract and direction share a group when their
    human-reviewed event windows overlap. Missing windows collapse to the
    event timestamp; no outcome field is read.
    """
    n = len(events)
    parent = list(range(n))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def join(a: int, b: int) -> None:
        ra, rb = root(a), root(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)

    intervals = []
    for i, item in enumerate(events):
        start = item.get("event_start_time", item.get("time", item.get("decision_time")))
        end = item.get("event_end_time", item.get("time", item.get("decision_time")))
        try:
            a, b = sorted((float(start), float(end)))
        except (TypeError, ValueError, OverflowError):
            a = b = None
        contract = item.get("contract_id")
        # Tianqin continuous series and concrete contracts remain distinct.
        direction = item.get("direction")
        intervals.append((contract, direction, a, b))

    by_series: dict[str, list[int]] = defaultdict(list)
    for i, (contract, direction, a, b) in enumerate(intervals):
        # Long/short mirror events and concrete contracts of the same product
        # stay in one holdout group when their time windows overlap.
        by_series[contract_product_key(contract)].append(i)
    for indices in by_series.values():
        ordered = sorted(indices, key=lambda i: (intervals[i][2] if intervals[i][2] is not None else float("inf"), i))
        active: list[int] = []
        for i in ordered:
            a, b = intervals[i][2:]
            if a is None:
                continue
            active = [j for j in active if intervals[j][3] is not None and intervals[j][3] >= a]
            for j in active:
                join(i, j)
            active.append(i)
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(n):
        groups[root(i)].append(i)
    out = [dict(item) for item in events]
    for members in groups.values():
        ids = sorted(str(events[i].get("event_id", events[i].get("id", i))) for i in members)
        gid = _digest(ids, "eg_")
        for i in members:
            out[i]["event_group_id"] = gid
    return out


def grouped_holdout_split(rows: list[dict[str, Any]], holdout_groups: set[str]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return train/holdout rows with whole event groups kept on one side."""
    train, holdout = [], []
    for row in rows:
        (holdout if row.get("event_group_id") in holdout_groups else train).append(row)
    return train, holdout


def match_missed_points(missed_points: list[dict[str, Any]], arm_candidates: list[dict[str, Any]],
                        *, tolerance: float, time_unit: str = "seconds") -> dict[str, Any]:
    """Match independently marked missed points to nearest candidate times.

    ``tolerance`` is frozen when an experiment is created. Direction is part
    of the match key to preserve multi-direction mirror comparisons.
    """
    if not math.isfinite(tolerance) or tolerance < 0:
        raise ValueError("tolerance must be non-negative")
    candidates = []
    seen = set()
    for candidate in arm_candidates:
        try:
            t = float(candidate.get("decision_time", candidate.get("time")))
            key = (candidate.get("direction"), t)
            if key not in seen:
                candidates.append((t, candidate.get("direction"), candidate)); seen.add(key)
        except (TypeError, ValueError, OverflowError):
            continue
    by_direction: dict[Any, list[tuple[float, dict[str, Any]]]] = defaultdict(list)
    for t, direction, row in candidates:
        by_direction[direction].append((t, row))
    for rows in by_direction.values():
        rows.sort(key=lambda x: x[0])
    ordered_points = sorted(enumerate(missed_points), key=lambda pair: (str(pair[1].get("direction")),
                              float(pair[1].get("time", pair[1].get("decision_time")))
                              if _finite_number(pair[1].get("time", pair[1].get("decision_time"))) else float("inf")))
    matches, unmatched, errors = [], [], []
    grouped_points: dict[Any, list[tuple[int, dict[str, Any], float]]] = defaultdict(list)
    invalid_points = []
    for original_index, point in ordered_points:
        t_raw = point.get("time", point.get("decision_time"))
        if not _finite_number(t_raw):
            invalid_points.append({"point": point, "reason": "invalid_time"}); continue
        grouped_points[point.get("direction")].append((original_index, point, float(t_raw)))
    # Absolute-distance matching on one time line has an order-preserving
    # optimum. A Fenwick tree computes maximum cardinality first, then minimum
    # total absolute timing error, over only feasible tolerance edges.
    for direction, points in grouped_points.items():
        rows = by_direction.get(direction, [])
        times = [t for t, _ in rows]
        tree: list[int | None] = [None] * (len(rows) + 1)
        nodes: list[dict[str, Any]] = []
        def better(left: int | None, right: int | None) -> int | None:
            if left is None: return right
            if right is None: return left
            a, b = nodes[left], nodes[right]
            if a["count"] != b["count"]: return left if a["count"] > b["count"] else right
            if a["cost"] != b["cost"]: return left if a["cost"] < b["cost"] else right
            return left if a["tie"] <= b["tie"] else right
        def query(end: int) -> int | None:
            best = None
            while end > 0:
                best = better(best, tree[end]); end -= end & -end
            return best
        def update(index: int, node_id: int) -> None:
            index += 1
            while index < len(tree):
                tree[index] = better(tree[index], node_id)
                index += index & -index
        for original_index, point, point_time in points:
            lo = bisect_left(times, point_time - tolerance)
            hi = bisect_right(times, point_time + tolerance)
            pending = []
            for candidate_index in range(lo, hi):
                previous = query(candidate_index)  # strictly earlier candidate index
                count = nodes[previous]["count"] if previous is not None else 0
                cost = nodes[previous]["cost"] if previous is not None else 0.0
                candidate_time, candidate = rows[candidate_index]
                node_id = len(nodes)
                nodes.append({"count": count + 1, "cost": cost + abs(candidate_time - point_time),
                              "previous": previous, "point_index": original_index, "point": point, "candidate": candidate,
                              "error": candidate_time - point_time,
                              "tie": (str(point.get("id")), str(candidate.get("id")), candidate_time)})
                pending.append((candidate_index, node_id))
            # Defer updates until all edges for this human point are evaluated.
            for candidate_index, node_id in pending:
                update(candidate_index, node_id)
        selected = query(len(rows))
        assigned_points = set()
        chain = []
        while selected is not None:
            node = nodes[selected]
            chain.append(node); selected = node["previous"]
        for node in reversed(chain):
            point, candidate, error = node["point"], node["candidate"], node["error"]
            assigned_points.add(node["point_index"])
            matches.append({"point_id": point.get("id"), "candidate_id": candidate.get("id"),
                            "signed_time_error": error, "absolute_time_error": abs(error)})
            errors.append(error)
        unmatched.extend({"point": point, "reason": "no_candidate_within_tolerance"}
                         for point_index, point, _ in points if point_index not in assigned_points)
    unmatched.extend(invalid_points)
    return {"time_unit": time_unit, "tolerance": tolerance, "matched": len(matches),
            "unmatched": len(unmatched), "matches": matches, "unmatched_points": unmatched,
            "mean_signed_time_error": sum(errors) / len(errors) if errors else None,
            "mean_absolute_time_error": sum(abs(x) for x in errors) / len(errors) if errors else None}


def _finite_number(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _rate(numerator: int, denominator: int, complete: bool) -> float | None:
    if not complete or denominator <= 0:
        return None
    return numerator / denominator


def build_report(experiment: dict[str, Any], reviews: list[dict[str, Any]],
                 machine: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    """Summarize only reviewed, frozen candidate union items."""
    items = experiment.get("items", [])
    workflow_complete = bool(items) and len({r.get("item_id") for r in reviews}) >= len(items)
    complete = workflow_complete and experiment.get("candidate_sampling", {}).get("complete", True)
    review_by_item = {r.get("item_id"): r for r in reviews}
    arm_ids = [a.get("id") for a in experiment.get("arms", [])]
    arms = []
    for arm_id in arm_ids:
        candidates = machine.get(arm_id, [])
        reviewed_candidates_raw = [c for c in candidates if c.get("item_id") in review_by_item]
        # The legacy generator can emit several S-period candidates at one
        # item. Score the shared human-reviewed event once per arm.
        reviewed_candidates = list({c.get("item_id"): c for c in reviewed_candidates_raw}.values())
        judged = [c for c in reviewed_candidates if review_by_item[c["item_id"]].get("pattern_fit") in ("match", "mismatch")]
        matches = sum(1 for c in judged if review_by_item[c["item_id"]].get("pattern_fit") == "match")
        unique_total = len({c.get("item_id") for c in candidates})
        arms.append({"id": arm_id, "blinded_label": f"Arm {len(arms) + 1}",
                     "total": unique_total, "raw_candidate_rows": len(candidates),
                     "reviewed": len(reviewed_candidates),
                     "judged": len(judged),
                     "coverage": (len(reviewed_candidates) / unique_total if complete and unique_total else None),
                     "precision": _rate(matches, len(judged), complete),
                     "recall": None, "mean_time_bias": None,
                     "status": "complete" if complete else "incomplete"})
    return {"experiment": {k: experiment.get(k) for k in ("id", "status", "mode", "range", "created_at")},
            "metrics": {"reviewed_items": len(review_by_item), "total_items": len(items),
                        "coverage": _rate(len(review_by_item), len(items), complete),
                        "shape_judged_items": sum(1 for r in reviews if r.get("pattern_fit") in ("match", "mismatch")),
                        "shape_uncertain_or_unjudged": sum(1 for r in reviews if r.get("pattern_fit") not in ("match", "mismatch")),
                        "shape_match_rate": _rate(sum(1 for r in reviews if r.get("pattern_fit") == "match"),
                                                   sum(1 for r in reviews if r.get("pattern_fit") in ("match", "mismatch")), complete),
                        "explanation_judged_items": sum(1 for r in reviews if r.get("explanation_fit") in ("match", "mismatch")),
                        "explanation_uncertain_or_unjudged": sum(1 for r in reviews if r.get("explanation_fit") not in ("match", "mismatch")),
                        "explanation_match_rate": _rate(sum(1 for r in reviews if r.get("explanation_fit") == "match"),
                                                         sum(1 for r in reviews if r.get("explanation_fit") in ("match", "mismatch")), complete)},
            "arms": arms, "complete": complete, "workflow_complete": workflow_complete,
            "incomplete_reason": None if complete else ("Candidate union was sampled to the frozen review budget; coverage rates are unknown."
                if workflow_complete else "Human review does not cover every frozen union item."),
            "comparison": {"status": "descriptive_only" if complete else "incomplete",
                           "profitability_claim": False}}
