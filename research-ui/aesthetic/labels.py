"""Append-only aesthetic label log with undo.

Each line of ``labels.jsonl`` is one event.  A ``label`` event carries a frozen
copy of the candidate (time, direction, pair, features, queue source) so the
training set never depends on regenerating the pool.  ``undo`` withdraws the
most recent still-effective label event.  Nothing is rewritten in place.
"""
from __future__ import annotations

import json
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

LABELS = ("like", "dislike", "unsure")
REASONS = ("背景趋势不足", "调整太深", "调整太短", "恢复未确认", "均线缠绕", "位置太晚", "其他")
CANDIDATE_KEYS = ("id", "contract_id", "timeframe", "dataset_id", "time", "index", "direction", "s_period", "cross_period", "pair", "features")

_lock = threading.Lock()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class LabelLog:
    def __init__(self, path: Path):
        self.path = Path(path)

    def events(self) -> list[dict[str, Any]]:
        if not self.path.is_file():
            return []
        return [json.loads(line) for line in self.path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def _append(self, event: dict[str, Any]) -> dict[str, Any]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, ensure_ascii=False, allow_nan=False) + "\n")
        return event

    def add(self, candidate: dict[str, Any], label: str, *, reason: str | None = None, note: str = "",
            queue_date: str | None = None, queue_source: str | None = None,
            queue_batch: int | None = None) -> dict[str, Any]:
        if label not in LABELS:
            raise ValueError(f"label must be one of {LABELS}")
        if label == "dislike":
            if reason not in REASONS:
                raise ValueError("dislike requires a reason")
        elif reason is not None:
            raise ValueError("reason is only for dislike")
        if not isinstance(note, str) or len(note) > 2000:
            raise ValueError("note must be a string up to 2000 characters")
        frozen = {k: candidate[k] for k in CANDIDATE_KEYS if k in candidate}
        if "id" not in frozen or "features" not in frozen:
            raise ValueError("candidate id and features are required")
        event = {"event_id": uuid.uuid4().hex, "action": "label", "created_at": _now(),
                 "candidate": frozen, "label": label, "reason": reason, "note": note,
                 "queue_date": queue_date, "queue_source": queue_source}
        if queue_batch is not None:
            batch = int(queue_batch)
            if batch < 1:
                raise ValueError("queue batch must be positive")
            event["queue_batch"] = batch
        with _lock:
            return self._append(event)

    def undo(self) -> dict[str, Any] | None:
        with _lock:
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
