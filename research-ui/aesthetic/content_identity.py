"""Pure content identities for aesthetic derived caches.

These identities deliberately separate computable bar content from source
catalog versions. Source verification must continue to use its own full
input signature; these helpers only describe reusable derived calculations.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Iterable


_IDENTITY_SCHEMA = "aesthetic-content-identity-v2"
_BAR_PUBLICATION_FIELDS = frozenset({"source_run", "source_version", "parent_versions"})
_RESEARCH_UI_ROOT = Path(__file__).resolve().parent.parent


def _canonical(value: Any, *, allow_nan: bool = True) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=allow_nan).encode("utf-8")


def bars_content_signature(bars: Iterable[dict[str, Any]], *, contract_id: str,
                           timeframe: str, context: dict[str, Any] | None = None) -> str:
    """Hash ordered bars, quality fields, and stable source interpretation context."""
    rows = list(bars or [])
    return bars_prefix_signatures(rows, [len(rows) - 1], contract_id=contract_id,
                                  timeframe=timeframe, context=context)[len(rows) - 1] if rows else _chain_seed(
                                      contract_id, timeframe, context=context).hex()


def _chain_seed(contract_id: str, timeframe: str,
                context: dict[str, Any] | None = None) -> bytes:
    return hashlib.sha256(_canonical({"schema": _IDENTITY_SCHEMA,
                                    "contract_id": str(contract_id),
                                    "timeframe": str(timeframe),
                                    "semantic_context": semantic_context(
                                        context or {}, contract_id=contract_id,
                                        timeframe=timeframe)})).digest()


def bars_prefix_signatures(bars: Iterable[dict[str, Any]], cutoffs: Iterable[int], *,
                           contract_id: str, timeframe: str,
                           context: dict[str, Any] | None = None) -> dict[int, str]:
    """Hash inclusive bar prefixes in one pass; cutoff values are zero-based indices.

    Each prefix identity uses the same row-chain rule as
    :func:`bars_content_signature`. This keeps work O(number of bars + cutoffs)
    instead of re-serializing every prefix for every saved label.
    """
    requested = sorted({int(value) for value in cutoffs if int(value) >= 0})
    targets = set(requested)
    results: dict[int, str] = {}
    state = _chain_seed(contract_id, timeframe, context=context)
    for index, row in enumerate(bars or []):
        # These fields identify a publication batch, not the market calculation
        # input. Keep every other row field: timestamps, quality/completion,
        # availability, conflict/gap markers, and aggregation semantics can
        # change the interpretation of a prefix.
        calculation_row = ({key: value for key, value in row.items()
                            if key not in _BAR_PUBLICATION_FIELDS}
                           if isinstance(row, dict) else row)
        row_bytes = _canonical(calculation_row)
        state = hashlib.sha256(state + len(row_bytes).to_bytes(8, "big") + row_bytes).digest()
        if index in targets:
            results[index] = state.hex()
    return results


_SEMANTIC_FIELDS = (
    "symbol", "provider", "source", "native", "native_timeframe", "native_frequency",
    "time_basis", "rule_version", "series_kind", "open_interest_semantics",
    "components_count", "aggregation_rule", "aggregation_rule_version",
    "quality_policy", "normalization_version", "bar_schema_version", "price_adjustment",
    "session_policy", "trading_session", "session_timezone", "timezone_policy",
    "bar_alignment", "bar_boundary_policy", "calendar_policy",
)
_AGGREGATION_SEMANTIC_FIELDS = (
    "native", "policy", "rule_version", "series_kind", "open_interest_semantics",
    "components_count", "trading_session", "session_policy", "session_timezone",
    "timezone_policy", "bar_alignment", "bar_boundary_policy", "calendar_policy",
)
_SOURCE_METADATA_FIELDS = (
    "native", "rule_version", "series_kind", "open_interest_semantics",
    "components_count", "aggregation_policy",
)


def semantic_context(dataset: dict[str, Any], *, contract_id: str,
                     timeframe: str) -> dict[str, Any]:
    """Return stable interpretation metadata, excluding revision/catalog identity.

    Dataset IDs, parent IDs, source paths, manifests, and inventory versions
    are intentionally omitted because a catalog refresh does not change how a
    frozen prefix is interpreted. Add a field only when it changes semantics.
    """
    source = dataset if isinstance(dataset, dict) else {}
    selected = {name: source[name] for name in _SEMANTIC_FIELDS if name in source}
    aggregation = source.get("aggregation_policy")
    if isinstance(aggregation, dict):
        selected["aggregation_policy"] = {
            name: aggregation[name] for name in _AGGREGATION_SEMANTIC_FIELDS
            if name in aggregation}
    elif aggregation is not None:
        selected["aggregation_policy"] = aggregation
    source_metadata = source.get("source_metadata")
    if isinstance(source_metadata, dict):
        metadata = {}
        for name in _SOURCE_METADATA_FIELDS:
            if name not in source_metadata:
                continue
            value = source_metadata[name]
            if name == "aggregation_policy" and isinstance(value, dict):
                value = {field: value[field] for field in _AGGREGATION_SEMANTIC_FIELDS
                         if field in value}
            metadata[name] = value
        if metadata:
            selected["source_metadata"] = metadata
    return {"schema": _IDENTITY_SCHEMA, "contract_id": str(contract_id),
            "timeframe": str(timeframe),
            "context": selected}


def prefix_signatures(bars: Iterable[dict[str, Any]], indices: Iterable[int],
                      context: dict[str, Any]) -> dict[int, str]:
    """Hash inclusive prefixes with both source semantics and ordered bar content.

    ``context`` is the source dataset metadata mapping and must contain
    ``contract_id`` and ``timeframe``. Revision IDs, parent versions, manifests,
    and source paths are filtered by :func:`semantic_context`.
    """
    return bars_prefix_signatures(
        bars, indices, contract_id=str(context.get("contract_id", "")),
        timeframe=str(context.get("timeframe", "")), context=context)


def computation_signature(dataset: dict[str, Any], *, contract_id: str,
                          timeframe: str) -> str:
    """Identify the complete input to candidate calculations."""
    source = dataset if isinstance(dataset, dict) else {}
    return bars_content_signature(source.get("bars") or [], contract_id=contract_id,
                                  timeframe=timeframe, context=source)


def algorithm_fingerprint(paths: Iterable[str | Path], *, root: str | Path | None = None) -> str:
    """Hash implementation file contents, using stable relative names when possible."""
    base = Path(root).resolve() if root is not None else _RESEARCH_UI_ROOT.resolve()
    entries = []
    for value in paths:
        path = Path(value)
        if not path.is_absolute():
            path = base / path
        try:
            resolved = path.resolve()
            label = resolved.relative_to(base).as_posix()
        except (OSError, ValueError):
            label = path.name
            resolved = path
        try:
            digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
        except OSError:
            digest = "missing"
        entries.append((label, digest))
    entries.sort()
    return hashlib.sha256(_canonical({"schema": _IDENTITY_SCHEMA,
                                     "implementation": entries})).hexdigest()

