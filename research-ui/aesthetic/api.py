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
                                    "today_done", "today_total", "extend_size", "model_eval")}
    payload["reasons"] = list(REASONS)
    payload["items"] = items
    return payload


def handle_get(ws: Workspace, parts: list[str], q: dict[str, list[str]]) -> dict[str, Any]:
    day = q.get("date", [Date.today().isoformat()])[0]
    if parts == ["queue"]:
        return _view_payload(ws, day)
    if len(parts) == 2 and parts[0] == "item":
        _queue, item = ws.find_item(day, parts[1])
        labeled = item["id"] in ws.labels.current()
        reveal = labeled and q.get("reveal", ["0"])[0] == "1"
        ds = ws.load(item["contract_id"], item["timeframe"])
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
        bars = [{k: rows[i][k] for k in ("time", "open", "high", "low", "close")} for i in range(start, end)]
        mas = {str(p): [{"time": prep["time"][i], "value": prep["ma"][p][i]} for i in range(start, end)
                        if prep["ma"][p][i] is not None] for p in MA_LADDER}
        return {"item": _public(item, ws.labels.current()), "bars": bars, "ma": mas,
                "decision_time": item["time"], "trend_periods": trend, "revealed": reveal,
                "can_reveal": labeled}
    raise KeyError("not found")


def handle_post(ws: Workspace, parts: list[str], body: dict[str, Any]) -> dict[str, Any]:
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
