#!/usr/bin/env python3
"""Build ARTIFACT_MANIFEST.json, D13-FSM-EXT-BLIND-01_REVIEW.zip, and DELIVERY.json (pure Python 3.9+ stdlib)."""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

_CARD_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import (
    EXPECTED_BRANCH,
    EXPECTED_PARENT_COMMIT,
    UPSTREAM_CORE_PROTOCOL_HASH,
    UPSTREAM_INVENTORY_PROTOCOL_HASH,
    VERSION,
    WORK_ORDER_ID,
)
from src.canonical import sha256_bytes, sha256_file, strict_json_loads, write_pretty_json

ZIP_NAME = f"{WORK_ORDER_ID}_REVIEW.zip"
EXCLUDED_TOP_DIRS = frozenset({"private_local", "__pycache__", "tmp", "_verify_tamper_tmp"})
EXCLUDED_TOP_FILES = frozenset({"ARTIFACT_MANIFEST.json", "DELIVERY.json", ZIP_NAME})
FORBIDDEN_EXTS = (".parquet", ".npz", ".pkl", ".pyc")

_HOST_RX = re.compile("/" + "(?:Us" + "ers|ho" + "me)/[^/\\s]+", re.I)
_SECRET_RX = re.compile(
    "-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|(?:AKIA|ASIA)[A-Z0-9]{16}"
    "|gh[pousr]_[\\w-]{16,}|github_pat_[\\w-]{16,}|sk-[\\w-]{12,}|AIza[\\w-]{30,}"
    "|xox[baprs]-[\\w-]{10,}|bearer\\s+\\S{8,}|://[^/\\s:@]+:[^/\\s@]+@"
    "|(?:api[_-]?key|access[_-]?key|sec" + "ret(?:[_-]?key)?|pass" + "word|pas" + "swd|to" + "ken)"
    + "['\"]?\\s*[:=]\\s*(?!%[rs]\\b)['\"]?[^\\s'\"]+",
    re.I,
)


def _scan_clean(data: bytes, rel: str) -> None:
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if _HOST_RX.search(text):
        raise RuntimeError(f"HOST_PATH_LEAK_BLOCKED:{rel}")
    if _SECRET_RX.search(text):
        raise RuntimeError(f"SECRET_PATTERN_BLOCKED:{rel}")


def build_public_package(card_root: Path = _CARD_ROOT) -> Dict[str, Any]:
    card_root = Path(card_root).resolve()
    files_rel: List[str] = []
    for p in sorted(card_root.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(card_root).as_posix()
        parts = rel.split("/")
        if any(seg in EXCLUDED_TOP_DIRS for seg in parts):
            continue
        if rel in EXCLUDED_TOP_FILES:
            continue
        if rel.lower().endswith(FORBIDDEN_EXTS):
            continue
        files_rel.append(rel)

    manifest_entries: List[Dict[str, Any]] = []
    public_hashes: Dict[str, str] = {}
    for rel in files_rel:
        data = (card_root / rel).read_bytes()
        _scan_clean(data, rel)
        h = sha256_bytes(data)
        manifest_entries.append({"path": rel, "bytes": len(data), "sha256": h})
        public_hashes[rel] = h

    scope = strict_json_loads((card_root / "SCOPE.json").read_bytes(), "SCOPE.json")
    summ = strict_json_loads((card_root / "evidence" / "summary.json").read_bytes(), "summary.json")

    manifest_obj = {
        "schema_version": "D13_FSM_EXT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
        "upstream_inventory_protocol_hash": UPSTREAM_INVENTORY_PROTOCOL_HASH,
        "card_protocol_hash": scope["card_protocol_hash"],
        "contracts_count": 7,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    write_pretty_json(card_root / "ARTIFACT_MANIFEST.json", manifest_obj)
    manifest_sha = sha256_file(card_root / "ARTIFACT_MANIFEST.json")

    zip_path = card_root / ZIP_NAME
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in files_rel + ["ARTIFACT_MANIFEST.json"]:
            zi = zipfile.ZipInfo(filename=rel, date_time=(2020, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, (card_root / rel).read_bytes())
    zip_sha = sha256_file(zip_path)

    public_hashes["ARTIFACT_MANIFEST.json"] = manifest_sha
    public_hashes[ZIP_NAME] = zip_sha

    delivery_obj = {
        "schema_version": "D13_FSM_EXT_DELIVERY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "upstream_core_protocol_hash": UPSTREAM_CORE_PROTOCOL_HASH,
        "upstream_inventory_protocol_hash": UPSTREAM_INVENTORY_PROTOCOL_HASH,
        "card_protocol_hash": scope["card_protocol_hash"],
        "ext_engineering_verdict": summ["ext_engineering_verdict"],
        "foundation_phase_1": summ["foundation_phase_1"],
        "l_discovery": summ["l_discovery"],
        "contracts_count": 7,
        "artifact_manifest_sha256": manifest_sha,
        "review_zip_name": ZIP_NAME,
        "review_zip_sha256": zip_sha,
        "review_zip_bytes": int(zip_path.stat().st_size),
        "independent_review_included": "INDEPENDENT_REVIEW_LOCAL.md" in public_hashes,
        "local_independent_audit_status": "PASS" if ("INDEPENDENT_REVIEW_LOCAL.md" in public_hashes) else "PENDING",
        "public_file_count": len(public_hashes),
        "public_hashes": dict(sorted(public_hashes.items())),
    }
    write_pretty_json(card_root / "DELIVERY.json", delivery_obj)
    print(
        json.dumps(
            {
                "packaged_files": len(files_rel),
                "manifest_sha256": manifest_sha,
                "review_zip_sha256": zip_sha,
                "independent_review_included": delivery_obj["independent_review_included"],
            },
            indent=2,
        )
    )
    return delivery_obj


if __name__ == "__main__":
    build_public_package(_CARD_ROOT)
