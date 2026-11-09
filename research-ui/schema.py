"""Schema and time ordering helpers for research samples.

The module deliberately contains no market-data loading.  Structural checks are
safe to use from the durable store; checks that a timestamp is a real completed
bar belong to the HTTP boundary where the trusted/frozen bars are available.
"""
from __future__ import annotations

import math
from typing import Any
from research_metadata import validate_process_stages, validate_research_meta

BOXES = ("entry_ma", "entry_candles", "exit_ma", "exit_candles")
LINES = ("entry_stop_loss",)
MODES = ("open", "close")
LINE_PRICE_SOURCES = ("manual", "open", "high", "low", "close")
OUTCOMES = ("success", "failure", "pending")
RESEARCH_OBJECTS = ("ma", "candles")
FOCUS_MA_PERIODS = (3, 5, 10, 20, 25, 35, 50, 60, 120, 168, 300, 600)


def validate_strategy_research(purpose: Any, research_object: Any, focus_ma_periods: Any) -> tuple[str | None, list[int]]:
    if purpose not in ("entry", "exit", "evolution"):
        raise ValueError("purpose must be entry, exit, or evolution")
    if purpose == "evolution":
        if research_object not in (None, ""):
            raise ValueError("evolution research_object must be null")
        if focus_ma_periods not in (None, []):
            raise ValueError("evolution focus_ma_periods must be empty")
        return None, []
    if research_object not in RESEARCH_OBJECTS:
        raise ValueError("research_object must be ma or candles")
    if focus_ma_periods is None:
        focus_ma_periods = []
    if not isinstance(focus_ma_periods, list):
        raise ValueError("focus_ma_periods must be an array")
    if any(type(x) is not int or x not in FOCUS_MA_PERIODS for x in focus_ma_periods):
        raise ValueError("focus_ma_periods contains an unsupported period")
    if len(set(focus_ma_periods)) != len(focus_ma_periods):
        raise ValueError("focus_ma_periods must not contain duplicates")
    return research_object, sorted(focus_ma_periods)


def normalize_sample(payload: dict[str, Any], *, legacy_default: bool = False) -> dict[str, Any]:
    """Return a copy using the v2 field names without reviving explicit nulls."""
    p = dict(payload)
    if p.get("purpose") == "evolution":
        # Narrative samples use their own schema; do not inject legacy trade
        # points or pricing modes into this distinct sample type.
        return p
    # A legacy client sends decision_time.  A deliberately sent entry_time=null
    # wins over that compatibility alias.
    if "entry_time" not in p and "decision_time" in p:
        p["entry_time"] = p["decision_time"]
    if "decision_time" in p and "entry_time" in p and p["decision_time"] != p["entry_time"]:
        # Keep the old field as an audit-compatible alias, but canonical data is
        # entry_time.  This is useful when a PATCH came from an old UI.
        p["decision_time"] = p["entry_time"]
    p.setdefault("entry_time", None)
    p.setdefault("exit_time", None)
    p.setdefault("entry_price_mode", "close")
    p.setdefault("exit_price_mode", "close")
    p.setdefault("schema_version", 2)
    # These annotations were added within schema v2. Older samples read as
    # empty arrays, while evolution schema v3 remains an independent contract.
    p.setdefault("add_position_points", [])
    p.setdefault("add_position_stop_losses", [])
    # MA-attention segments were added within schema v2. Older samples read as
    # an empty list without manufacturing a revision on a no-op PATCH.
    p.setdefault("ma_segments", [])
    p.setdefault("main_judgment_time", None)
    # Older samples stored only the horizontal line geometry.  Preserve them
    # as explicit manual lines; never infer a candle source retrospectively.
    line = p.get("entry_stop_loss")
    if isinstance(line, dict) and "price_source" not in line:
        line = dict(line)
        line["price_source"] = "manual"
        p["entry_stop_loss"] = line
    if legacy_default:
        p.setdefault("purpose", "entry")
    return p


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def validate_box(value: Any, name: str, *, required: bool = False) -> None:
    if value is None and not required:
        return
    if not isinstance(value, dict):
        raise ValueError(f"invalid {name}")
    for key in ("start_time", "end_time", "low", "high"):
        if key not in value:
            raise ValueError(f"missing {name}.{key}")
    if value["start_time"] is None or value["end_time"] is None:
        raise ValueError(f"invalid {name} time")
    if not _finite(value["low"]) or not _finite(value["high"]):
        raise ValueError(f"invalid {name} price")
    try:
        bad_time = value["start_time"] > value["end_time"]
    except TypeError:
        bad_time = False  # the data boundary checks canonical bar identity
    if bad_time or float(value["low"]) > float(value["high"]):
        raise ValueError(f"invalid {name} range")


def validate_line(value: Any, name: str, *, required: bool = False) -> None:
    """Validate an optional horizontal annotation line.

    A line is anchored to two real bars by the HTTP data boundary and carries
    one price.  Keeping the shape explicit makes old samples (which omit the
    field) and future line types forward compatible.
    """
    if value is None and not required:
        return
    if not isinstance(value, dict):
        raise ValueError(f"invalid {name}")
    for key in ("start_time", "end_time", "price"):
        if key not in value:
            raise ValueError(f"missing {name}.{key}")
    if value["start_time"] is None or value["end_time"] is None or not _finite(value["price"]):
        raise ValueError(f"invalid {name}")
    source = value.get("price_source", "manual")
    if source not in LINE_PRICE_SOURCES:
        raise ValueError(f"invalid {name}.price_source")
    if source in ("open", "high", "low", "close") and value.get("reference_time") in (None, ""):
        raise ValueError(f"missing {name}.reference_time")
    try:
        if value["start_time"] > value["end_time"]:
            raise ValueError(f"invalid {name} range")
    except TypeError:
        # The data boundary checks canonical bar identity and ordering.
        pass


def validate_structure(payload: dict[str, Any]) -> None:
    from post_entry_evolution import is_observation, validate_observation, ROLES
    validate_observation(payload)
    if not is_observation(payload) and any(s.get('semantic_role') in ROLES for s in payload.get('ma_segments', []) if isinstance(s, dict)):
        raise ValueError('post-entry roles require post_entry_evolution')
    from exit_review import validate_exit_review
    validate_exit_review(payload.get("exit_review"), payload.get("purpose", "entry"), payload.get("research_object", "ma"))
    validate_research_meta(payload.get("research_meta"))
    validate_process_stages(payload.get("process_stages"))
    for key in ("observation_time", "confirmation_time"):
        if payload.get(key) == "":
            raise ValueError(f"invalid {key}")
    if payload.get("main_judgment_time") == "":
        raise ValueError("invalid main_judgment_time")
    if payload.get("main_judgment_time") not in (None, "") and (
            payload.get("purpose", "entry") != "entry" or payload.get("research_object", "ma") != "ma"):
        raise ValueError("main_judgment_time is only available for entry MA research")
    from ma_annotations import validate_ma_segments
    validate_ma_segments(payload.get("ma_segments", []), purpose=payload.get("purpose", "entry"),
                         research_object=payload.get("research_object", "ma"))
    if payload.get("purpose") == "evolution":
        if payload.get("add_position_points") or payload.get("add_position_stop_losses"):
            raise ValueError("evolution samples cannot contain add-position annotations")
        from evolution import validate_evolution_structure
        validate_evolution_structure(payload)
        return
    if payload.get("schema_version", 2) != 2:
        raise ValueError("unsupported sample schema_version")
    if payload.get("outcome") not in (None, *OUTCOMES):
        raise ValueError("invalid outcome")
    if "focus_ma_periods" in payload:
        obj, focus = validate_strategy_research(payload.get("purpose", "entry"), payload.get("research_object"), payload["focus_ma_periods"])
        if payload.get("research_object") != obj or payload["focus_ma_periods"] != focus:
            raise ValueError("invalid sample research metadata")
    required = ("contract_id", "timeframe", "dataset_id", "direction", "category", "ma_config")
    missing = [key for key in required if key not in payload]
    if missing:
        raise ValueError("missing sample fields: " + ", ".join(missing))
    if payload["direction"] not in (("long", "short", "unknown") if is_observation(payload) else ("long", "short")):
        raise ValueError("invalid direction")
    if payload["category"] not in ("positive", "failed", "excluded", "pending"):
        raise ValueError("invalid category")
    if payload.get("entry_price_mode", "close") not in MODES:
        raise ValueError("invalid entry_price_mode")
    if payload.get("exit_price_mode", "close") not in MODES:
        raise ValueError("invalid exit_price_mode")
    if not payload.get("dataset_id"):
        raise ValueError("dataset_id is required")

    validate_box(payload.get("context"), "context")
    validate_box(payload.get("entry_region"), "entry_region")
    validate_add_position_annotations(payload)
    any_research = any(payload.get(key) is not None for key in BOXES + LINES)
    if not any_research and payload.get("entry_region") is None and payload.get("entry_time") is None and payload.get("exit_time") is None and not payload.get("process_stages") and not payload.get("add_position_points") and not payload.get("add_position_stop_losses") and not payload.get("ma_segments") and payload.get("main_judgment_time") is None and (payload.get("exit_review") or {}).get("judgment_time") is None:
        raise ValueError("at least one research frame, process stage, stop-loss line, entry_region, point, main judgment, or MA-attention segment is required")
    for key in BOXES:
        validate_box(payload.get(key), key)
    for key in LINES:
        validate_line(payload.get(key), key)
    for key in ("entry_time", "exit_time"):
        value = payload.get(key)
        if value is not None and value == "":
            raise ValueError(f"invalid {key}")


def validate_add_position_annotations(payload: dict[str, Any]) -> None:
    """Validate v2 add-position marker structure, independent of bar data."""
    points = payload.get("add_position_points", [])
    stops = payload.get("add_position_stop_losses", [])
    if not isinstance(points, list) or len(points) > 100:
        raise ValueError("add_position_points must contain at most 100 items")
    if not isinstance(stops, list) or len(stops) > 100:
        raise ValueError("add_position_stop_losses must contain at most 100 items")
    seen: set[str] = set()
    for i, point in enumerate(points):
        if not isinstance(point, dict):
            raise ValueError(f"invalid add_position_points[{i}]")
        ident = point.get("id")
        if not isinstance(ident, str) or not ident.strip() or len(ident) > 200 or ident in seen:
            raise ValueError("add-position annotation ids must be non-empty and unique")
        seen.add(ident)
        if point.get("time") in (None, "") or point.get("reference_time") in (None, ""):
            raise ValueError(f"invalid add_position_points[{i}] time anchor")
        if not _finite(point.get("price")):
            raise ValueError(f"invalid add_position_points[{i}] price")
        source = point.get("price_source")
        if source not in ("open", "high", "low", "close"):
            raise ValueError(f"invalid add_position_points[{i}] price_source")
        if not isinstance(point.get("note", ""), str) or len(point.get("note", "")) > 5000:
            raise ValueError(f"invalid add_position_points[{i}] note")
        if point.get("annotation_role") not in (None, "supplemental_entry"):
            raise ValueError(f"invalid add_position_points[{i}].annotation_role")
    points_by_id = {point["id"]: point for point in points}
    linked_point_ids: set[str] = set()
    for i, line in enumerate(stops):
        if not isinstance(line, dict):
            raise ValueError(f"invalid add_position_stop_losses[{i}]")
        ident = line.get("id")
        if not isinstance(ident, str) or not ident.strip() or len(ident) > 200 or ident in seen:
            raise ValueError("add-position annotation ids must be non-empty and unique")
        seen.add(ident)
        if line.get("reference_time") in (None, ""):
            raise ValueError(f"missing add_position_stop_losses[{i}].reference_time")
        if not isinstance(line.get("note", ""), str) or len(line.get("note", "")) > 5000:
            raise ValueError(f"invalid add_position_stop_losses[{i}] note")
        if line.get("source") not in (None, "auto", "manual"):
            raise ValueError(f"invalid add_position_stop_losses[{i}].source")
        point_id = line.get("point_id")
        source = line.get("source")
        if (point_id is None) != (source is None):
            raise ValueError(f"add_position_stop_losses[{i}] source and point_id must appear together")
        if point_id is not None and point_id not in points_by_id:
            raise ValueError(f"invalid add_position_stop_losses[{i}].point_id")
        if point_id is not None:
            point = points_by_id[point_id]
            if point.get("annotation_role") != "supplemental_entry":
                raise ValueError(f"add_position_stop_losses[{i}] may only link to a supplemental entry point")
            if point_id in linked_point_ids:
                raise ValueError("each supplemental entry point may have at most one linked stop reference")
            linked_point_ids.add(point_id)
            if str(line.get("reference_time")) != str(point.get("time")):
                raise ValueError(f"add_position_stop_losses[{i}].reference_time must match linked point")
        validate_line(line, f"add_position_stop_losses[{i}]")


def bar_key(index: int, mode: str) -> tuple[int, int]:
    return (int(index), 0 if mode == "open" else 1)
