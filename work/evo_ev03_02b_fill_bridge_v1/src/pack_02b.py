"""Safe in-sandbox packager and PROTECTED_AFTER auditor for `LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0`.

Stays 100% inside `work/evo_ev03_02b_fill_bridge_v1/`:
- Verifies PROTECTED_AFTER.json == PROTECTED_BEFORE.json across all 67 read-only files (including
  11 core_v1 FROZEN.sha256 files, 319-line runs/evolution_ledger.jsonl, 6 pre-existing unstaged docs,
  all sealed 02a/core_v2 artifacts, and E01 read-only benchmarks);
- Enforces 0 symlinks, 0 `..` traversal, 0 `.parquet/.npz/.npy/.pt/.pkl/.csv/.pyc`, 0 host personal paths,
  `d_only_local/fills_diff.parquet` strictly excluded, and `EV03_02B_REVIEW.zip < 5 MiB`;
- Writes `ARTIFACT_MANIFEST.json` and deterministic `EV03_02B_REVIEW.zip`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import subprocess
import sys
import zipfile
from typing import Any, Dict, List

FORBIDDEN_ZIP_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
HOST_PERSONAL_TOKENS = (
    "/" + "Users" + "/",
    "/" + "home" + "/",
    "\\" + "Users" + "\\",
)
MAX_ZIP_BYTES = 5 * 1024 * 1024


def _sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _read_bytes(p: str) -> bytes:
    with open(p, "rb") as f:
        return f.read()


def build_package() -> Dict[str, Any]:
    sb = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if os.path.basename(sb) != "evo_ev03_02b_fill_bridge_v1":
        raise RuntimeError(f"pack_02b.py must run strictly inside evo_ev03_02b_fill_bridge_v1, got {sb}")
    repo = os.path.dirname(os.path.dirname(sb))

    # 1. Verify PROTECTED_AFTER == PROTECTED_BEFORE across all 67 read-only files
    pb = json.loads(_read_bytes(os.path.join(sb, "PROTECTED_BEFORE.json")).decode("utf-8"))
    after_files: Dict[str, Any] = {}
    mismatches: List[str] = []
    for rel, exp in sorted(pb["files"].items()):
        fp = os.path.join(repo, rel)
        raw = _read_bytes(fp)
        gp = subprocess.run(["git", "-C", repo, "show", f"HEAD:{rel}"], capture_output=True)
        head_raw = gp.stdout if gp.returncode == 0 else None
        cur: Dict[str, Any] = {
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
        "schema_version": "EV03_02B_PROTECTED_SNAPSHOT_V1",
        "captured_stage": "AFTER_EXECUTION",
        "captured_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "baseline_contract_anchor_head": pb["baseline_contract_anchor_head"],
        "current_git_head": pb["current_git_head"],
        "core_v1_frozen_11_verified": len(mismatches) == 0,
        "protected_file_count": len(after_files),
        "all_protected_files_byte_identical": len(mismatches) == 0,
        "mismatches": mismatches,
        "files": after_files,
    }
    with open(os.path.join(sb, "PROTECTED_AFTER.json"), "w", encoding="utf-8") as f:
        f.write(json.dumps(pa, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
    if mismatches:
        raise RuntimeError(f"Protected read-only file modified! {mismatches}")

    # 2. Collect explicit package file list (strictly EXCLUDING d_only_local/)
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
        base = os.path.join(sb, sub)
        for dp, dn, fns in os.walk(base):
            dn[:] = sorted(d for d in dn if d != "__pycache__" and not d.startswith("."))
            for fn in sorted(fns):
                if fn.startswith("."):
                    continue
                fp = os.path.join(dp, fn)
                if os.path.islink(fp):
                    raise RuntimeError(f"Symlink forbidden in package: {fp}")
                rel = os.path.relpath(fp, sb).replace("\\", "/")
                include_rels.append(rel)

    include_rels = sorted(set(include_rels))
    files_manifest: Dict[str, Dict[str, Any]] = {}
    for rel in include_rels:
        if ".." in rel or rel.startswith("/") or rel.startswith("d_only_local/"):
            raise RuntimeError(f"Unsafe or excluded path in package: {rel}")
        if any(rel.lower().endswith(ext) for ext in FORBIDDEN_ZIP_EXTS):
            raise RuntimeError(f"Forbidden binary/data extension in package: {rel}")
        fp = os.path.join(sb, rel)
        if os.path.islink(fp) or not os.path.isfile(fp):
            raise RuntimeError(f"Invalid package entry: {rel}")
        raw = _read_bytes(fp)
        txt = raw.decode("utf-8")
        for tok in HOST_PERSONAL_TOKENS:
            if tok in txt:
                raise RuntimeError(f"Host personal path token '{tok}' leaked in {rel}")
        files_manifest[rel] = {
            "sha256": _sha256_bytes(raw),
            "size_bytes": len(raw),
        }

    manifest_doc = {
        "schema_version": "EV03_02B_ARTIFACT_MANIFEST_V1",
        "work_order": "LC5-EVO-D1.2 / CP-2 / 02b / EV03 / FILL_BRIDGE_G0",
        "exclusive_sandbox": "work/evo_ev03_02b_fill_bridge_v1",
        "excluded_local_only": [
            "d_only_local/",
            "tmp/",
            "__pycache__/",
            "EV03_02B_REVIEW.zip",
            "EV03_02B_SUMMARY.md",
        ],
        "file_count_excluding_manifest": len(files_manifest),
        "total_packaged_entries_including_manifest": len(files_manifest) + 1,
        "files": files_manifest,
    }
    manifest_bytes = (json.dumps(manifest_doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n").encode("utf-8")
    with open(os.path.join(sb, "ARTIFACT_MANIFEST.json"), "wb") as f:
        f.write(manifest_bytes)
    manifest_sha = _sha256_bytes(manifest_bytes)

    zip_path = os.path.join(sb, "EV03_02B_REVIEW.zip")
    if os.path.exists(zip_path):
        os.remove(zip_path)

    fixed_dt = (2026, 12, 18, 2, 30, 0)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for rel in sorted(list(files_manifest.keys()) + ["ARTIFACT_MANIFEST.json"]):
            data = _read_bytes(os.path.join(sb, rel))
            zi = zipfile.ZipInfo(filename=rel, date_time=fixed_dt)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)

    zip_bytes = _read_bytes(zip_path)
    if len(zip_bytes) >= MAX_ZIP_BYTES:
        raise RuntimeError(f"EV03_02B_REVIEW.zip exceeded 5 MiB cap: {len(zip_bytes)}")
    return {
        "zip_rel_path": "work/evo_ev03_02b_fill_bridge_v1/EV03_02B_REVIEW.zip",
        "zip_size_bytes": len(zip_bytes),
        "zip_sha256": _sha256_bytes(zip_bytes),
        "artifact_manifest_sha256": manifest_sha,
        "packaged_file_count": len(files_manifest) + 1,
        "protected_files_unchanged": len(after_files),
    }


if __name__ == "__main__":
    res = build_package()
    print(json.dumps(res, indent=2))
    sys.exit(0)
