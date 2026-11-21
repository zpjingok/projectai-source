"""Independent, bounded favorites storage; never mutates source records."""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

MAX_ITEMS = 10000
MAX_TEXT = 500
SERVER_TIMES = {"favorite_created_at", "favorite_updated_at", "source_updated_at"}
METADATA = {"title", "strategy_name", "contract_id", "contract_name", "symbol", "timeframe", "signal_time", "direction", "strategies", *SERVER_TIMES}


def _now():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _identity(item):
    if not isinstance(item, dict):
        raise ValueError("item must be an object")
    kind = item.get("kind")
    if kind == "sample":
        fields = ("strategy_id", "sample_id")
        patterns = (r"STR-V2-[0-9]{4,}", r"S-[0-9]+")
    elif kind == "signal":
        fields = ("queue_id", "card_id")
        patterns = (r"[A-Za-z0-9_.-]+", r"[A-Za-z0-9_.:-]+")
    else:
        raise ValueError("invalid favorite kind")
    for name, pattern in zip(fields, patterns):
        value = item.get(name)
        if not isinstance(value, str) or len(value) > 200 or not re.fullmatch(pattern, value) or ".." in value:
            raise ValueError(f"invalid {name}")
    return (kind, *(item[name] for name in fields))


def _normalize(item):
    identity = _identity(item)
    fields = ("strategy_id", "sample_id") if identity[0] == "sample" else ("queue_id", "card_id")
    allowed = {"kind", *fields, *METADATA}
    if set(item) - allowed:
        raise ValueError("unknown favorite field")
    result = {key: item[key] for key in ("kind", *fields)}
    for key in sorted(METADATA):
        if key in item:
            value = item[key]
            if not isinstance(value, str) or len(value) > MAX_TEXT:
                raise ValueError(f"invalid {key}")
            result[key] = value
    return result


def list_items(store):
    path = store.root / "favorites.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != {"items"} or not isinstance(data["items"], list) or len(data["items"]) > MAX_ITEMS:
            raise ValueError("invalid format")
        items = [_normalize(item) for item in data["items"]]
        if len({_identity(item) for item in items}) != len(items):
            raise ValueError("duplicate identity")
        return items
    except (OSError, UnicodeError, ValueError, TypeError) as exc:
        raise RuntimeError("invalid favorites storage") from exc


def list_for_api(store, items=None):
    """Add live source modification times without changing favorites.json."""
    result = []
    for item in items if items is not None else list_items(store):
        view = dict(item)
        if item["kind"] == "sample":
            try:
                sample = store.sample(item["strategy_id"], item["sample_id"])
                updated = sample.get("updated_at")
                if isinstance(updated, str) and updated:
                    view["source_updated_at"] = updated
            except (KeyError, OSError, ValueError, TypeError):
                pass
        result.append(view)
    return result


def set_favorite(store, body):
    if not isinstance(body, dict) or set(body) != {"favorite", "item"} or type(body["favorite"]) is not bool:
        raise ValueError("expected favorite boolean and item")
    item = {key:value for key,value in _normalize(body["item"]).items() if key not in SERVER_TIMES}
    identity = _identity(item)
    with store._lock():
        items = list_items(store)
        index = next((i for i, existing in enumerate(items) if _identity(existing) == identity), None)
        if body["favorite"]:
            if index is None:
                if len(items) >= MAX_ITEMS:
                    raise ValueError("favorites limit reached")
                now = _now(); items.append({**item, "favorite_created_at": now, "favorite_updated_at": now})
                store._write(store.root / "favorites.json", {"items": items})
            else:
                existing = items[index]
                comparable = {key:value for key,value in existing.items() if key not in SERVER_TIMES}
                if comparable != item:
                    items[index] = {**item, "favorite_created_at": existing.get("favorite_created_at") or _now(), "favorite_updated_at": _now()}
                    store._write(store.root / "favorites.json", {"items": items})
        elif index is not None:
            items.pop(index)
            store._write(store.root / "favorites.json", {"items": items})
    return list_for_api(store, items)
