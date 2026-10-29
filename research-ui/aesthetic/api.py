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
from . import dynamic_roles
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
            _ws = Workspace(project, load, contract_ids, source_provider=True, **roots)
        return _ws


def _public(item: dict[str, Any], current: dict[str, Any]) -> dict[str, Any]:
    done = current.get(item["id"])
    return {"id": item["id"], "contract_id": item["contract_id"], "timeframe": item["timeframe"],
            "time": item["time"], "direction": item["direction"], "s_period": s_period(item),
            "cross_period": item.get("cross_period", item.get("pair", [None])[0]),
            "label": done["label"] if done else None, "reason": done.get("reason") if done else None,
            "roles": item.get("roles"), "k_match": item.get("k_match"),
            "k_similarity": item.get("k_similarity"), "k_match_reason": item.get("k_match_reason"),
            "k_direction": item.get("k_direction"), "support_similarity": item.get("support_similarity", 0.0),
            "k_template_version": item.get("k_template_version"),
            "k_provenance": item.get("k_provenance")}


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
        bars = [{k: rows[i][k] for k in rows[i] if k in ("time", "open", "high", "low", "close", "is_complete", "gap_before", "quality_flags", "warmup_sufficient")} for i in range(start, end)]
        mas = {str(p): [{"time": prep["time"][i], "value": prep["ma"][p][i]} for i in range(start, end)
                        if prep["ma"][p][i] is not None] for p in MA_LADDER}
        enriched = ws._enrich_candidate(item, frozen["dataset"])
        frozen_enriched = enriched
        # Persisted queue K fields stay frozen. Add a separately versioned
        # current diagnostic when its direction result is absent or stale.
        from . import k_evidence
        current_bundle = k_evidence.templates_for(ws.project)
        if (not enriched.get("k_direction") or
                enriched.get("k_template_version") != current_bundle.get("version")):
            enriched = k_evidence.enrich_candidate(item, frozen["dataset"], current_bundle)
            enriched["k_provenance"] = {"template_version": current_bundle.get("version"),
                                        "source": "current_diagnostic"}
        derived = dynamic_roles.roles_for(enriched, rows[:idx + 1])
        k_payload = dynamic_roles.k_payload(enriched)
        frozen_k_payload = dynamic_roles.k_payload(frozen_enriched)
        current_direction = k_payload.get("k_direction") or {}
        current_diagnostic = {"k_direction": current_direction or None,
                              "k_match": k_payload.get("k_match"),
                              "k_similarity": k_payload.get("k_similarity"),
                              "k_match_reason": k_payload.get("k_match_reason"),
                              "k_status": k_payload.get("k_status"),
                              "k_bars": k_payload.get("k_bars"),
                              "k_template_id": k_payload.get("k_template_id"),
                              "template_version": current_direction.get("template_version"),
                              "k_provenance": k_payload.get("k_provenance"),
                              "support_similarity": k_payload.get("support_similarity", 0.0),
                              "provenance": "current" if (enriched.get("k_provenance") or {}).get("source") == "current_diagnostic" else "frozen_queue_current_version",
                              "frozen_template_version": item.get("k_template_version"),
                              "differs_from_frozen": bool(item.get("k_template_version") and
                                  item.get("k_template_version") != current_direction.get("template_version"))}
        current = ws.labels.current().get(item["id"])
        review_annotations = ((current or {}).get("candidate", {}).get("training_override", {}).get("annotations")) if current else None
        machine_annotations = {**derived["machine_annotations"], **frozen_k_payload,
                               "k_direction": k_payload.get("k_direction")}
        interpretation = {"id": dynamic_roles.INTERPRETATION_ID,
                          "interpretation_id": dynamic_roles.INTERPRETATION_ID,
                          "annotations": machine_annotations,
                          "ma_points": derived["machine_ma_points"], "roles": derived["roles"],
                          **frozen_k_payload, "k_direction": k_payload.get("k_direction"),
                          "display_ma_config": dynamic_roles.standard_display_ma_config()}
        result_item = {**_public(item, ws.labels.current()), **derived,
                       "machine_annotations": machine_annotations,
                       "k_provenance": frozen_enriched.get("k_provenance", item.get("k_provenance")),
                       "current_diagnostic": current_diagnostic,
                       "review_annotations": review_annotations}
        return {**derived, "machine_annotations": machine_annotations,
                "k_match": frozen_k_payload.get("k_match"), "k_similarity": frozen_k_payload.get("k_similarity"),
                "k_match_reason": frozen_k_payload.get("k_match_reason"),
                "k_template_version": frozen_k_payload.get("k_template_version"),
                "k_direction": k_payload.get("k_direction"),
                "current_diagnostic": current_diagnostic,
                "review_annotations": review_annotations,
                "item": result_item, "bars": bars, "ma": mas,
                "decision_time": item["time"], "trend_periods": derived["roles"]["trend_periods"], "revealed": reveal,
                "can_reveal": labeled, "source_ref": frozen["source_ref"],
                "snapshot_ref": frozen["snapshot_ref"], "provenance_status": frozen["provenance_status"],
                "ma_config": dynamic_roles.standard_display_ma_config(),
                "display_ma_config": dynamic_roles.standard_display_ma_config(),
                "interpretations": [interpretation]}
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
        return ws.save_capture_feedback(parts[1], body)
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
