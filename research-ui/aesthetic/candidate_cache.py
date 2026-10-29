"""Bounded, lossless disk cache for complete per-dataset candidates."""
from __future__ import annotations

import gzip
import hashlib
import json
import math
import os
import random
import re
import stat
import sys
import tempfile
import threading
import zlib
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Callable, Iterator

try:  # POSIX
    import fcntl as _fcntl
except ImportError:  # Windows
    _fcntl = None

from .features import FEATURES_VERSION, FEATURE_NAMES, S_LINES
from .content_identity import algorithm_fingerprint, bars_content_signature

CACHE_VERSION = "aesthetic-candidates-cache-v2"
MAX_BYTES = 512 * 1024 * 1024
MAX_FILES = 512
_CACHE_FILE_RE = re.compile(r"^[0-9a-f]{64}\.json\.gz$")
_TEMP_FILE_RE = re.compile(r"^\.candidate-[A-Za-z0-9_-]+\.tmp$")
_INDEX_FILE_RE = re.compile(r"^[0-9a-f]{64}\.candidx$")
_INDEX_TEMP_RE = re.compile(r"^\.candidate-index-[A-Za-z0-9_-]+\.tmp$")
_INDEX_MAGIC = b"ACANDIDX2"
_INDEX_VERSION = "aesthetic-candidates-index-v4"
_INDEX_CHUNK_ROWS = 16
_COMPUTATION_CODE_PATHS = ("aesthetic/candidate_cache.py", "aesthetic/candidates.py",
                           "aesthetic/content_identity.py",
                           "aesthetic/features.py", "quality.py")


class CacheBudget:
    """Shared, conservative byte budget for owned derived-cache files.

    Cache modules register their roots. Only recognized cache payload/temp
    names count; unrelated state files are never removed or rewritten.
    """
    OWNED = re.compile(r"^(?:[0-9a-f]{64}\.(?:candidx|json\.gz|source|training)|\.(?:candidate|source|training)[A-Za-z0-9_.-]*\.tmp|feature-cache-v4\.json(?:\.tmp)?)$")

    def __init__(self, root: Path, limit_bytes: int = MAX_BYTES, owned_roots=()):
        self.root = Path(root)
        self.limit_bytes = max(0, int(limit_bytes))
        self.owned_roots = {self.root, *(Path(p) for p in owned_roots)}
        self._lock = threading.RLock()

    def register(self, path: Path) -> None:
        with self._lock:
            self.owned_roots.add(Path(path))

    def usage(self) -> int:
        file_sizes: dict[Path, int] = {}
        with self._lock:
            roots = tuple(self.owned_roots)
        registered_roots = set(roots)
        child_names = {"candidates-v1", "candidates", "candidates-v2",
                       "candidate-cache", "source-cache", "training-cache"}
        pending_roots = list(roots)
        scanned_roots: set[Path] = set()
        while pending_roots:
            root = pending_roots.pop()
            if root in scanned_roots:
                continue
            scanned_roots.add(root)
            if not _safe_directory(root):
                continue
            try:
                with os.scandir(root) as entries:
                    for entry in entries:
                        is_owned = bool(self.OWNED.fullmatch(entry.name))
                        may_descend = root in registered_roots and entry.name in child_names
                        if not is_owned and not may_descend:
                            continue
                        try:
                            info = entry.stat(follow_symlinks=False)
                        except OSError:
                            continue
                        if (may_descend
                                and stat.S_ISDIR(info.st_mode)
                                and not stat.S_ISLNK(info.st_mode)):
                            pending_roots.append(Path(entry.path))
                        if is_owned and stat.S_ISREG(info.st_mode) and info.st_nlink == 1:
                            file_sizes.setdefault(Path(entry.path), info.st_size)
            except OSError:
                continue
        return sum(file_sizes.values())

    def reserve(self, path: Path, incoming_bytes: int, *, replacing: Path | None = None) -> bool:
        """Return whether a write fits. The caller must recheck under its lock."""
        path = Path(path)
        self.register(path.parent)
        with self._lock:
            used = self.usage()
            old = 0
            if replacing is not None and _regular_file(Path(replacing)):
                try:
                    old = Path(replacing).lstat().st_size
                except OSError:
                    pass
            return used - old + max(0, int(incoming_bytes)) <= self.limit_bytes

    @contextmanager
    def locked(self):
        """Hold one cross-family lock from budget check through atomic replace."""
        if not _safe_directory(self.root):
            raise OSError("unsafe cache budget root")
        self.root.mkdir(parents=True, exist_ok=True)
        lock_path = self.root / ".cache-budget.lock"
        if lock_path.is_symlink() or (lock_path.exists() and not _regular_file(lock_path)):
            raise OSError("unsafe cache budget lock")
        with self._lock:
            with lock_path.open("a+b") as lock_file:
                with _exclusive_file_lock(lock_file):
                    if not _safe_directory(self.root):
                        raise OSError("cache budget root changed")
                    yield self


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("utf-8")


def dataset_signature(dataset: dict[str, Any], *, contract_id: str | None = None,
                      timeframe: str | None = None) -> str:
    """Hash identity and source rows, including quality and completion fields.

    Python's deterministic JSON float spellings also cover NaN and infinities
    here. They are only used as hash input; cache payloads remain strict JSON.
    """
    cid = str(contract_id if contract_id is not None else dataset.get("contract_id", ""))
    tf = str(timeframe if timeframe is not None else dataset.get("timeframe", ""))
    raw = json.dumps({"contract_id": cid, "timeframe": tf,
                      "dataset_id": dataset.get("dataset_id"),
                      "bars": dataset.get("bars") or []}, ensure_ascii=False,
                     sort_keys=True, separators=(",", ":"), allow_nan=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _key(dataset: dict[str, Any], signature: str, *, contract_id: str, timeframe: str,
         generator_version: str, dedup_bars: int,
         computation_signature: str | None = None,
         computation_identity_version: str | None = None) -> str:
    content_signature = computation_signature or bars_content_signature(
        dataset.get("bars") or [], contract_id=contract_id, timeframe=timeframe,
        context=dataset)
    algorithm_version = computation_identity_version or algorithm_fingerprint(_COMPUTATION_CODE_PATHS)
    config = {"cache_version": CACHE_VERSION, "contract_id": contract_id, "timeframe": timeframe,
              "computation_signature": content_signature,
              "computation_identity_version": algorithm_version,
              "features_version": FEATURES_VERSION, "candidate_generator_version": generator_version,
              "dedup_bars": dedup_bars, "s_lines": list(S_LINES),
              "directions": ["long", "short"], "feature_names": list(FEATURE_NAMES)}
    return hashlib.sha256(_canonical(config)).hexdigest()


def _regular_file(path: Path) -> bool:
    try:
        info = path.lstat()
        return stat.S_ISREG(info.st_mode) and info.st_nlink == 1
    except OSError:
        return False


def _safe_directory(path: Path) -> bool:
    """Reject symlinks in every existing component before touching the cache."""
    absolute = path.absolute()
    for component in (absolute, *absolute.parents):
        try:
            mode = component.lstat().st_mode
        except FileNotFoundError:
            continue
        except OSError:
            return False
        if stat.S_ISLNK(mode):
            return False
        if not stat.S_ISDIR(mode):
            return False
    return True


@contextmanager
def _exclusive_file_lock(lock_file) -> Iterator[None]:
    """Lock byte zero with fcntl or msvcrt, and always release the descriptor."""
    if _fcntl is not None:
        _fcntl.flock(lock_file.fileno(), _fcntl.LOCK_EX)
        try:
            yield
        finally:
            _fcntl.flock(lock_file.fileno(), _fcntl.LOCK_UN)
        return
    import msvcrt  # type: ignore[import-not-found]  # Windows only
    lock_file.seek(0, os.SEEK_END)
    if lock_file.tell() == 0:
        lock_file.write(b"\0")
        lock_file.flush()
    lock_file.seek(0)
    msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
    try:
        yield
    finally:
        lock_file.seek(0)
        msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)


class CandidateCache:
    """A cache that only reads, writes, and evicts its own validated files.

    The byte limit includes the single temporary gzip file while it is being
    written. ``max_files`` limits completed dataset entries; the global lock
    permits at most one owned temporary file at a time.
    """

    def __init__(self, directory: Path, *, max_bytes: int = MAX_BYTES, max_files: int = MAX_FILES,
                 budget: CacheBudget | None = None):
        self.directory = Path(directory)
        self.max_bytes = max(0, int(max_bytes))
        self.max_files = max(0, int(max_files))
        self.budget = budget
        if self.budget is not None:
            self.budget.register(self.directory)
        self.stats = {"hit": 0, "miss": 0, "rebuild": 0, "migrated": 0,
                      "bytes": 0, "compute_calls": 0}
        self._mutex = threading.RLock()
        self._computation_identity_version = algorithm_fingerprint(_COMPUTATION_CODE_PATHS)

    def _paths(self, contract_id: str, timeframe: str) -> tuple[Path, Path]:
        # One slot per logical (contract, timeframe), so a source revision
        # replaces its prior candidate set instead of retaining stale entries.
        identity = hashlib.sha256(_canonical([contract_id, timeframe])).hexdigest()
        return self.directory / (identity + ".json.gz"), self.directory / ".cache.lock"

    def get_or_build(self, dataset: dict[str, Any], builder: Callable[[], list[dict[str, Any]]], *,
                     contract_id: str, timeframe: str, generator_version: str,
                     dedup_bars: int) -> tuple[list[dict[str, Any]], str]:
        signature = dataset_signature(dataset, contract_id=contract_id, timeframe=timeframe)
        key = _key(dataset, signature, contract_id=contract_id, timeframe=timeframe,
                   generator_version=generator_version, dedup_bars=dedup_bars,
                   computation_identity_version=self._computation_identity_version)
        path, lock_path = self._paths(contract_id, timeframe)
        with self._mutex:
            if not _safe_directory(self.directory):
                return self._recompute(signature, builder)
            try:
                self.directory.mkdir(parents=True, exist_ok=True)
                if not _safe_directory(self.directory):
                    return self._recompute(signature, builder)
                if lock_path.is_symlink() or (lock_path.exists() and not _regular_file(lock_path)):
                    return self._recompute(signature, builder)
                lock_file = lock_path.open("a+b")
            except OSError:
                return self._recompute(signature, builder)
            try:
                lock_context = _exclusive_file_lock(lock_file)
                lock_context.__enter__()
            except OSError:
                lock_file.close()
                return self._recompute(signature, builder)
            try:
                if not _safe_directory(self.directory):
                    return self._recompute(signature, builder)
                self._cleanup_orphan_temps()
                found = self._read(path, key)
                if found is not None:
                    self.stats["hit"] += 1
                    try:
                        os.utime(path, None, follow_symlinks=False)
                    except OSError:
                        pass
                    self._evict(except_path=path)
                    self.stats["bytes"] = self._total_bytes()
                    return _bind_dataset_id(found, dataset.get("dataset_id")), signature
                self.stats["miss"] += 1
                self.stats["compute_calls"] += 1
                found = builder()
                self.stats["rebuild"] += 1
                found = _bind_dataset_id(found, dataset.get("dataset_id"))
                self._write_bounded(path, key, found)
                self.stats["bytes"] = self._total_bytes()
                return found, signature
            finally:
                try:
                    lock_context.__exit__(*sys.exc_info())
                finally:
                    lock_file.close()

    def sample_or_build(self, source, builder: Callable[[], list[dict[str, Any]]], *,
                        sample_seed: str, limit: int, contract_id: str, timeframe: str,
                        generator_version: str, dedup_bars: int, refresh_stats: bool = True) -> tuple[list[dict[str, Any]], str, int]:
        """Return the same daily sample as list-based ``random.sample``.

        ``source.describe`` must establish a content-backed input signature.
        Indexed records are individually checksummed; a bad selected record
        invalidates this entry and causes a complete rebuild.
        """
        description = source.describe(contract_id, timeframe)
        signature = str(description.get("input_signature") or "")
        dataset_id = description.get("dataset_id")
        if (not description.get("available") or not signature
                or not description.get("source_proven", False)):
            dataset = source.load(contract_id, timeframe)
            found = builder(dataset) if _accepts_dataset(builder) else builder()
            return _take_sample(found, sample_seed, limit), signature, len(found)
        computation_signature = str(description.get("computation_signature") or signature)
        computation_identity_version = str(description.get("computation_identity_version")
                                            or self._computation_identity_version)
        config = {"cache_version": _INDEX_VERSION, "contract_id": contract_id,
                  "timeframe": timeframe, "computation_signature": computation_signature,
                  "computation_identity_version": computation_identity_version,
                  "features_version": FEATURES_VERSION, "candidate_generator_version": generator_version,
                  "dedup_bars": dedup_bars, "s_lines": list(S_LINES),
                  "directions": ["long", "short"], "feature_names": list(FEATURE_NAMES)}
        key = hashlib.sha256(_canonical(config)).hexdigest()
        path, lock_path = self._paths(contract_id, timeframe)
        path = path.with_name(path.name.replace(".json.gz", ".candidx"))
        with self._mutex:
            if not _safe_directory(self.directory):
                ds = source.load(contract_id, timeframe)
                found = _build_from(builder, ds)
                return _take_sample(found, sample_seed, limit), signature, len(found)
            try:
                self.directory.mkdir(parents=True, exist_ok=True)
                lock_file = lock_path.open("a+b")
            except OSError:
                ds = source.load(contract_id, timeframe)
                found = _build_from(builder, ds)
                return _take_sample(found, sample_seed, limit), signature, len(found)
            try:
                lock_context = _exclusive_file_lock(lock_file)
                lock_context.__enter__()
            except OSError:
                lock_file.close()
                ds = source.load(contract_id, timeframe)
                found = _build_from(builder, ds)
                return _take_sample(found, sample_seed, limit), signature, len(found)
            try:
                if not _safe_directory(self.directory):
                    ds = source.load(contract_id, timeframe)
                    found = _build_from(builder, ds)
                    return _take_sample(found, sample_seed, limit), signature, len(found)
                self._cleanup_orphan_temps()
                ordinals, header = self._indexed_ordinals(path, key, sample_seed, limit)
                if ordinals is not None:
                    selected = self._indexed_records(path, header, ordinals)
                    if selected is not None:
                        self.stats["hit"] += 1
                        # A batch refreshes this reporting-only size once after
                        # sampling. Bounded writes retain all lock/space checks.
                        if refresh_stats:
                            self.stats["bytes"] = self._total_bytes()
                        return _bind_dataset_id(selected, dataset_id), signature, int(header["count"])
                self.stats["miss"] += 1
                self.stats["compute_calls"] += 1
                ds = source.load(contract_id, timeframe)
                found = _build_from(builder, ds)
                found = _bind_dataset_id(found, dataset_id)
                self.stats["rebuild"] += 1
                self._write_indexed(path, key, found)
                self.stats["bytes"] = self._total_bytes()
                return _take_sample(found, sample_seed, limit), signature, len(found)
            finally:
                try:
                    lock_context.__exit__(*sys.exc_info())
                finally:
                    lock_file.close()

    def _indexed_ordinals(self, path: Path, key: str, seed: str, limit: int):
        if not _regular_file(path):
            return None, None
        try:
            with path.open("rb") as stream:
                if stream.read(len(_INDEX_MAGIC)) != _INDEX_MAGIC:
                    return None, None
                size_raw = stream.read(4)
                if len(size_raw) != 4:
                    return None, None
                size = int.from_bytes(size_raw, "big")
                if size > 64 * 1024 * 1024:
                    return None, None
                header_hash = stream.read(32)
                header_raw = stream.read(size)
                if len(header_hash) != 32 or len(header_raw) != size or hashlib.sha256(header_raw).digest() != header_hash:
                    return None, None
                header = json.loads(header_raw.decode("utf-8"))
            if (header.get("version") != _INDEX_VERSION or header.get("key") != key
                    or not isinstance(header.get("count"), int)
                    or header.get("chunk_rows") != _INDEX_CHUNK_ROWS
                    or header["count"] < 0 or not isinstance(header.get("chunks"), list)
                    or len(header["chunks"]) != (header["count"] + _INDEX_CHUNK_ROWS - 1) // _INDEX_CHUNK_ROWS
                    or sum(int(row.get("rows", -1)) for row in header["chunks"] if isinstance(row, dict)) != header["count"]):
                return None, None
            count = header["count"]
            base = len(_INDEX_MAGIC) + 4 + 32 + size
            stream_size = path.stat().st_size
            if base > stream_size or not isinstance(header.get("payload_sha256"), str):
                return None, None
            with path.open("rb") as stream:
                stream.seek(base)
                digest = hashlib.sha256()
                remaining = stream_size - base
                while remaining:
                    block = stream.read(min(1024 * 1024, remaining))
                    if not block:
                        return None, None
                    digest.update(block); remaining -= len(block)
            if digest.hexdigest() != header["payload_sha256"]:
                return None, None
            ordinals = list(range(count)) if count <= max(0, limit) else random.Random(seed).sample(range(count), max(0, limit))
            return ordinals, header
        except (OSError, ValueError, TypeError, UnicodeError, AttributeError, OverflowError):
            return None, None

    def _indexed_records(self, path: Path, header: dict[str, Any], ordinals: list[int]):
        try:
            base = len(_INDEX_MAGIC) + 4 + 32 + len(_canonical(header))
            chunks_needed = sorted({i // _INDEX_CHUNK_ROWS for i in ordinals})
            decoded: dict[int, list[dict[str, Any]]] = {}
            with path.open("rb") as stream:
                for chunk_no in chunks_needed:
                    if chunk_no >= len(header["chunks"]):
                        return None
                    chunk = header["chunks"][chunk_no]
                    offset, length = int(chunk["offset"]), int(chunk["length"])
                    if length > 16 * 1024 * 1024 or offset < 0:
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
                    decoded[chunk_no] = lines
            selected = []
            for ordinal in ordinals:
                item = json.loads(decoded[ordinal // _INDEX_CHUNK_ROWS][ordinal % _INDEX_CHUNK_ROWS].decode("utf-8"))
                if not _valid_candidates([item]):
                    return None
                selected.append(item)
            return selected
        except (OSError, ValueError, TypeError, UnicodeError, AttributeError, OverflowError):
            return None

    def _write_indexed(self, path: Path, key: str, candidates: list[dict[str, Any]]) -> None:
        if self.budget is not None:
            try:
                with self.budget.locked():
                    self._write_indexed_locked(path, key, candidates)
            except OSError:
                return
            return
        self._write_indexed_locked(path, key, candidates)

    def _write_indexed_locked(self, path: Path, key: str, candidates: list[dict[str, Any]]) -> None:
        try:
            chunks = []
            compressed_chunks = []
            cursor = 0
            for start in range(0, len(candidates), _INDEX_CHUNK_ROWS):
                rows = candidates[start:start + _INDEX_CHUNK_ROWS]
                raw = b"\n".join(_canonical(item) for item in rows)
                compressed = zlib.compress(raw, level=6)
                chunks.append({"offset": cursor, "length": len(compressed), "raw_length": len(raw),
                               "rows": len(rows), "sha256": hashlib.sha256(compressed).hexdigest()})
                compressed_chunks.append(compressed)
                cursor += len(compressed)
            header = {"version": _INDEX_VERSION, "key": key, "count": len(candidates),
                      "chunk_rows": _INDEX_CHUNK_ROWS, "chunks": chunks,
                      "payload_sha256": hashlib.sha256(b"".join(compressed_chunks)).hexdigest()}
            header_bytes = _canonical(header)
            total = len(_INDEX_MAGIC) + 4 + 32 + len(header_bytes) + cursor
            if total > self.max_bytes or self.max_files == 0 or not _safe_directory(self.directory):
                return
            if not self._make_room_for_temp(total, destination=path):
                return
            if path.exists() and not _regular_file(path):
                return
            if self.budget is not None and not self.budget.reserve(path, total):
                for old_path in (path, path.with_suffix(".json.gz")):
                    if _regular_file(old_path):
                        try: old_path.unlink()
                        except OSError: pass
                if not self.budget.reserve(path, total):
                    return
            fd, tmp_name = tempfile.mkstemp(prefix=".candidate-index-", suffix=".tmp", dir=self.directory)
            tmp = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as stream:
                    stream.write(_INDEX_MAGIC); stream.write(len(header_bytes).to_bytes(4, "big"))
                    stream.write(hashlib.sha256(header_bytes).digest()); stream.write(header_bytes)
                    for compressed in compressed_chunks: stream.write(compressed)
                    stream.flush(); os.fsync(stream.fileno())
                if not _safe_directory(self.directory) or not _regular_file(tmp):
                    return
                tmp.replace(path)
            finally:
                try: tmp.unlink()
                except OSError: pass
            # The v1 file for this exact logical slot is now safely superseded.
            old = path.with_suffix(".json.gz")
            if _regular_file(old):
                try: old.unlink()
                except OSError: pass
            self._evict(except_path=path)
        except (OSError, TypeError, ValueError, RecursionError):
            return

    def _recompute(self, signature: str, builder: Callable[[], list[dict[str, Any]]]):
        self.stats["miss"] += 1
        self.stats["compute_calls"] += 1
        found = builder()
        self.stats["rebuild"] += 1
        self.stats["bytes"] = self._total_bytes()
        return found, signature

    def _read(self, path: Path, key: str) -> list[dict[str, Any]] | None:
        if not _regular_file(path):
            return None
        try:
            with gzip.open(path, "rb") as f:
                doc = json.loads(f.read().decode("utf-8"))
            if not isinstance(doc, dict):
                return None
            if doc.get("cache_version") != CACHE_VERSION or doc.get("key") != key:
                return None
            candidates = doc.get("candidates")
            if not isinstance(candidates, list) or not _valid_candidates(candidates):
                return None
            checksum = hashlib.sha256(_canonical(candidates)).hexdigest()
            if doc.get("candidates_sha256") != checksum:
                return None
            return candidates
        except (OSError, EOFError, UnicodeError, ValueError, TypeError, AttributeError,
                OverflowError, RecursionError):
            return None

    def _write_bounded(self, path: Path, key: str, candidates: list[dict[str, Any]]) -> None:
        if self.budget is not None:
            try:
                with self.budget.locked():
                    self._write_bounded_locked(path, key, candidates)
            except OSError:
                return
            return
        self._write_bounded_locked(path, key, candidates)

    def _write_bounded_locked(self, path: Path, key: str, candidates: list[dict[str, Any]]) -> None:
        try:
            raw_candidates = _canonical(candidates)
            doc = {"cache_version": CACHE_VERSION, "key": key,
                   "candidates_sha256": hashlib.sha256(raw_candidates).hexdigest(),
                   "candidates": candidates}
            compressed = gzip.compress(_canonical(doc), compresslevel=6, mtime=0)
            if len(compressed) > self.max_bytes or self.max_files == 0:
                return
            if not _safe_directory(self.directory) or path.is_symlink():
                return
            self.directory.mkdir(parents=True, exist_ok=True)
            if not self._make_room_for_temp(len(compressed), destination=path):
                return
            if self.budget is not None and not self.budget.reserve(path, len(compressed)):
                if _regular_file(path):
                    try: path.unlink()
                    except OSError: pass
                if not self.budget.reserve(path, len(compressed)):
                    return
            # If an old entry cannot be removed, do not exceed the byte cap.
            if path.exists() and not _regular_file(path):
                return
            current = self._total_bytes()
            if current + len(compressed) > self.max_bytes:
                return
            fd, tmp_name = tempfile.mkstemp(prefix=".candidate-", suffix=".tmp", dir=self.directory)
            tmp = Path(tmp_name)
            try:
                with os.fdopen(fd, "wb") as f:
                    f.write(compressed)
                    f.flush()
                    os.fsync(f.fileno())
                if not _safe_directory(self.directory) or not _regular_file(tmp):
                    return
                tmp.replace(path)
            finally:
                try:
                    tmp.unlink()
                except FileNotFoundError:
                    pass
                except OSError:
                    # The owned temp is still included in bytes and cleaned on
                    # the next locked access; never delete unrelated files.
                    pass
            self._evict(except_path=path)
        except (OSError, TypeError, ValueError, RecursionError):
            return

    def _owned_files(self) -> list[Path]:
        if not _safe_directory(self.directory):
            return []
        try:
            return [p for p in self.directory.iterdir()
                    if (_CACHE_FILE_RE.fullmatch(p.name) or _INDEX_FILE_RE.fullmatch(p.name))
                    and _regular_file(p)]
        except OSError:
            return []

    def _owned_temps(self) -> list[Path]:
        if not _safe_directory(self.directory):
            return []
        try:
            return [p for p in self.directory.iterdir()
                    if (_TEMP_FILE_RE.fullmatch(p.name) or _INDEX_TEMP_RE.fullmatch(p.name))
                    and _regular_file(p)]
        except OSError:
            return []

    def _cleanup_orphan_temps(self) -> None:
        for path in self._owned_temps():
            try:
                path.unlink()
            except OSError:
                pass

    def _total_bytes(self) -> int:
        total = 0
        for p in (*self._owned_files(), *self._owned_temps()):
            try:
                total += p.lstat().st_size
            except OSError:
                pass
        return total

    def _make_room_for_temp(self, incoming: int, *, destination: Path) -> bool:
        """Evict until existing payloads plus the sole temp fit under max_bytes."""
        files = self._owned_files()
        sizes: dict[Path, tuple[int, int]] = {}
        for p in files:
            try:
                st = p.lstat()
                sizes[p] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
        total = sum(size for _, size in sizes.values())
        blocked: set[Path] = set()
        while (total + incoming > self.max_bytes
               or len(sizes) - int(destination in sizes) >= self.max_files):
            candidates = [p for p in sizes if p != destination and p not in blocked]
            if not candidates and destination in sizes and destination not in blocked:
                candidates = [destination]
            if not candidates:
                return False
            victim = min(candidates, key=lambda p: sizes[p][0])
            try:
                victim.unlink()
            except OSError:
                # Keep the failed victim accounted for and try other owned files.
                blocked.add(victim)
                continue
            total -= sizes.pop(victim)[1]
        return total + incoming <= self.max_bytes and len(sizes) - int(destination in sizes) < self.max_files

    def _evict(self, *, except_path: Path) -> None:
        sizes: dict[Path, tuple[int, int]] = {}
        for p in self._owned_files():
            try:
                st = p.lstat()
                sizes[p] = (st.st_mtime_ns, st.st_size)
            except OSError:
                continue
        total = sum(size for _, size in sizes.values())
        blocked: set[Path] = set()
        while len(sizes) > self.max_files or total > self.max_bytes:
            candidates = [p for p in sizes if p != except_path and p not in blocked]
            if not candidates:
                if except_path in sizes:
                    try:
                        except_path.unlink()
                    except OSError:
                        pass
                break
            victim = min(candidates, key=lambda p: sizes[p][0])
            try:
                victim.unlink()
            except OSError:
                blocked.add(victim)
                continue
            total -= sizes.pop(victim)[1]


def _valid_candidates(candidates: list[Any]) -> bool:
    required = {"id", "contract_id", "timeframe", "dataset_id", "time", "index",
                "direction", "s_period", "cross_period", "features"}
    feature_set = set(FEATURE_NAMES)
    for c in candidates:
        if not isinstance(c, dict) or not required.issubset(c):
            return False
        if not isinstance(c.get("id"), str) or not c["id"]:
            return False
        if not isinstance(c.get("contract_id"), str) or not isinstance(c.get("timeframe"), str):
            return False
        if c.get("direction") not in ("long", "short"):
            return False
        if type(c.get("time")) is not int or type(c.get("index")) is not int:
            return False
        if type(c.get("s_period")) is not int or c["s_period"] not in S_LINES:
            return False
        if c.get("cross_period") is not None and type(c["cross_period"]) is not int:
            return False
        features = c.get("features")
        if not isinstance(features, dict) or set(features) != feature_set:
            return False
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in features.values()):
            return False
    return True


def _take_sample(candidates: list[dict[str, Any]], seed: str, limit: int) -> list[dict[str, Any]]:
    cap = max(0, int(limit))
    if len(candidates) <= cap:
        return candidates
    ordinals = random.Random(seed).sample(range(len(candidates)), cap)
    return [candidates[i] for i in ordinals]


def _bind_dataset_id(candidates: list[dict[str, Any]], dataset_id: Any) -> list[dict[str, Any]]:
    """Copy candidate records and bind their source revision to this request."""
    return [{**candidate, "dataset_id": dataset_id} for candidate in candidates]


def _accepts_dataset(builder: Callable) -> bool:
    # Legacy get_or_build callers pass a zero-argument closure. A direct
    # builder accepting a dataset is useful to SourceSession callers.
    import inspect
    try:
        return len(inspect.signature(builder).parameters) > 0
    except (TypeError, ValueError):
        return False


def _build_from(builder: Callable, dataset: dict[str, Any]) -> list[dict[str, Any]]:
    return builder(dataset) if _accepts_dataset(builder) else builder()

