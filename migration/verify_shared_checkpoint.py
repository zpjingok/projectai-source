#!/usr/bin/env python3
"""Verify every frozen-dataset reference and every compressed object.

This check is read-only. It validates the complete graph, including orphan
objects, gzip CRC/trailers, raw bytes, JSON structure, and dataset identity.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
from pathlib import Path

REF_SCHEMA = "frozen-dataset-ref/v1"
OBJECT_ROOT = Path("_objects/datasets/v1/sha256")
SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_RAW_BYTES = 2 * 1024 * 1024 * 1024


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _dataset(raw: bytes, where: str) -> dict:
    try:
        value = json.loads(raw.decode("utf-8"))
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"invalid dataset JSON: {where}") from exc
    if not isinstance(value, dict) or value.get("schema") == REF_SCHEMA:
        raise ValueError(f"object is not a dataset: {where}")
    required = ("dataset_id", "contract_id", "symbol", "timeframe", "bars")
    if any(not value.get(key) for key in required):
        raise ValueError(f"dataset identity fields are missing: {where}")
    bars = value["bars"]
    if not isinstance(bars, list) or any(not isinstance(bar, dict) for bar in bars):
        raise ValueError(f"dataset bars must be a list of objects: {where}")
    return value


def verify(research_root: Path) -> dict[str, int]:
    research_root = Path(research_root).absolute()
    if research_root.is_symlink():
        raise ValueError(f"symlink research root: {research_root}")
    research_root = research_root.resolve(strict=True)
    if not research_root.is_dir() or research_root.name != "strategy-research-v2":
        raise ValueError("pass the strategy-research-v2 directory")

    refs: dict[str, list[tuple[Path, dict]]] = {}
    reference_paths: list[Path] = []
    for path in research_root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"symlink in research tree: {path}")
    for path in sorted(research_root.rglob("*.json")):
        if path.is_symlink():
            raise ValueError(f"symlink in research tree: {path}")
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeError, json.JSONDecodeError):
            raise ValueError(f"invalid research JSON: {path}")
        if isinstance(value, dict) and value.get("schema") == REF_SCHEMA:
            if set(value) != {"schema", "sha256", "size"}:
                raise ValueError(f"invalid reference fields: {path}")
            digest = value.get("sha256")
            size = value.get("size")
            if not isinstance(digest, str) or not SHA256.fullmatch(digest):
                raise ValueError(f"invalid reference digest: {path}")
            if isinstance(size, bool) or not isinstance(size, int) or not 0 <= size <= MAX_RAW_BYTES:
                raise ValueError(f"invalid reference size: {path}")
            refs.setdefault(digest, []).append((path, value))
            reference_paths.append(path)

    object_root = research_root / OBJECT_ROOT
    if object_root.is_symlink():
        raise ValueError(f"symlink object root: {object_root}")
    if object_root.is_symlink() or not object_root.is_dir():
        raise ValueError(f"missing or unsafe object directory: {object_root}")
    objects: dict[str, Path] = {}
    for path in sorted(object_root.iterdir()):
        if path.is_symlink() or not path.is_file() or not path.name.endswith(".json.gz"):
            raise ValueError(f"unexpected object entry: {path}")
        digest = path.name[:-8]
        if not SHA256.fullmatch(digest):
            raise ValueError(f"invalid object filename: {path}")
        objects[digest] = path

    missing = set(refs) - set(objects)
    if missing:
        raise ValueError(f"references point to missing objects: {len(missing)}")

    identities: set[tuple[str, str, str, str]] = set()
    raw_bytes = 0
    object_rows: dict[str, dict] = {}
    for digest, path in objects.items():
        compressed = path.read_bytes()
        object_rows[digest] = {
            "path": path.relative_to(research_root.parent).as_posix(),
            "gzip_bytes": len(compressed),
            "gzip_sha256": _sha256(compressed),
        }
    for digest, path in objects.items():
        try:
            with gzip.open(path, "rb") as stream:
                raw = stream.read(MAX_RAW_BYTES + 1)
        except (OSError, EOFError) as exc:
            raise ValueError(f"gzip stream or CRC is invalid: {path}") from exc
        if len(raw) > MAX_RAW_BYTES or _sha256(raw) != digest:
            raise ValueError(f"object raw size/hash mismatch: {path}")
        data = _dataset(raw, str(path))
        identity = (data["dataset_id"], data["contract_id"], data["symbol"], data["timeframe"])
        identities.add(identity)
        object_rows[digest].update({
            "raw_bytes": len(raw),
            "raw_sha256": _sha256(raw),
            "dataset_id": identity[0],
            "contract_id": identity[1],
            "symbol": identity[2],
            "timeframe": identity[3],
            "bars": len(data["bars"]),
        })
        raw_bytes += len(raw)
        for ref_path, ref in refs.get(digest, []):
            if len(raw) != ref["size"]:
                raise ValueError(f"reference size differs from object: {ref_path}")

    reference_links = []
    for path in reference_paths:
        ref = json.loads(path.read_text(encoding="utf-8"))
        digest = ref["sha256"]
        reference_links.append({
            "reference_path": path.relative_to(research_root.parent).as_posix(),
            "reference_file_bytes": path.stat().st_size,
            "reference_file_sha256": _sha256(path.read_bytes()),
            "object_digest": digest,
            "reference_raw_bytes": ref["size"],
            "object": object_rows[digest],
        })
    return {
        "references": sum(map(len, refs.values())),
        "referenced_objects": len(refs),
        "objects": len(objects),
        "orphan_objects": len(set(objects) - set(refs)),
        "dataset_identities": len(identities),
        "expanded_object_bytes": raw_bytes,
        "reference_links": reference_links,
        "objects_manifest": [object_rows[digest] for digest in sorted(object_rows)],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research-root", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(verify(args.research_root), ensure_ascii=False, sort_keys=True))
