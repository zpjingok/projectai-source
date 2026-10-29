"""Content-backed source context for one isolated queue build.

Normalized rows use a checksummed 16-row chunk index. This lets cache hits
validate every source byte while loading only the candidate's causal K window.
"""
from __future__ import annotations

import hashlib
import importlib
import json
import math
import os
from pathlib import Path
import re
import stat
import tempfile
import zlib
from collections import OrderedDict
from typing import Any, Callable

from .candidate_cache import _exclusive_file_lock, _regular_file, _safe_directory, dataset_signature
from .content_identity import algorithm_fingerprint, computation_signature as dataset_computation_signature

SOURCE_CACHE_VERSION = "normalized-bars-source-v3"
SOURCE_TRANSFORM_VERSION = "data-adapter-normalization-v2"
_SOURCE_MAGIC = b"ASRCC03"
_SOURCE_CHUNK_ROWS = 16
_SOURCE_CACHE_FILE = re.compile(r"^[0-9a-f]{64}\.source$")
_MAX_RESIDENT_ESTIMATE = 256 * 1024 * 1024
_MAX_WINDOW_CACHE_ESTIMATE = 32 * 1024 * 1024
_MAX_WINDOW_CACHE_CHUNKS = 2048
_NONFINITE_JSON_TOKEN = re.compile(rb"(?<![A-Za-z0-9_])(?:NaN|Infinity|-Infinity)(?![A-Za-z0-9_])")


def _adapter_module():
    try:
        return importlib.import_module("data_adapter")
    except ImportError:
        return None


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=True).encode("utf-8")


def _strict_canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def _reject_json_constant(value: str):
    raise ValueError(f"non-finite JSON number is not valid in a frozen source: {value}")


class SourceSession:
    """Memoize full source datasets and verify their complete file inputs.

    ``load`` accepts the same ``(contract_id, timeframe)`` callable used by
    candidate generation. ``cache_root`` and ``budget`` are retained for
    shared cache coordination by downstream modules. Normalized datasets are
    persisted only when the provider proves the complete adapter dependency list.
    """

    def __init__(self, project, load: Callable[[str, str], dict[str, Any]], cache_root, budget,
                 *, source_provider: bool | None = None):
        self.project = Path(project)
        self._loader = load
        self.cache_root = Path(cache_root)
        self.budget = budget
        module = str(getattr(load, "__module__", ""))
        self._source_provider = bool(source_provider) if source_provider is not None else module.endswith("data_adapter")
        self._items: dict[tuple[str, str], dict[str, Any]] = {}
        self._source_header_sizes: dict[Path, int] = {}
        self._resident: OrderedDict[tuple[str, str], int] = OrderedDict()
        self._resident_bytes = 0
        self._window_chunks: OrderedDict[tuple[str, int], tuple[list[dict[str, Any]], int]] = OrderedDict()
        self._window_cache_bytes = 0
        self._changed = False
        self._cache_dir = self.cache_root / "source-cache"
        self._transform_token = self._compute_transform_token()
        self._computation_identity_version = algorithm_fingerprint((
            "aesthetic/candidate_cache.py", "aesthetic/candidates.py",
            "aesthetic/content_identity.py", "aesthetic/features.py", "quality.py"))
        self._inventory_snapshot = None
        self._dependency_cache: dict[tuple[str, str], list[Path]] = {}
        self._batch_inventory = False
        self._inventory_dependency_paths_snapshot: set[Path] = set()
        self._inventory_dependency_entries: tuple = ()
        # A content check must not inherit a stale adapter result from a prior
        # server request whose source changed while preserving stat metadata.
        try:
            adapter = _adapter_module()
            if adapter is not None:
                adapter.clear_caches()
                helper = getattr(adapter, "bar_dependency_paths", None)
                self._batch_inventory = (getattr(helper, "__module__", None) == adapter.__name__
                                         and getattr(helper, "__name__", None) == "bar_dependency_paths")
                if self._source_provider and self._batch_inventory:
                    self._inventory_dependency_paths_snapshot = set(
                        adapter._inventory_dependency_paths(self.project))
                    _, self._inventory_dependency_entries = self._hash_paths(
                        sorted(self._inventory_dependency_paths_snapshot, key=lambda p: str(p)))
                    self._inventory_snapshot = adapter.inventory_rows(self.project)
        except (ImportError, AttributeError):
            pass

    def _paths(self, cid: str, tf: str, dataset: dict[str, Any]) -> list[Path]:
        symbol = str(dataset.get("symbol") or str(cid).split(":", 1)[-1])
        paths: set[Path] = set()
        paths.update(self._dependency_paths(cid, tf, symbol=symbol))
        for name in dataset.get("source_paths") or []:
            path = Path(name)
            paths.add(path if path.is_absolute() else self.project / path)
        for name in (dataset.get("source_manifest"),):
            if name:
                path = Path(name)
                paths.add(path if path.is_absolute() else self.project / path)
        return sorted(paths, key=lambda item: str(item))

    def _dependency_paths(self, cid: str, tf: str, *, symbol: str | None = None) -> list[Path]:
        symbol = str(symbol or str(cid).split(":", 1)[-1])
        cache_key = (str(cid), str(tf))
        cached = self._dependency_cache.get(cache_key)
        if cached is not None and symbol == str(cid).split(":", 1)[-1]:
            return list(cached)
        try:
            adapter = _adapter_module()
            if adapter is not None:
                if self._batch_inventory and self._inventory_snapshot is not None:
                    used_paths = adapter._source_paths(self.project, symbol, tf, rows=self._inventory_snapshot)
                    result = adapter._bar_dependency_paths(
                        self.project, symbol, tf, self._inventory_snapshot, used_paths)
                else:
                    result = adapter.bar_dependency_paths(self.project, symbol, tf)
                result = sorted(result, key=lambda p: str(p))
                if symbol == str(cid).split(":", 1)[-1]:
                    self._dependency_cache[cache_key] = result
                return list(result)
            return []
        except (ImportError, AttributeError, OSError, ValueError, TypeError):
            return []

    def _cache_path(self, cid: str, tf: str) -> Path:
        slot = hashlib.sha256(_canonical([str(cid), str(tf)])).hexdigest()
        return self._cache_dir / (slot + ".source")

    def _read_persisted_header(self, path: Path, source_bytes_token: str):
        if not self._source_provider or not _regular_file(path) or not _safe_directory(path.parent):
            return None
        try:
            if path.stat().st_size > 128 * 1024 * 1024:
                return None
            with path.open("rb") as stream:
                if stream.read(len(_SOURCE_MAGIC)) != _SOURCE_MAGIC:
                    return None
                size_raw = stream.read(4)
                if len(size_raw) != 4:
                    return None
                header_size = int.from_bytes(size_raw, "big")
                if header_size > 16 * 1024 * 1024:
                    return None
                header_hash = stream.read(32)
                header_bytes = stream.read(header_size)
            if len(header_hash) != 32 or len(header_bytes) != header_size or hashlib.sha256(header_bytes).digest() != header_hash:
                return None
            header = json.loads(header_bytes.decode("utf-8"))
            if (header.get("version") != SOURCE_CACHE_VERSION
                    or header.get("transform_version") != SOURCE_TRANSFORM_VERSION
                    or header.get("source_bytes_token") != source_bytes_token
                    or header.get("computation_identity_version") != self._computation_identity_version
                    or header.get("chunk_rows") != _SOURCE_CHUNK_ROWS
                    or not isinstance(header.get("metadata"), dict)
                    or not isinstance(header.get("computation_signature"), str)
                    or not isinstance(header.get("chunks"), list)
                    or not isinstance(header.get("bars_count"), int) or header["bars_count"] < 0
                    or len(header["chunks"]) != (header["bars_count"] + _SOURCE_CHUNK_ROWS - 1) // _SOURCE_CHUNK_ROWS
                    or sum(int(row.get("rows", -1)) for row in header["chunks"] if isinstance(row, dict)) != header["bars_count"]):
                return None
            base = len(_SOURCE_MAGIC) + 4 + 32 + header_size
            file_size = path.stat().st_size
            if base > file_size or not isinstance(header.get("payload_sha256"), str):
                return None
            digest = hashlib.sha256()
            with path.open("rb") as stream:
                stream.seek(base)
                while True:
                    block = stream.read(1024 * 1024)
                    if not block:
                        break
                    digest.update(block)
            if digest.hexdigest() != header["payload_sha256"]:
                return None
            self._source_header_sizes[path] = header_size
            return header
        except (OSError, EOFError, UnicodeError, ValueError, TypeError, AttributeError, OverflowError):
            return None

    def _read_persisted_dataset(self, path: Path, header: dict[str, Any]):
        try:
            base = len(_SOURCE_MAGIC) + 4 + 32 + len(_canonical(header))
            rows = []
            with path.open("rb") as stream:
                for chunk in header["chunks"]:
                    offset, length = int(chunk["offset"]), int(chunk["length"])
                    if offset < 0 or length > 64 * 1024 * 1024:
                        return None
                    stream.seek(base + offset)
                    compressed = stream.read(length)
                    if len(compressed) != length or hashlib.sha256(compressed).hexdigest() != chunk["sha256"]:
                        return None
                    raw = zlib.decompress(compressed)
                    if len(raw) != int(chunk["raw_length"]):
                        return None
                    lines = raw.splitlines()
                    if len(lines) != int(chunk["rows"]):
                        return None
                    rows.extend(json.loads(line.decode("utf-8")) for line in lines)
            if len(rows) != int(header["bars_count"]):
                return None
            dataset = dict(header["metadata"])
            dataset["bars"] = rows
            if hashlib.sha256(_canonical(dataset)).hexdigest() != header["dataset_hash"]:
                return None
            return dataset
        except (OSError, EOFError, UnicodeError, ValueError, TypeError, AttributeError, OverflowError):
            return None

    def _read_persisted_window(self, path: Path, header: dict[str, Any], start: int, end: int,
                               *, header_size: int | None = None, source_key: str = ""):
        windows = self._read_persisted_ranges(
            path, header, [(start, end)], header_size=header_size, source_key=source_key)
        return windows[0] if windows is not None else None

    def _read_persisted_ranges(self, path: Path, header: dict[str, Any], ranges,
                               *, header_size: int | None = None, source_key: str = ""):
        """Read several ordinal ranges with one file open for all cache misses."""
        try:
            size = header_size if header_size is not None else len(_canonical(header))
            base = len(_SOURCE_MAGIC) + 4 + 32 + size
            normalized_ranges = []
            chunks_needed_set = set()
            for start, end in ranges:
                if (type(start) is not int or type(end) is not int or start < 0 or end < start
                        or end >= int(header["bars_count"])):
                    return None
                normalized_ranges.append((start, end))
                chunks_needed_set.update(range(start // _SOURCE_CHUNK_ROWS,
                                               end // _SOURCE_CHUNK_ROWS + 1))
            chunks_needed = sorted(chunks_needed_set)
            decoded: dict[int, list[dict[str, Any]]] = {}
            missing = []
            for chunk_no in chunks_needed:
                cache_key = (source_key, chunk_no)
                cached = self._window_chunks.get(cache_key)
                if cached is not None:
                    self._window_chunks.move_to_end(cache_key)
                    decoded[chunk_no] = cached[0]
                else:
                    missing.append((chunk_no, cache_key))
            if missing:
                with path.open("rb") as stream:
                    for chunk_no, cache_key in missing:
                        chunk = header["chunks"][chunk_no]
                        offset, length = int(chunk["offset"]), int(chunk["length"])
                        stream.seek(base + offset)
                        compressed = stream.read(length)
                        if (len(compressed) != length
                                or hashlib.sha256(compressed).hexdigest() != chunk["sha256"]):
                            return None
                        raw = zlib.decompress(compressed)
                        if len(raw) != int(chunk["raw_length"]):
                            return None
                        lines = raw.splitlines()
                        if len(lines) != int(chunk["rows"]):
                            return None
                        # The cache stores one canonical JSON row per line.
                        # Decode the chunk as one array to avoid one Python
                        # parser invocation per bar while preserving each
                        # decoded row's exact value and order.
                        rows = json.loads((b"[" + b",".join(lines) + b"]").decode("utf-8"))
                        decoded[chunk_no] = rows
                        estimate = max(1, int(chunk["raw_length"]) * 4)
                        if estimate <= _MAX_WINDOW_CACHE_ESTIMATE:
                            self._window_chunks[cache_key] = (rows, estimate)
                            self._window_cache_bytes += estimate
                            while (self._window_cache_bytes > _MAX_WINDOW_CACHE_ESTIMATE
                                   or len(self._window_chunks) > _MAX_WINDOW_CACHE_CHUNKS):
                                _, (_, removed_size) = self._window_chunks.popitem(last=False)
                                self._window_cache_bytes -= removed_size
            return [[decoded[i // _SOURCE_CHUNK_ROWS][i % _SOURCE_CHUNK_ROWS]
                     for i in range(start, end + 1)]
                    for start, end in normalized_ranges]
        except (OSError, EOFError, UnicodeError, ValueError, TypeError, AttributeError, OverflowError):
            return None

    @staticmethod
    def _fast_k_capable(rows) -> bool:
        seen = set()
        for row in rows:
            if not isinstance(row, dict):
                return False
            value = row.get("time")
            if type(value) not in (int, float) or not isinstance(value, (int, float)):
                return False
            if isinstance(value, float) and not math.isfinite(value):
                return False
            if value in seen:
                return False
            seen.add(value)
        return True

    def _remember_dataset(self, key: tuple[str, str], dataset: dict[str, Any]) -> None:
        if key in self._resident and self._items[key].get("dataset") is dataset:
            self._resident.move_to_end(key)
            return
        estimate = max(1, len(_canonical(dataset)) * 4)
        prior = self._resident.pop(key, 0)
        self._resident_bytes -= prior
        self._items[key]["dataset"] = dataset
        self._resident[key] = estimate
        self._resident_bytes += estimate
        while self._resident_bytes > _MAX_RESIDENT_ESTIMATE and len(self._resident) > 1:
            old_key, old_size = self._resident.popitem(last=False)
            self._resident_bytes -= old_size
            if old_key in self._items:
                self._items[old_key]["dataset"] = None

    def _forget_dataset(self, key: tuple[str, str]) -> None:
        self._resident_bytes -= self._resident.pop(key, 0)
        if key in self._items:
            self._items[key]["dataset"] = None

    def _write_persisted(self, path: Path, source_token: str, dataset: dict[str, Any]) -> None:
        if self.budget is None:
            return
        try:
            with self.budget.locked():
                self._write_persisted_locked(path, source_token, dataset)
        except OSError:
            return

    def _write_persisted_locked(self, path: Path, source_token: str, dataset: dict[str, Any]) -> None:
        if not self._source_provider or self.budget is None or not _safe_directory(self._cache_dir):
            return
        try:
            bars = dataset.get("bars") or []
            chunks, compressed_chunks, cursor = [], [], 0
            for start in range(0, len(bars), _SOURCE_CHUNK_ROWS):
                selected = bars[start:start + _SOURCE_CHUNK_ROWS]
                raw = b"\n".join(_canonical(row) for row in selected)
                compressed = zlib.compress(raw, level=6)
                chunks.append({"offset": cursor, "length": len(compressed), "raw_length": len(raw),
                               "rows": len(selected), "sha256": hashlib.sha256(compressed).hexdigest()})
                compressed_chunks.append(compressed); cursor += len(compressed)
            header = {"version": SOURCE_CACHE_VERSION, "transform_version": SOURCE_TRANSFORM_VERSION,
                      "source_bytes_token": source_token, "dataset_hash": hashlib.sha256(_canonical(dataset)).hexdigest(),
                      "input_signature": dataset_signature(dataset, contract_id=str(dataset.get("contract_id", "")),
                                                           timeframe=str(dataset.get("timeframe", ""))),
                      "computation_signature": dataset_computation_signature(
                          dataset, contract_id=str(dataset.get("contract_id", "")),
                          timeframe=str(dataset.get("timeframe", ""))),
                      "computation_identity_version": self._computation_identity_version,
                      "dataset_id": dataset.get("dataset_id"), "bars_count": len(bars),
                      "metadata": {k: v for k, v in dataset.items() if k != "bars"},
                      "fast_k_window_supported": self._fast_k_capable(bars),
                      "chunk_rows": _SOURCE_CHUNK_ROWS, "chunks": chunks,
                      "payload_sha256": hashlib.sha256(b"".join(compressed_chunks)).hexdigest()}
            header_bytes = _canonical(header)
            packed = (_SOURCE_MAGIC + len(header_bytes).to_bytes(4, "big")
                      + hashlib.sha256(header_bytes).digest() + header_bytes + b"".join(compressed_chunks))
            if len(packed) > 128 * 1024 * 1024:
                return
            self._cache_dir.mkdir(parents=True, exist_ok=True)
            lock_path = self._cache_dir / ".source-cache.lock"
            if lock_path.is_symlink() or (lock_path.exists() and not _regular_file(lock_path)):
                return
            with lock_path.open("a+b") as lock_file:
                with _exclusive_file_lock(lock_file):
                    if not _safe_directory(self._cache_dir) or path.is_symlink():
                        return
                    for orphan in self._cache_dir.iterdir():
                        if not re.fullmatch(r"\.source-[A-Za-z0-9_-]+\.tmp", orphan.name):
                            continue
                        if _regular_file(orphan):
                            try: orphan.unlink()
                            except OSError: pass
                    if not self.budget.reserve(path, len(packed)):
                        victims = []
                        for item in self._cache_dir.iterdir():
                            if not _SOURCE_CACHE_FILE.fullmatch(item.name):
                                continue
                            try:
                                info = item.lstat()
                                if stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                                    victims.append((info.st_mtime_ns, item))
                            except OSError:
                                continue
                        for _, victim in sorted(victims):
                            try: victim.unlink()
                            except OSError: continue
                            if self.budget.reserve(path, len(packed)):
                                break
                        if not self.budget.reserve(path, len(packed)):
                            return
                    fd, name = tempfile.mkstemp(prefix=".source-", suffix=".tmp", dir=self._cache_dir)
                    temp = Path(name)
                    try:
                        with os.fdopen(fd, "wb") as stream:
                            stream.write(packed); stream.flush(); os.fsync(stream.fileno())
                        if not _regular_file(temp) or not _safe_directory(self._cache_dir):
                            return
                        temp.replace(path)
                    finally:
                        try: temp.unlink()
                        except OSError: pass
        except (OSError, TypeError, ValueError, RecursionError):
            return

    @property
    def supports_persistent_cache(self) -> bool:
        return self._source_provider

    def _compute_transform_token(self) -> str:
        code_root = Path(__file__).resolve().parent.parent
        files = [code_root / name for name in ("data_adapter.py", "quality.py", "ma_annotations.py")]
        # data_adapter.inventory_rows dynamically imports this project module
        # with importlib.util.spec_from_file_location. Its code changes alter
        # dataset discovery and source normalization even when all market data
        # bytes remain unchanged, so fingerprint this single definition file
        # without recursively hashing the full inventory dependency graph.
        files.append(self.project / "data-collection" / "inventory.py")
        entries = []
        for path in files:
            try:
                entries.append((path.name, hashlib.sha256(path.read_bytes()).hexdigest()))
            except OSError:
                entries.append((path.name, "missing"))
        return hashlib.sha256(_canonical([SOURCE_TRANSFORM_VERSION, entries])).hexdigest()

    @staticmethod
    def _hash_paths(paths: list[Path]) -> tuple[str, tuple]:
        entries = []
        for path in paths:
            try:
                before = path.stat()
                raw = path.read_bytes()
                after = path.stat()
                stable = (before.st_size == after.st_size and before.st_mtime_ns == after.st_mtime_ns
                          and len(raw) == after.st_size)
                digest = hashlib.sha256(raw).hexdigest() if stable else "UNSTABLE"
                entries.append((str(path.resolve()), after.st_size, after.st_mtime_ns, digest))
            except OSError:
                entries.append((str(path.absolute()), None, None, "MISSING"))
        token = hashlib.sha256(_canonical(entries)).hexdigest()
        return token, tuple(entries)

    def _inventory_matches_snapshot(self) -> bool:
        """Check that the inventory graph used for this batch is still current.

        The inventory rows are intentionally frozen once for the build. Before
        publishing a normalized per-source cache, verify that the complete
        discovery set and its contents still match that frozen snapshot. This
        prevents rows parsed from an old catalog from being stored under a
        fingerprint of newer catalog bytes.
        """
        if not (self._source_provider and self._batch_inventory):
            return True
        adapter = _adapter_module()
        if adapter is None:
            return False
        try:
            paths = set(adapter._inventory_dependency_paths(self.project))
            if paths != self._inventory_dependency_paths_snapshot:
                return False
            _, entries = self._hash_paths(sorted(paths, key=lambda p: str(p)))
            return entries == self._inventory_dependency_entries
        except (AttributeError, OSError, TypeError, ValueError):
            return False

    def describe(self, cid: str, tf: str) -> dict[str, Any]:
        key = (str(cid), str(tf))
        prior = self._items.get(key)
        if prior is not None:
            return dict(prior["description"])
        try:
            paths = self._dependency_paths(cid, tf) if self._source_provider else []
            before_raw_token, before_entries = self._hash_paths(paths)
            before_token = hashlib.sha256(_canonical([self._transform_token, before_raw_token])).hexdigest()
            cache_path = self._cache_path(cid, tf)
            has_proven_inputs = self._source_provider and bool(paths) and any(p.is_file() for p in paths)
            source_header = self._read_persisted_header(cache_path, before_token) if has_proven_inputs else None
            cache_hit = source_header is not None
            dataset = dict(source_header["metadata"]) if source_header else self._loader(cid, tf)
            if not isinstance(dataset, dict):
                raise TypeError("source loader did not return a dataset mapping")
            paths = sorted(set(paths).union(self._paths(cid, tf, dataset)), key=lambda item: str(item))
            raw_token, path_entries = self._hash_paths(paths)
            source_token = hashlib.sha256(_canonical([self._transform_token, raw_token])).hexdigest()
            if self._source_provider and (source_token != before_token or path_entries != before_entries):
                self._changed = True
            if source_header:
                dataset_hash = source_header["dataset_hash"]
                input_signature = source_header["input_signature"]
                bars_count = int(source_header["bars_count"])
                dataset_id = source_header.get("dataset_id")
                computation_signature = source_header["computation_signature"]
                fast_k_window_supported = bool(source_header.get("fast_k_window_supported"))
            else:
                dataset_hash = hashlib.sha256(_canonical(dataset)).hexdigest()
                input_signature = dataset_signature(dataset, contract_id=cid, timeframe=tf)
                bars_count = len(dataset.get("bars") or [])
                dataset_id = dataset.get("dataset_id")
                computation_signature = dataset_computation_signature(
                    dataset, contract_id=cid, timeframe=tf)
                fast_k_window_supported = self._fast_k_capable(dataset.get("bars") or [])
            source_token = hashlib.sha256(_canonical([source_token, dataset_hash])).hexdigest()
            source_proven = self._source_provider and bool(paths) and any(p.is_file() for p in paths)
            if source_proven and not cache_hit and not self._changed:
                if not self._inventory_matches_snapshot():
                    self._changed = True
                else:
                    self._write_persisted(cache_path, hashlib.sha256(_canonical([self._transform_token, raw_token])).hexdigest(), dataset)
                source_header = self._read_persisted_header(
                    cache_path, hashlib.sha256(_canonical([self._transform_token, raw_token])).hexdigest())
            desc = {"source_token": source_token, "dataset_id": dataset_id,
                    "input_signature": input_signature, "bars_count": bars_count,
                    "dataset_hash": dataset_hash,
                    "computation_signature": computation_signature,
                    "computation_identity_version": self._computation_identity_version,
                    "fast_k_window_supported": fast_k_window_supported,
                    "metadata": {k: v for k, v in dataset.items() if k != "bars"},
                    "available": bool(bars_count), "source_proven": source_proven,
                    "error": None}
            self._items[key] = {"dataset": None if cache_hit else dataset,
                                "source_header": source_header, "source_path": cache_path,
                                "source_header_size": self._source_header_sizes.get(cache_path),
                                "dataset_verified": not cache_hit,
                                "paths": paths, "path_entries": path_entries,
                                "description": desc}
            if not cache_hit:
                self._remember_dataset(key, dataset)
            return dict(desc)
        except Exception as exc:
            error_paths = self._dependency_paths(cid, tf) if self._source_provider else []
            error_token, error_entries = self._hash_paths(error_paths)
            desc = {"source_token": "", "dataset_id": None, "input_signature": "",
                    "bars_count": 0, "dataset_hash": "", "computation_signature": "",
                    "computation_identity_version": self._computation_identity_version, "metadata": {},
                    "available": False, "source_proven": bool(error_paths), "error": str(exc)}
            self._items[key] = {"dataset": None, "source_header": None, "source_path": self._cache_path(cid, tf),
                                "paths": error_paths, "path_entries": error_entries,
                                "description": desc}
            return dict(desc)

    def load(self, cid: str, tf: str) -> dict[str, Any]:
        self.describe(cid, tf)
        entry = self._items[(str(cid), str(tf))]
        key = (str(cid), str(tf))
        if entry["dataset"] is None and entry.get("source_header") is not None:
            entry["dataset"] = self._read_persisted_dataset(entry["source_path"], entry["source_header"])
            entry["dataset_verified"] = entry["dataset"] is not None
        if entry["dataset"] is None:
            try:
                entry["dataset"] = self._loader(cid, tf)
            except Exception as exc:
                raise ValueError(entry["description"].get("error") or str(exc)) from exc
        if entry["dataset"] is None:
            raise ValueError(entry["description"].get("error") or f"source unavailable: {cid}/{tf}")
        if not entry.get("dataset_verified"):
            actual_hash = hashlib.sha256(_canonical(entry["dataset"])).hexdigest()
            if actual_hash != entry["description"].get("dataset_hash"):
                self._changed = True
                self._forget_dataset(key)
                raise ValueError("normalized source cache does not match the described dataset")
            entry["dataset_verified"] = True
        self._remember_dataset(key, entry["dataset"])
        return entry["dataset"]

    def iter_dataset_bytes(self, cid: str, tf: str):
        """Yield the exact strict-canonical bytes for the described dataset.

        The source-cache path retains only one decompressed 16-row chunk at a
        time. Every chunk and the complete reconstructed dataset are checked
        before the iterator completes. A caller must publish only after full
        exhaustion; any late error means the partial byte stream is invalid.
        """
        key = (str(cid), str(tf))
        desc = self.describe(cid, tf)
        if desc.get("error") is not None:
            raise ValueError(desc["error"])
        entry = self._items[key]
        if entry.get("source_header") is None or entry.get("dataset") is not None:
            dataset = entry.get("dataset")
            if dataset is None:
                dataset = self.load(cid, tf)
            canonical = _strict_canonical(dataset)
            digest = hashlib.sha256(canonical).hexdigest()
            if digest != desc.get("dataset_hash"):
                self._changed = True
                raise ValueError("dataset bytes do not match the described source hash")
            yield canonical
            return
        yield from self._iter_cache_dataset_bytes(entry, desc)

    def _iter_cache_dataset_bytes(self, entry: dict[str, Any], desc: dict[str, Any]):
        path = entry["source_path"]
        expected_header = entry["source_header"]
        if not _safe_directory(path.parent) or not _regular_file(path):
            raise OSError("source-cache file is missing or unsafe")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path, flags)
        digest = hashlib.sha256()
        payload_digest = hashlib.sha256()
        try:
            with os.fdopen(fd, "rb") as stream:
                fd = -1
                file_stat = os.fstat(stream.fileno())
                if not stat.S_ISREG(file_stat.st_mode) or file_stat.st_nlink != 1:
                    raise OSError("source-cache file is not a private regular file")
                if stream.read(len(_SOURCE_MAGIC)) != _SOURCE_MAGIC:
                    raise ValueError("source-cache magic mismatch")
                size_raw = stream.read(4)
                if len(size_raw) != 4:
                    raise ValueError("truncated source-cache header length")
                header_size = int.from_bytes(size_raw, "big")
                if header_size > 16 * 1024 * 1024:
                    raise ValueError("source-cache header exceeds limit")
                header_hash = stream.read(32)
                header_raw = stream.read(header_size)
                if (len(header_hash) != 32 or len(header_raw) != header_size
                        or hashlib.sha256(header_raw).digest() != header_hash):
                    raise ValueError("source-cache header checksum mismatch")
                header = json.loads(header_raw.decode("utf-8"))
                if _canonical(header) != _canonical(expected_header):
                    raise ValueError("source-cache header changed after describe")
                metadata = header.get("metadata")
                chunks = header.get("chunks")
                bars_count = header.get("bars_count")
                if not isinstance(metadata, dict) or "bars" in metadata:
                    raise ValueError("source-cache metadata is invalid")
                if (not isinstance(chunks, list) or type(bars_count) is not int or bars_count < 0
                        or len(chunks) != (bars_count + _SOURCE_CHUNK_ROWS - 1) // _SOURCE_CHUNK_ROWS
                        or header.get("dataset_hash") != desc.get("dataset_hash")):
                    raise ValueError("source-cache chunk index is incomplete or has the wrong identity")

                payload_base = len(_SOURCE_MAGIC) + 4 + 32 + header_size
                payload_size = file_stat.st_size - payload_base
                if payload_size < 0:
                    raise ValueError("source-cache payload is truncated")
                keys = list(metadata)
                if any(not isinstance(key, str) for key in keys):
                    raise ValueError("source-cache metadata keys must be strings")
                keys.append("bars")
                keys.sort()
                if keys.count("bars") != 1:
                    raise ValueError("source-cache metadata contains duplicate bars key")
                emitted_rows = 0
                first_field = True

                def emit(raw: bytes):
                    digest.update(raw)
                    return raw

                # The dataset object is emitted in strict canonical key order.
                yield emit(b"{")
                for name in keys:
                    if not first_field:
                        yield emit(b",")
                    first_field = False
                    yield emit(_strict_canonical(name) + b":")
                    if name != "bars":
                        yield emit(_strict_canonical(metadata[name]))
                        continue
                    yield emit(b"[")
                    expected_offset = 0
                    for chunk_index, chunk in enumerate(chunks):
                        if not isinstance(chunk, dict):
                            raise ValueError("source-cache chunk entry is invalid")
                        chunk_offset = chunk.get("offset")
                        length = chunk.get("length")
                        raw_length = chunk.get("raw_length")
                        row_count = chunk.get("rows")
                        expected_rows = min(_SOURCE_CHUNK_ROWS, bars_count - emitted_rows)
                        if (type(chunk_offset) is not int or type(length) is not int
                                or type(raw_length) is not int or type(row_count) is not int
                                or chunk_offset != expected_offset or length <= 0 or raw_length < 0
                                or raw_length > 16 * 1024 * 1024 or row_count != expected_rows):
                            raise ValueError("source-cache chunk bounds or row count are invalid")
                        if payload_base + chunk_offset + length > file_stat.st_size:
                            raise ValueError("source-cache chunk exceeds file bounds")
                        stream.seek(payload_base + chunk_offset)
                        compressed = stream.read(length)
                        if (len(compressed) != length
                                or hashlib.sha256(compressed).hexdigest() != chunk.get("sha256")):
                            raise ValueError("source-cache compressed chunk checksum mismatch")
                        payload_digest.update(compressed)
                        decoder = zlib.decompressobj()
                        raw = decoder.decompress(compressed, raw_length + 1)
                        if len(raw) > raw_length or decoder.unconsumed_tail:
                            raise ValueError("source-cache chunk expands beyond its declared size")
                        raw += decoder.flush()
                        if (len(raw) != raw_length or not decoder.eof or decoder.unused_data
                                or decoder.unconsumed_tail):
                            raise ValueError("source-cache compressed chunk is truncated or has trailing data")
                        row_bytes = raw.splitlines()
                        if len(row_bytes) != row_count:
                            raise ValueError("source-cache row count does not match chunk")
                        # Every regex token contains one of these byte strings.
                        # Skip per-row regex work for the common finite chunk,
                        # while retaining the exact match and strict-parse path
                        # whenever a chunk can contain a candidate token.
                        may_contain_nonfinite = b"NaN" in raw or b"Infinity" in raw
                        needs_comma = emitted_rows > 0
                        for row in row_bytes:
                            if may_contain_nonfinite and _NONFINITE_JSON_TOKEN.search(row):
                                parsed = json.loads(row.decode("utf-8"), parse_constant=_reject_json_constant)
                                if _strict_canonical(parsed) != row:
                                    raise ValueError("source-cache row is not strict canonical JSON")
                            emitted_rows += 1
                        if row_bytes:
                            # Keep the canonical row separator but yield once
                            # per compressed chunk instead of once per row.
                            row_payload = (b"," if needs_comma else b"") + b",".join(row_bytes)
                            yield emit(row_payload)
                        expected_offset += length
                    if emitted_rows != bars_count or expected_offset != payload_size:
                        raise ValueError("source-cache chunks do not cover the full dataset")
                    if payload_digest.hexdigest() != header.get("payload_sha256"):
                        raise ValueError("source-cache complete payload checksum mismatch")
                    yield emit(b"]")
                closing = b"}"
                digest.update(closing)
                if digest.hexdigest() != desc.get("dataset_hash"):
                    raise ValueError("streamed dataset hash does not match the described source")
                yield closing
        except (OSError, EOFError, UnicodeError, zlib.error, json.JSONDecodeError) as exc:
            raise ValueError(f"source-cache stream validation failed: {exc}") from exc
        finally:
            if fd >= 0:
                os.close(fd)

    def k_window(self, candidate):
        """Return at most 100 causal bars when the timestamp lookup is exact."""
        desc = self.describe(candidate["contract_id"], candidate["timeframe"])
        if candidate.get("k_window") is not None or not desc.get("fast_k_window_supported"):
            return self.load(candidate["contract_id"], candidate["timeframe"]), False
        index = candidate.get("index")
        if type(index) is not int or not 0 <= index < int(desc.get("bars_count") or 0):
            return self.load(candidate["contract_id"], candidate["timeframe"]), False
        start = max(0, index - 99)
        entry = self._items[(str(candidate["contract_id"]), str(candidate["timeframe"]))]
        if entry["dataset"] is not None:
            rows = (entry["dataset"].get("bars") or [])[start:index + 1]
        elif entry.get("source_header") is not None:
            rows = self._read_persisted_window(entry["source_path"], entry["source_header"], start, index,
                                               header_size=entry.get("source_header_size"),
                                               source_key=desc["source_token"])
        else:
            rows = None
        if not rows or rows[-1].get("time") != candidate.get("time"):
            return self.load(candidate["contract_id"], candidate["timeframe"]), False
        minimal = dict(desc.get("metadata") or {})
        minimal["bars"] = rows
        return minimal, True

    def k_worker_descriptor(self, cid: str, tf: str) -> dict[str, Any] | None:
        """Expose an already verified persistent source entry to a read-only K worker.

        This method does not describe, load, rebuild, or write a cache entry.
        The caller must call ``describe`` first. A descriptor is valid only for
        the current build and only while its source metadata remains unchanged.
        """
        if not self._source_provider or self._changed:
            return None
        key = (str(cid), str(tf))
        entry = self._items.get(key)
        if entry is None:
            return None
        desc = entry.get("description") or {}
        path = entry.get("source_path")
        header = entry.get("source_header")
        header_size = entry.get("source_header_size")
        if (desc.get("error") is not None or not desc.get("source_proven")
                or desc.get("fast_k_window_supported") is not True
                or not isinstance(header, dict) or type(header_size) is not int
                or header_size < 0 or not isinstance(path, Path)):
            return None
        try:
            cache_root = self._cache_dir.absolute()
            path = path.absolute()
            if (not _safe_directory(cache_root) or not _safe_directory(path.parent)
                    or not _regular_file(path) or path.parent != cache_root
                    or header.get("dataset_hash") != desc.get("dataset_hash")
                    or header.get("bars_count") != desc.get("bars_count")
                    or header.get("metadata") != desc.get("metadata")):
                return None
        except (OSError, TypeError, ValueError):
            return None
        return {"contract_id": str(cid), "timeframe": str(tf),
                "cache_root": str(cache_root), "source_path": str(path),
                "source_token": desc.get("source_token"),
                "dataset_hash": desc.get("dataset_hash"),
                "source_header": header, "source_header_size": header_size,
                "metadata": desc.get("metadata"), "bars_count": desc.get("bars_count"),
                "fast_k_window_supported": True}

    def k_evidence_window(self, candidate, max_template_k: int):
        """Return only the real rows used by K-evidence scoring.

        The first row of the original 100-bar window is retained because
        coverage checks use that endpoint. The complete tail required by the
        largest eligible template is also retained. No synthetic/intermediate
        rows are created. Generic callers must continue to use ``k_window``.
        """
        if type(max_template_k) is not int or not 1 <= max_template_k <= 100:
            return self.k_window(candidate)
        desc = self.describe(candidate["contract_id"], candidate["timeframe"])
        if (candidate.get("k_window") is not None
                or not desc.get("fast_k_window_supported")):
            return self.load(candidate["contract_id"], candidate["timeframe"]), False
        index = candidate.get("index")
        if type(index) is not int or not 0 <= index < int(desc.get("bars_count") or 0):
            return self.load(candidate["contract_id"], candidate["timeframe"]), False

        start = max(0, index - 99)
        tail_start = max(start, index + 1 - max_template_k)
        entry = self._items[(str(candidate["contract_id"]), str(candidate["timeframe"]))]
        if entry["dataset"] is not None:
            all_rows = entry["dataset"].get("bars") or []
            first = all_rows[start]
            tail = all_rows[tail_start:index + 1]
        elif entry.get("source_header") is not None:
            selected = self._read_persisted_ranges(
                entry["source_path"], entry["source_header"], [(start, start), (tail_start, index)],
                header_size=entry.get("source_header_size"), source_key=desc["source_token"])
            if not selected or not selected[0] or not selected[1]:
                return self.load(candidate["contract_id"], candidate["timeframe"]), False
            first = selected[0][0]
            tail = selected[1]
        else:
            return self.load(candidate["contract_id"], candidate["timeframe"]), False

        if not tail or tail[-1].get("time") != candidate.get("time"):
            return self.load(candidate["contract_id"], candidate["timeframe"]), False
        rows = tail if tail_start == start else [first, *tail]
        minimal = dict(desc.get("metadata") or {})
        minimal["bars"] = rows
        return minimal, True

    def verify_unchanged(self) -> bool:
        """Re-read all source dependency bytes before publishing a queue."""
        if self._compute_transform_token() != self._transform_token:
            self._changed = True
            return False
        if self._source_provider:
            adapter = _adapter_module()
            if adapter is not None:
                adapter.clear_caches()
                if self._batch_inventory:
                    current_inventory_dependencies = set(
                        adapter._inventory_dependency_paths(self.project))
                    _, current_inventory_entries = self._hash_paths(
                        sorted(current_inventory_dependencies, key=lambda p: str(p)))
                    if (current_inventory_dependencies != self._inventory_dependency_paths_snapshot
                            or current_inventory_entries != self._inventory_dependency_entries):
                        self._changed = True
                        return False
                    self._inventory_snapshot = adapter.inventory_rows(self.project)
                self._dependency_cache.clear()
        for (cid, tf), entry in self._items.items():
            if entry["description"].get("error") is not None:
                if not self._source_provider:
                    continue
                current_paths = set(self._dependency_paths(cid, tf))
                if current_paths != set(entry["paths"]):
                    self._changed = True
                    return False
                _, current_entries = self._hash_paths(entry["paths"])
                if current_entries != entry["path_entries"]:
                    self._changed = True
                    return False
                continue
            metadata = entry["description"].get("metadata") or {}
            expected_paths = set(self._dependency_paths(cid, tf)) if self._source_provider else set()
            for name in metadata.get("source_paths") or []:
                path = Path(name)
                expected_paths.add(path if path.is_absolute() else self.project / path)
            if metadata.get("source_manifest"):
                path = Path(metadata["source_manifest"])
                expected_paths.add(path if path.is_absolute() else self.project / path)
            expected_paths = set(sorted(expected_paths, key=lambda item: str(item)))
            if expected_paths != set(entry["paths"]):
                self._changed = True
                return False
            current_token, current_entries = self._hash_paths(entry["paths"])
            dataset_hash = entry["description"]["dataset_hash"]
            current_token = hashlib.sha256(_canonical([self._transform_token, current_token])).hexdigest()
            current_token = hashlib.sha256(_canonical([current_token, dataset_hash])).hexdigest()
            if current_token != entry["description"]["source_token"] or current_entries != entry["path_entries"]:
                self._changed = True
                return False
        return not self._changed

