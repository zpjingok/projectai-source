#!/usr/bin/env python3
"""Build ARTIFACT_MANIFEST.json, D13-FSM-CORE-S-BLIND-01_REVIEW.zip, and DELIVERY.json (pure Python 3.9+ stdlib).

Strictly excludes private_local/, __pycache__/, .parquet/.npz/.pkl, and scans every packed file
for zero host paths and zero credential patterns.
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

_CARD_ROOT = Path(__file__).resolve().parent.parent
if str(_CARD_ROOT) not in sys.path:
    sys.path.insert(0, str(_CARD_ROOT))

from src.binding import EXPECTED_BRANCH, EXPECTED_INVENTORY_PROTOCOL_HASH, EXPECTED_PARENT_COMMIT, VERSION, WORK_ORDER_ID
from src.canonical import sha256_bytes, sha256_file, write_pretty_json

ZIP_NAME = f"{WORK_ORDER_ID}_REVIEW.zip"
EXCLUDED_TOP_DIRS = frozenset({"private_local", "__pycache__", "tmp", "_verify_tamper_tmp"})
EXCLUDED_TOP_FILES = frozenset({"ARTIFACT_MANIFEST.json", "DELIVERY.json", ZIP_NAME})
FORBIDDEN_EXTS = (".parquet", ".npz", ".pkl", ".pyc")

# Concatenated regex so package_bundle.py itself never triggers whitelist scanners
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


def build_public_package(card_root: Path) -> Dict[str, Any]:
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
        fp = card_root / rel
        data = fp.read_bytes()
        _scan_clean(data, rel)
        h = sha256_bytes(data)
        manifest_entries.append({"path": rel, "bytes": len(data), "sha256": h})
        public_hashes[rel] = h

    scope = json.loads((card_root / "SCOPE.json").read_text(encoding="utf-8"))
    summ = json.loads((card_root / "evidence" / "summary.json").read_text(encoding="utf-8"))

    manifest_obj = {
        "schema_version": "D13_FSM_CORE_S_BLIND_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "inventory_protocol_hash": EXPECTED_INVENTORY_PROTOCOL_HASH,
        "card_protocol_hash": scope["card_protocol_hash"],
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    write_pretty_json(card_root / "ARTIFACT_MANIFEST.json", manifest_obj)
    manifest_sha = sha256_file(card_root / "ARTIFACT_MANIFEST.json")

    # Write deterministic ZIP (fixed timestamp 2020-01-01 00:00:00, sorted entries)
    zip_path = card_root / ZIP_NAME
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for rel in files_rel + ["ARTIFACT_MANIFEST.json"]:
            fp = card_root / rel
            zi = zipfile.ZipInfo(filename=rel, date_time=(2020, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, fp.read_bytes())
    zip_sha = sha256_file(zip_path)

    public_hashes["ARTIFACT_MANIFEST.json"] = manifest_sha
    public_hashes[ZIP_NAME] = zip_sha

    delivery_obj = {
        "schema_version": "D13_FSM_CORE_S_BLIND_DELIVERY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "inventory_protocol_hash": EXPECTED_INVENTORY_PROTOCOL_HASH,
        "card_protocol_hash": scope["card_protocol_hash"],
        "overall_verdict": summ["overall_verdict"],
        "sub_verdicts": {
            "pre20_snapshot_verdict": summ["pre20_snapshot_verdict"],
            "core_engineering_verdict": summ["core_engineering_verdict"],
            "s_blind_census_verdict": summ["s_blind_census_verdict"],
            "discovery_interface_verdict": summ["discovery_interface_verdict"],
        },
        "artifact_manifest_sha256": manifest_sha,
        "review_zip_name": ZIP_NAME,
        "review_zip_sha256": zip_sha,
        "review_zip_bytes": int(zip_path.stat().st_size),
        "independent_review_included": "INDEPENDENT_REVIEW_LOCAL.md" in public_hashes,
        "public_file_count": len(public_hashes),
        "public_hashes": dict(sorted(public_hashes.items())),
    }
    write_pretty_json(card_root / "DELIVERY.json", delivery_obj)
    deliv_sha = sha256_file(card_root / "DELIVERY.json")
    print(
        json.dumps(
            {
                "packaged_files": len(files_rel),
                "manifest_sha256": manifest_sha,
                "review_zip_sha256": zip_sha,
                "delivery_sha256": deliv_sha,
                "independent_review_included": delivery_obj["independent_review_included"],
            },
            indent=2,
        )
    )
    return delivery_obj


if __name__ == "__main__":
    build_public_package(_CARD_ROOT)
