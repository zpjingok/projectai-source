"""Deterministic ARTIFACT_MANIFEST.json and W23-P1_REVIEW.zip builder (pure Python 3.9+ stdlib).

Ensures:
- Strictly whitelisted public files ONLY (zero private_local/, zero local governance files, zero host paths).
- Canonical .12f ROUND_HALF_EVEN ARTIFACT_MANIFEST.json covering every other public file in the ZIP.
- Deterministic ZIP timestamps (2026-12-20 00:00:00), sorted entries, exact byte identity with disk.
"""

from __future__ import annotations

import hashlib
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

from .binding import CARD_ID, LOCAL_ONLY_NAMES, PUBLIC_EXACT_FILES
from .canonical import canonical_bytes, write_canonical_json

HOST_PATH_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
SECRET_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|password|passwd|token)"
    r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""",
    re.I,
)

ZIP_FIXED_DT: Tuple[int, int, int, int, int, int] = (2026, 12, 20, 0, 0, 0)


def is_whitelisted_public_relpath(rel: str) -> bool:
    """Return True iff relative POSIX path is strictly allowed in W23-P1 public package / ZIP."""
    if not rel or rel.startswith("/") or "\\" in rel:
        return False
    parts = rel.split("/")
    if ".." in parts or "." in parts:
        return False
    if any(p.lower() in ("private_local", "tmp", "_verify_tamper_tmp", "__pycache__") for p in parts):
        return False
    if rel.lower().endswith((".parquet", ".npz", ".pkl", ".pyc", ".pyo", ".zip")):
        return False
    if len(parts) == 1 and (parts[0] in LOCAL_ONLY_NAMES or (parts[0].startswith("PROTECTED_") and parts[0].endswith(".json"))):
        return False
    if rel in PUBLIC_EXACT_FILES:
        return True
    if rel.startswith(("src/", "tests/")) and rel.endswith(".py"):
        return True
    return False


def scan_public_bytes(data: bytes, rel: str) -> None:
    """Fail-closed scanner matching scripts/check_d121_public_whitelist.py host-path & secret rules."""
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if HOST_PATH_RE.search(text):
        raise ValueError(f"HOST_PATH_LEAK:{rel}")
    if SECRET_RE.search(text):
        raise ValueError(f"SECRET_PATTERN_MATCH:{rel}")


def discover_public_files(sandbox_root: Path) -> List[str]:
    """Discover all whitelisted public files under sandbox_root (excluding ARTIFACT_MANIFEST.json)."""
    rels: List[str] = []
    for p in sorted(sandbox_root.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(sandbox_root).as_posix()
        if rel == "ARTIFACT_MANIFEST.json":
            continue
        if is_whitelisted_public_relpath(rel):
            rels.append(rel)
    return sorted(rels)


def build_artifact_manifest(sandbox_root: Path, relpaths: Sequence[str] | None = None) -> Dict[str, Any]:
    """Build ARTIFACT_MANIFEST.json dictionary covering all public files except itself."""
    targets = sorted(relpaths) if relpaths is not None else discover_public_files(sandbox_root)
    entries: List[Dict[str, Any]] = []
    total_bytes = 0
    for rel in targets:
        if rel == "ARTIFACT_MANIFEST.json":
            continue
        if not is_whitelisted_public_relpath(rel):
            raise ValueError(f"UNWHITELISTED_PUBLIC_PATH:{rel}")
        fpath = sandbox_root / rel
        if not fpath.is_file() or fpath.is_symlink():
            raise ValueError(f"MISSING_OR_SYMLINK_PUBLIC_FILE:{rel}")
        raw = fpath.read_bytes()
        scan_public_bytes(raw, rel)
        sha = hashlib.sha256(raw).hexdigest()
        size = len(raw)
        total_bytes += size
        entries.append(
            {
                "bytes": size,
                "path": rel,
                "sha256": sha,
            }
        )
    return {
        "card_id": CARD_ID,
        "excludes_self": True,
        "file_count": len(entries),
        "files": entries,
        "schema_version": "W23_P1_ARTIFACT_MANIFEST_V1",
        "total_bytes": total_bytes,
    }


def write_manifest_and_zip(sandbox_root: Path) -> Dict[str, Any]:
    """Write canonical ARTIFACT_MANIFEST.json and deterministic W23-P1_REVIEW.zip."""
    manifest = build_artifact_manifest(sandbox_root)
    manifest_path = sandbox_root / "ARTIFACT_MANIFEST.json"
    m_bytes, m_sha = write_canonical_json(manifest_path, manifest)

    zip_path = sandbox_root / f"{CARD_ID}_REVIEW.zip"
    all_zip_rels = sorted([e["path"] for e in manifest["files"]] + ["ARTIFACT_MANIFEST.json"])
    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in all_zip_rels:
            data = (sandbox_root / rel).read_bytes()
            scan_public_bytes(data, rel)
            zi = zipfile.ZipInfo(filename=rel, date_time=ZIP_FIXED_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)

    z_bytes = zip_path.stat().st_size
    z_sha = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    return {
        "manifest_path": "ARTIFACT_MANIFEST.json",
        "manifest_bytes": m_bytes,
        "manifest_sha256": m_sha,
        "manifest_file_count": manifest["file_count"],
        "zip_path": f"{CARD_ID}_REVIEW.zip",
        "zip_bytes": z_bytes,
        "zip_sha256": z_sha,
        "zip_entry_count": len(all_zip_rels),
    }
