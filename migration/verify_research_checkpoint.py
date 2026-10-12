#!/usr/bin/env python3
"""Read-only exact-tree verifier for a source Git checkpoint plus its Release payload."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_path(name: str) -> PurePosixPath:
    path = PurePosixPath(name)
    if path.is_absolute() or "\\" in name or any(part in ("", ".", "..", ".git") for part in path.parts):
        raise ValueError(f"Unsafe manifest path: {name}")
    if not name.startswith("strategy-research-v2/"):
        raise ValueError(f"Path outside the study tree: {name}")
    return path


def verify(root: Path, manifest_path: Path) -> dict[str, int]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    if manifest.get("schema") != "migration-assets/v1" or manifest.get("scope") != "tianqin-only":
        raise ValueError("Unexpected manifest schema or scope")
    rows = manifest.get("files", []) + manifest.get("git_files", [])
    expected = {}
    for row in rows:
        name = row["path"]
        safe_path(name)
        folded = name.casefold()
        if folded in expected:
            raise ValueError(f"Duplicate/case-colliding path: {name}")
        expected[folded] = row
    study_root = root / "strategy-research-v2"
    if study_root.is_symlink() or not study_root.is_dir():
        raise ValueError("Expected a real strategy-research-v2 directory")
    actual = {}
    for path in study_root.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Symlink in study tree: {path}")
        if path.is_file():
            name = path.relative_to(root).as_posix()
            folded = name.casefold()
            if folded in actual:
                raise ValueError(f"Case-colliding file in study tree: {name}")
            actual[folded] = (name, path)
    if set(actual) != set(expected):
        missing = set(expected) - set(actual)
        extra = set(actual) - set(expected)
        raise ValueError(f"Study tree path set differs: missing={len(missing)}, extra={len(extra)}")
    for folded, row in expected.items():
        name, path = actual[folded]
        if name != row["path"] or path.stat().st_size != int(row["bytes"]) or digest(path) != row["sha256"]:
            raise ValueError(f"Study file differs from checkpoint: {name}")
    return {"verified_files": len(rows), "git_files": len(manifest.get("git_files", [])), "release_files": len(manifest.get("files", []))}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="source repository checkout")
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.root.resolve(), args.manifest.resolve())
    print(json.dumps(result, ensure_ascii=False))
