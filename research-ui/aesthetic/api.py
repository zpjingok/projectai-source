"""HTTP routes for the daily aesthetic review, mounted under ``/api/aesthetic/``.

Bars after the decision bar are withheld until that item has an effective
label, so the chart naturally ends at the decision bar while judging.
Queue source and score are not sent to the page.
"""
from __future__ import annotations

import os
import threading
from datetime import date as Date
from pathlib import Path
from typing import Any

from .features import MA_LADDER, prepare
from .captures import RevisionConflict
from .labels import REASONS
from .scorer import s_period
from .workspace import Workspace

HISTORY_BARS = 250
REVEAL_BARS = 120

_ws: Workspace | None = None
_ws_lock = threading.Lock()


def workspace(project, load, contract_ids) -> Workspace:
    """Process-wide workspace; ``RESEARCH_UI_AESTHETIC_ROOT`` isolates test runs from the real records."""
    global _ws
    with _ws_lock:
        if _ws is None:
            override = os.environ.get("RESEARCH_UI_AESTHETIC_ROOT")
            roots = {"research_root": Path(override) / "research", "state_root": Path(override) / "state"} if override else {}
            _ws = Workspace(project, load, contract_ids, **roots)
        return _ws


def _public(item: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    done = current.get(item["id"])
    return {"id": item["id"], "contract_id": item["contract_id"], "timeframe": item["timeframe"],
            "time": item["time"], "direction": item["direction"], "s_period": s_period(item),
            "cross_period": item.get("cross_period", item.get("pair", [None])[0]),
            "label": done["label"] if done else None, "reason": done.get("reason") if done else None}


def _view_payload(ws: Workspace, day: str) -> dict[str, Any]:
    view = ws.view(day)
    current = ws.labels.current()
    items = [_public(i, current) for i in view["queue"]["items"]]
    payload = {k: view[k] for k in ("date", "batch", "total", "done", "can_extend", "no_more",
                                    "today_done", "today_total", "extend_size", "model_eval",
                                    "batch_model", "latest_model")}
    payload["reasons"] = list(REASONS)
    payload["items"] = items
    return payload


def _view_batch_payload(ws: Workspace, day: str, batch: int) -> dict[str, Any]:
    view = ws.view_batch(day, batch)
    current = ws.labels.current()
    items = [_public(i, current) for i in view["queue"]["items"]]
    payload = {k: view[k] for k in ("date", "batch", "total", "done", "can_extend", "no_more",
                                    "today_done", "today_total", "extend_size", "model_eval",
                                    "batch_model", "latest_model")}
    payload["reasons"] = list(REASONS)
    payload["items"] = items
    return payload


def _ma_config() -> dict[str, Any]:
    from data_adapter import MA_PERIODS, MA_COLORS, MA_WIDTHS
    return {"mas": [{"period": p, "color": color, "width": width}
                     for p, color, width in zip(MA_PERIODS, MA_COLORS, MA_WIDTHS)]}


def _interpretations(dataset: dict[str, Any], item: dict[str, Any]) -> list[dict[str, Any]]:
    from .combinations import interpretations_for_event
    return interpretations_for_event(dataset, item["time"], item["direction"])


def _capture_detail(ws: Workspace, capture_ref: str) -> dict[str, Any]:
    value = ws.get_capture(capture_ref)
    from .captures import _return_url
    value["return_url"] = _return_url(value.get("return_context", {}))
    return value


def _time_le(value: Any, cutoff: Any) -> bool:
    try:
        return float(value) <= float(cutoff)
    except (TypeError, ValueError):
        try:
            return str(value) <= str(cutoff)
        except Exception:
            return False


def handle_get(ws: Workspace, parts: list[str], q: dict[str, list[str]]) -> dict[str, Any]:
    day = q.get("date", [Date.today().isoformat()])[0]
    if parts == ["queue"]:
        batch_text = q.get("batch", [None])[0]
        return _view_payload(ws, day) if batch_text in (None, "") else _view_batch_payload(ws, day, int(batch_text))
    if len(parts) == 2 and parts[0] == "captures":
        return _capture_detail(ws, parts[1])
    if len(parts) == 2 and parts[0] == "item":
        batch_text = q.get("batch", [None])[0]
        if batch_text:
            _queue, item, frozen = ws.resolve_queue_source(day, int(batch_text), parts[1])
        else:
            queue, item = ws.find_item(day, parts[1])
            _queue, item, frozen = ws.resolve_queue_source(day, queue["batch"], parts[1])
        labeled = item["id"] in ws.labels.current()
        reveal = labeled and q.get("reveal", ["0"])[0] == "1"
        ds = frozen["dataset"]
        rows = ds["bars"]
        prep = prepare(rows)
        idx = next((i for i, t in enumerate(prep["time"]) if t == item["time"]), None)
        if idx is None:
            raise KeyError("decision bar not in current data")
        start = max(0, idx - HISTORY_BARS + 1)
        end = min(len(rows), idx + 1 + (REVEAL_BARS if reveal else 0))
        d = 1 if item["direction"] == "long" else -1
        slow = s_period(item)
        trend = [p for p in MA_LADDER if p > slow and idx >= 3 and prep["ma"][p][idx] is not None
                 and prep["ma"][p][idx - 3] is not None and d * (prep["ma"][p][idx] - prep["ma"][p][idx - 3]) > 0]
        bars = [{k: rows[i][k] for k in rows[i] if k in ("time", "open", "high", "low", "close", "is_complete", "gap_before", "quality_flags", "warmup_sufficient")} for i in range(start, end)]
        mas = {str(p): [{"time": prep["time"][i], "value": prep["ma"][p][i]} for i in range(start, end)
                        if prep["ma"][p][i] is not None] for p in MA_LADDER}
        for p in (25,):
            if any(row.get(f"ma{p}") is not None for row in rows):
                mas[str(p)] = [{"time": row["time"], "value": row[f"ma{p}"]} for row in rows[start:end]
                               if row.get(f"ma{p}") is not None]
        return {"item": _public(item, ws.labels.current()), "bars": bars, "ma": mas,
                "decision_time": item["time"], "trend_periods": trend, "revealed": reveal,
                "can_reveal": labeled, "source_ref": frozen["source_ref"],
                "snapshot_ref": frozen["snapshot_ref"], "provenance_status": frozen["provenance_status"],
                "ma_config": _ma_config(), "interpretations": _interpretations(ds, item)}
    raise KeyError("not found")


def handle_post(ws: Workspace, parts: list[str], body: dict[str, Any]) -> dict[str, Any]:
    if parts == ["captures"]:
        if set(body) - {"date", "batch", "candidate_id", "interpretation_id"}:
            raise ValueError("unsupported capture identity fields")
        day = body.get("date")
        batch = body.get("batch")
        candidate_id = body.get("candidate_id")
        if not isinstance(day, str) or type(batch) is not int or not isinstance(candidate_id, str):
            raise ValueError("date, batch, and candidate_id are required")
        result = ws.create_capture(body)
        context = result.get("return_context", {})
        from .captures import _return_url
        result["return_url"] = _return_url(context) if context else None
        return result
    if len(parts) == 3 and parts[0] == "captures" and parts[2] == "feedback":
        capture = ws.captures.get(parts[1])
        source = ws.captures.read_source(capture["source_ref"])
        return ws.captures.feedback(parts[1], body, source["dataset"])
    if parts == ["labels"]:
        day = body.get("date") or Date.today().isoformat()
        queue, item = ws.find_item(day, str(body.get("id")))
        event = ws.labels.add(item, body.get("label"), reason=body.get("reason"), note=body.get("note") or "",
                              queue_date=day, queue_source=item.get("queue_source"), queue_batch=queue["batch"])
        return {"saved": True, "event_id": event["event_id"], "status": ws.status(day)}
    if parts == ["undo"]:
        target = ws.labels.undo()
        return {"undone": target["candidate"]["id"] if target else None}
    if parts == ["queue", "next"]:
        day = str(body.get("date") or Date.today().isoformat())
        result = ws.extend(day)
        payload: dict[str, Any] = {"created": result["created"], "reason": result["reason"]}
        if result["reason"] not in ("not_today", "missing"):
            payload["queue"] = _view_payload(ws, day)
        return payload
    raise KeyError("not found")
