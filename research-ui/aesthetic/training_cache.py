"""Bounded persistent cache for complete, refreshed training entries.

The cache stores the full entry objects consumed by the scorer and queue
builder. A hit is accepted only for the caller's content-derived input key.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .candidate_cache import MAX_BYTES, _regular_file, _safe_directory


_FILE = re.compile(r"^[0-9a-f]{64}\.training$")


@contextmanager
def _write_lock(root: Path):
    path = root / ".training-cache.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as stream:
        try:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX)
        except ImportError:  # pragma: no cover - Windows fallback
            fcntl = None
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(stream.fileno(), fcntl.LOCK_UN)


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=True).encode("utf-8")


def _read_payload(path: Path, maximum: int) -> dict[str, Any] | None:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > maximum:
            return None
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(maximum + 1)
        if len(raw) > maximum:
            return None
        value = json.loads(raw.decode("utf-8"))
        return value if isinstance(value, dict) else None
    finally:
        os.close(fd)


class TrainingCache:
    """Store refreshed entries under a shared cache budget when one is given."""

    def __init__(self, root: Path, budget=None):
        self.root = Path(root)
        self.budget = budget
        self._safe_root = _safe_directory(self.root)
        if self._safe_root:
            try:
                self.root.mkdir(parents=True, exist_ok=True)
            except OSError:
                self._safe_root = False
        if budget is not None and hasattr(budget, "register"):
            budget.register(self.root)

    @staticmethod
    def key(inputs: Any) -> str:
        return hashlib.sha256(_canonical(inputs)).hexdigest()

    def get(self, key: str) -> list[dict[str, Any]] | None:
        if not re.fullmatch(r"[0-9a-f]{64}", str(key)):
            return None
        if not self._safe_root or not _safe_directory(self.root):
            return None
        path = self.root / f"{key}.training"
        try:
            maximum = int(getattr(self.budget, "limit_bytes", MAX_BYTES))
            payload = _read_payload(path, maximum)
            if payload is None:
                return None
            entries = payload.get("entries")
            if (payload.get("schema") != "aesthetic-training-cache/v1"
                    or payload.get("key") != key or not isinstance(entries, list)
                    or any(not isinstance(row, dict) for row in entries)):
                return None
            digest = hashlib.sha256(_canonical(entries)).hexdigest()
            if payload.get("entries_sha256") != digest:
                return None
            return entries
        except (OSError, ValueError, TypeError):
            return None

    def put(self, key: str, entries: list[dict[str, Any]]) -> bool:
        if not re.fullmatch(r"[0-9a-f]{64}", str(key)):
            return False
        path = self.root / f"{key}.training"
        try:
            payload = {"schema": "aesthetic-training-cache/v1", "key": key,
                       "entries_sha256": hashlib.sha256(_canonical(entries)).hexdigest(),
                       "entries": entries}
            raw = _canonical(payload)
        except (TypeError, ValueError):
            return False
        try:
            if not self._safe_root or not _safe_directory(self.root):
                return False
            lock_path = self.root / ".training-cache.lock"
            if lock_path.is_symlink() or (lock_path.exists() and not _regular_file(lock_path)):
                return False
            lock = self.budget.locked() if self.budget is not None and hasattr(self.budget, "locked") \
                else _write_lock(self.root)
            with lock:
                if not _safe_directory(self.root) or lock_path.is_symlink():
                    return False
                if path.exists() and not _regular_file(path):
                    return False
                if self.budget is not None and not self.budget.reserve(path, len(raw)):
                    # Only this module's own, regular cache files are disposable.
                    # Never follow symlinks or touch unrelated cache families.
                    for stale in self.root.iterdir():
                        if stale != path and _FILE.fullmatch(stale.name) and _regular_file(stale):
                            try:
                                stale.unlink()
                            except OSError:
                                pass
                    if not self.budget.reserve(path, len(raw)):
                        return False
                elif self.budget is None:
                    pass
                fd, temporary = tempfile.mkstemp(prefix=".training-", suffix=".tmp", dir=self.root)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    if not _regular_file(Path(temporary)) or not _safe_directory(self.root):
                        return False
                    os.replace(temporary, path)
                    return True
                finally:
                    try:
                        os.unlink(temporary)
                    except OSError:
                        pass
        except (OSError, RuntimeError):
            return False
