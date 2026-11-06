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
    if sample.get("evolution_direction") not in (None, "long", "short"):
        raise ValueError("invalid evolution_direction")
    if sample.get("evolution_direction_source") not in (None, "manual", "auto_trend_ma", "auto_entry_candles", "auto_exit_candles"):
        raise ValueError("invalid evolution_direction_source")
    has_new = bool(segments or sample.get("entry_candles") is not None or sample.get("exit_candles") is not None)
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
    for key in ("entry_candles", "exit_candles"):
        box = sample.get(key)
        if box is None:
            continue
        _box(box, key)
        start, end = by_time.get(str(box["start_time"])), by_time.get(str(box["end_time"]))
        if start is None or end is None or start > end:
            raise ValueError(f"{key} endpoints must match ordered real bars")
        selected = bars[start:end + 1]
        if any(row.get("is_complete") is not True or not valid_row(row, research_context=True) for row in selected):
            raise ValueError(f"{key} contains an incomplete or invalid bar")
        sample[key] = {**box, "start_time": bars[start].get("time", bars[start].get("source_time")),
                       "end_time": bars[end].get("time", bars[end].get("source_time")),
                       "low": min(row["low"] for row in selected), "high": max(row["high"] for row in selected)}
