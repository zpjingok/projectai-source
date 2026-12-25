"""Public byte scanner, ARTIFACT_MANIFEST.json, REVIEW.zip, and DELIVERY.json builder/validator (pure stdlib)."""

from __future__ import annotations

import io
import re
import stat
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Set

from .canonical import canonical_bytes, canonical_loads, sha256_bytes, sha256_file, write_canonical_json
from .constants import (
    BRANCH_NAME,
    EVIDENCE_PUBLIC_FILES,
    FROZEN_DOWNSTREAM_GATES,
    GOVERNANCE_D13_SHA,
    LEDGER_FROZEN_LINES,
    REQUIRED_PARENT_SHA,
    ROOT_MANIFEST_FILES,
    SRC_PUBLIC_FILES,
    TESTS_PUBLIC_FILES,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_POOL30_SHA,
    UPSTREAM_PUBLIC_FILE_ANCHORS,
    UPSTREAM_V2_LOCK_HEAD_SHA256,
    UPSTREAM_V2_PROTOCOL_HASH,
    VERSION,
    WORK_ORDER_ID,
    ZERO_REEXECUTION_LOCKS,
)

HOST_PATH_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
SECRET_RE = re.compile(
    r"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    r"|gh[pousr]_[\w-]{16,}|github_pat_[\w-]{16,}|sk-[\w-]{12,}|AIza[\w-]{30,}"
    r"|xox[baprs]-[\w-]{10,}|bearer\s+\S{8,}|://[^/\s:@]+:[^/\s@]+@"
    r"|(?:api[_-]?key|access[_-]?key|secret(?:[_-]?key)?|password|passwd|token)"
    r"""['"]?\s*[:=]\s*(?!%[rs]\b)['"]?[^\s'"]+""",
    re.I,
)
PRIVATE_SEGMENTS = {"private_local", "tmp", "_verify_tamper_tmp", "__pycache__"}
FORBIDDEN_EXTS = (".parquet", ".npz", ".pkl", ".npy", ".pyc", ".sqlite", ".duckdb")
FIXED_ZIP_DT = (2026, 12, 21, 0, 0, 0)


def expected_manifest_relpaths() -> List[str]:
    return sorted(set(ROOT_MANIFEST_FILES) | set(SRC_PUBLIC_FILES) | set(TESTS_PUBLIC_FILES) | set(EVIDENCE_PUBLIC_FILES))


def check_public_relpath(rel: str) -> None:
    if not rel or rel.startswith("/") or "\\" in rel or ".." in rel.split("/"):
        raise ValueError(f"UNSAFE_PUBLIC_PATH:{rel}")
    parts_l = {seg.lower() for seg in rel.split("/")}
    if PRIVATE_SEGMENTS.intersection(parts_l):
        raise ValueError(f"DISALLOWED_PRIVATE_SEGMENT:{rel}")
    if rel.lower().endswith(FORBIDDEN_EXTS):
        raise ValueError(f"DISALLOWED_FILE_EXT:{rel}")


def scan_public_bytes(data: bytes, rel: str) -> None:
    check_public_relpath(rel)
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if HOST_PATH_RE.search(text):
        raise ValueError(f"HOST_PATH_LEAK:{rel}")
    if SECRET_RE.search(text):
        raise ValueError(f"SECRET_PATTERN_LEAK:{rel}")


def build_artifact_manifest(card_root: Path) -> Dict[str, Any]:
    root = Path(card_root).resolve()
    expected = expected_manifest_relpaths()
    entries: List[Dict[str, Any]] = []
    for rel in expected:
        p = root / rel
        if not p.is_file():
            raise ValueError(f"MANIFEST_FILE_MISSING:{rel}")
        raw = p.read_bytes()
        scan_public_bytes(raw, rel)
        entries.append({
            "path": rel,
            "size_bytes": len(raw),
            "sha256": sha256_bytes(raw),
        })
    return {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_ARTIFACT_MANIFEST",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "file_count": len(entries),
        "files": entries,
    }


def write_manifest_and_review_zip(card_root: Path) -> Dict[str, str]:
    root = Path(card_root).resolve()
    manifest = build_artifact_manifest(root)
    m_path = root / "ARTIFACT_MANIFEST.json"
    _, m_sha = write_canonical_json(m_path, manifest)

    zip_path = root / f"{WORK_ORDER_ID}_REVIEW.zip"
    member_rels = sorted([e["path"] for e in manifest["files"]] + ["ARTIFACT_MANIFEST.json"])
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in member_rels:
            data = (root / rel).read_bytes()
            zi = zipfile.ZipInfo(filename=rel, date_time=FIXED_ZIP_DT)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)
    zip_bytes = buf.getvalue()
    zip_path.write_bytes(zip_bytes)
    return {
        "ARTIFACT_MANIFEST.json": m_sha,
        zip_path.name: sha256_bytes(zip_bytes),
    }


def verify_zip_bytes_strict(zip_bytes: bytes, *, expected_manifest: Dict[str, Any], card_root: Path) -> None:
    root = Path(card_root).resolve()
    expected_map: Dict[str, str] = {e["path"]: e["sha256"] for e in expected_manifest["files"]}
    expected_map["ARTIFACT_MANIFEST.json"] = sha256_bytes(canonical_bytes(expected_manifest))
    seen: Set[str] = set()
    with zipfile.ZipFile(io.BytesIO(zip_bytes), mode="r") as zf:
        for info in zf.infolist():
            name = info.filename
            if name in seen:
                raise ValueError(f"ZIP_DUPLICATE_ENTRY:{name}")
            if name.startswith("/") or "\\" in name or ".." in name.split("/"):
                raise ValueError(f"UNSAFE_ZIP_ENTRY:{name}")
            if stat.S_ISLNK(info.external_attr >> 16):
                raise ValueError(f"ZIP_SYMLINK_ENTRY:{name}")
            check_public_relpath(name)
            if name not in expected_map:
                raise ValueError(f"DISALLOWED_ZIP_MEMBER:{name}")
            seen.add(name)
            data = zf.read(info)
            scan_public_bytes(data, name)
            if sha256_bytes(data) != expected_map[name]:
                raise ValueError(f"ZIP_HASH_MISMATCH:{name}")
            disk_p = root / name
            if disk_p.is_file() and sha256_file(disk_p) != expected_map[name]:
                raise ValueError(f"DISK_VS_ZIP_MISMATCH:{name}")
    missing = set(expected_map.keys()) - seen
    if missing:
        raise ValueError(f"ZIP_MISSING_MEMBERS:{sorted(missing)}")


def build_delivery_dict(card_root: Path, *, summary: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
    root = Path(card_root).resolve()
    zip_name = f"{WORK_ORDER_ID}_REVIEW.zip"
    pub_keys = [
        "SCOPE.json",
        "REPORT.md",
        "ARTIFACT_MANIFEST.json",
        zip_name,
        "evidence/summary.json",
        "evidence/upstream_binding.json",
        "evidence/original_hash_coverage.json",
        "evidence/formal_waterfall_reconciliation.json",
        "evidence/tamper_test_summary.json",
    ]
    pub_hashes = {rel: sha256_file(root / rel) for rel in pub_keys}
    return {
        "schema_version": "D13_L2_CAL30_CLOSEOUT_V1_DELIVERY",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "upstream_cal30_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "upstream_cal30_v1_sha": UPSTREAM_CAL30_V1_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "upstream_v2_protocol_hash": UPSTREAM_V2_PROTOCOL_HASH,
        "upstream_v2_lock_head_sha256": UPSTREAM_V2_LOCK_HEAD_SHA256,
        "engineering_result": summary["engineering_result"],
        "upstream_engineering_l3": summary["upstream_engineering_l3"],
        "original_cal30_v2_result": summary["original_cal30_v2_result"],
        "original_confirmation_result": summary["original_confirmation_result"],
        "scientific_applicability_review": summary["scientific_applicability_review"],
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": UPSTREAM_PUBLIC_FILE_ANCHORS["runs/evolution_ledger.jsonl"],
        "zero_reexecution_locks": dict(ZERO_REEXECUTION_LOCKS),
        "downstream_gates": dict(FROZEN_DOWNSTREAM_GATES),
        "public_hashes": pub_hashes,
        "subagent_audit": {
            "max_subagent_count": 0,
            "max_subagent_rounds": 0,
            "subagent_count": 0,
            "subagent_rounds": 0,
            "policy": "ZERO_SUBAGENT_PURE_STDLIB_CLOSEOUT",
        },
        "scope_sha256": pub_hashes["SCOPE.json"],
    }


def write_delivery_json(card_root: Path, *, summary: Dict[str, Any], scope: Dict[str, Any]) -> str:
    root = Path(card_root).resolve()
    deliv = build_delivery_dict(root, summary=summary, scope=scope)
    _, sha = write_canonical_json(root / "DELIVERY.json", deliv)
    return sha
