"""Safe in-sandbox packager and PROTECTED_AFTER auditor for LC5-EVO-D1.2 / 01c / EV01 D10 expansion.

Stays 100% inside work/evo_ev01_01c_d10_v1/, verifies zero modifications to all 36
protected files (and 319-line runs/evolution_ledger.jsonl), enforces zero .parquet/.npz,
zero symlinks, < 5 MB size cap, and zero host personal path leaks inside EV01_01C_REVIEW.zip.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from typing import Any, Dict, List

FORBIDDEN_ZIP_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
HOST_PERSONAL_TOKENS = (
    "/" + "Users" + "/",
    "/" + "home" + "/",
    "\\" + "Users" + "\\",
)
MAX_ZIP_BYTES = 5 * 1024 * 1024  # 5 MiB


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def build_package() -> Dict[str, Any]:
    sb = Path(__file__).resolve().parents[1]
    if sb.name != "evo_ev01_01c_d10_v1":
        raise RuntimeError(f"pack_01c.py must run strictly inside evo_ev01_01c_d10_v1, got {sb}")
    repo = sb.parents[1]

    # 1. Verify PROTECTED_AFTER == PROTECTED_BEFORE across all 36 read-only files
    pb = json.loads((sb / "PROTECTED_BEFORE.json").read_text(encoding="utf-8"))
    after_files: Dict[str, Any] = {}
    mismatches: List[str] = []
    for rel, exp in sorted(pb["files"].items()):
        fp = repo / rel
        raw = fp.read_bytes()
        gp = subprocess.run(["git", "-C", str(repo), "show", f"HEAD:{rel}"], capture_output=True)
        head_raw = gp.stdout if gp.returncode == 0 else None
        cur = {
            "git_head_sha256": _sha256_bytes(head_raw) if head_raw is not None else None,
            "git_head_size_bytes": len(head_raw) if head_raw is not None else None,
            "working_tree_sha256": _sha256_bytes(raw),
            "working_tree_size_bytes": len(raw),
        }
        if "line_count" in exp:
            cur["line_count"] = sum(1 for ln in raw.splitlines() if ln.strip())
        after_files[rel] = cur
        if cur != exp:
            mismatches.append(f"{rel}: before={exp} != after={cur}")

    pa = {
        "schema_version": "EV01_01C_PROTECTED_SNAPSHOT_V1",
        "captured_stage": "AFTER_EXECUTION",
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "baseline_contract_anchor_head": pb["baseline_contract_anchor_head"],
        "current_git_head": pb["current_git_head"],
        "protected_file_count": len(after_files),
        "all_36_protected_files_byte_identical": len(mismatches) == 0,
        "mismatches": mismatches,
        "files": after_files,
    }
    (sb / "PROTECTED_AFTER.json").write_text(json.dumps(pa, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if mismatches:
        raise RuntimeError(f"Protected read-only file modified! {mismatches}")

    # 2. Collect explicit package file list inside work/evo_ev01_01c_d10_v1/
    include_rels: List[str] = [
        "AUTHORIZATION.md",
        "PROTOCOL.json",
        "INPUT_MANIFEST.json",
        "EXPOSURE.json",
        "FOLD_PROOF.json",
        "PROTECTED_BEFORE.json",
        "PROTECTED_AFTER.json",
        "ATTEMPT_LEDGER.jsonl",
        "BUDGET.json",
        "CHANGELOG.md",
        "INCIDENT.md",
        "NOT_APPLICABLE.md",
        "commands.txt",
    ]
    for sub in ("src", "tests", "evidence"):
        for p in sorted((sb / sub).rglob("*")):
            if p.is_symlink():
                raise RuntimeError(f"Symlink forbidden in package: {p}")
            if p.is_dir():
                continue
            if "__pycache__" in p.parts or p.name.startswith("."):
                continue
            include_rels.append(str(p.relative_to(sb)).replace("\\", "/"))

    include_rels = sorted(set(include_rels))
    files_manifest: Dict[str, Dict[str, Any]] = {}
    for rel in include_rels:
        if ".." in rel or rel.startswith("/"):
            raise RuntimeError(f"Unsafe path in package: {rel}")
        if any(rel.lower().endswith(ext) for ext in FORBIDDEN_ZIP_EXTS):
            raise RuntimeError(f"Forbidden binary/data extension in package: {rel}")
        fp = sb / rel
        if fp.is_symlink() or not fp.is_file():
            raise RuntimeError(f"Invalid package entry: {rel}")
        raw = fp.read_bytes()
        txt = raw.decode("utf-8")
        for tok in HOST_PERSONAL_TOKENS:
            if tok in txt:
                raise RuntimeError(f"Host personal path token leaked in {rel}")
        files_manifest[rel] = {
            "sha256": _sha256_bytes(raw),
            "size_bytes": len(raw),
        }

    manifest_doc = {
        "schema_version": "EV01_01C_ARTIFACT_MANIFEST_V1",
        "work_order": "LC5-EVO-D1.2 / 01c / EV01_D10_FULL_EXPANSION",
        "exclusive_sandbox": "work/evo_ev01_01c_d10_v1",
        "excluded_local_only_dirs": [
            "d_only_local/",
            "runs/",
            "tmp/",
            "__pycache__/",
            "EV01_01C_REVIEW.zip",
            "EV01_01C_SUMMARY.md",
        ],
        "file_count_excluding_manifest": len(files_manifest),
        "total_packaged_entries_including_manifest": len(files_manifest) + 1,
        "files": files_manifest,
    }
    manifest_bytes = (json.dumps(manifest_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    (sb / "ARTIFACT_MANIFEST.json").write_bytes(manifest_bytes)
    manifest_sha = _sha256_bytes(manifest_bytes)

    zip_path = sb / "EV01_01C_REVIEW.zip"
    if zip_path.exists():
        zip_path.unlink()

    fixed_dt = (2026, 12, 17, 18, 25, 0)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in sorted(list(files_manifest.keys()) + ["ARTIFACT_MANIFEST.json"]):
            data = (sb / rel).read_bytes()
            zi = zipfile.ZipInfo(filename=rel, date_time=fixed_dt)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)

    zip_bytes = zip_path.read_bytes()
    if len(zip_bytes) >= MAX_ZIP_BYTES:
        raise RuntimeError(f"EV01_01C_REVIEW.zip exceeded 5 MiB cap: {len(zip_bytes)}")
    zip_sha = _sha256_bytes(zip_bytes)
    return {
        "zip_rel_path": "work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip",
        "zip_size_bytes": len(zip_bytes),
        "zip_sha256": zip_sha,
        "artifact_manifest_sha256": manifest_sha,
        "packaged_file_count": len(files_manifest) + 1,
        "protected_36_files_unchanged": True,
    }


if __name__ == "__main__":
    res = build_package()
    print(json.dumps(res, indent=2))
    sys.exit(0)
