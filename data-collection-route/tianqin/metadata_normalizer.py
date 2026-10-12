"""Normalize Tianqin SDK and saved instrument metadata without evaluating code."""
from __future__ import annotations

import ast
import json
from collections.abc import Mapping, Sequence
from typing import Any


ALLOWED_FIELDS = {
    "instrument_id", "instrument_name", "exchange_id", "product_id", "trading_time",
    "price_tick", "volume_multiple", "underlying_symbol", "ins_class", "class", "name",
    "expired", "expire_datetime", "delivery_year", "delivery_month", "pre_open_interest",
}
MAX_DEPTH = 12


def _entity_items(value: Any):
    if isinstance(value, Mapping):
        return value.items()
    items = getattr(value, "items", None)
    if callable(items):
        try:
            return items()
        except Exception:
            pass
    keys = getattr(value, "keys", None)
    get = getattr(value, "get", None)
    if callable(keys) and callable(get):
        try:
            return ((key, get(key)) for key in keys())
        except Exception:
            pass
    # TqSdk entities expose known fields as attributes. Never enumerate arbitrary
    # attributes, which can trigger lazy accessors or traverse the whole API object.
    return None


def _plain(value: Any, *, depth: int, seen: set[int], issues: list[dict], path: str):
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if depth > MAX_DEPTH:
        issues.append({"code": "metadata_depth_limit", "path": path})
        return None
    identity = id(value)
    if identity in seen:
        issues.append({"code": "metadata_cycle", "path": path})
        return None
    pairs = _entity_items(value)
    if pairs is not None:
        seen.add(identity)
        result = {}
        try:
            for key, item in pairs:
                if not isinstance(key, (str, int, float, bool)):
                    issues.append({"code": "metadata_key_unsupported", "path": path})
                    continue
                name = str(key)
                result[name] = _plain(item, depth=depth + 1, seen=seen, issues=issues,
                                      path=f"{path}.{name}")
        except Exception as exc:
            issues.append({"code": "metadata_entity_iteration_failed", "path": path,
                           "error_type": type(exc).__name__})
        finally:
            seen.remove(identity)
        return result
    if isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        seen.add(identity)
        try:
            return [_plain(item, depth=depth + 1, seen=seen, issues=issues, path=f"{path}[{i}]")
                    for i, item in enumerate(value)]
        finally:
            seen.remove(identity)
    issues.append({"code": "metadata_type_unsupported", "path": path,
                   "type": type(value).__name__})
    return None


def _parse_saved_trading_time(value: Any):
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except (json.JSONDecodeError, TypeError):
        try:
            # Existing checkpoints used str(SDK entity), usually repr(dict).
            # literal_eval parses data only and cannot execute expressions.
            return ast.literal_eval(value)
        except (ValueError, SyntaxError):
            return value


def _valid_trading_time(value: Any) -> bool:
    if not isinstance(value, Mapping) or not value:
        return False
    for session_name, segments in value.items():
        if session_name not in {"day", "night"} or not isinstance(segments, (list, tuple)):
            return False
        max_hour = 48 if session_name == "night" else 24
        for segment in segments:
            if not isinstance(segment, (list, tuple)) or len(segment) != 2:
                return False
            for clock in segment:
                if (not isinstance(clock, str) or len(clock) != 8 or clock[2] != ":" or clock[5] != ":"
                        or not all(part.isdigit() for part in (clock[:2], clock[3:5], clock[6:]))):
                    return False
                hour, minute, second = int(clock[:2]), int(clock[3:5]), int(clock[6:])
                if hour > max_hour or minute > 59 or second > 59 or (hour == max_hour and (minute or second)):
                    return False
    return True


def _normalize_instruments(payload: Any, issues: list[dict], source_ref: str) -> dict:
    if not isinstance(payload, Mapping):
        return {}
    instruments = payload.get("instruments", payload)
    if not isinstance(instruments, Mapping):
        issues.append({"code": "metadata_instruments_not_mapping", "source_ref": source_ref})
        return {}
    out = {}
    for symbol, raw in instruments.items():
        key = str(symbol)
        raw_items = _entity_items(raw)
        if raw_items is None:
            issues.append({"code": "instrument_metadata_not_mapping", "symbol": key,
                           "source_ref": source_ref})
            continue
        item = {}
        for field, value in raw_items:
            if field not in ALLOWED_FIELDS:
                continue
            item[field] = _plain(value, depth=0, seen=set(), issues=issues,
                                 path=f"{key}.{field}")
        if "trading_time" in item:
            parsed = _parse_saved_trading_time(item["trading_time"])
            if _valid_trading_time(parsed):
                item["trading_time"] = parsed
            else:
                issues.append({"code": "trading_time_invalid", "symbol": key,
                               "source_ref": source_ref})
                item.pop("trading_time", None)
        out[key] = item
    return out


def normalize_instrument_metadata(payload, *, fallback_payload=None, source_ref: str) -> dict:
    """Normalize quote metadata and record any explicit public-reference fallback."""
    issues: list[dict] = []
    primary = _normalize_instruments(payload, issues, source_ref)
    fallback_source = (fallback_payload.get("source_ref", "public_reference")
                       if isinstance(fallback_payload, Mapping) else "public_reference")
    fallback = _normalize_instruments(fallback_payload, issues, fallback_source) if fallback_payload is not None else {}
    normalized = {}
    provenance = {}
    for symbol in sorted(set(primary) | set(fallback)):
        current = dict(primary.get(symbol, {}))
        backup = fallback.get(symbol, {})
        used_fallback = []
        if not _valid_trading_time(current.get("trading_time")) and _valid_trading_time(backup.get("trading_time")):
            current["trading_time"] = backup["trading_time"]
            used_fallback.append("trading_time")
        for field, value in backup.items():
            if field not in current and value is not None:
                current[field] = value
                used_fallback.append(field)
        normalized[symbol] = current
        provenance[symbol] = {
            "source_ref": source_ref,
            "fallback_source_ref": fallback_source if used_fallback else None,
            "fallback_fields": sorted(set(used_fallback)),
            "trading_time_status": "validated" if _valid_trading_time(current.get("trading_time")) else "unavailable",
        }
    return {"instruments": normalized, "issues": issues, "provenance": provenance}
