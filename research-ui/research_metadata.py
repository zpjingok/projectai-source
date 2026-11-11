"""Validation and audit helpers for user-authored research metadata."""
from __future__ import annotations

import math
import re
from typing import Any


RESEARCH_STATES = ("discussion", "meaning_confirmed", "candidate", "compatibility_checked", "reviewing")
OBSERVED_FIELDS = (
    "research_meta", "process_stages", "observation_time", "confirmation_time",
    "context", "entry_region", "entry_ma", "entry_candles", "exit_ma",
    "exit_candles", "entry_stop_loss", "entry_time", "exit_time", "direction",
    "category", "outcome", "note", "context_note", "title", "ma_config", "entry_price_mode",
    "research_object", "focus_ma_periods",
    "exit_price_mode",
    "add_position_points", "add_position_stop_losses",
    "ma_segments",
    "overall_range", "stages", "narrative", "relations", "evolution_direction", "evolution_direction_source",
)


def _positive_int_list(value: Any, field: str) -> None:
    if not isinstance(value, list) or any(isinstance(x, bool) or not isinstance(x, int) or x <= 0 for x in value):
        raise ValueError(f"invalid {field}")


def validate_research_meta(value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, dict):
        raise ValueError("invalid research_meta")
    if "family" in value and not isinstance(value["family"], str):
        raise ValueError("invalid research_meta.family")
    for key in ("event_id", "hypotheses"):
        if key in value and not isinstance(value[key], str):
            raise ValueError(f"invalid research_meta.{key}")
    if any(len(value[key]) > 500 for key in ("family", "event_id", "hypotheses") if key in value):
        raise ValueError("research_meta text is too long")
    if "groups" in value and (not isinstance(value["groups"], list) or any(not isinstance(x, str) for x in value["groups"])):
        raise ValueError("invalid research_meta.groups")
    if len(value.get("groups", [])) > 100 or any(len(x) > 200 for x in value.get("groups", [])):
        raise ValueError("research_meta.groups is too large")
    for key in ("main_ma", "aux_ma"):
        if key in value:
            _positive_int_list(value[key], f"research_meta.{key}")
    # Other studies' samples whose pens were copied into this one (行情演变「带入」, ZPJ 2026-11-10): full names
    # "STR-V2-xxxx/S-xxxx", so AI treats them as the same drawing and does not count it twice.
    if "linked_samples" in value:
        links = value["linked_samples"]
        if not isinstance(links, list) or len(links) > 100:
            raise ValueError("invalid research_meta.linked_samples")
        if any(not isinstance(x, str) or not re.fullmatch(r"STR-V2-\d{4}/S-\d{4,}", x) for x in links):
            raise ValueError("research_meta.linked_samples must be full sample names like STR-V2-0010/S-0123")
    # Written by evolution_sync.py: this sample was filed from one part of a 行情演变 case (ZPJ 2026-11-10).
    if "synced_from" in value:
        src = value["synced_from"]
        if (not isinstance(src, dict) or set(src) - {"sample", "part", "revision"}
                or not isinstance(src.get("sample"), str) or not re.fullmatch(r"STR-V2-\d{4}/S-\d{4,}", src["sample"])
                or not isinstance(src.get("part"), str) or not 0 < len(src["part"]) <= 200
                or type(src.get("revision")) is not int or src["revision"] < 1):
            raise ValueError("invalid research_meta.synced_from")


def validate_process_stages(value: Any) -> None:
    if value is None:
        return
    if not isinstance(value, list):
        raise ValueError("invalid process_stages")
    if len(value) > 100:
        raise ValueError("too many process_stages")
    ids = set()
    for stage in value:
        if not isinstance(stage, dict):
            raise ValueError("invalid process_stage")
        for key in ("id", "name"):
            if not isinstance(stage.get(key), str) or not stage[key].strip():
                raise ValueError(f"invalid process_stage.{key}")
            if len(stage[key]) > 200:
                raise ValueError(f"process_stage.{key} is too long")
        if stage["id"] in ids:
            raise ValueError("duplicate process_stage.id")
        ids.add(stage["id"])
        box = stage.get("box")
        if not isinstance(box, dict):
            raise ValueError("invalid process_stage.box")
        for key in ("start_time", "end_time"):
            if box.get(key) in (None, ""):
                raise ValueError(f"invalid process_stage.box.{key}")
        for key in ("low", "high"):
            try:
                if not math.isfinite(float(box[key])):
                    raise ValueError
            except (KeyError, TypeError, ValueError):
                raise ValueError(f"invalid process_stage.box.{key}") from None
        if float(box["low"]) > float(box["high"]):
            raise ValueError("invalid process_stage.box range")
        if "note" in stage and not isinstance(stage["note"], str):
            raise ValueError("invalid process_stage.note")
        if len(stage.get("note", "")) > 5000:
            raise ValueError("process_stage.note is too long")
        if "ma_periods" in stage:
            _positive_int_list(stage["ma_periods"], "process_stage.ma_periods")
            if len(stage["ma_periods"]) > 100:
                raise ValueError("too many process_stage.ma_periods")
        if "boundary_uncertain" in stage and not isinstance(stage["boundary_uncertain"], bool):
            raise ValueError("invalid process_stage.boundary_uncertain")


def validate_time_anchors(payload: dict[str, Any], by_time: dict[str, Any]) -> None:
    """Require optional annotation anchors to identify real completed bars."""
    anchors = []
    for key in ("observation_time", "confirmation_time"):
        value = payload.get(key)
        if value not in (None, ""):
            anchors.append((key, value))
    for i, stage in enumerate(payload.get("process_stages") or []):
        endpoints = []
        for endpoint in ("start_time", "end_time"):
            key = f"process_stages[{i}].box.{endpoint}"
            value = stage["box"][endpoint]
            anchors.append((key, value))
            found = by_time.get(str(value))
            if found:
                endpoints.append(found[0] if isinstance(found, tuple) else None)
        if len(endpoints) == 2 and endpoints[0] > endpoints[1]:
            raise ValueError(f"process_stages[{i}].box time range is invalid")
    for i, point in enumerate(payload.get("add_position_points") or []):
        anchors.append((f"add_position_points[{i}].time", point["time"]))
        anchors.append((f"add_position_points[{i}].reference_time", point["reference_time"]))
    for i, line in enumerate(payload.get("add_position_stop_losses") or []):
        endpoints = []
        for endpoint in ("start_time", "end_time"):
            key = f"add_position_stop_losses[{i}].{endpoint}"
            value = line[endpoint]
            anchors.append((key, value))
            found = by_time.get(str(value))
            if found:
                endpoints.append(found[0] if isinstance(found, tuple) else None)
        anchors.append((f"add_position_stop_losses[{i}].reference_time", line["reference_time"]))
        if len(endpoints) == 2 and endpoints[0] > endpoints[1]:
            raise ValueError(f"add_position_stop_losses[{i}] time range is invalid")
    for key, value in anchors:
        found = by_time.get(str(value))
        if not found:
            raise ValueError(f"{key} does not match a real bar")
        row = found[1] if isinstance(found, tuple) else found
        if row.get("is_complete") is not True:
            raise ValueError(f"{key} bar is incomplete")


def observed_changes(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    changes = []
    for key in OBSERVED_FIELDS:
        # Schema-v2 add-position arrays default to empty for old samples. A
        # first no-op PATCH must not manufacture a revision solely because an
        # older JSON omitted these newly optional fields.
        default = [] if key in ("add_position_points", "add_position_stop_losses", "ma_segments") else None
        before, after = old.get(key, default), new.get(key, default)
        if before != after:
            changes.append({"field": key, "old": before, "new": after})
    return changes


def validate_research_progress(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("invalid research_progress")
    status = value.get("status")
    if status not in RESEARCH_STATES:
        raise ValueError("invalid research_progress.status")
    note = value.get("note", "")
    artifacts = value.get("artifacts", [])
    if not isinstance(note, str) or not isinstance(artifacts, list):
        raise ValueError("invalid research_progress")
    clean_artifacts = []
    for item in artifacts:
        if not isinstance(item, dict) or not isinstance(item.get("label"), str) or not isinstance(item.get("path"), str):
            raise ValueError("invalid research_progress.artifact")
        clean_artifacts.append({"label": item["label"], "path": item["path"]})
    return {"status": status, "note": note, "artifacts": clean_artifacts}
