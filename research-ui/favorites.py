"""Independent, bounded favorites storage; never mutates source records."""
from __future__ import annotations

import base64
import gzip
import io
import zipfile
import json
import re
from datetime import datetime, timezone
from pathlib import Path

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
        patterns = (r"[A-Za-z0-9_.-]+", r"[A-Za-z0-9_.:@-]+" if item.get("queue_id") == "incubator" else r"[A-Za-z0-9_.:-]+")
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


def remove_favorite_sample(store, strategy_id: str, sample_id: str):
    """Remove a sample from favorites.json if present."""
    identity = ("sample", str(strategy_id), str(sample_id))
    with store._lock():
        items = list_items(store)
        new_items = [it for it in items if _identity(it) != identity]
        if len(new_items) != len(items):
            store._write(store.root / "favorites.json", {"items": new_items})


def prune_deleted_favorites(store):
    """Remove favorited samples that have been deleted from their strategies."""
    path = store.root / "favorites.json"
    if not path.exists():
        return []
    with store._lock():
        items = list_items(store)
        keep = []
        changed = False
        strategies = {s["id"]: s for s in store.list()}
        for item in items:
            if item["kind"] == "sample":
                sid = item.get("strategy_id")
                sample_id = item.get("sample_id")
                if sid in strategies:
                    try:
                        sample = store.sample(sid, sample_id, include_deleted=True)
                        if sample.get("deleted"):
                            changed = True
                            continue
                    except KeyError:
                        changed = True
                        continue
            keep.append(item)
        if changed:
            store._write(path, {"items": keep})
        return keep


def list_for_api(store, items=None):
    """Add live source modification times, pruning deleted samples."""
    result = []
    if items is None:
        items = prune_deleted_favorites(store)
    for item in items:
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


def export_selected_samples(store, body, model_review=None, require_bookmarked=True, incubator_signals=None, export_format="zip"):
    """Package selected bookmarked sample records and signal cards along with their on-disk evidence."""
    if export_format not in ("zip", "json"):
        raise ValueError("invalid export format")
    keys = body.get("samples") if isinstance(body, dict) else None
    if keys is None:
        keys = []
    signal_keys = body.get("signals") if isinstance(body, dict) else None
    if signal_keys is None:
        signal_keys = []
    if not isinstance(keys, list) or not isinstance(signal_keys, list):
        raise ValueError("invalid selection")
    if not (1 <= len(keys) + len(signal_keys) <= 1000):
        raise ValueError("select 1 to 1000 items")
    selected_samples = set()
    for key in keys:
        if not isinstance(key, dict):
            raise ValueError("invalid sample selection")
        selected_samples.add(_identity({"kind": "sample", "strategy_id": key.get("strategy_id"), "sample_id": key.get("sample_id")}))
    if len(selected_samples) != len(keys):
        raise ValueError("duplicate sample selection")
    if require_bookmarked:
        bookmarked_samples = {_identity(item) for item in list_items(store) if item["kind"] == "sample"}
        if not selected_samples <= bookmarked_samples:
            raise ValueError("selection is not bookmarked")

    selected_signals = set()
    for sig in signal_keys:
        if not isinstance(sig, dict):
            raise ValueError("invalid signal selection")
        selected_signals.add(_identity({"kind": "signal", "queue_id": sig.get("queue_id", "live"), "card_id": sig.get("card_id")}))
    if len(selected_signals) != len(signal_keys):
        raise ValueError("duplicate signal selection")
    if require_bookmarked and selected_signals:
        bookmarked_signals = {_identity(item) for item in list_items(store) if item["kind"] == "signal"}
        if not selected_signals <= bookmarked_signals:
            raise ValueError("selection is not bookmarked")

    project = store.project.resolve()
    paths = set()
    sample_manifest = []
    signal_manifest = []

    def add(raw):
        if not raw:
            return
        path = Path(raw)
        path = path if path.is_absolute() else project / path
        path = path.absolute()
        if not path.is_relative_to(project):
            raise ValueError("sample evidence is outside project")
        if not path.is_file():
            return
        paths.add(path)

    def add_record_files(record):
        for field in ("snapshot_path", "chart_snapshot_path", "snapshot_image_path", "exit_review_evidence_path"):
            add(record.get(field))
        if export_format == "zip":
            for source in record.get("source_paths") or []:
                add(source)
        ref = record.get("snapshot_path")
        if ref:
            path = Path(ref)
            path = path if path.is_absolute() else project / path
            if path.is_file():
                try:
                    reference = json.loads(path.read_text(encoding="utf-8"))
                    if reference.get("schema") == "frozen-dataset-ref/v1":
                        digest = reference.get("sha256", "")
                        if re.fullmatch(r"[0-9a-f]{64}", digest):
                            add(project / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256" / f"{digest}.json.gz")
                except Exception:
                    pass

    for _, sid, sample_id in sorted(selected_samples):
        item = store._item(sid)
        sample_path = store._machine_dir(item, "samples") / f"{sample_id}.json"
        sample = store.sample(sid, sample_id, include_deleted=True)
        add(sample_path)
        revisions = sample_path.parent / "revisions"
        if revisions.is_dir():
            for revision in revisions.glob(f"{sample_id}.r*.json"):
                add(revision)
                try:
                    add_record_files(json.loads(revision.read_text(encoding="utf-8")))
                except Exception:
                    pass
        add_record_files(sample)
        ref = sample.get("snapshot_path")
        sample_manifest.append({
            "strategy_id": sid,
            "sample_id": sample_id,
            "revision": sample.get("revision"),
            "sample_path": str(sample_path.relative_to(project)),
            "snapshot_path": ref,
            "deleted": bool(sample.get("deleted")),
        })

    extra_archive_files: dict[str, str] = {}
    if selected_signals:
        mr = model_review
        if mr is None:
            from model_review import ModelReview
            mr = ModelReview(project, store.root)

        incubator_by_id = None
        for _, qid, cid in sorted(selected_signals):
            try:
                if qid == "live":
                    card = mr.card(cid)
                elif qid == "incubator":
                    if incubator_by_id is None:
                        incubator_by_id = {row["id"]: row for row in incubator_signals()} if incubator_signals else {}
                    card = incubator_by_id.get(cid)
                    if card is None:
                        raise ValueError("incubator signal unavailable")
                else:
                    card = mr.research_queue_card(qid, cid)
                card_filename = f"signals/{qid}/{cid}.json"
                extra_archive_files[card_filename] = json.dumps(card, ensure_ascii=False, indent=2)
                ev = card.get("event") or card
                signal_manifest.append({
                    "queue_id": qid,
                    "card_id": cid,
                    "contract_id": ev.get("contract_id"),
                    "symbol": ev.get("symbol"),
                    "timeframe": ev.get("timeframe") or ev.get("micro_tf"),
                    "direction": ev.get("direction"),
                    "signal_time": ev.get("signal_time"),
                    "strategies": ev.get("strategy_id") or ev.get("strategies"),
                    "archive_path": card_filename,
                })
            except Exception as exc:
                signal_manifest.append({
                    "queue_id": qid,
                    "card_id": cid,
                    "status": f"load_failed: {exc}",
                })

    if export_format == "json":
        files = {}
        for path in sorted(paths):
            name = str(path.relative_to(project))
            if name.endswith(".json.gz"):
                with gzip.open(path, "rt", encoding="utf-8") as stream:
                    files[name] = json.load(stream)
            elif path.suffix.lower() == ".json":
                files[name] = json.loads(path.read_text(encoding="utf-8"))
            else:
                payload = path.read_bytes()
                try:
                    files[name] = payload.decode("utf-8")
                except UnicodeDecodeError:
                    files[name] = {"encoding": "base64", "data": base64.b64encode(payload).decode("ascii")}
        files.update({name: json.loads(content) for name, content in extra_archive_files.items()})
        bundle = {
            "schema": "workbench-selected-records/v1",
            "samples": sample_manifest,
            "signals": signal_manifest,
            "files": files,
        }
        return json.dumps(bundle, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")

    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as archive:
        manifest_data = {
            "schema": "favorite-samples-export/v1",
            "samples": sample_manifest,
            "files": [str(p.relative_to(project)) for p in sorted(paths)] + sorted(extra_archive_files.keys()),
        }
        if signal_manifest:
            manifest_data["signals"] = signal_manifest
        archive.writestr("manifest.json", json.dumps(manifest_data, ensure_ascii=False, indent=2))
        for path in sorted(paths):
            archive.write(path, str(path.relative_to(project)))
        for rel_name, content in extra_archive_files.items():
            archive.writestr(rel_name, content)
    return output.getvalue()
