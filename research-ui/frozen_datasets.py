"""Content-addressed, lossless storage for immutable research datasets.

The reference format contains no path. Object locations are derived from the
project's research root and the SHA-256 of the original JSON bytes.
"""
from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import re
import stat
import uuid
from pathlib import Path
from typing import Any

SCHEMA = "frozen-dataset-ref/v1"
MAX_JSON_BYTES = 2 * 1024 * 1024 * 1024
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


def _read_regular_nofollow(path: Path, limit: int) -> bytes:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("frozen dataset object is not a regular file")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            raw = stream.read(limit + 1)
        return raw
    finally:
        os.close(fd)


def _decompress_limited(compressed: bytes, expected_size: int | None = None) -> bytes:
    limit = MAX_JSON_BYTES if expected_size is None else min(MAX_JSON_BYTES, expected_size)
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(compressed), mode="rb") as stream:
            raw = stream.read(limit + 1)
    except (OSError, EOFError) as exc:
        raise ValueError("frozen dataset object is corrupt") from exc
    if len(raw) > limit:
        raise ValueError("frozen dataset object exceeds the supported size")
    return raw


def compression_enabled() -> bool:
    return os.environ.get("RESEARCH_FROZEN_DATASET_COMPRESSION", "").strip().lower() in ("1", "true", "yes", "on")


def canonical_json_bytes(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def object_root(project: Path | str) -> Path:
    project = Path(project).resolve()
    return project / "strategy-research-v2" / "_objects" / "datasets" / "v1" / "sha256"


def assert_default_research_root(project: Path | str, research_root: Path | str) -> None:
    if Path(research_root).resolve() != (Path(project).resolve() / "strategy-research-v2").resolve():
        raise ValueError("shared frozen storage requires the project's strategy-research-v2 root")


def _fsync_directory(path: Path) -> None:
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    except OSError:
        return
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _check_directory_chain(root: Path, *, create: bool = False) -> Path:
    root = root.absolute()
    anchor = Path(root.anchor)
    current = anchor
    for part in root.parts[1:]:
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            if not create:
                raise ValueError("frozen dataset object is unavailable")
            current.mkdir()
            info = os.lstat(current)
        attributes = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise ValueError("frozen dataset object path contains a symlink or reparse point")
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError("frozen dataset object path is not a directory")
    return root


def _object_path(project: Path | str, digest: str, *, create: bool = False) -> Path:
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ValueError("invalid frozen dataset digest")
    root = object_root(project)
    if create:
        # Create each component only after validating its parent. mkdir(exist_ok)
        # alone would follow a planted symlink.
        current = Path(root.anchor)
        for part in root.parts[1:]:
            current = current / part
            try:
                os.mkdir(current)
            except FileExistsError:
                pass
            info = os.lstat(current)
            attributes = getattr(info, "st_file_attributes", 0)
            if stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400) or not stat.S_ISDIR(info.st_mode):
                raise ValueError("frozen dataset object path contains a symlink or reparse point")
    else:
        _check_directory_chain(root)
    return root / f"{digest}.json.gz"


def make_reference(project: Path | str, raw: bytes, *, write: bool = True) -> dict[str, Any]:
    if not isinstance(raw, bytes) or len(raw) > MAX_JSON_BYTES:
        raise ValueError("frozen dataset JSON exceeds the supported size")
    digest = hashlib.sha256(raw).hexdigest()
    if write:
        path = _object_path(project, digest, create=True)
        compressed = gzip.compress(raw, compresslevel=6, mtime=0)
        try:
            stored = _read_regular_nofollow(path, MAX_JSON_BYTES)
            if _decompress_limited(stored, len(raw)) != raw:
                raise ValueError("existing frozen dataset object failed verification")
        except FileNotFoundError:
            temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
            try:
                with temp.open("xb") as stream:
                    stream.write(compressed)
                    stream.flush()
                    os.fsync(stream.fileno())
                try:
                    os.link(temp, path)
                    _fsync_directory(path.parent)
                except FileExistsError:
                    # Another writer may have published the same digest.
                    stored = _read_regular_nofollow(path, MAX_JSON_BYTES)
                    if _decompress_limited(stored, len(raw)) != raw:
                        raise ValueError("existing frozen dataset object failed verification")
            finally:
                temp.unlink(missing_ok=True)
    return {"schema": SCHEMA, "sha256": digest, "size": len(raw)}


def read_regular_nofollow(path: Path, limit: int = MAX_JSON_BYTES) -> bytes:
    return _read_regular_nofollow(Path(path), limit)


def read_reference(project: Path | str, reference: Any) -> bytes:
    if not isinstance(reference, dict) or set(reference) != {"schema", "sha256", "size"} or reference.get("schema") != SCHEMA:
        raise ValueError("invalid frozen dataset reference")
    digest = reference.get("sha256")
    size = reference.get("size")
    if not isinstance(digest, str) or not _SHA256.fullmatch(digest):
        raise ValueError("invalid frozen dataset digest")
    if isinstance(size, bool) or not isinstance(size, int) or size < 0 or size > MAX_JSON_BYTES:
        raise ValueError("invalid frozen dataset size")
    path = _object_path(project, digest)
    try:
        compressed = _read_regular_nofollow(path, MAX_JSON_BYTES)
    except OSError as exc:
        raise ValueError("frozen dataset object is unavailable") from exc
    if len(compressed) > MAX_JSON_BYTES:
        raise ValueError("frozen dataset object exceeds the supported size")
    raw = _decompress_limited(compressed, size)
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("frozen dataset object failed size or digest validation")
    return raw


def parse_dataset_bytes(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("frozen dataset JSON is invalid") from exc
    if not isinstance(value, dict) or value.get("schema") == SCHEMA:
        raise ValueError("frozen dataset object must contain a dataset, not a reference")
    return value


def read_dataset_file(project: Path | str, path: Path, research_root: Path | str) -> dict[str, Any]:
    """Read a legacy JSON or reference while rejecting path symlinks."""
    research_root = _check_directory_chain(Path(research_root).resolve())
    lexical_path = Path(os.path.abspath(path))
    lexical_root = Path(os.path.abspath(research_root))
    try:
        relative = lexical_path.relative_to(lexical_root)
    except ValueError as exc:
        raise ValueError("frozen dataset path escapes its research root") from exc
    current = lexical_root
    for index, part in enumerate(relative.parts):
        current = current / part
        info = os.lstat(current)
        attributes = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise ValueError("frozen dataset path contains a symlink or reparse point")
        if index < len(relative.parts) - 1 and not stat.S_ISDIR(info.st_mode):
            raise ValueError("frozen dataset path has a non-directory parent")
    raw = _read_regular_nofollow(lexical_path, MAX_JSON_BYTES)
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("frozen dataset JSON is invalid") from exc
    if isinstance(value, dict) and value.get("schema") == SCHEMA:
        return parse_dataset_bytes(read_reference(project, value))
    if not isinstance(value, dict):
        raise ValueError("frozen dataset JSON must be an object")
    return value


def write_reference_file(project: Path | str, path: Path, raw: bytes) -> dict[str, Any]:
    reference = make_reference(project, raw)
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("xb") as stream:
            stream.write(canonical_json_bytes(reference) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        _fsync_directory(path.parent)
    finally:
        temp.unlink(missing_ok=True)
    return reference
