"""Outcome-blind K-bar shape templates from frozen user annotations."""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from frozen_datasets import read_dataset_file
from quality import gap_before_row, valid_row


def normalized_candle(row: dict[str, Any], direction: str, atr: float | None = None) -> list[float]:
    """Return mirror-normalized body, upper/lower wick, close location, range/ATR."""
    o, h, low, c = (float(row[k]) for k in ("open", "high", "low", "close"))
    span = max(h - low, 1e-12)
    d = 1.0 if direction == "long" else -1.0
    body = d * (c - o) / span
    if direction == "long":
        upper, lower = (h - max(o, c)) / span, (min(o, c) - low) / span
    else:
        # Reflecting price swaps the physical upper/lower sides.
        upper, lower = (min(o, c) - low) / span, (h - max(o, c)) / span
    close_location = d * (2.0 * (c - low) / span - 1.0)
    volatility = span / atr if atr is not None and atr > 0 else 0.0
    return [body, upper, lower, close_location, volatility]


def _at_time(rows: list[dict[str, Any]], value: Any) -> int | None:
    for i, row in enumerate(rows):
        if row.get("time") == value:
            return i
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return next((i for i, row in enumerate(rows) if row.get("time") is not None and float(row["time"]) == numeric), None)


def template_from_sample(sample: dict[str, Any], dataset: dict[str, Any]) -> dict[str, Any] | None:
    """Build a K-template from entry_candles and source bars; outcome is ignored."""
    box = sample.get("entry_candles")
    if not isinstance(box, dict) or sample.get("direction") not in ("long", "short"):
        return None
    rows = dataset.get("bars") or []
    start = _at_time(rows, box.get("start_time")); end = _at_time(rows, box.get("end_time"))
    decision = _at_time(rows, sample.get("entry_time", sample.get("decision_time")))
    if start is None or end is None or start > end:
        return None
    if decision is None or end > decision:
        return None
    # The annotated K window is frozen before or at the decision cutoff.
    selected = rows[start:end + 1]
    if any(not valid_row(row, research_context=True) for row in selected):
        return None
    if any(gap_before_row(row) is True for row in selected[1:]):
        return None
    mean_range = sum(float(r["high"]) - float(r["low"]) for r in selected) / len(selected)
    base = [normalized_candle(row, sample["direction"]) for row in selected]
    for vector, row in zip(base, selected):
        vector[4] = (float(row["high"]) - float(row["low"])) / max(mean_range, 1e-12)
    vector = []
    direction = 1 if sample["direction"] == "long" else -1
    for i, row in enumerate(selected):
        previous = selected[i - 1] if i else row
        relative_close = direction * (float(row["close"]) - float(previous["close"])) / max(mean_range, 1e-12)
        cumulative = direction * (float(row["close"]) - float(selected[0]["close"])) / max(mean_range, 1e-12)
        vector.append([*base[i], relative_close, cumulative])
    if not vector:
        return None
    return {"template_id": f"{sample.get('strategy_id','STR-V2-0010')}:{sample.get('id')}:{sample.get('revision',0)}",
            "source_event_id": f"{sample.get('contract_id')}:{sample.get('timeframe')}:{box.get('start_time')}:{box.get('end_time')}",
            "contract_id": sample.get("contract_id"), "timeframe": sample.get("timeframe"),
            "direction": sample["direction"], "start_time": box["start_time"],
            "end_time": box["end_time"], "decision_time": sample.get("entry_time", sample.get("decision_time")),
            "k": len(vector), "vector": vector,
            "feature_names": ["directional_body_fraction", "directional_upper_wick_fraction",
                              "directional_lower_wick_fraction", "directional_close_location", "range_over_group_mean",
                              "relative_close_change_over_group_range", "cumulative_directional_change_over_group_range"],
            "source": {"kind": "entry_candles", "sample_id": sample.get("id"),
                       "revision": sample.get("revision"), "dataset_id": dataset.get("dataset_id")}}


def load_frozen_templates(project: Path, *, max_templates: int = 500) -> dict[str, Any]:
    """Read current K-好K samples and their frozen dataset snapshots, without outcomes."""
    project = Path(project)
    folder = project / "strategy-research-v2" / "STR-V2-0010_入场研究_K-好K"
    index = folder / "系统记录" / "samples" / "current-index.json"
    if not index.is_file():
        return {"schema": "aesthetic-k-templates/v1", "templates": [], "skipped": ["current-index-missing"]}
    entries = json.loads(index.read_text(encoding="utf-8")).get("samples", [])
    templates, skipped = [], []
    for entry in entries[:max_templates]:
        try:
            sample = json.loads((folder / entry["sample_path"]).read_text(encoding="utf-8"))
            if sample.get("deleted") or sample.get("deleted_at"):
                skipped.append({"sample_id": sample.get("id"), "reason": "deleted"}); continue
            rel = Path(sample.get("snapshot_path") or "")
            path = project / rel
            if not path.is_file():
                skipped.append({"sample_id": sample.get("id"), "reason": "snapshot_missing"}); continue
            dataset = read_dataset_file(project, path, project / "strategy-research-v2")
            template = template_from_sample(sample, dataset)
            if template:
                templates.append(template)
            else:
                skipped.append({"sample_id": sample.get("id"), "reason": "entry_candles_or_cutoff_unavailable"})
        except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
            skipped.append({"sample_id": entry.get("id"), "reason": type(exc).__name__})
    return {"schema": "aesthetic-k-templates/v1", "source": "STR-V2-0010 entry_candles",
            "outcome_used": False, "templates": templates, "skipped": skipped}


def score_k_templates(rows: list[dict[str, Any]], direction: str, templates: list[dict[str, Any]],
                      *, max_k: int = 100, excluded_groups: set[str] | None = None) -> dict[str, Any]:
    """Compare all feasible K lengths; this is shape similarity, not a probability."""
    if direction not in ("long", "short"):
        raise ValueError("direction must be long or short")
    excluded_groups = excluded_groups or set()
    by_k: dict[int, list[tuple[dict[str, Any], list[list[float]]]]] = {}
    for template in templates:
        if template.get("source_event_id") in excluded_groups:
            continue
        k = template.get("k")
        if type(k) is int and 1 <= k <= max_k and isinstance(template.get("vector"), list):
            by_k.setdefault(k, []).append((template, template["vector"]))
    output = []
    limit = min(len(rows), max_k)
    for k, sources in sorted(by_k.items()):
        if k > limit:
            continue
        sample = rows[-k:]
        if any(not valid_row(row, research_context=True) for row in sample) or any(gap_before_row(r) is True for r in sample[1:]):
            continue
        base = [normalized_candle(row, direction) for row in sample]
        mean_range = sum(float(r["high"]) - float(r["low"]) for r in sample) / k
        for vector, row in zip(base, sample):
            vector[4] = (float(row["high"]) - float(row["low"])) / max(mean_range, 1e-12)
        d = 1 if direction == "long" else -1
        candidate = []
        for i, row in enumerate(sample):
            previous = sample[i - 1] if i else row
            relative = d * (float(row["close"]) - float(previous["close"])) / max(mean_range, 1e-12)
            cumulative = d * (float(row["close"]) - float(sample[0]["close"])) / max(mean_range, 1e-12)
            candidate.append([*base[i], relative, cumulative])
        distances = []
        for source, vector in sources:
            if len(vector) != k:
                continue
            width = min(len(candidate[0]), len(vector[0]))
            err = sum((candidate[i][j] - float(vector[i][j])) ** 2
                      for i in range(k) for j in range(width)) / (width * k)
            distances.append((math.sqrt(err), source))
        if distances:
            distance, source = min(distances, key=lambda x: (x[0], str(x[1].get("template_id"))))
            output.append({"k": k, "distance": distance, "similarity": 1.0 / (1.0 + distance),
                           "template_id": source.get("template_id"),
                           "source_event_id": source.get("source_event_id")})
    output.sort(key=lambda x: (x["distance"], x["k"]))
    return {"kind": "shape_similarity", "higher_is_closer": True, "probability": None,
            "matches_by_k": output}
