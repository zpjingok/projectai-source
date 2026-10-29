"""Immutable source snapshots and isolated human review captures.

Capture feedback is kept in its own append-only event log. It is not a training
label and is never copied into the daily aesthetic labels or strategy samples.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import threading
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from schema import validate_box, validate_line
from .candidate_cache import _exclusive_file_lock, _regular_file, _safe_directory

SHAPE_FIT = ("match", "mismatch", "uncertain")
TIMING = ("on_time", "too_early", "too_late", "uncertain")
ANNOTATION_FIELDS = (
    "context", "entry_ma", "entry_candles", "entry_stop_loss",
    "add_position_points", "add_position_stop_losses", "ma_segments",
    "main_judgment_time", "entry_time", "entry_price_mode", "exit_ma",
    "exit_candles", "exit_time", "exit_price_mode", "direction", "ma_config",
    "entry_region", "research_meta",
)
BOX_FIELDS = ("context", "entry_ma", "entry_candles", "exit_ma", "exit_candles", "entry_region")
_JSON_OUTSIDE_EVENT = re.compile(
    rb'(?P<string>"(?:\\.|[^"\\])*")'
    rb'|(?P<open>"(?:\\.|[^"\\]|\\\Z)*\Z)'
    rb'|(?P<word>[A-Za-z-]+)'
)
_JSON_STRING_CONTINUATION = re.compile(rb'(?:\\.|[^"\\]|\\\Z)*(?P<close>"|\Z)')
_NONFINITE_JSON = {b"NaN", b"Infinity", b"-Infinity"}


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_bytes(_canonical(value))
    temp.replace(path)


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("invalid capture record")
    return value


class CaptureStore:
    """Store trusted frozen datasets, capture records, and feedback events."""

    def __init__(self, root: Path, *, source_ref_cache: Path | None = None, budget=None):
        self.root = Path(root)
        self.sources = self.root / "sources"
        self.records = self.root / "records"
        self.queue_refs = self.root / "queue_sources"
        self.source_ref_cache = Path(source_ref_cache) if source_ref_cache is not None else None
        self.budget = budget
        if self.source_ref_cache is not None and budget is not None and hasattr(budget, "register"):
            budget.register(self.source_ref_cache)
        self._lock = threading.RLock()

    @contextmanager
    def _write_lock(self):
        """Serialize feedback across threads and POSIX service processes."""
        self.root.mkdir(parents=True, exist_ok=True)
        with self._lock, (self.root / ".feedback.lock").open("a+b") as lock_file:
            try:
                import fcntl
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            except ImportError:  # pragma: no cover - non-POSIX fallback
                fcntl = None
            try:
                yield
            finally:
                if fcntl is not None:
                    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)

    def freeze_source(self, dataset: dict[str, Any], *, provenance_status: str = "source_frozen") -> dict[str, str]:
        if not isinstance(dataset, dict) or not isinstance(dataset.get("bars"), list):
            raise ValueError("complete source dataset is required")
        raw = _canonical(dataset)
        digest = hashlib.sha256(raw).hexdigest()
        # Both object-based and source-cache streaming freezes use one
        # no-clobber publication protocol for this immutable digest path.
        return self.freeze_source_bytes((raw,), expected_dataset_hash=digest,
                                        provenance_status=provenance_status,
                                        json_already_validated=True)

    def freeze_source_bytes(self, chunks, *, expected_dataset_hash: str,
                             provenance_status: str = "source_frozen",
                             json_already_validated: bool = False) -> dict[str, str]:
        """Freeze canonical dataset bytes without decoding the complete dataset.

        The incoming stream is independently hashed while it is copied. The
        immutable snapshot is made visible only after the stream, snapshot
        checksum, and on-disk bytes have all been verified.

        ``json_already_validated`` is an internal fast-path for a producer
        that guarantees strict canonical finite JSON for the fully exhausted
        stream. It skips only this method's duplicate lexical scan; it does
        not skip stream exhaustion, dataset hashing, or snapshot verification.
        Generic callers must keep the default ``False``.
        """
        digest = str(expected_dataset_hash)
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("invalid expected dataset hash")
        if type(json_already_validated) is not bool:
            raise TypeError("json_already_validated must be a bool")
        source_ref, snapshot_ref = "src_" + digest, "snap_" + digest
        path = self.sources / (digest + ".json")

        def verified_existing():
            existing = self.verified_source_ref(source_ref, expected_dataset_hash=digest)
            if existing is not None:
                return existing
            try:
                # During another process's atomic hard-link publication the
                # final path briefly has two links. Wait for its temp unlink;
                # a corrupt ordinary file (one link) is rejected at once.
                if path.lstat().st_nlink > 1:
                    for _ in range(100):
                        time.sleep(0.01)
                        existing = self.verified_source_ref(source_ref, expected_dataset_hash=digest)
                        if existing is not None:
                            return existing
            except OSError:
                pass
            return None

        existing = self.verified_source_ref(source_ref, expected_dataset_hash=digest)
        if existing is not None:
            return existing
        if path.exists() or path.is_symlink():
            existing = verified_existing()
            if existing is None:
                raise ValueError("immutable source snapshot exists but failed integrity verification")
            return existing
        if not _safe_directory(self.sources):
            raise ValueError("unsafe source snapshot path")
        self.sources.mkdir(parents=True, exist_ok=True)
        if not _safe_directory(self.sources) or path.is_symlink():
            raise ValueError("unsafe source snapshot path")

        frozen_at = _utcnow()
        suffix = b"," + _canonical({
            "dataset_hash": digest, "frozen_at": frozen_at,
            "provenance_status": provenance_status, "schema": "aesthetic-source/v1",
            "snapshot_ref": snapshot_ref, "source_ref": source_ref,
        })[1:]
        tmp_name = None
        dataset_digest = hashlib.sha256()
        snapshot_digest = hashlib.sha256()
        dataset_size = 0
        snapshot_size = 0
        # The regex engine scans complete JSON strings in C. Keep only string
        # continuation state and an unfinished outside-string word between
        # chunks so tokens split at arbitrary boundaries remain verifiable.
        in_string = False
        escaped_at_boundary = False
        pending_word = b""

        def write_snapshot(stream, data: bytes):
            nonlocal snapshot_size
            if data:
                stream.write(data)
                snapshot_digest.update(data)
                snapshot_size += len(data)

        def check_nonfinite(data: bytes, *, final: bool = False):
            nonlocal in_string, escaped_at_boundary, pending_word
            if escaped_at_boundary and data:
                # The prior chunk ended at a backslash inside a string.
                data = data[1:]
                escaped_at_boundary = False
            if pending_word:
                data = pending_word + data
                pending_word = b""
            position = 0
            while position < len(data):
                if in_string:
                    match = _JSON_STRING_CONTINUATION.match(data, position)
                    if match is None:
                        break
                    position = match.end()
                    in_string = match.group("close") != b'"'
                    trailing_slashes = len(data) - len(data.rstrip(b"\\"))
                    if in_string and trailing_slashes % 2:
                        escaped_at_boundary = True
                    continue
                match = _JSON_OUTSIDE_EVENT.search(data, position)
                if match is None:
                    break
                word = match.group("word")
                position = match.end()
                if match.group("string") is not None:
                    continue
                if match.group("open") is not None:
                    in_string = True
                    trailing_slashes = len(data) - len(data.rstrip(b"\\"))
                    if trailing_slashes % 2:
                        escaped_at_boundary = True
                elif word in _NONFINITE_JSON:
                    if position == len(data) and not final:
                        pending_word = word
                    else:
                        raise ValueError("non-finite JSON number in source dataset")
                elif position == len(data) and not final:
                    # A finite keyword can also continue in the next chunk;
                    # retain only short words that could still become a
                    # non-finite token.
                    if len(word) <= 9:
                        pending_word = word
            if final:
                if pending_word in _NONFINITE_JSON:
                    raise ValueError("non-finite JSON number in source dataset")
                pending_word = b""

        # Snapshots are durable research evidence, not regenerable cache bytes.
        # The shared cache lock is therefore reserved for the optional index
        # sidecar, which is written after leaving this lock.
        budget_lock = self._lock
        try:
            with budget_lock:
                fd, tmp_name = tempfile.mkstemp(prefix=".source-snapshot-", suffix=".tmp", dir=self.sources)
                with os.fdopen(fd, "wb") as stream:
                    prefix = b'{"dataset":'
                    write_snapshot(stream, prefix)
                    for chunk in chunks:
                        if not isinstance(chunk, (bytes, bytearray, memoryview)):
                            raise ValueError("source byte iterator yielded a non-byte chunk")
                        data = bytes(chunk)
                        dataset_digest.update(data)
                        dataset_size += len(data)
                        if not json_already_validated:
                            check_nonfinite(data)
                        write_snapshot(stream, data)
                    if not json_already_validated:
                        check_nonfinite(b"", final=True)
                    if dataset_digest.hexdigest() != digest or dataset_size == 0:
                        raise ValueError("source dataset bytes do not match described hash")
                    write_snapshot(stream, suffix)
                    stream.flush()
                    os.fsync(stream.fileno())
                tmp_path = Path(tmp_name)
                if not _regular_file(tmp_path) or not _safe_directory(self.sources):
                    raise ValueError("unsafe temporary source snapshot")
                expected_snapshot_hash = snapshot_digest.hexdigest()
                if (_sha256_file(tmp_path) != expected_snapshot_hash
                        or tmp_path.stat().st_size != snapshot_size):
                    raise ValueError("streamed source snapshot failed write verification")
                if path.exists() or path.is_symlink():
                    existing = verified_existing()
                    if existing is None:
                        raise ValueError("immutable source snapshot exists but failed integrity verification")
                    return existing
                try:
                    # link() publishes atomically without replacing another
                    # writer's immutable same-digest snapshot.
                    os.link(tmp_path, path)
                except FileExistsError:
                    existing = verified_existing()
                    if existing is None:
                        raise ValueError("concurrent immutable snapshot failed integrity verification")
                    return existing
                os.unlink(tmp_name)
                tmp_name = None
                if (_sha256_file(path) != expected_snapshot_hash
                        or path.stat().st_size != snapshot_size):
                    raise ValueError("published source snapshot failed write verification")
                self._write_source_ref_index(source_ref, digest, provenance_status,
                                             snapshot_sha256=expected_snapshot_hash,
                                             snapshot_size=snapshot_size)
                verified = self.verified_source_ref(source_ref, expected_dataset_hash=digest)
                if verified is None:
                    raise ValueError("source snapshot failed post-write integrity verification")
                return verified
        except Exception:
            # If this call published the final path and a subsequent integrity
            # check failed, retain it as immutable evidence; never overwrite or
            # silently delete a possibly concurrent writer's file.
            raise
        finally:
            if tmp_name:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass

    def verified_source_ref(self, source_ref: str, *, expected_dataset_hash: str | None = None) -> dict[str, str] | None:
        """Verify a frozen snapshot by hashing its complete bytes without JSON decoding."""
        try:
            digest = _digest_ref(source_ref, "src_")
        except ValueError:
            return None
        if expected_dataset_hash is not None and digest != expected_dataset_hash:
            return None
        path = self.sources / (digest + ".json")
        if not _safe_directory(self.sources) or not _regular_file(path):
            return None
        meta_path = self._source_ref_index_path(digest)
        try:
            if self.source_ref_cache is not None and _safe_directory(self.source_ref_cache) and _regular_file(meta_path):
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                index_checksum = meta.get("index_sha256") if isinstance(meta, dict) else None
                core = {k: v for k, v in meta.items() if k != "index_sha256"} if isinstance(meta, dict) else {}
                if (isinstance(meta, dict)
                        and meta.get("schema") == "aesthetic-source-ref-index/v1"
                        and isinstance(index_checksum, str)
                        and hashlib.sha256(_canonical(core)).hexdigest() == index_checksum
                        and meta.get("source_ref") == source_ref
                        and meta.get("dataset_hash") == digest
                        and meta.get("snapshot_size") == path.stat().st_size):
                    actual = _sha256_file(path)
                    if actual == meta.get("snapshot_sha256"):
                        return {"source_ref": source_ref,
                                "snapshot_ref": meta["snapshot_ref"],
                                "provenance_status": meta.get("provenance_status", "source_frozen")}
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            pass
        # Upgrade legacy frozen references once. This performs full JSON and
        # canonical dataset verification before writing the small index.
        try:
            raw = path.read_bytes()
            doc = json.loads(raw.decode("utf-8"))
            actual_dataset_hash = hashlib.sha256(_canonical(doc.get("dataset"))).hexdigest()
            if (not isinstance(doc, dict) or doc.get("source_ref") != source_ref
                    or doc.get("dataset_hash") != digest or actual_dataset_hash != digest):
                return None
            if expected_dataset_hash is not None and doc.get("dataset_hash") != expected_dataset_hash:
                return None
            status = doc.get("provenance_status", "source_frozen")
            raw_hash = hashlib.sha256(raw).hexdigest()
            self._write_source_ref_index(source_ref, digest, status,
                                         snapshot_sha256=raw_hash, snapshot_size=len(raw))
            if _sha256_file(path) != raw_hash:
                return None
            return {"source_ref": source_ref, "snapshot_ref": doc["snapshot_ref"],
                    "provenance_status": status}
        except Exception:
            return None

    def _source_ref_index_path(self, digest: str) -> Path:
        root = self.source_ref_cache or (self.root / "source_ref_index")
        return root / (digest + ".source")

    def _write_source_ref_index(self, source_ref: str, digest: str, status: str, *,
                                snapshot_sha256: str, snapshot_size: int) -> None:
        if self.source_ref_cache is None:
            return
        path = self.sources / (digest + ".json")
        meta_path = self._source_ref_index_path(digest)
        if not _safe_directory(self.source_ref_cache) or not _regular_file(path):
            return
        try:
            if path.stat().st_size != snapshot_size or _sha256_file(path) != snapshot_sha256:
                return
            core = {"schema": "aesthetic-source-ref-index/v1", "source_ref": source_ref,
                    "snapshot_ref": "snap_" + digest, "dataset_hash": digest,
                    "snapshot_size": snapshot_size, "snapshot_sha256": snapshot_sha256,
                    "provenance_status": status}
            raw = _canonical({**core, "index_sha256": hashlib.sha256(_canonical(core)).hexdigest()})
            lock = self.budget.locked() if self.budget is not None and hasattr(self.budget, "locked") else self._lock
            with lock:
                if not _safe_directory(self.source_ref_cache):
                    return
                if meta_path.is_symlink() or (meta_path.exists() and not _regular_file(meta_path)):
                    return
                if self.budget is not None and not self.budget.reserve(meta_path, len(raw)):
                    return
                self.source_ref_cache.mkdir(parents=True, exist_ok=True)
                fd, name = tempfile.mkstemp(prefix=".source-", suffix=".tmp", dir=self.source_ref_cache)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
                    if not _regular_file(Path(name)) or not _safe_directory(self.source_ref_cache):
                        return
                    os.replace(name, meta_path)
                finally:
                    try: os.unlink(name)
                    except OSError: pass
        except (OSError, ValueError, RuntimeError):
            return

    def read_source(self, source_ref: str) -> dict[str, Any]:
        digest = _digest_ref(source_ref, "src_")
        path = self.sources / (digest + ".json")
        if not _safe_directory(self.sources) or not _regular_file(path):
            raise ValueError("source snapshot is missing or unsafe")
        doc = _read_json(path)
        actual = hashlib.sha256(_canonical(doc.get("dataset"))).hexdigest()
        if (doc.get("source_ref") != source_ref or doc.get("dataset_hash") != digest
                or actual != digest):
            raise ValueError("source reference integrity check failed")
        return doc

    def bind_queue_sources(self, day: str, batch: int, mappings: dict[str, dict[str, str]]) -> None:
        """Persist source refs beside a legacy queue without changing the queue file."""
        key = _queue_key(day, batch)
        path = self.queue_refs / (key + ".json")
        with self._lock:
            doc = (_read_json(path) if path.is_file() else
                   {"schema": "aesthetic-queue-sources/v1", "date": day,
                    "batch": int(batch), "items": {}})
            items = doc.setdefault("items", {})
            for item_id, ref in mappings.items():
                if item_id not in items:
                    items[item_id] = ref
            _write_json(path, doc)

    def queue_source(self, day: str, batch: int, item_id: str) -> dict[str, str] | None:
        path = self.queue_refs / (_queue_key(day, batch) + ".json")
        if not path.is_file():
            return None
        doc = _read_json(path)
        value = doc.get("items", {}).get(item_id)
        return value if isinstance(value, dict) else None

    def create(self, *, day: str, batch: int, item: dict[str, Any], source: dict[str, str],
               interpretation_id: str | None, interpretations: list[dict[str, Any]],
               ma_config: dict[str, Any], position: int | None = None) -> dict[str, Any]:
        choices = {str(x.get("interpretation_id", x.get("id"))): x for x in interpretations
                   if isinstance(x, dict) and x.get("interpretation_id", x.get("id")) is not None}
        chosen_id = interpretation_id or (next(iter(choices)) if choices else "default")
        if interpretation_id is not None and chosen_id not in choices:
            raise ValueError("interpretation_id does not match this candidate")
        selected = choices.get(chosen_id, {})
        machine = selected.get("annotations", {})
        if not isinstance(machine, dict):
            machine = {}
        machine = {k: v for k, v in machine.items() if k not in ("category", "outcome", "note", "ma_points")}
        machine_points = selected.get("ma_points", selected.get("annotations", {}).get("ma_points", []))
        capture_ref = "cap_" + hashlib.sha256(
            f"{day}|{int(batch)}|{item['id']}|{chosen_id}".encode("utf-8")).hexdigest()[:32]
        path = self.records / (capture_ref[4:] + ".json")
        with self._lock:
            if path.is_file():
                return self.public_record(_read_json(path))
            initial = _empty_annotations(item, ma_config)
            doc = {"schema": "aesthetic-capture/v1", "capture_ref": capture_ref,
                   "source_ref": source["source_ref"], "snapshot_ref": source["snapshot_ref"],
                   "decision_time": item["time"], "date": day, "batch": int(batch),
                   "item_id": item["id"], "candidate_id": item["id"],
                   "direction": item["direction"],
                   "interpretation_id": chosen_id, "provenance_status": source["provenance_status"],
                   "machine_annotations": machine, "machine_ma_points": machine_points,
                   "roles": selected.get("roles", machine.get("roles")),
                   "k_match": selected.get("k_match", machine.get("k_match")),
                   "k_similarity": selected.get("k_similarity", machine.get("k_similarity")),
                   "k_provenance": selected.get("k_provenance", machine.get("k_provenance")),
                   "interpretations": interpretations, "ma_config": ma_config,
                   "display_ma_config": selected.get("display_ma_config", ma_config),
                   "position": position, "return_context": {"date": day, "batch": int(batch),
                   "item_id": item["id"], "position": position, "interpretation_id": chosen_id},
                   "annotations": initial,
                   "created_at": _utcnow()}
            _write_json(path, doc)
        return self.public_record(doc)

    def get(self, capture_ref: str) -> dict[str, Any]:
        doc = self._load_capture(capture_ref)
        events = self._events(capture_ref)
        latest = events[-1]["request"]["annotations"] if events else doc["annotations"]
        review = events[-1]["request"] if events else {"pattern_fit": None, "explanation_fit": None,
                                                         "timing": None, "note": ""}
        return {**self.public_record(doc), "annotations": latest, "revision": len(events),
                "interpretations": doc.get("interpretations", []), "ma_config": doc.get("ma_config", {}),
                "review_feedback": {k: review.get(k) for k in ("pattern_fit", "explanation_fit", "timing", "note")}}

    def get_capture(self, capture_ref: str) -> dict[str, Any]:
        """Compatibility name used by the frozen Lab service."""
        return self.get(capture_ref)

    def feedback(self, capture_ref: str, body: dict[str, Any], dataset: dict[str, Any]) -> dict[str, Any]:
        if not isinstance(body, dict):
            raise ValueError("feedback body must be an object")
        if set(body) - {"request_id", "expected_revision", "annotations", "pattern_fit", "explanation_fit", "timing", "note"}:
            raise ValueError("feedback contains unsupported fields")
        request_id = body.get("request_id")
        if not isinstance(request_id, str) or not request_id.strip() or len(request_id) > 200:
            raise ValueError("request_id is required")
        expected = body.get("expected_revision")
        if type(expected) is not int or expected < 0:
            raise ValueError("expected_revision must be a non-negative integer")
        pattern = body.get("pattern_fit")
        explanation = body.get("explanation_fit")
        timing = body.get("timing")
        if pattern not in (*SHAPE_FIT, None) or explanation not in (*SHAPE_FIT, None):
            raise ValueError("pattern_fit and explanation_fit must be match, mismatch, uncertain, or null")
        if timing not in (*TIMING, None):
            raise ValueError("timing must be on_time, too_early, too_late, uncertain, or null")
        note = body.get("note", "")
        if not isinstance(note, str) or len(note) > 5000:
            raise ValueError("note must be a string of at most 5000 characters")
        capture = self._load_capture(capture_ref)
        annotations = _validate_annotations(body.get("annotations"), dataset, capture["decision_time"])
        if annotations.get("direction") not in (None, capture["direction"]):
            raise ValueError("annotations.direction cannot change candidate identity")
        if annotations.get("ma_config") not in (None, capture.get("ma_config")):
            raise ValueError("annotations.ma_config cannot change capture identity")
        event_body = {"request_id": request_id, "expected_revision": expected,
                      "annotations": annotations, "pattern_fit": pattern,
                      "explanation_fit": explanation, "timing": timing, "note": note}
        with self._write_lock():
            events = self._events(capture_ref)
            existing = next((e for e in events if e.get("request_id") == request_id), None)
            if existing:
                old_request = existing.get("request", {})
                if {k: old_request.get(k) for k in event_body} != event_body:
                    raise ValueError("request_id was already used with different feedback")
                context = self._return_context(capture_ref)
                return {"saved": True, "review_event_id": existing["event_id"],
                        "revision": existing["revision"], "return_context": context,
                        "return_url": _return_url(context)}
            revision = len(events)
            if expected != revision:
                raise RevisionConflict(revision)
            event = {"event_id": "evt_" + hashlib.sha256(f"{capture_ref}|{request_id}".encode()).hexdigest()[:24],
                     "request_id": request_id, "revision": revision + 1, "request": event_body,
                     "sync_intent_version": "capture-label-projection/v1",
                     "created_at": _utcnow()}
            path = self._event_path(capture_ref)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n")
                stream.flush()
            context = self._return_context(capture_ref)
            return {"saved": True, "review_event_id": event["event_id"],
                    "revision": revision + 1, "return_context": context,
                    "return_url": _return_url(context)}

    def feedback_events(self, capture_ref: str) -> list[dict[str, Any]]:
        return self._events(capture_ref)

    def _load_capture(self, capture_ref: str) -> dict[str, Any]:
        suffix = _digest_ref(capture_ref, "cap_", 32)
        return _read_json(self.records / (suffix + ".json"))

    def _event_path(self, capture_ref: str) -> Path:
        suffix = _digest_ref(capture_ref, "cap_", 32)
        return self.records / (suffix + ".events.jsonl")

    def _events(self, capture_ref: str) -> list[dict[str, Any]]:
        path = self._event_path(capture_ref)
        if not path.is_file():
            return []
        output = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                value = json.loads(line)
                if isinstance(value, dict):
                    output.append(value)
        return output

    def _return_context(self, capture_ref: str) -> dict[str, Any]:
        doc = self._load_capture(capture_ref)
        context = doc.get("return_context") or {}
        return {"date": doc["date"], "batch": doc["batch"], "item_id": doc["item_id"],
                "position": doc.get("position"), "interpretation_id": doc["interpretation_id"],
                **{k: v for k, v in context.items() if k not in ("date", "batch", "item_id", "position", "interpretation_id")}}

    @staticmethod
    def public_record(doc: dict[str, Any]) -> dict[str, Any]:
        return {k: doc[k] for k in ("capture_ref", "source_ref", "snapshot_ref", "decision_time",
                                     "date", "batch", "candidate_id", "item_id", "direction",
                                     "provenance_status", "return_context", "interpretation_id",
                                     "machine_annotations", "machine_ma_points", "annotations", "created_at",
                                     "roles", "k_match", "k_similarity", "k_provenance", "ma_config",
                                     "display_ma_config") if k in doc}


class RevisionConflict(ValueError):
    status_code = 409

    def __init__(self, revision: int):
        self.revision = revision
        super().__init__(f"stale revision; current revision is {revision}")


def _digest_ref(value: Any, prefix: str, length: int = 64) -> str:
    if not isinstance(value, str) or not value.startswith(prefix):
        raise ValueError("invalid reference")
    suffix = value[len(prefix):]
    if len(suffix) != length or any(c not in "0123456789abcdef" for c in suffix):
        raise ValueError("invalid reference")
    return suffix


def _queue_key(day: str, batch: int) -> str:
    if not isinstance(day, str) or len(day) != 10 or type(batch) is not int or batch < 1:
        raise ValueError("invalid queue identity")
    return hashlib.sha256(f"{day}|{batch}".encode()).hexdigest()


def _empty_annotations(item: dict[str, Any], ma_config: dict[str, Any]) -> dict[str, Any]:
    return {"context": None, "entry_ma": None, "entry_candles": None,
            "entry_stop_loss": None, "add_position_points": [], "add_position_stop_losses": [],
            "ma_segments": [], "main_judgment_time": item["time"], "entry_time": item["time"],
            "entry_price_mode": "close", "exit_ma": None, "exit_candles": None,
            "exit_time": None, "exit_price_mode": "close", "direction": item["direction"],
            "ma_config": ma_config, "entry_region": None,
            "research_meta": {"family": "", "groups": [], "main_ma": [], "aux_ma": [], "event_id": "", "hypotheses": ""}}


def _validate_annotations(value: Any, dataset: dict[str, Any], cutoff: Any) -> dict[str, Any]:
    from quality import gap_before_row, valid_row
    if not isinstance(value, dict) or set(value) - set(ANNOTATION_FIELDS):
        raise ValueError("annotations contains unsupported fields")
    annotations = dict(value)
    rows = dataset.get("bars")
    if not isinstance(rows, list):
        raise ValueError("frozen bars are unavailable")
    by_time: dict[str, tuple[int, dict[str, Any]]] = {}
    for index, row in enumerate(rows):
        if isinstance(row, dict) and row.get("time") is not None:
            by_time[str(row["time"])] = (index, row)
    decision = by_time.get(str(cutoff))
    if not decision or decision[1].get("is_complete") is not True or not valid_row(decision[1], research_context=True):
        raise ValueError("decision time must match a completed valid frozen bar")
    limit = decision[0]

    def anchor(value: Any, field: str) -> tuple[int, dict[str, Any]]:
        found = by_time.get(str(value))
        if value is None or not found:
            raise ValueError(f"{field} must match a frozen bar")
        if found[0] > limit:
            raise ValueError(f"{field} cannot be after decision_time")
        if found[1].get("is_complete") is not True or not valid_row(found[1], research_context=True):
            raise ValueError(f"{field} must match a completed valid bar")
        return found

    def span(first: int, last: int, field: str) -> None:
        if first > last:
            raise ValueError(f"{field} time range is invalid")
        for index in range(first, last + 1):
            if rows[index].get("is_complete") is not True or not valid_row(rows[index], research_context=True):
                raise ValueError(f"{field} spans an incomplete or invalid bar")
            if index > first and gap_before_row(rows[index]) is True:
                raise ValueError(f"{field} spans a data gap")

    for field in BOX_FIELDS:
        box = annotations.get(field)
        validate_box(box, field)
        if isinstance(box, dict):
            first = anchor(box.get("start_time"), field + ".start_time")[0]
            last = anchor(box.get("end_time"), field + ".end_time")[0]
            span(first, last, field)
    line = annotations.get("entry_stop_loss")
    validate_line(line, "entry_stop_loss")
    if isinstance(line, dict):
        first = anchor(line.get("start_time"), "entry_stop_loss.start_time")[0]
        last = anchor(line.get("end_time"), "entry_stop_loss.end_time")[0]
        span(first, last, "entry_stop_loss")
        if line.get("reference_time") is not None:
            anchor(line["reference_time"], "entry_stop_loss.reference_time")
    for field in ("entry_time", "main_judgment_time", "exit_time"):
        if annotations.get(field) is not None:
            anchor(annotations[field], field)
    points = annotations.get("add_position_points", [])
    if not isinstance(points, list) or len(points) > 100:
        raise ValueError("add_position_points must be an array of at most 100 items")
    for i, point in enumerate(points):
        if not isinstance(point, dict):
            raise ValueError(f"invalid add_position_points[{i}]")
        anchor(point.get("time"), f"add_position_points[{i}].time")
        anchor(point.get("reference_time"), f"add_position_points[{i}].reference_time")
        if not _finite(point.get("price")):
            raise ValueError(f"invalid add_position_points[{i}].price")
    from schema import validate_add_position_annotations
    validate_add_position_annotations(annotations)
    for i, line in enumerate(annotations.get("add_position_stop_losses", [])):
        first = anchor(line.get("start_time"), f"add_position_stop_losses[{i}].start_time")[0]
        last = anchor(line.get("end_time"), f"add_position_stop_losses[{i}].end_time")[0]
        span(first, last, f"add_position_stop_losses[{i}]")
        anchor(line.get("reference_time"), f"add_position_stop_losses[{i}].reference_time")
    segments = annotations.get("ma_segments", [])
    if not isinstance(segments, list) or len(segments) > 100:
        raise ValueError("ma_segments must be an array of at most 100 items")
    from ma_annotations import validate_ma_segments
    validate_ma_segments(segments, purpose="entry", research_object="ma")
    for i, segment in enumerate(segments):
        first = anchor(segment.get("start_time"), f"ma_segments[{i}].start_time")[0]
        last = anchor(segment.get("end_time"), f"ma_segments[{i}].end_time")[0]
        span(first, last, f"ma_segments[{i}]")
    if annotations.get("direction") not in (None, "long", "short"):
        raise ValueError("invalid direction")
    for field in ("entry_price_mode", "exit_price_mode"):
        if annotations.get(field) not in (None, "open", "close"):
            raise ValueError(f"invalid {field}")
    return {field: annotations[field] for field in ANNOTATION_FIELDS if field in annotations}


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _return_url(context: dict[str, Any], *, resume: str | None = None) -> str:
    from urllib.parse import urlencode
    values = {"date": context["date"], "batch": context["batch"],
              "item": context["item_id"], "interpretation": context["interpretation_id"]}
    if resume == "next":
        values["resume"] = "next"
    return "/aesthetic.html?" + urlencode(values)
