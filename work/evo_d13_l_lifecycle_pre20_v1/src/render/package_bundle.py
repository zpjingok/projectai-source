"""Public artifact manifest, REVIEW.zip packager, and DELIVERY.json generator.

Pure Python 3.9+ standard library only.
Enforces: ZERO private_local files, ZERO .parquet/.npz/.pkl, ZERO host paths, ZERO image/chart files.
"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List

from ..binding import (
    EXPECTED_BRANCH,
    EXPECTED_PARENT_COMMIT,
    FORBIDDEN_IMAGE_CHART_EXTS,
    GOVERNANCE_LOCKS,
    UPSTREAM_CORE_COMMIT,
    VERSION,
    WORK_ORDER_ID,
)
from ..canonical import canonical_sha256, sha256_bytes, sha256_file, strict_json_loads, write_pretty_json

HOST_PATH_RE = re.compile(r"/(?:Users|home)/[^/\s]+", re.I)
REVIEW_ZIP_NAME = f"{WORK_ORDER_ID}_REVIEW.zip"


def collect_public_files(card_root: Path) -> List[Path]:
    """Collect all authorized public files in card_root (strictly excluding private_local, caches, zip, manifests)."""
    exclude_top = {"private_local", "__pycache__", "_verify_tamper_tmp", "tmp"}
    exclude_root_files = {REVIEW_ZIP_NAME, "ARTIFACT_MANIFEST.json", "DELIVERY.json"}
    files: List[Path] = []
    for fp in sorted(card_root.rglob("*")):
        if not fp.is_file():
            continue
        rel = fp.relative_to(card_root).as_posix()
        parts = rel.split("/")
        if any(p in exclude_top for p in parts):
            continue
        if rel in exclude_root_files:
            continue
        if fp.suffix.lower() in (".parquet", ".npz", ".pkl", ".pyc"):
            raise ValueError(f"PRIVATE_OR_COMPILED_FILE_IN_PUBLIC_TREE:{rel}")
        if fp.suffix.lower() in FORBIDDEN_IMAGE_CHART_EXTS:
            raise ValueError(f"IMAGE_OR_CHART_FILE_FORBIDDEN:{rel}")
        files.append(fp)
    return files


def scan_public_bytes_clean(rel: str, data: bytes) -> None:
    text = data.decode("utf-8", errors="replace").replace("\\/", "/").replace("\0", "")
    if HOST_PATH_RE.search(text):
        raise ValueError(f"HOST_PATH_LEAK:{rel}")


def package_public_bundle(card_root: Path) -> Dict[str, Any]:
    """Build ARTIFACT_MANIFEST.json, D13-L-LIFECYCLE-PRE20-01_REVIEW.zip, and DELIVERY.json."""
    card_root = Path(card_root).resolve()
    pub_files = collect_public_files(card_root)

    entries: Dict[str, Dict[str, Any]] = {}
    for fp in pub_files:
        rel = fp.relative_to(card_root).as_posix()
        data = fp.read_bytes()
        scan_public_bytes_clean(rel, data)
        entries[rel] = {"bytes": len(data), "sha256": sha256_bytes(data)}

    # Protocol hash derived canonically from the 6 frozen contracts + SCOPE.json
    proto_payload = {
        rel: strict_json_loads((card_root / rel).read_bytes(), rel)
        for rel in sorted(entries.keys())
        if rel == "SCOPE.json" or rel.startswith("contract/")
    }
    card_protocol_hash = canonical_sha256(proto_payload)

    manifest_obj = {
        "schema_version": "D13_L_ARTIFACT_MANIFEST_V1",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "card_protocol_hash": card_protocol_hash,
        "public_file_count": len(entries),
        "files": entries,
    }
    _, manifest_sha = write_pretty_json(card_root / "ARTIFACT_MANIFEST.json", manifest_obj)

    # Deterministic REVIEW.zip (fixed timestamp 2020-01-01 00:00:00, sorted order, includes ARTIFACT_MANIFEST.json)
    zip_path = card_root / REVIEW_ZIP_NAME
    zip_members = list(pub_files) + [card_root / "ARTIFACT_MANIFEST.json"]
    zip_members.sort(key=lambda p: p.relative_to(card_root).as_posix())
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for fp in zip_members:
            rel = fp.relative_to(card_root).as_posix()
            data = fp.read_bytes()
            scan_public_bytes_clean(rel, data)
            zi = zipfile.ZipInfo(filename=rel, date_time=(2020, 1, 1, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, data)
    zip_sha = sha256_file(zip_path)

    public_hashes = {rel: meta["sha256"] for rel, meta in sorted(entries.items())}
    public_hashes["ARTIFACT_MANIFEST.json"] = manifest_sha
    public_hashes[REVIEW_ZIP_NAME] = zip_sha

    summ = strict_json_loads((card_root / "evidence/summary.json").read_bytes(), "summary.json")
    has_local_audit = (card_root / "INDEPENDENT_REVIEW_LOCAL.md").exists()

    delivery_obj = {
        "schema_version": "D13_L_DELIVERY_V1",
        "work_order_id": WORK_ORDER_ID,
        "version": VERSION,
        "branch": EXPECTED_BRANCH,
        "parent_commit": EXPECTED_PARENT_COMMIT,
        "upstream_core_commit": UPSTREAM_CORE_COMMIT,
        "card_protocol_hash": card_protocol_hash,
        "artifact_manifest_sha256": manifest_sha,
        "review_zip_name": REVIEW_ZIP_NAME,
        "review_zip_sha256": zip_sha,
        "local_independent_audit_present": has_local_audit,
        "stage_b_verdict": summ["stage_b_verdict"],
        "stage_c_trials_consumed": summ["stage_c_trials_consumed"],
        "y01_y20_passed": summ["passed"],
        "governance_locks": GOVERNANCE_LOCKS,
        "public_hashes": public_hashes,
    }
    _, delivery_sha = write_pretty_json(card_root / "DELIVERY.json", delivery_obj)

    return {
        "card_protocol_hash": card_protocol_hash,
        "artifact_manifest_sha256": manifest_sha,
        "review_zip_sha256": zip_sha,
        "delivery_sha256": delivery_sha,
        "public_file_count": len(public_hashes),
    }


def main() -> None:
    card_root = Path(__file__).resolve().parents[2]
    res = package_public_bundle(card_root)
    print(f"PACKAGED {WORK_ORDER_ID}: files={res['public_file_count']} zip={res['review_zip_sha256'][:16]} delivery={res['delivery_sha256'][:16]}")


if __name__ == "__main__":
    main()
