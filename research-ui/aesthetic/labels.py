"""Append-only aesthetic label log with idempotent external feedback and undo."""
from __future__ import annotations

import json
import threading
from contextlib import contextmanager
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LABELS = ("like", "dislike", "unsure")
REASONS = ("背景趋势不足", "调整太深", "调整太短", "恢复未确认", "均线缠绕", "位置太晚", "其他")
CANDIDATE_KEYS = ("id", "contract_id", "timeframe", "dataset_id", "time", "index", "direction",
                  "s_period", "cross_period", "pair", "features", "roles", "k_match", "k_similarity",
                  "k_provenance", "k_match_reason", "k_status", "k_bars", "k_template_id",
                  "k_template_version", "training_override", "feature_version", "training_source")
_lock = threading.RLock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LabelLog:
    def __init__(self, path: Path):
        self.path = Path(path)

    @contextmanager
    def _write_lock(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with _lock, (self.path.with_suffix(self.path.suffix + ".lock")).open("a+b") as lock_file:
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

    def events(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _append(self, event: dict[str, Any]) -> dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
            fh.flush()
        return event

    def event_for_external_id(self, external_event_id: str) -> dict[str, Any] | None:
        return next((e for e in self.events() if e.get("action") in ("label", "projection_superseded")
                     and e.get("external_event_id") == external_event_id), None)

    def add(self, candidate: dict[str, Any], label: str, *, reason: str | None = None, note: str = "",
            queue_date: str | None = None, queue_source: str | None = None,
            queue_batch: int | None = None, external_event_id: str | None = None,
            training_override: dict[str, Any] | None = None,
            source_created_at: str | None = None) -> dict[str, Any]:
        if label not in LABELS:
            raise ValueError(f"label must be one of {LABELS}")
        if label == "dislike":
            if reason not in REASONS:
                raise ValueError("dislike requires a reason")
        elif reason is not None:
            raise ValueError("reason is only for dislike")
        if not isinstance(note, str) or len(note) > 2000:
            raise ValueError("note must be a string up to 2000 characters")
        if external_event_id is not None and (not isinstance(external_event_id, str) or not external_event_id):
            raise ValueError("external_event_id must be a non-empty string")
        frozen = {k: candidate[k] for k in CANDIDATE_KEYS if k in candidate}
        if "id" not in frozen or "features" not in frozen:
            raise ValueError("candidate id and features are required")
        with self._write_lock():
            # External events are idempotent over the entire append-only history, including undone events.
            if external_event_id is not None:
                old = self.event_for_external_id(external_event_id)
                if old:
                    return old
            elif training_override is None:
                current = self.current().get(frozen["id"])
                if current and current["candidate"].get("training_override"):
                    frozen["training_override"] = current["candidate"]["training_override"]
            if training_override is not None:
                frozen["training_override"] = training_override
            if external_event_id is not None and source_created_at:
                newer = self.current().get(frozen["id"])
                newer_source_time = (newer or {}).get("source_created_at") or (newer or {}).get("created_at", "")
                if newer and str(newer_source_time) > str(source_created_at):
                    projection = {"event_id": uuid.uuid4().hex, "action": "projection_superseded",
                                  "created_at": _now(), "external_event_id": external_event_id,
                                  "source_created_at": source_created_at, "candidate": frozen,
                                  "label": label, "reason": reason, "note": note,
                                  "queue_date": queue_date, "queue_source": queue_source}
                    if queue_batch is not None:
                        projection["queue_batch"] = int(queue_batch)
                    return self._append(projection)
            event = {"event_id": uuid.uuid4().hex, "action": "label", "created_at": _now(),
                     "candidate": frozen, "label": label, "reason": reason, "note": note,
                     "queue_date": queue_date, "queue_source": queue_source}
            if external_event_id is not None:
                event["external_event_id"] = external_event_id
            if source_created_at is not None:
                event["source_created_at"] = source_created_at
            if queue_batch is not None:
                batch = int(queue_batch)
                if batch < 1:
                    raise ValueError("queue batch must be positive")
                event["queue_batch"] = batch
            return self._append(event)

    def undo(self) -> dict[str, Any] | None:
        with self._write_lock():
            effective = self._effective_events()
            if not effective:
                return None
            target = effective[-1]
            self._append({"event_id": uuid.uuid4().hex, "action": "undo", "created_at": _now(),
                          "target_event_id": target["event_id"]})
            return target

    def _effective_events(self) -> list[dict[str, Any]]:
        stack: list[dict[str, Any]] = []
        for e in self.events():
            if e.get("action") == "label":
                stack.append(e)
            elif e.get("action") == "undo":
                stack = [x for x in stack if x["event_id"] != e.get("target_event_id")]
        return stack

    def current(self) -> dict[str, dict[str, Any]]:
        """Latest effective label per candidate id."""
        out: dict[str, dict[str, Any]] = {}
        for e in self._effective_events():
            out[e["candidate"]["id"]] = e
        return out
