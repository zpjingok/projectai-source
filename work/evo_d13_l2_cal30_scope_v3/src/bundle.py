"""Public byte scanner, ARTIFACT_MANIFEST.json, REVIEW.zip, and DELIVERY.json builder/validator (pure stdlib)."""

from __future__ import annotations

import io
import re
import stat
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

from .canonical import canonical_bytes, canonical_loads, sha256_bytes, sha256_file, write_canonical_json
from .constants import (
    BRANCH_NAME,
    BUDGET_CAPS,
    CONTRACT_PUBLIC_FILES,
    EVIDENCE_PUBLIC_FILES,
    EXECUTION_MODE,
    FROZEN_G2_FLAGS,
    FROZEN_HISTORY_AND_DOWNSTREAM,
    FROZEN_VOTING_LOCKS,
    GOVERNANCE_D13_SHA,
    LEDGER_FROZEN_LINES,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    REQUIRED_PARENT_SHA,
    RESEARCH_SCOPE,
    ROOT_MANIFEST_FILES,
    SEED_NAMESPACE,
    SRC_PUBLIC_FILES,
    TESTS_PUBLIC_FILES,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_CLOSEOUT_SHA,
    UPSTREAM_FILE_ANCHORS,
    UPSTREAM_POOL30_SHA,
    VERSION,
    WORK_ORDER_ID,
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
    return sorted(
        set(ROOT_MANIFEST_FILES)
        | set(CONTRACT_PUBLIC_FILES)
        | set(SRC_PUBLIC_FILES)
        | set(TESTS_PUBLIC_FILES)
        | set(EVIDENCE_PUBLIC_FILES)
    )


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
        "schema_version": "D13_L2_CAL30_V3_ARTIFACT_MANIFEST",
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


def build_delivery_dict(
    card_root: Path,
    *,
    summary: Dict[str, Any],
    scope: Dict[str, Any],
    subagent_count: int,
    subagent_rounds: int,
    local_audit_verdict: str,
    local_audit_first_opened_utc: Optional[str] = None,
) -> Dict[str, Any]:
    root = Path(card_root).resolve()
    zip_name = f"{WORK_ORDER_ID}_REVIEW.zip"
    pub_keys = [
        "SCOPE.json",
        "REPORT.md",
        "ARTIFACT_MANIFEST.json",
        zip_name,
        "REDTEAM_PRIOR_SEAL.json",
        "evidence/summary.json",
        "evidence/audit.json",
        "evidence/checks.json",
        "evidence/upstream_binding.json",
        "evidence/p01_independent_confirmation.json",
        "evidence/conditional_power.json",
        "evidence/conditional_coverage.json",
        "evidence/conditional_false_promotion.json",
        "evidence/formal_lock_summary.json",
        "evidence/tamper_test_summary.json",
    ]
    if (root / "INDEPENDENT_REVIEW_LOCAL.md").is_file():
        pub_keys.append("INDEPENDENT_REVIEW_LOCAL.md")
    pub_hashes = {rel: sha256_file(root / rel) for rel in sorted(pub_keys)}

    prior_seal = canonical_loads((root / "REDTEAM_PRIOR_SEAL.json").read_bytes())
    lock_sum = canonical_loads((root / "evidence/formal_lock_summary.json").read_bytes())

    return {
        "schema_version": "D13_L2_CAL30_V3_DELIVERY",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "branch": BRANCH_NAME,
        "required_parent_sha": REQUIRED_PARENT_SHA,
        "upstream_closeout_sha": UPSTREAM_CLOSEOUT_SHA,
        "upstream_cal30_v2_sha": UPSTREAM_CAL30_V2_SHA,
        "upstream_cal30_v1_sha": UPSTREAM_CAL30_V1_SHA,
        "upstream_pool30_sha": UPSTREAM_POOL30_SHA,
        "upstream_base30_sha": UPSTREAM_BASE30_SHA,
        "governance_d13_sha": GOVERNANCE_D13_SHA,
        "protocol_hash": scope["protocol_hash"],
        "seed_namespace": SEED_NAMESPACE,
        "execution_mode": EXECUTION_MODE,
        "calibration_scope": RESEARCH_SCOPE,
        "calibration_protocol": WORK_ORDER_ID,
        "engineering_result": summary["engineering_result"],
        "calibration_result": summary["calibration_result"],
        "low_base_rate_delta_power": summary["low_base_rate_delta_power"],
        "formal_lock_head_sha256": lock_sum["head_entry_sha256"],
        "prior_seal_sha256": prior_seal["seal_body_sha256"],
        "prior_seal_utc": prior_seal["sealed_at_utc"],
        "real_y": 0,
        "scientific_tickets": 0,
        "new_formal_cells": 5,
        "new_formal_replicates": 14000,
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": UPSTREAM_FILE_ANCHORS["runs/evolution_ledger.jsonl"],
        "now_md_lines": NOW_MD_LINES,
        "now_md_bytes": NOW_MD_BYTES,
        "now_md_sha256": UPSTREAM_FILE_ANCHORS["NOW.md"],
        "voting_locks": dict(FROZEN_VOTING_LOCKS),
        "g2_flags": dict(FROZEN_G2_FLAGS),
        "history_and_downstream": dict(FROZEN_HISTORY_AND_DOWNSTREAM),
        "local_subagent_audit": {
            "max_subagent_count": int(BUDGET_CAPS["max_subagent_count"]),
            "max_subagent_rounds": int(BUDGET_CAPS["max_subagent_rounds"]),
            "subagent_count": int(subagent_count),
            "subagent_rounds": int(subagent_rounds),
            "within_quota": (int(subagent_count) <= 1 and int(subagent_rounds) <= 1),
            "verdict": str(local_audit_verdict),
            "prior_seal_utc": prior_seal["sealed_at_utc"],
            "first_opened_utc": local_audit_first_opened_utc,
        },
        "public_hashes": pub_hashes,
        "scope_sha256": pub_hashes["SCOPE.json"],
    }


def write_delivery_json(
    card_root: Path,
    *,
    summary: Dict[str, Any],
    scope: Dict[str, Any],
    subagent_count: int,
    subagent_rounds: int,
    local_audit_verdict: str,
    local_audit_first_opened_utc: Optional[str] = None,
) -> str:
    root = Path(card_root).resolve()
    deliv = build_delivery_dict(
        root,
        summary=summary,
        scope=scope,
        subagent_count=subagent_count,
        subagent_rounds=subagent_rounds,
        local_audit_verdict=local_audit_verdict,
        local_audit_first_opened_utc=local_audit_first_opened_utc,
    )
    _, sha = write_canonical_json(root / "DELIVERY.json", deliv)
    return sha
