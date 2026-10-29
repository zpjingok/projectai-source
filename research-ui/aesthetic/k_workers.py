"""Spawn-safe, read-only workers for bounded K candidate enrichment.

Workers receive one frozen template bundle and a dataset-local batch. They do
not create SourceSession, cache budgets, loaders, or writers.
"""
from __future__ import annotations

import hashlib
import json
import os
from collections import OrderedDict
from pathlib import Path
import stat
import zlib
from typing import Any

from .candidate_cache import _regular_file, _safe_directory
from .source_cache import _SOURCE_CHUNK_ROWS, _SOURCE_MAGIC, _canonical

_MAX_WORKER_WINDOW_CACHE_ESTIMATE = 32 * 1024 * 1024
_MAX_WORKER_WINDOW_CACHE_CHUNKS = 2048
_MAX_SOURCE_CHUNK_RAW = 16 * 1024 * 1024
_MAX_TASK_CANDIDATES = 60
K_WORKER_TASK_SCHEMA = "k-worker-task/v1"
K_WORKER_RESULT_SCHEMA = "k-worker-result/v1"
K_WORKER_VERSION = "k-worker/v1"
_WORKER_BUNDLE: dict[str, Any] | None = None
_WORKER_CHUNKS: OrderedDict[tuple[str, int], tuple[list[dict[str, Any]], int]] = OrderedDict()
_WORKER_CHUNK_CACHE_BYTES = 0


def init_worker(bundle: dict[str, Any]) -> None:
    """Initialize one spawned process with its private, read-only bundle copy."""
    global _WORKER_BUNDLE, _WORKER_CHUNKS, _WORKER_CHUNK_CACHE_BYTES
    _WORKER_BUNDLE = bundle
    _WORKER_CHUNKS = OrderedDict()
    _WORKER_CHUNK_CACHE_BYTES = 0


class ReadOnlySourceChunks:
    """Read verified ranges from one already validated source-cache descriptor."""

    def __init__(self, descriptor: dict[str, Any]):
        self.descriptor = descriptor
        self.stream = None
        self.header: dict[str, Any] | None = None
        self.header_size = None
        self.payload_base = None
        self.file_size = None
        self.usable = False

    def __enter__(self):
        try:
            self._open_verified()
        except (OSError, EOFError, UnicodeError, ValueError, TypeError,
                AttributeError, OverflowError, json.JSONDecodeError):
            self.close()
            self.usable = False
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    def close(self):
        stream, self.stream = self.stream, None
        if stream is not None:
            stream.close()

    def _open_verified(self):
        descriptor = self.descriptor
        root_text, path_text = descriptor.get("cache_root"), descriptor.get("source_path")
        expected_header = descriptor.get("source_header")
        expected_size = descriptor.get("source_header_size")
        if (not isinstance(root_text, str) or not isinstance(path_text, str)
                or not isinstance(expected_header, dict) or type(expected_size) is not int
                or expected_size < 0):
            return
        root, path = Path(root_text), Path(path_text)
        if ".." in root.parts or ".." in path.parts:
            return
        root_abs, path_abs = Path(os.path.abspath(root)), Path(os.path.abspath(path))
        try:
            if (path_abs.parent != root_abs or not _safe_directory(root_abs)
                    or not _safe_directory(path_abs.parent) or not _regular_file(path_abs)):
                return
            path_abs.relative_to(root_abs)
        except (OSError, ValueError):
            return
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        fd = os.open(path_abs, flags)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                return
            stream = os.fdopen(fd, "rb")
            fd = -1
            self.stream = stream
            if stream.read(len(_SOURCE_MAGIC)) != _SOURCE_MAGIC:
                stream.close()
                return
            size_raw = stream.read(4)
            if len(size_raw) != 4 or int.from_bytes(size_raw, "big") != expected_size:
                stream.close()
                return
            header_hash = stream.read(32)
            raw_header = stream.read(expected_size)
            if (len(header_hash) != 32 or len(raw_header) != expected_size
                    or hashlib.sha256(raw_header).digest() != header_hash):
                stream.close()
                return
            header = json.loads(raw_header.decode("utf-8"))
            if header != expected_header:
                stream.close()
                return
            if (header.get("dataset_hash") != descriptor.get("dataset_hash")
                    or header.get("metadata") != descriptor.get("metadata")
                    or header.get("bars_count") != descriptor.get("bars_count")
                    or header.get("fast_k_window_supported") is not True
                    or header.get("chunk_rows") != _SOURCE_CHUNK_ROWS
                    or not isinstance(header.get("chunks"), list)):
                stream.close()
                return
            payload_base = len(_SOURCE_MAGIC) + 4 + 32 + expected_size
            if payload_base > info.st_size:
                stream.close()
                return
            self.header = header
            self.header_size = expected_size
            self.payload_base = payload_base
            self.file_size = info.st_size
            self.usable = True
        finally:
            if fd >= 0:
                os.close(fd)

    def read_ranges(self, ranges: list[tuple[int, int]]) -> list[list[dict[str, Any]]] | None:
        if not self.usable or self.stream is None or self.header is None:
            return None
        global _WORKER_CHUNK_CACHE_BYTES
        try:
            bars_count = self.header["bars_count"]
            normalized = []
            requested_rows = 0
            needed: set[int] = set()
            for start, end in ranges:
                if (type(start) is not int or type(end) is not int or start < 0
                        or end < start or end >= bars_count):
                    return None
                requested_rows += end - start + 1
                if requested_rows > 102:
                    return None
                normalized.append((start, end))
                needed.update(range(start // _SOURCE_CHUNK_ROWS,
                                    end // _SOURCE_CHUNK_ROWS + 1))
            output = [[None] * (end - start + 1) for start, end in normalized]
            for chunk_no in sorted(needed):
                cache_key = (str(self.descriptor.get("source_token")), chunk_no)
                cached = _WORKER_CHUNKS.get(cache_key)
                if cached is not None:
                    _WORKER_CHUNKS.move_to_end(cache_key)
                    chunk_rows = cached[0]
                else:
                    chunk_rows = self._read_chunk(chunk_no)
                    if chunk_rows is None:
                        return None
                    chunk = self.header["chunks"][chunk_no]
                    estimate = max(1, int(chunk["raw_length"]) * 4)
                    if estimate <= _MAX_WORKER_WINDOW_CACHE_ESTIMATE:
                        _WORKER_CHUNKS[cache_key] = (chunk_rows, estimate)
                        _WORKER_CHUNK_CACHE_BYTES += estimate
                        while (_WORKER_CHUNK_CACHE_BYTES > _MAX_WORKER_WINDOW_CACHE_ESTIMATE
                               or len(_WORKER_CHUNKS) > _MAX_WORKER_WINDOW_CACHE_CHUNKS):
                            _, (_, removed) = _WORKER_CHUNKS.popitem(last=False)
                            _WORKER_CHUNK_CACHE_BYTES -= removed
                chunk_start = chunk_no * _SOURCE_CHUNK_ROWS
                chunk_end = chunk_start + len(chunk_rows) - 1
                for range_i, (start, end) in enumerate(normalized):
                    overlap_start, overlap_end = max(start, chunk_start), min(end, chunk_end)
                    if overlap_start > overlap_end:
                        continue
                    for absolute_i in range(overlap_start, overlap_end + 1):
                        output[range_i][absolute_i - start] = chunk_rows[absolute_i - chunk_start]
            if any(any(row is None or not isinstance(row, dict) for row in selected)
                   for selected in output):
                return None
            return output
        except (OSError, EOFError, UnicodeError, ValueError, TypeError,
                AttributeError, OverflowError, zlib.error, json.JSONDecodeError):
            return None

    def _read_chunk(self, chunk_no: int) -> list[dict[str, Any]] | None:
        assert self.stream is not None and self.header is not None
        chunks = self.header["chunks"]
        if not 0 <= chunk_no < len(chunks):
            return None
        chunk = chunks[chunk_no]
        offset, length = chunk.get("offset"), chunk.get("length")
        raw_length, row_count = chunk.get("raw_length"), chunk.get("rows")
        expected_rows = min(_SOURCE_CHUNK_ROWS,
                            self.header["bars_count"] - chunk_no * _SOURCE_CHUNK_ROWS)
        if (type(offset) is not int or type(length) is not int or type(raw_length) is not int
                or type(row_count) is not int or offset < 0 or length <= 0
                or length > _MAX_SOURCE_CHUNK_RAW + 65536
                or raw_length < 0 or raw_length > _MAX_SOURCE_CHUNK_RAW
                or row_count != expected_rows
                or self.payload_base + offset + length > self.file_size):
            return None
        self.stream.seek(self.payload_base + offset)
        compressed = self.stream.read(length)
        if (len(compressed) != length
                or hashlib.sha256(compressed).hexdigest() != chunk.get("sha256")):
            return None
        decoder = zlib.decompressobj()
        raw = decoder.decompress(compressed, raw_length + 1)
        if len(raw) > raw_length or decoder.unconsumed_tail:
            return None
        raw += decoder.flush()
        if (len(raw) != raw_length or not decoder.eof or decoder.unused_data
                or decoder.unconsumed_tail):
            return None
        lines = raw.splitlines()
        if len(lines) != row_count:
            return None
        rows = json.loads((b"[" + b",".join(lines) + b"]").decode("utf-8"))
        return rows if isinstance(rows, list) and len(rows) == row_count else None


def _read_k_evidence_window(reader: ReadOnlySourceChunks, descriptor: dict[str, Any],
                            candidate: dict[str, Any], template_tail: int):
    if (candidate.get("k_window") is not None or type(template_tail) is not int
            or not 1 <= template_tail <= 100):
        return None
    index = candidate.get("index")
    bars_count = descriptor.get("bars_count")
    if type(index) is not int or type(bars_count) is not int or not 0 <= index < bars_count:
        return None
    start = max(0, index - 99)
    tail_start = max(start, index + 1 - template_tail)
    selected = reader.read_ranges([(start, start), (tail_start, index)])
    if not selected or len(selected) != 2 or not selected[0] or not selected[1]:
        return None
    first, tail = selected[0][0], selected[1]
    if tail[-1].get("time") != candidate.get("time"):
        return None
    rows = tail if tail_start == start else [first, *tail]
    dataset = dict(descriptor.get("metadata") or {})
    dataset["bars"] = rows
    return dataset


def run_dataset_task(task: dict[str, Any]) -> dict[str, Any]:
    """Enrich one dataset's candidates; source failures request main fallback."""
    from . import k_evidence

    if _WORKER_BUNDLE is None:
        raise RuntimeError("K worker initializer was not called")
    if (not isinstance(task, dict) or task.get("schema") != K_WORKER_TASK_SCHEMA
            or task.get("worker_version") != K_WORKER_VERSION):
        raise ValueError("unsupported K worker task schema or source version")
    descriptor = task["descriptor"]
    items = task["items"]
    if not isinstance(items, list) or len(items) > _MAX_TASK_CANDIDATES:
        raise ValueError("K worker task must contain at most 60 candidates")
    results = []
    with ReadOnlySourceChunks(descriptor) as reader:
        if not reader.usable:
            return {"schema": K_WORKER_RESULT_SCHEMA, "worker_version": K_WORKER_VERSION,
                    "task_id": task.get("task_id"),
                    "source_token": descriptor.get("source_token"),
                    "dataset_hash": descriptor.get("dataset_hash"), "results": [
                {"ordinal": ordinal, "status": "needs_main_fallback"}
                for ordinal, _candidate in items]}
        for ordinal, candidate in items:
            dataset = _read_k_evidence_window(reader, descriptor, candidate,
                                              task["template_tail"])
            if dataset is None:
                results.append({"ordinal": ordinal, "status": "needs_main_fallback"})
                continue
            try:
                context = k_evidence.prepare_context(dataset)
            except Exception:
                results.append({"ordinal": ordinal, "status": "skip_enrich"})
                continue
            enriched = k_evidence.enrich_candidate(
                candidate, dataset, _WORKER_BUNDLE, context=context)
            results.append({"ordinal": ordinal, "status": "ok", "candidate": enriched})
    return {"schema": K_WORKER_RESULT_SCHEMA, "worker_version": K_WORKER_VERSION,
            "task_id": task.get("task_id"),
            "source_token": descriptor.get("source_token"),
            "dataset_hash": descriptor.get("dataset_hash"), "results": results}


def worker_cache_stats() -> dict[str, int]:
    """Test-only snapshot of bounded worker chunk residency."""
    return {"chunks": len(_WORKER_CHUNKS), "estimated_bytes": _WORKER_CHUNK_CACHE_BYTES,
            "max_chunks": _MAX_WORKER_WINDOW_CACHE_CHUNKS,
            "max_estimated_bytes": _MAX_WORKER_WINDOW_CACHE_ESTIMATE}
