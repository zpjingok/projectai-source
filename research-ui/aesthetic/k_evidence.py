"""Outcome-blind K-shape evidence adapter for candidate scoring.

Templates are loaded once per batch by ``templates_for``. Candidate enrichment
uses only completed bars up to the candidate time and never reads outcomes.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .candle_templates import CANDLE_TEMPLATE_VERSION, coverage_interval, load_frozen_templates, score_k_templates
from .evaluation import contract_product_key
from quality import gap_before_row, valid_row

TEMPLATE_VERSION = "aesthetic-k-evidence/v3"
DIRECTION_SCHEMA = "k-direction/v1"
DIRECTION_SIMILARITY_THRESHOLD = 0.65
DIRECTION_MARGIN_THRESHOLD = 0.05
_CACHE: dict[str, tuple[str, dict[str, Any]]] = {}


@dataclass(frozen=True)
class KLookupContext:
    """Per-dataset time lookup tables for one candidate batch.

    The context is deliberately bound to the dataset and its bars list by
    identity. It is not a process-wide cache and must not outlive a stable
    dataset snapshot.
    """

    dataset: dict[str, Any]
    rows: list[dict[str, Any]]
    exact_first: dict[Any, int]
    candidate_numeric_first: dict[float, int]
    window_numeric_first: dict[float, int]


def prepare_context(dataset: dict[str, Any]) -> KLookupContext:
    """Build candidate and human-window lookup tables once for a batch."""
    rows = dataset.get("bars") or []
    exact_first: dict[Any, int] = {}
    candidate_numeric_first: dict[float, int] = {}
    window_numeric_first: dict[float, int] = {}
    candidate_numeric_open = True
    for i, row in enumerate(rows):
        value = row.get("time")
        try:
            if isinstance(value, float) and math.isnan(value):
                raise TypeError
            if value not in exact_first:
                exact_first[value] = i
        except TypeError:
            # Preserve list-scan semantics for unusual unhashable time labels.
            pass
        if value is None:
            continue
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            # _candidate_index aborts its numeric scan at the first invalid
            # row time. Human window lookup, in contrast, skips invalid rows.
            candidate_numeric_open = False
            continue
        if math.isnan(number):
            continue
        if candidate_numeric_open:
            candidate_numeric_first.setdefault(number, i)
        window_numeric_first.setdefault(number, i)
    return KLookupContext(dataset, rows, exact_first, candidate_numeric_first, window_numeric_first)


def _usable_context(dataset: dict[str, Any], context: KLookupContext | None) -> bool:
    return (isinstance(context, KLookupContext) and context.dataset is dataset
            and context.dataset.get("bars") is dataset.get("bars")
            and (not dataset.get("bars") or context.rows is dataset.get("bars")))


def _indexed_exact(value: Any, rows: list[dict[str, Any]], exact_first: dict[Any, int]) -> int | None:
    try:
        return exact_first.get(value)
    except TypeError:
        return next((i for i, row in enumerate(rows) if row.get("time") == value), None)


def _fingerprint(project: Path) -> str:
    folder = project / "strategy-research-v2" / "STR-V2-0010_入场研究_K-好K"
    index = folder / "系统记录" / "samples" / "current-index.json"
    paths = [index]
    sample_paths = set()
    snapshot_paths = set()
    try:
        entries = json.loads(index.read_text(encoding="utf-8")).get("samples", [])
        for entry in entries[:500]:
            sample_path = folder / entry.get("sample_path", "")
            paths.append(sample_path)
            sample_paths.add(sample_path)
            try:
                sample = json.loads(sample_path.read_text(encoding="utf-8"))
                snapshot = sample.get("snapshot_path")
                if snapshot:
                    paths.append(project / snapshot)
                    snapshot_paths.add(project / snapshot)
            except (OSError, ValueError, TypeError):
                pass
    except (OSError, ValueError, TypeError):
        pass
    h = hashlib.sha256(f"{TEMPLATE_VERSION}:{CANDLE_TEMPLATE_VERSION}".encode())
    for path in sorted(set(paths), key=str):
        try:
            st = path.stat()
            h.update(f"{path}:{st.st_size}:{st.st_mtime_ns}".encode())
            # Snapshot contents, including shared compressed objects, are
            # dependencies too. Equal size/mtime must not hide a revision.
            # Normal legacy datasets have a literal bars key and cannot be a
            # valid three-field reference, so do not parse their full history
            # merely to discover whether a shared object exists.
            from frozen_datasets import SCHEMA, _object_path, read_regular_nofollow
            raw = read_regular_nofollow(path)
            h.update(hashlib.sha256(raw).digest())
            if path in snapshot_paths and b'"bars"' not in raw:
                reference = json.loads(raw)
                if isinstance(reference, dict) and reference.get("schema") == SCHEMA:
                    object_path = _object_path(project, reference.get("sha256"))
                    h.update(hashlib.sha256(read_regular_nofollow(object_path)).digest())
            if path == index or path in sample_paths:
                if path != index:
                    sample = json.loads(raw)
                    # Snapshot identity/revision is part of the cache version,
                    # even when the indexed sample file remains unchanged.
                    h.update(json.dumps({k: sample.get(k) for k in
                        ("id", "revision", "snapshot_path", "dataset_id", "entry_candles", "main_judgment_time")},
                        sort_keys=True, ensure_ascii=False, default=str).encode())
        except (OSError, ValueError, TypeError):
            h.update(f"{path}:missing".encode())
    return h.hexdigest()[:20]


def templates_for(project: Path) -> dict[str, Any]:
    """Return a frozen bundle. Call once for a candidate batch, not per item."""
    project = Path(project).resolve()
    key = str(project)
    fingerprint = _fingerprint(project)
    old = _CACHE.get(key)
    if old and old[0] == fingerprint:
        return old[1]
    loaded = load_frozen_templates(project)
    version = f"{TEMPLATE_VERSION}:{fingerprint}"
    bundle = {**loaded, "version": version, "template_version": version}
    _CACHE[key] = (fingerprint, bundle)
    return bundle


def _candidate_index(candidate: dict[str, Any], rows: list[dict[str, Any]],
                     context: KLookupContext | None = None) -> int | None:
    wanted = candidate.get("time")
    if wanted is None:
        return None
    if context is not None:
        exact = _indexed_exact(wanted, rows, context.exact_first)
        if exact is not None:
            return exact
        try:
            numeric = float(wanted)
            if math.isnan(numeric):
                return None
            return context.candidate_numeric_first.get(numeric)
        except (TypeError, ValueError, OverflowError):
            return None
    for i, row in enumerate(rows):
        if row.get("time") == wanted:
            return i
    try:
        numeric = float(wanted)
        for i, row in enumerate(rows):
            if row.get("time") is not None and float(row["time"]) == numeric:
                return i
    except (TypeError, ValueError, OverflowError):
        pass
    # A timestamp is the causal cutoff. Never trust a stale index when the
    # timestamp is present but does not resolve in this dataset.
    return None


def _window_index(rows: list[dict[str, Any]], value: Any,
                  context: KLookupContext | None = None) -> int | None:
    """Resolve a human box endpoint only when it exactly names a dataset bar."""
    if context is not None:
        exact = _indexed_exact(value, rows, context.exact_first)
        if exact is not None:
            return exact
        try:
            numeric = float(value)
            if math.isnan(numeric):
                return None
            return context.window_numeric_first.get(numeric)
        except (TypeError, ValueError, OverflowError):
            return None
    for i, row in enumerate(rows):
        if row.get("time") == value:
            return i
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return next((i for i, row in enumerate(rows) if row.get("time") is not None
                 and _same_numeric_time(row.get("time"), numeric)), None)


def _same_numeric_time(value: Any, numeric: float) -> bool:
    try:
        return float(value) == numeric
    except (TypeError, ValueError, OverflowError):
        return False


def _time_number(value: Any, *, time_basis: str | None = None) -> float | None:
    """Normalize epoch-like or ISO-8601 timestamps for interval comparison."""
    try:
        number = float(value)
        if str(time_basis or "").casefold() in ("asia/shanghai", "shanghai", "utc+08:00"):
            number -= 8 * 3600
        return number
    except (TypeError, ValueError, OverflowError):
        if not isinstance(value, str):
            return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=(timezone(timedelta(hours=8)) if
                str(time_basis or "").casefold() in ("asia/shanghai", "shanghai", "utc+08:00")
                else timezone.utc))
        return parsed.timestamp()
    except (ValueError, OverflowError):
        return None


def _coverage_bounds(rows: list[dict[str, Any]], dataset: dict[str, Any]) -> tuple[Any, Any]:
    """Actual covered interval, with explicit bar metadata preferred."""
    return coverage_interval(rows, timeframe=dataset.get("timeframe"), time_basis=dataset.get("time_basis"))


def _interval_overlaps(a_start: Any, a_end: Any, b_start: Any, b_end: Any) -> bool:
    """Inclusive overlap; old templates fall back to their timestamp endpoints."""
    a0, a1 = _time_number(a_start), _time_number(a_end)
    b0, b1 = _time_number(b_start), _time_number(b_end)
    if None in (a0, a1, b0, b1):
        # Stable point fallback for legacy rows with non-parseable labels.
        return str(a_start) == str(b_start) or str(a_start) == str(b_end) or str(a_end) == str(b_start) or str(a_end) == str(b_end)
    aa, ab = sorted((a0, a1))
    ba, bb = sorted((b0, b1))
    return aa <= bb and ba <= ab


def _human_window(candidate: dict[str, Any], rows: list[dict[str, Any]], cutoff_index: int,
                  *, time_basis: str | None = None, context: KLookupContext | None = None):
    """Validate and return an explicitly human-marked K window, if supplied."""
    box = candidate.get("k_window")
    if box is None:
        return None, None
    if not isinstance(box, dict) or box.get("source") not in {
            "human_entry_candles", "entry_candles", "human", "manual"}:
        return None, "invalid_k_window_source"
    start = _window_index(rows, box.get("start_time"), context)
    end = _window_index(rows, box.get("end_time"), context)
    if start is None or end is None:
        return None, "k_window_time_unavailable"
    if start > end:
        return None, "k_window_reversed"
    cutoff_value = candidate.get("time")
    end_value = rows[end].get("time")
    end_scalar = _time_number(end_value, time_basis=time_basis)
    cutoff_scalar = _time_number(cutoff_value, time_basis=time_basis)
    if (start > cutoff_index or end > cutoff_index
            or (end_scalar is not None and cutoff_scalar is not None and end_scalar > cutoff_scalar)):
        return None, "k_window_after_decision"
    if end - start + 1 > 100:
        return None, "k_window_too_long"
    selected = rows[start:end + 1]
    if any(not valid_row(row, research_context=True) for row in selected):
        return None, "k_window_incomplete_or_invalid_bars"
    if any(gap_before_row(row) is True for row in selected[1:]):
        return None, "k_window_crosses_gap"
    return {"start_index": start, "end_index": end, "rows": selected,
            "start_time": selected[0].get("time"), "end_time": selected[-1].get("time"),
            "source": box.get("source")}, None


def enrich_candidate(candidate: dict[str, Any], dataset: dict[str, Any], bundle: dict[str, Any],
                     context: KLookupContext | None = None) -> dict[str, Any]:
    """Copy a candidate and attach causal nearest-template shape similarity."""
    out = dict(candidate)
    version = bundle.get("version", bundle.get("template_version", "unknown"))
    rows = dataset.get("bars") or []
    if not _usable_context(dataset, context):
        context = None
    index = _candidate_index(candidate, rows, context)
    templates = bundle.get("templates") or []
    out.update({"k_match": None, "k_similarity": 0.0, "support_similarity": 0.0,
                "k_direction": {"schema_version": DIRECTION_SCHEMA, "status": "unavailable",
                    "requested_direction": candidate.get("direction"), "same_similarity": None,
                    "opposite_similarity": None, "same_template_id": None,
                    "opposite_template_id": None, "margin": None, "bars": None,
                    "start_time": None, "end_time": None, "template_version": version,
                    "provenance": "current", "reason": None},
                "k_bars": None, "k_template_id": None, "k_template_version": version})
    if not templates:
        out.update(k_status="unavailable", k_match_reason="no_templates")
        out["k_direction"]["reason"] = "no_templates"
        return out
    if index is None:
        out.update(k_status="unavailable", k_match_reason="invalid_candidate_window")
        out["k_direction"]["reason"] = "invalid_candidate_window"
        return out
    # score_k_templates only examines the final max_k (<= 100) bars. Avoid
    # copying an arbitrarily long historical prefix for every candidate.
    prefix = rows[max(0, index - 99):index + 1]
    if not prefix:
        out.update(k_status="unavailable", k_match_reason="no_valid_bars")
        out["k_direction"]["reason"] = "no_valid_bars"
        return out
    window, window_error = _human_window(candidate, rows, index,
        time_basis=dataset.get("time_basis"), context=context)
    if window_error:
        out.update(k_status="unavailable", k_match_reason=window_error)
        out["k_direction"]["reason"] = window_error
        return out
    scoring_rows = window["rows"] if window else prefix
    # Remove source annotations whose product-level time intervals overlap any
    # candidate K window. This catches cross-contract and cross-timeframe leak.
    max_k = min(100, len(scoring_rows))
    covered = scoring_rows if window else scoring_rows[-max_k:]
    coverage_start, coverage_end = _coverage_bounds(covered, dataset)
    product = contract_product_key(dataset.get("contract_id", candidate.get("contract_id")))
    eligible = []
    for template in templates:
        if contract_product_key(template.get("contract_id")) != product:
            eligible.append(template); continue
        ta = template.get("coverage_start_time", template.get("start_time"))
        tb = template.get("coverage_end_time", template.get("end_time"))
        if _interval_overlaps(coverage_start, coverage_end, ta, tb):
            continue
        eligible.append(template)
    if window:
        actual_k = len(window["rows"])
        eligible = [template for template in eligible if template.get("k") == actual_k]
    if not eligible:
        reason = "no_template_for_k_window_length" if window else "no_eligible_template"
        out.update(k_status="unavailable", k_match_reason=reason)
        out["k_direction"]["reason"] = reason
        return out
    direction = candidate.get("direction")
    if direction not in ("long", "short"):
        out.update(k_status="unavailable", k_match_reason="invalid_direction")
        out["k_direction"]["reason"] = "invalid_direction"
        return out
    evidence = score_k_templates(scoring_rows, direction, eligible, max_k=max_k)
    matches = evidence.get("matches_by_k") or []
    if not matches:
        out.update(k_status="no_match", k_match_reason="no_valid_bars")
        out["k_direction"]["reason"] = "no_valid_bars"
        return out
    best = matches[0]
    best_k = int(best["k"])
    matched_rows = scoring_rows if window else scoring_rows[-best_k:]
    actual_start = matched_rows[0].get("time")
    actual_end = matched_rows[-1].get("time")
    # Compare the reverse-direction rendering on this exact K window and the
    # same overlap-filtered, K-length-eligible template set. This is one extra
    # fixed-length score, not a second search across every K length.
    same_similarity = float(best["similarity"])
    reverse_matches = score_k_templates(matched_rows, "short" if direction == "long" else "long",
                                        [t for t in eligible if t.get("k") == best_k], max_k=best_k).get("matches_by_k") or []
    reverse_best = reverse_matches[0] if reverse_matches else None
    opposite_similarity = float(reverse_best["similarity"]) if reverse_best else 0.0
    margin = same_similarity - opposite_similarity
    if same_similarity < DIRECTION_SIMILARITY_THRESHOLD and opposite_similarity < DIRECTION_SIMILARITY_THRESHOLD:
        direction_status, direction_reason = "unclear", "no_typical_shape"
    elif same_similarity >= DIRECTION_SIMILARITY_THRESHOLD and margin >= DIRECTION_MARGIN_THRESHOLD:
        direction_status, direction_reason = "same_direction", None
    elif opposite_similarity >= DIRECTION_SIMILARITY_THRESHOLD and margin <= -DIRECTION_MARGIN_THRESHOLD:
        direction_status, direction_reason = "opposite_direction", None
    else:
        direction_status, direction_reason = "unclear", "direction_margin_below_threshold"
    direction_diagnostic = {"schema_version": DIRECTION_SCHEMA, "status": direction_status,
        "requested_direction": direction, "same_similarity": same_similarity,
        "opposite_similarity": opposite_similarity, "same_template_id": best.get("template_id"),
        "opposite_template_id": reverse_best.get("template_id") if reverse_best else None,
        "margin": margin, "bars": best_k, "start_time": actual_start, "end_time": actual_end,
        "template_version": version, "provenance": "current", "reason": direction_reason,
        "thresholds": {"similarity": DIRECTION_SIMILARITY_THRESHOLD, "margin": DIRECTION_MARGIN_THRESHOLD}}
    match_coverage_start, match_coverage_end = _coverage_bounds(matched_rows, dataset)
    match = {"kind": "shape_similarity", "similarity": float(best["similarity"]),
             "bars": int(best["k"]), "template_id": best.get("template_id"),
             "start_time": actual_start, "end_time": actual_end,
             "coverage_start_time": match_coverage_start, "coverage_end_time": match_coverage_end,
             "template_version": version,
             **({"candidate_window_source": window["source"]} if window else {})}
    out.update({"k_match": match, "k_similarity": match["similarity"],
                "support_similarity": same_similarity if direction_status == "same_direction" else 0.0,
                "k_direction": direction_diagnostic, "k_bars": match["bars"],
                "k_template_id": match["template_id"], "k_status": "matched", "k_match_reason": None})
    return out
