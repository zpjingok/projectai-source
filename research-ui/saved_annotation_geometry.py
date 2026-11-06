"""Build small frozen geometry payloads for saved chart annotations."""
from __future__ import annotations

import math
from typing import Any


BOX_FIELDS = (
    "context", "entry_ma", "entry_candles", "exit_ma", "exit_candles",
    "entry_region", "overall_range", "entry_stop_loss",
)


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _bar_time(row: dict[str, Any]) -> Any:
    value = row.get("time") if row.get("time") is not None else row.get("source_time")
    return value


def _canonical_timeframe(value: Any) -> str:
    raw = str(value or "").strip().lower()
    aliases = {"m1": "1m", "m3": "3m", "m5": "5m", "m10": "10m", "m15": "15m",
               "m30": "30m", "m60": "60m", "m120": "120m", "m240": "240m",
               "1h": "60m", "2h": "120m", "4h": "240m", "d1": "1d", "w1": "1w",
               "mo1": "1mo", "mn1": "1mo"}
    return aliases.get(raw, raw)


def _index_by_time(bars: list[dict[str, Any]]) -> dict[str, int]:
    result: dict[str, int] = {}
    for index, row in enumerate(bars):
        if isinstance(row, dict):
            value = _bar_time(row)
            if value is not None:
                result[str(value)] = index
    return result


def _geometry(sample: dict[str, Any]) -> dict[str, Any]:
    """Copy only fields needed to paint the saved sample on the live chart."""
    result: dict[str, Any] = {}
    if "purpose" in sample:
        result["purpose"] = sample["purpose"]
    if "main_judgment_time" in sample:
        result["main_judgment_time"] = sample["main_judgment_time"]
    if isinstance(sample.get('post_entry_evolution'), dict):
        result['post_entry_evolution'] = dict(sample['post_entry_evolution'])
    if isinstance(sample.get("exit_review"), dict):
        er = sample["exit_review"]
        result["exit_review"] = {
            "judgment_time": er.get("judgment_time"),
            "warning_type": er.get("warning_type"),
            "intent": er.get("intent"),
            "s_anchor": dict(er["s_anchor"]) if isinstance(er.get("s_anchor"), dict) else None,
            "looked_at": list(er["looked_at"]) if isinstance(er.get("looked_at"), list) else None,
        }
    for key in BOX_FIELDS:
        value = sample.get(key)
        if isinstance(value, dict):
            result[key] = dict(value)
    for key in ("add_position_points", "add_position_stop_losses", "process_stages", "stages"):
        value = sample.get(key)
        if isinstance(value, list):
            result[key] = [dict(item) for item in value if isinstance(item, dict)]
    segments = sample.get("ma_segments")
    if isinstance(segments, list):
        allowed = ("id", "period", "start_time", "end_time", "note", "color", "display_points", "semantic_role")
        result["ma_segments"] = [
            {**{key: segment[key] for key in allowed if key in segment},
             "semantic_role": segment.get("semantic_role", "unclassified")}
            for segment in segments if isinstance(segment, dict)
        ]
    ma_config = sample.get("ma_config")
    if isinstance(ma_config, list):
        configured = ma_config
    elif isinstance(ma_config, dict):
        configured = ma_config.get("mas", ma_config.get("periods", []))
    else:
        configured = []
    if isinstance(configured, list):
        result["ma_config"] = {
            "mas": [
                {key: item[key] for key in ("period", "color") if key in item}
                for item in configured if isinstance(item, dict)
            ]
        }
    for key in ("entry_time", "entry_price", "exit_time", "exit_price", "decision_time", "observation_time", "confirmation_time"):
        if key in sample:
            result[key] = sample[key]
    return result


def _collect_intervals(geometry: dict[str, Any], index: dict[str, int], bars: list[dict[str, Any]]) -> list[tuple[int, int]]:
    intervals: list[tuple[int, int]] = []

    def add(start: Any, end: Any | None = None) -> None:
        if start is None:
            return
        first = index.get(str(start))
        last = index.get(str(start if end is None else end))
        if first is None or last is None or first > last:
            raise ValueError("annotation anchor is unavailable in its frozen snapshot")
        intervals.append((first, last))

    for key in BOX_FIELDS:
        box = geometry.get(key)
        if isinstance(box, dict):
            add(box.get("start_time"), box.get("end_time"))
            if box.get("reference_time") is not None:
                add(box["reference_time"])
    for key in ("entry_time", "exit_time", "decision_time", "observation_time", "confirmation_time", "main_judgment_time"):
        add(geometry.get(key))
    exit_time = (geometry.get("exit_review") or {}).get("judgment_time")
    add(exit_time)
    if exit_time is not None:
        exit_bar = bars[index[str(exit_time)]]
        if exit_bar.get("is_complete") is not True or not _finite(exit_bar.get("close")):
            raise ValueError("exit judgment anchor must be a completed bar with a finite close")
    s_anchor_time = ((geometry.get("exit_review") or {}).get("s_anchor") or {}).get("time")
    add(s_anchor_time)
    if s_anchor_time is not None:
        anchor_bar = bars[index[str(s_anchor_time)]]
        if anchor_bar.get("is_complete") is not True or not _finite(anchor_bar.get("close")):
            raise ValueError("exit s_anchor must be a completed bar with a finite close")
    judgment_time = geometry.get("main_judgment_time")
    judgment_index = index.get(str(judgment_time)) if judgment_time not in (None, "") else None
    if judgment_time not in (None, "") and judgment_index is None:
        raise ValueError("main judgment anchor is unavailable in its frozen snapshot")
    if judgment_index is not None:
        judgment_bar = bars[judgment_index]
        if judgment_bar.get("is_complete") is not True or not _finite(judgment_bar.get("close")):
            raise ValueError("main judgment anchor must be a completed bar with a finite close")
    for point in geometry.get("add_position_points", []):
        add(point.get("time"))
    for line in geometry.get("add_position_stop_losses", []):
        add(line.get("start_time"), line.get("end_time"))
        add(line.get("reference_time"))
    for collection in ("process_stages", "stages"):
        for stage in geometry.get(collection, []):
            box = stage.get("box")
            if isinstance(box, dict):
                add(box.get("start_time"), box.get("end_time"))
    for segment in geometry.get("ma_segments", []):
        first = index.get(str(segment.get("start_time")))
        last = index.get(str(segment.get("end_time")))
        period = segment.get("period")
        if first is None or last is None or first > last or type(period) is not int or period < 1:
            raise ValueError("MA annotation anchor is invalid in its frozen snapshot")
        # displaySma skips invalid closes and continues its rolling close window.
        valid_closes = 0
        warmup = first
        while warmup > 0 and valid_closes < period - 1:
            warmup -= 1
            if _finite(bars[warmup].get("close")):
                valid_closes += 1
        if valid_closes < period - 1:
            raise ValueError("MA annotation has insufficient frozen warmup bars")
        # The saved drawing may intentionally extend beyond the main judgment point.
        # Keep the full frozen display points here; downstream research evidence still
        # uses pre_judgment_end_time from ma_annotations.py for causal evaluation.
        intervals.append((warmup, last))
    return _merge_intervals(intervals)


def _merge_intervals(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    merged: list[list[int]] = []
    for first, last in sorted(intervals):
        if merged and first <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], last)
        else:
            merged.append([first, last])
    return [(first, last) for first, last in merged]


def _dependency_bar(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "time": _bar_time(row),
        "open": row.get("open"),
        "high": row.get("high"),
        "low": row.get("low"),
        "close": row.get("close"),
        "is_complete": row.get("is_complete"),
        "gap_before": row.get("gap_before"),
    }


def build_saved_annotation_geometry(sample: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return geometry plus only the frozen bars needed to verify and draw it."""
    bars = snapshot.get("bars")
    if not isinstance(bars, list) or not bars or any(not isinstance(row, dict) for row in bars):
        raise ValueError("frozen snapshot bars are unavailable")
    if (snapshot.get("contract_id") != sample.get("contract_id")
            or _canonical_timeframe(snapshot.get("timeframe")) != _canonical_timeframe(sample.get("timeframe"))
            or snapshot.get("dataset_id") != sample.get("dataset_id")
            or snapshot.get("time_basis") != sample.get("time_basis")):
        raise ValueError("frozen snapshot identity does not match sample")
    geometry = _geometry(sample)
    intervals = _collect_intervals(geometry, _index_by_time(bars), bars)
    dependencies = []
    for first, last in intervals:
        dependencies.append({"start_time": _bar_time(bars[first]), "end_time": _bar_time(bars[last]),
                             "bars": [_dependency_bar(row) for row in bars[first:last + 1]]})
    return {
        "sample_id": sample.get("id"),
        "revision": sample.get("revision"),
        "updated_at": sample.get("updated_at"),
        "contract_id": sample.get("contract_id"),
        "timeframe": sample.get("timeframe"),
        "dataset_id": sample.get("dataset_id"),
        "time_basis": sample.get("time_basis"),
        "geometry": geometry,
        "dependencies": dependencies,
    }
