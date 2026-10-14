"""Resolve immutable sample snapshots within their owning strategy folder.

Missing-file recovery is deliberately conservative: a replacement must be a
direct child of the same strategy's datasets directory, carry the same frozen
dataset identity, and reproduce the digest encoded in the sample's original
filename. Live market data is never consulted here.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from frozen_datasets import SCHEMA as FROZEN_REF_SCHEMA, parse_dataset_bytes, read_reference


_DIGEST_SUFFIX = re.compile(r"-([0-9a-f]{24})\.json$")


def canonical_snapshot_bytes(snapshot: Any) -> bytes:
    return json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")


def snapshot_digest(snapshot: Any) -> str:
    return hashlib.sha256(canonical_snapshot_bytes(snapshot)).hexdigest()


def _identity_matches(snapshot: Any, sample: dict[str, Any], *, require_all: bool = False) -> bool:
    if not isinstance(snapshot, dict):
        return False
    for key in ("dataset_id", "contract_id", "timeframe"):
        expected = sample.get(key)
        if require_all and expected is None:
            return False
        if expected is not None:
            if key not in snapshot and not require_all:
                continue
            if snapshot.get(key) != expected:
                return False
    return True


def _is_retired_wind(sample: dict[str, Any], snapshot: dict[str, Any] | None = None) -> bool:
    identifiers = [sample.get("contract_id"), sample.get("dataset_id")]
    if str(sample.get("source") or "").strip().lower().startswith("wind"):
        return True
    if snapshot:
        identifiers.extend((snapshot.get("contract_id"), snapshot.get("dataset_id")))
        if str(snapshot.get("source") or "").strip().lower().startswith("wind"):
            return True
    return any(str(value or "").strip().lower().startswith("wind:") for value in identifiers)


def _safe_snapshot_root(project: Path, strategy_folder: Path | str, raw_sample_path: str | None = None) -> Path:
    folder = Path(strategy_folder)
    if not folder.is_absolute():
        folder = project / folder
    strategy_root = folder.resolve()
    candidates = [strategy_root / "系统记录" / "datasets", strategy_root / "datasets"]
    datasets_path = candidates[0]
    if raw_sample_path:
        raw = Path(raw_sample_path)
        expected = (raw if raw.is_absolute() else project / raw).resolve()
        datasets_path = next((candidate for candidate in candidates if _inside(expected, candidate.resolve())), candidates[0])
    elif not datasets_path.exists() and not datasets_path.is_symlink():
        datasets_path = candidates[1]
    try:
        info = os.lstat(datasets_path)
    except FileNotFoundError:
        return datasets_path
    attributes = getattr(info, "st_file_attributes", 0)
    if stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
        raise ValueError("strategy datasets folder contains a symlink or reparse point")
    datasets = datasets_path.resolve()
    try:
        datasets.relative_to(strategy_root)
    except ValueError as exc:
        raise ValueError("strategy datasets folder escapes its owner") from exc
    return datasets


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root)
        return True
    except (OSError, ValueError):
        return False


def _reject_snapshot_path_links(raw_path: Path, root: Path) -> Path:
    lexical = raw_path.absolute()
    lexical_root = root.absolute()
    try:
        relative = lexical.relative_to(lexical_root)
    except ValueError as exc:
        raise ValueError("source sample snapshot is unavailable") from exc
    current = lexical_root
    for part in relative.parts:
        if part in (".", ".."):
            raise ValueError("source sample snapshot is unavailable")
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            break
        attributes = getattr(info, "st_file_attributes", 0)
        if stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
            raise ValueError("source sample snapshot path contains a symlink or reparse point")
    return lexical


def load_verified_snapshot(project: Path | str, strategy_folder: Path | str,
                           sample: dict[str, Any]) -> tuple[Path, dict[str, Any]]:
    """Return a trusted snapshot path and its already-verified decoded value.

    Existing paths are validated against their filename digest and sample
    identity too. When the referenced path is absent, only files directly in
    the same strategy datasets folder are considered. Multiple candidates are
    accepted only when their canonical JSON bytes are identical.
    """
    raw_path = sample.get("snapshot_path")
    if not isinstance(raw_path, str) or not raw_path:
        raise ValueError("source sample snapshot is unavailable")
    if _is_retired_wind(sample):
        raise ValueError("来源已退役：Wind 冻结行情不可读取或恢复")

    project = Path(project).resolve()
    root = _safe_snapshot_root(project, strategy_folder, raw_path)
    raw = Path(raw_path)
    raw_lexical = raw if raw.is_absolute() else project / raw
    raw_lexical = _reject_snapshot_path_links(raw_lexical, root)
    expected = raw_lexical.resolve()
    if not _inside(expected, root):
        raise ValueError("source sample snapshot is unavailable")

    match = _DIGEST_SUFFIX.search(expected.name)
    expected_digest = match.group(1) if match else None

    def read_candidate(path: Path, *, require_identity: bool = False) -> tuple[Path, bytes, dict[str, Any]] | None:
        if not _inside(path, root) or not path.is_file():
            return None
        try:
            info = os.lstat(path)
            attributes = getattr(info, "st_file_attributes", 0)
            if stat.S_ISLNK(info.st_mode) or attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
                return None
            text = path.read_text(encoding="utf-8")
            raw = text.encode("utf-8")
            value = json.loads(text)
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        if isinstance(value, dict) and value.get("schema") == FROZEN_REF_SCHEMA:
            raw = read_reference(project, value)
            value = parse_dataset_bytes(raw)
        if not _identity_matches(value, sample, require_all=require_identity):
            return None
        if _is_retired_wind(sample, value):
            raise ValueError("来源已退役：Wind 冻结行情不可读取或恢复")
        canonical = canonical_snapshot_bytes(value)
        if expected_digest and hashlib.sha256(canonical).hexdigest()[:24] != expected_digest:
            return None
        return path.resolve(), canonical, value

    direct = read_candidate(expected)
    if direct:
        return direct[0], direct[2]
    if expected.exists():
        raise ValueError("source sample snapshot failed identity or digest validation")

    if not expected_digest:
        raise ValueError("source sample snapshot filename has no canonical digest")

    if not root.is_dir():
        raise ValueError("source sample snapshot is unavailable")
    candidates = []
    try:
        paths = sorted(root.iterdir(), key=lambda path: path.name.casefold())
    except OSError as exc:
        raise ValueError("source sample snapshot is unavailable") from exc
    for path in paths:
        if path == expected or not path.is_file():
            continue
        candidate = read_candidate(path, require_identity=True)
        if candidate:
            candidates.append(candidate)
    if not candidates:
        raise ValueError("source sample snapshot is unavailable")

    # Duplicate storage names can be treated as one source only if they hold
    # exactly the same canonical snapshot. A digest collision is rejected.
    distinct = {canonical for _, canonical, _ in candidates}
    if len(distinct) != 1:
        raise ValueError("ambiguous source sample snapshot candidates")
    return candidates[0][0], candidates[0][2]


def resolve_snapshot(project: Path | str, strategy_folder: Path | str, sample: dict[str, Any]) -> Path:
    """Return a trusted snapshot path, or raise ``ValueError`` if unresolved.

    Kept as a path-only compatibility wrapper around :func:`load_verified_snapshot`.
    """
    return load_verified_snapshot(project, strategy_folder, sample)[0]


def restore_snapshot_copy(project: Path | str, strategy_folder: Path | str, sample: dict[str, Any]) -> Path:
    """Create the missing original filename as a no-overwrite byte copy.

    This helper is intended for explicit repair operations. Ordinary reads use
    :func:`resolve_snapshot` and do not write files.
    """
    import os
    import shutil
    import uuid

    project = Path(project).resolve()
    raw_path = Path(sample.get("snapshot_path") or "")
    expected = (raw_path if raw_path.is_absolute() else project / raw_path).resolve()
    root = _safe_snapshot_root(project, strategy_folder, raw_path)
    if not _inside(expected, root):
        raise ValueError("source sample snapshot is unavailable")
    try:
        resolved = resolve_snapshot(project, strategy_folder, sample)
    except ValueError:
        raise
    if expected.exists():
        return resolve_snapshot(project, strategy_folder, sample)
    expected.parent.mkdir(parents=True, exist_ok=True)
    temp = expected.with_name(f".{expected.name}.{uuid.uuid4().hex}.tmp")
    try:
        with resolved.open("rb") as src, temp.open("xb") as dst:
            shutil.copyfileobj(src, dst)
            dst.flush()
            os.fsync(dst.fileno())
        # Atomic create without replacing any file that appeared concurrently.
        try:
            os.link(temp, expected)
        except FileExistsError:
            return resolve_snapshot(project, strategy_folder, sample)
        return resolve_snapshot(project, strategy_folder, sample)
    finally:
        try:
            temp.unlink()
        except FileNotFoundError:
            pass
