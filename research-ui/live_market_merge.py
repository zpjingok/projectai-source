"""Pure, non-publishing merge rules for a live Tianqin chart view.

This module does not subscribe to data, modify the formal catalog, or resolve
saved research snapshots.  Callers must supply validated datasets and persist
the exact merged result before using it as a sample source.
"""
from __future__ import annotations

import copy
import math
from typing import Any

VALUES = ("open", "high", "low", "close", "volume", "open_interest")


def _index(rows: list[dict[str, Any]]) -> dict[int, dict[str, Any]]:
    indexed = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("bar must be an object")
        time = row.get("time")
        if isinstance(time, bool) or not isinstance(time, (int, float)) or not math.isfinite(time) or int(time) != time:
            raise ValueError("bar time must be an integer")
        time = int(time)
        if time in indexed:
            raise ValueError("duplicate bar time")
        vals = [row.get(k) for k in ("open", "high", "low", "close")]
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) for v in vals):
            raise ValueError("invalid OHLC")
        o, h, l, c = vals
        if not l <= min(o, c) <= max(o, c) <= h:
            raise ValueError("invalid OHLC shape")
        indexed[time] = row
    return indexed


def merge_chart_rows(history: list[dict[str, Any]], live: list[dict[str, Any]]) -> dict[str, Any]:
    """Prefer verified live rows at identical times, reporting revisions.

    At most one live bar may be incomplete and it must be the newest live bar.
    Historical rows are never mutated.  Incomplete rows remain ineligible for
    research under the workbench's existing completed-bar checks.
    """
    historic = _index(history)
    current = _index(live)
    unfinished = [t for t, r in current.items() if r.get("is_complete") is False]
    if any(r.get("is_complete") not in (True, False) for r in current.values()):
        raise ValueError("live completion state must be explicit")
    if len(unfinished) > 1 or (unfinished and unfinished[0] != max(current)):
        raise ValueError("incomplete live bar must be the single latest live bar")
    if unfinished and any(t > unfinished[0] for t in historic):
        raise ValueError("incomplete live bar precedes published history")
    merged, revisions = [], []
    for t in sorted(historic.keys() | current.keys()):
        original, newer = historic.get(t), current.get(t)
        if original and newer:
            if original.get("is_complete") is True and newer.get("is_complete") is False:
                raise ValueError("live incomplete bar cannot replace completed history")
            fields = [field for field in VALUES if original.get(field) != newer.get(field)]
            if fields:
                revisions.append({"time": t, "changed_fields": fields})
        chosen = copy.deepcopy(newer if newer is not None else original)
        chosen["row_source_kind"] = "tianqin_live" if newer is not None else "published_history"
        merged.append(chosen)
    return {"bars": merged, "overlap_revisions": revisions,
            "incomplete_time": unfinished[0] if unfinished else None}
