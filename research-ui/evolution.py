"""Schema and trusted-bar validation for narrative market-evolution samples."""
from __future__ import annotations

import math
from typing import Any


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


def _box(value: Any, name: str) -> None:
    if not isinstance(value, dict):
        raise ValueError(f"invalid {name}")
    for key in ("start_time", "end_time", "low", "high"):
        if key not in value:
            raise ValueError(f"missing {name}.{key}")
    if value["start_time"] in (None, "") or value["end_time"] in (None, ""):
        raise ValueError(f"invalid {name} time")
    if not _finite(value["low"]) or not _finite(value["high"]):
        raise ValueError(f"invalid {name} price")
    if float(value["low"]) > float(value["high"]):
        raise ValueError(f"invalid {name} range")


# ZPJ 2026-11-10: one case may hold several entry / exit K-line boxes (re-entries in the same move) and several
# pullback-end points (≈ the MAs turning together; each one = one STR-V2-0012 sample when synced).
EXTRA_BOX_KEYS = ("extra_entry_candles", "extra_exit_candles")
POINT_KEY = "pullback_end_points"
MAX_EXTRA = 50


def _id(value: Any, name: str, seen: set[str]) -> None:
    if not isinstance(value, str) or not value.strip() or len(value) > 200 or value in seen:
        raise ValueError(f"{name} ids must be non-empty and unique")
    seen.add(value)


def _validate_extras(sample: dict[str, Any]) -> None:
    seen: set[str] = set()
    for key in EXTRA_BOX_KEYS:
        items = sample.get(key, [])
        if not isinstance(items, list) or len(items) > MAX_EXTRA:
            raise ValueError(f"{key} must be a list of at most {MAX_EXTRA} boxes")
        for i, box in enumerate(items):
            _box(box, f"{key}[{i}]")
            _id(box.get("id"), key, seen)
            if not isinstance(box.get("note", ""), str):
                raise ValueError(f"{key}[{i}].note must be text")
    points = sample.get(POINT_KEY, [])
    if not isinstance(points, list) or len(points) > MAX_EXTRA:
        raise ValueError(f"{POINT_KEY} must be a list of at most {MAX_EXTRA} points")
    for i, point in enumerate(points):
        if not isinstance(point, dict) or point.get("time") in (None, ""):
            raise ValueError(f"invalid {POINT_KEY}[{i}]")
        _id(point.get("id"), POINT_KEY, seen)
        if not isinstance(point.get("note", ""), str) or len(point.get("note", "")) > 5000:
            raise ValueError(f"invalid {POINT_KEY}[{i}].note")
    for key in ("entry_candles", "exit_candles"):
        box = sample.get(key)
        if isinstance(box, dict) and box.get("id") is not None:
            _id(box["id"], key, seen)


def validate_evolution_structure(sample: dict[str, Any]) -> None:
    if sample.get("purpose") != "evolution" or sample.get("schema_version") != 3:
        raise ValueError("evolution samples require purpose=evolution and schema_version=3")
    required = ("contract_id", "timeframe", "dataset_id", "ma_config", "title", "narrative", "overall_range", "stages", "relations")
    missing = [key for key in required if key not in sample]
    if missing:
        raise ValueError("missing evolution sample fields: " + ", ".join(missing))
    if not isinstance(sample.get("title"), str) or not sample["title"].strip():
        raise ValueError("evolution case title is required")
    if not isinstance(sample.get("narrative"), str):
        raise ValueError("evolution narrative must be text")
    if not sample.get("contract_id") or not sample.get("timeframe") or not sample.get("dataset_id"):
        raise ValueError("contract_id, timeframe, and dataset_id are required")
    if any(k in sample for k in ("direction", "category", "entry_time", "exit_time", "entry_price_mode", "exit_price_mode", "entry_price", "exit_price", "entry_feature_cutoff", "exit_feature_cutoff")):
        raise ValueError("evolution samples cannot contain trade direction, category, or entry/exit fields")
    stages = sample.get("stages")
    if not isinstance(stages, list):
        raise ValueError("evolution stages must be a list")
    from ma_annotations import validate_ma_segments
    segments = sample.get("ma_segments", [])
    validate_ma_segments(segments, purpose="evolution", research_object=None)
    for key in ("entry_candles", "exit_candles"):
        if sample.get(key) is not None:
            _box(sample[key], key)
    _validate_extras(sample)
    for key, primary in (("extra_entry_candles", "entry_candles"), ("extra_exit_candles", "exit_candles")):
        if sample.get(key) and sample.get(primary) is None:
            raise ValueError(f"{key} requires {primary}")
    if sample.get("evolution_direction") not in (None, "long", "short"):
        raise ValueError("invalid evolution_direction")
    if sample.get("evolution_direction_source") not in (None, "manual", "auto_trend_ma", "auto_entry_candles", "auto_exit_candles"):
        raise ValueError("invalid evolution_direction_source")
    has_new = bool(segments or sample.get("entry_candles") is not None or sample.get("exit_candles") is not None
                   or sample.get(POINT_KEY))
    if sample.get("overall_range") is None:
        if stages or not has_new:
            raise ValueError("evolution requires overall_range and stages or new annotations")
    else:
        _box(sample["overall_range"], "overall_range")
        if not stages:
            raise ValueError("evolution requires at least one stage with overall_range")
    stage_ids: set[str] = set()
    overall = sample["overall_range"]
    for i, stage in enumerate(stages):
        if not isinstance(stage, dict):
            raise ValueError(f"invalid stages[{i}]")
        sid, name = stage.get("id"), stage.get("name")
        if not isinstance(sid, str) or not sid.strip() or sid in stage_ids:
            raise ValueError("stage ids must be non-empty and unique")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"stages[{i}].name is required")
        stage_ids.add(sid)
        _box(stage.get("box"), f"stages[{i}].box")
        box = stage["box"]
        if float(box["low"]) < float(overall["low"]) or float(box["high"]) > float(overall["high"]):
            raise ValueError(f"stage {sid} price range must stay within overall_range")
        if not isinstance(stage.get("note", ""), str):
            raise ValueError(f"stages[{i}].note must be text")
    relations = sample.get("relations")
    if not isinstance(relations, list):
        raise ValueError("evolution relations must be a list")
    relation_ids: set[str] = set()
    for i, relation in enumerate(relations):
        if not isinstance(relation, dict):
            raise ValueError(f"invalid relations[{i}]")
        rid, source, target = relation.get("id"), relation.get("from_stage_id"), relation.get("to_stage_id")
        if not isinstance(rid, str) or not rid.strip() or rid in relation_ids:
            raise ValueError("relation ids must be non-empty and unique")
        relation_ids.add(rid)
        if source not in stage_ids or target not in stage_ids or source == target:
            raise ValueError("relations must connect two different existing stage ids")
        if not isinstance(relation.get("note"), str) or not relation["note"].strip():
            raise ValueError("relation note is required")


def validate_evolution_bars(sample: dict[str, Any], bars: list[dict[str, Any]]) -> None:
    """Require every annotation boundary to resolve to a completed source bar."""
    by_time: dict[str, tuple[int, dict[str, Any]]] = {}
    for index, row in enumerate(bars):
        for key in ("time", "source_time"):
            if row.get(key) is not None:
                by_time[str(row[key])] = (index, row)

    overall = sample["overall_range"]
    endpoints: dict[str, tuple[int, dict[str, Any]]] = {}
    def check_box(box: dict[str, Any], name: str) -> tuple[int, int]:
        found = []
        for key in ("start_time", "end_time"):
            entry = by_time.get(str(box[key]))
            if entry is None:
                raise ValueError(f"{name}.{key} does not match a real bar")
            if entry[1].get("is_complete") is not True:
                raise ValueError(f"{name}.{key} bar is incomplete")
            found.append(entry)
            endpoints[str(box[key])] = entry
        if found[0][0] > found[1][0]:
            raise ValueError(f"invalid {name} time range")
        return found[0][0], found[1][0]

    if overall is not None:
        overall_indexes = check_box(overall, "overall_range")
        for index in range(overall_indexes[0], overall_indexes[1] + 1):
            if bars[index].get("is_complete") is not True:
                raise ValueError("overall_range contains an incomplete bar")
        for stage in sample["stages"]:
            span = check_box(stage["box"], f"stage {stage['id']}.box")
            if span[0] < overall_indexes[0] or span[1] > overall_indexes[1]:
                raise ValueError(f"stage {stage['id']} time range must stay within overall_range")


def enrich_evolution_annotations(sample: dict[str, Any], bars: list[dict[str, Any]]) -> None:
    """Rebuild optional geometry from trusted frozen OHLC and MA values."""
    from ma_annotations import enrich_ma_segments
    from quality import valid_row
    if "ma_segments" in sample:
        sample["ma_segments"] = enrich_ma_segments(sample["ma_segments"], bars, purpose="evolution", research_object=None)
    by_time = {str(row[key]): i for i, row in enumerate(bars) if isinstance(row, dict)
               for key in ("time", "source_time") if row.get(key) is not None}
    def remeasure(box: dict[str, Any], key: str) -> dict[str, Any]:
        _box(box, key)
        start, end = by_time.get(str(box["start_time"])), by_time.get(str(box["end_time"]))
        if start is None or end is None or start > end:
            raise ValueError(f"{key} endpoints must match ordered real bars")
        selected = bars[start:end + 1]
        if any(row.get("is_complete") is not True or not valid_row(row, research_context=True) for row in selected):
            raise ValueError(f"{key} contains an incomplete or invalid bar")
        return {**box, "start_time": bars[start].get("time", bars[start].get("source_time")),
                "end_time": bars[end].get("time", bars[end].get("source_time")),
                "low": min(row["low"] for row in selected), "high": max(row["high"] for row in selected)}
    for key in ("entry_candles", "exit_candles"):
        box = sample.get(key)
        if box is None:
            continue
        sample[key] = remeasure(box, key)
    for key in EXTRA_BOX_KEYS:
        if key in sample:
            sample[key] = [remeasure(box, f"{key}[{i}]") for i, box in enumerate(sample[key] or [])]
    if POINT_KEY in sample:
        points = []
        for i, point in enumerate(sample[POINT_KEY] or []):
            at = by_time.get(str(point.get("time")))
            if at is None or bars[at].get("is_complete") is not True:
                raise ValueError(f"{POINT_KEY}[{i}] must be a completed bar")
            points.append({"id": point["id"], "time": bars[at].get("time", bars[at].get("source_time")),
                           "note": str(point.get("note", ""))})
        sample[POINT_KEY] = sorted(points, key=lambda p: by_time[str(p["time"])])
