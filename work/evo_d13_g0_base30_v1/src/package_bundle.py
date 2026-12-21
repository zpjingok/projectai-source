"""Pure-stdlib public whitelist checker, privacy scanner, ARTIFACT_MANIFEST.json & REVIEW.zip builder.

Enforces Section 10 & Section 13.1:
- Strict D13-G0-BASE30-01 public file whitelist (forward-compatible with D1.2.1 + contract/EVOLUTION_ADDENDUM_D1_3.md).
- Zero private_local/, tmp/, __pycache__, .parquet/.npz/.pkl, host paths, or credentials in public tree or ZIP.
- Deterministic ZIP member ordering and fixed timestamps (1980-01-01 00:00:00) for byte-reproducible builds.
"""

from __future__ import annotations

import hashlib
import io
import re
import stat
import struct
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from .binding import (
    EXTERNAL_REVIEW_NAMES,
    LOCAL_ONLY_NAMES,
    PRIVATE_LOCAL_DIR_NAME,
    PUBLIC_EXACT_FILES,
    WORK_ORDER_ID,
)
from .canonical import canonical_bytes, write_canonical_json

# Split regex fragments so static scanners never false-positive on this source file itself
_HOST_RE = re.compile(r"/(?:" + "Users" + "|" + "home" + r")/[^/\s]+", re.I)
_CRED_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:api[_-]?k" + "ey|access[_-]?k" + "ey|sec" + "ret(?:[_-]?k" + "ey)?|pass" + "word|pass" + "wd|tok" + "en)"
    r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""",
    re.I,
)
_FORBIDDEN_DIRS = frozenset({PRIVATE_LOCAL_DIR_NAME, "tmp", "_verify_tamper_tmp", "__pycache__"})
_FORBIDDEN_EXTS = (".parquet", ".npz", ".pkl", ".pyc", ".pyo")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_whitelisted_public_relpath(rel: str, *, allow_external: bool = False) -> bool:
    norm = rel.replace("\\", "/")
    parts = norm.split("/")
    if not norm or norm.startswith("/") or ".." in parts:
        return False
    if _FORBIDDEN_DIRS.intersection(p.lower() for p in parts):
        return False
    if norm.lower().endswith(_FORBIDDEN_EXTS):
        return False
    base = parts[-1]
    if base in LOCAL_ONLY_NAMES or (base.startswith("PROTECTED_") and base.endswith(".json")):
        return False
    if norm in PUBLIC_EXACT_FILES:
        return True
    if norm.startswith(("src/", "tests/")) and norm.endswith(".py"):
        return True
    if allow_external and norm in EXTERNAL_REVIEW_NAMES:
        return True
    return False


def scan_public_bytes(data: bytes, rel_name: str) -> None:
    text = re.sub(r"[\\/]+", "/", data.decode("utf-8", errors="replace").replace("\0", ""))
    if _HOST_RE.search(text):
        raise ValueError(f"HOST_PATH_LEAK:{rel_name}")
    if _CRED_RE.search(text):
        raise ValueError(f"POSSIBLE_CREDENTIAL_LEAK:{rel_name}")


def collect_public_package_files(card_root: Path) -> List[str]:
    """Return sorted relative paths of all whitelisted public files inside card_root (excluding ARTIFACT_MANIFEST.json)."""
    sroot = card_root.resolve()
    rels: List[str] = []
    stack: List[Path] = [sroot]
    while stack:
        cur_dir = stack.pop()
        for p in sorted(cur_dir.iterdir(), key=lambda x: x.name):
            if p.name.lower() in _FORBIDDEN_DIRS:
                continue
            if p.is_symlink():
                raise ValueError(f"SYMLINK_IN_PUBLIC_TREE:{p.relative_to(sroot).as_posix()}")
            if p.is_dir():
                stack.append(p)
                continue
            if not p.is_file():
                continue
            rel = p.relative_to(sroot).as_posix()
            if rel in EXTERNAL_REVIEW_NAMES or rel == "ARTIFACT_MANIFEST.json":
                continue
            if not is_whitelisted_public_relpath(rel, allow_external=False):
                raise ValueError(f"UNWHITELISTED_PUBLIC_FILE:{rel}")
            rels.append(rel)
    return sorted(rels)


def build_artifact_manifest(card_root: Path) -> Dict[str, Any]:
    sroot = card_root.resolve()
    rels = collect_public_package_files(sroot)
    entries: List[Dict[str, Any]] = []
    total_bytes = 0
    for rel in rels:
        raw = (sroot / rel).read_bytes()
        scan_public_bytes(raw, rel)
        sz = len(raw)
        total_bytes += sz
        entries.append({"path": rel, "bytes": sz, "sha256": sha256_bytes(raw)})
    return {
        "schema_version": "D13_G0_BASE30_ARTIFACT_MANIFEST_V1",
        "card_id": WORK_ORDER_ID,
        "excludes_self": True,
        "file_count": len(entries),
        "total_bytes": total_bytes,
        "files": entries,
    }


def write_manifest_and_review_zip(card_root: Path) -> Dict[str, Any]:
    """Write canonical ARTIFACT_MANIFEST.json and deterministic <CARD>_REVIEW.zip."""
    sroot = card_root.resolve()
    manifest = build_artifact_manifest(sroot)
    m_path = sroot / "ARTIFACT_MANIFEST.json"
    m_size, m_sha = write_canonical_json(m_path, manifest)
    scan_public_bytes(m_path.read_bytes(), "ARTIFACT_MANIFEST.json")

    zip_name = f"{WORK_ORDER_ID}_REVIEW.zip"
    zip_path = sroot / zip_name
    zip_members = sorted([e["path"] for e in manifest["files"]] + ["ARTIFACT_MANIFEST.json"])

    with zipfile.ZipFile(zip_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in zip_members:
            raw = (sroot / rel).read_bytes()
            zi = zipfile.ZipInfo(filename=rel, date_time=(1980, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (0o644 & 0xFFFF) << 16
            zf.writestr(zi, raw)

    z_bytes = zip_path.read_bytes()
    verify_zip_bytes_strict(z_bytes, expected_manifest=manifest, card_root=sroot)
    return {
        "artifact_manifest_path": "ARTIFACT_MANIFEST.json",
        "artifact_manifest_bytes": m_size,
        "artifact_manifest_sha256": m_sha,
        "artifact_manifest_file_count": manifest["file_count"],
        "review_zip_path": zip_name,
        "review_zip_bytes": len(z_bytes),
        "review_zip_sha256": sha256_bytes(z_bytes),
    }


def verify_zip_bytes_strict(
    zip_bytes: bytes,
    *,
    expected_manifest: Dict[str, Any],
    card_root: Path,
) -> None:
    """Verify ZIP has exact contiguous zero-preamble/zero-postamble/zero-comment framing, safe entries, exact manifest membership, disk parity, and zero leaks."""
    if not zip_bytes.startswith(b"PK\x03\x04"):
        raise ValueError("ZIP_POLYGLOT_PREAMBLE_DETECTED")
    scan_public_bytes(zip_bytes, "REVIEW.zip:raw")
    expected_files = {e["path"]: e for e in expected_manifest["files"]}
    with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
        if zf.comment:
            raise ValueError("ZIP_NONEMPTY_ARCHIVE_COMMENT")
        bad_member = zf.testzip()
        if bad_member is not None:
            raise ValueError(f"ZIP_CORRUPT_CRC:{bad_member}")
        infolist = zf.infolist()
        # Strict contiguous ZIP framing: zero preamble, zero inter-member gaps, zero comments/extra, zero postamble
        ordered_infos = sorted(infolist, key=lambda x: x.header_offset)
        pos = 0
        for info in ordered_infos:
            if info.comment:
                raise ValueError(f"ZIP_NONEMPTY_MEMBER_COMMENT:{info.filename}")
            if info.extra:
                raise ValueError(f"ZIP_NONEMPTY_MEMBER_EXTRA:{info.filename}")
            if info.header_offset != pos:
                raise ValueError(f"ZIP_UNREFERENCED_GAP_OR_PREAMBLE:{info.filename}")
            if pos + 30 > len(zip_bytes) or zip_bytes[pos : pos + 4] != b"PK\x03\x04":
                raise ValueError(f"ZIP_BAD_LOCAL_HEADER:{info.filename}")
            lf_flags, _, _, _, _, lf_comp_sz, _, lf_fname_len, lf_extra_len = struct.unpack_from("<HHHHIIIHH", zip_bytes, pos + 6)
            if (lf_flags & 0x08) != 0 or lf_extra_len != 0 or lf_comp_sz != info.compress_size:
                raise ValueError(f"ZIP_LOCAL_HEADER_ANOMALY:{info.filename}")
            pos += 30 + lf_fname_len + lf_extra_len + info.compress_size
        # Walk Central Directory headers strictly contiguous with local entries and EOCD
        for _ in range(len(ordered_infos)):
            if pos + 46 > len(zip_bytes) or zip_bytes[pos : pos + 4] != b"PK\x01\x02":
                raise ValueError("ZIP_UNREFERENCED_GAP_BEFORE_CD")
            cd_fname_len, cd_extra_len, cd_comment_len = struct.unpack_from("<HHH", zip_bytes, pos + 28)
            if cd_extra_len != 0 or cd_comment_len != 0:
                raise ValueError("ZIP_CD_NONEMPTY_EXTRA_OR_COMMENT")
            pos += 46 + cd_fname_len + cd_extra_len + cd_comment_len
        if pos + 22 != len(zip_bytes) or zip_bytes[pos : pos + 4] != b"PK\x05\x06":
            raise ValueError("ZIP_TRAILING_POSTAMBLE_OR_BAD_EOCD")
        (eocd_comment_len,) = struct.unpack_from("<H", zip_bytes, pos + 20)
        if eocd_comment_len != 0:
            raise ValueError("ZIP_EOCD_NONEMPTY_COMMENT")

        seen: Set[str] = set()
        for info in infolist:
            name = info.filename
            if (
                name in seen
                or name.startswith("/")
                or "\\" in name
                or ".." in name.split("/")
                or stat.S_ISLNK(info.external_attr >> 16)
            ):
                raise ValueError(f"UNSAFE_ZIP_ENTRY:{name}")
            seen.add(name)
            if not is_whitelisted_public_relpath(name, allow_external=False):
                raise ValueError(f"DISALLOWED_ZIP_MEMBER:{name}")
            data = zf.read(info)
            scan_public_bytes(data, f"ZIP:{name}")
            if name == "ARTIFACT_MANIFEST.json":
                if data != canonical_bytes(expected_manifest):
                    raise ValueError("ZIP_MANIFEST_MISMATCH")
            else:
                if name not in expected_files:
                    raise ValueError(f"UNREGISTERED_ZIP_MEMBER:{name}")
                meta = expected_files[name]
                if len(data) != meta["bytes"] or sha256_bytes(data) != meta["sha256"]:
                    raise ValueError(f"ZIP_MEMBER_HASH_MISMATCH:{name}")
            disk_p = card_root / name
            if not disk_p.is_file() or disk_p.read_bytes() != data:
                raise ValueError(f"ZIP_DISK_PARITY_MISMATCH:{name}")
        expected_set = set(expected_files.keys()) | {"ARTIFACT_MANIFEST.json"}
        if seen != expected_set:
            raise ValueError(f"ZIP_MEMBER_SET_MISMATCH: missing={sorted(expected_set - seen)} extra={sorted(seen - expected_set)}")
