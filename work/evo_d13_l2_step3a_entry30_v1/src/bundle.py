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
    FROZEN_UPSTREAM_STATUS,
    GOVERNANCE_D13_SHA,
    LEDGER_FROZEN_LINES,
    LEDGER_FROZEN_SHA256,
    MANDATORY_TAIL_LOCK,
    NOW_MD_BYTES,
    NOW_MD_LINES,
    NOW_MD_SHA256,
    PRIMARY_ENDPOINT,
    REQUIRED_PARENT_SHA,
    RESEARCH_SCOPE,
    RESERVED_LEDGER_TRIAL_IDS,
    ROOT_MANIFEST_FILES,
    SCIENTIFIC_TRIAL_UID,
    SEED_NAMESPACE,
    SRC_PUBLIC_FILES,
    TESTS_PUBLIC_FILES,
    UPSTREAM_BASE30_SHA,
    UPSTREAM_CAL30_V1_SHA,
    UPSTREAM_CAL30_V2_SHA,
    UPSTREAM_CAL30_V3_SHA,
    UPSTREAM_CLOSEOUT_SHA,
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
FIXED_ZIP_DT = (2026, 12, 22, 0, 0, 0)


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
        "schema_version": "D13_L2_STEP3A_ARTIFACT_MANIFEST_V1",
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
        "evidence/summary.json",
        "evidence/audit.json",
        "evidence/checks.json",
        "evidence/stage_a_closeout.json",
        "evidence/upstream_binding.json",
        "evidence/prediction_seal_chain.json",
        "evidence/scientific_trial_receipt.json",
        "evidence/label_conservation.json",
        "evidence/gate_waterfall.json",
        "evidence/nb_l3_cal30_03_01_closeout.json",
        "evidence/tamper_test_summary.json",
    ]
    if (root / "REDTEAM_PRIOR_SEAL.json").is_file():
        pub_keys.append("REDTEAM_PRIOR_SEAL.json")
    if (root / "INDEPENDENT_REVIEW_LOCAL.md").is_file():
        pub_keys.append("INDEPENDENT_REVIEW_LOCAL.md")
    pub_hashes = {rel: sha256_file(root / rel) for rel in sorted(pub_keys)}

    prior_seal_sha = None
    prior_seal_utc = None
    if (root / "REDTEAM_PRIOR_SEAL.json").is_file():
        ps = canonical_loads((root / "REDTEAM_PRIOR_SEAL.json").read_bytes())
        prior_seal_sha = ps["seal_body_sha256"]
        prior_seal_utc = ps["sealed_at_utc"]

    seal_chain = canonical_loads((root / "evidence/prediction_seal_chain.json").read_bytes())
    receipt = canonical_loads((root / "evidence/scientific_trial_receipt.json").read_bytes())

    return {
        "schema_version": "D13_L2_STEP3A_DELIVERY_V1",
        "work_order": WORK_ORDER_ID,
        "version": VERSION,
        "branch": BRANCH_NAME,
        "parent_commit": REQUIRED_PARENT_SHA,
        "upstream_commits": {
            "governance_d13": GOVERNANCE_D13_SHA,
            "base30": UPSTREAM_BASE30_SHA,
            "pool30": UPSTREAM_POOL30_SHA,
            "cal30_v1": UPSTREAM_CAL30_V1_SHA,
            "cal30_v2": UPSTREAM_CAL30_V2_SHA,
            "closeout": UPSTREAM_CLOSEOUT_SHA,
            "cal30_v3_scope": UPSTREAM_CAL30_V3_SHA,
        },
        "protocol_hash": scope["protocol_hash"],
        "seed_namespace": SEED_NAMESPACE,
        "research_scope": RESEARCH_SCOPE,
        "primary_endpoint": PRIMARY_ENDPOINT,
        "scientific_trial_uid": SCIENTIFIC_TRIAL_UID,
        "reserved_ledger_trial_ids": list(RESERVED_LEDGER_TRIAL_IDS),
        "engineering_verdict": summary["engineering_verdict"],
        "scientific_verdict": summary["scientific_verdict"],
        "real_y_exposed": bool(receipt["real_y_exposed"]),
        "scientific_tickets_consumed": int(receipt["scientific_tickets_consumed"]),
        "formal_real_run_count": int(receipt["formal_real_run_count"]),
        "stage_a_seal_sha256": seal_chain["genesis_stage_a_seal_sha256"],
        "final_prediction_seal_sha256": seal_chain["head_seal_sha256"],
        "evolution_ledger_lines": LEDGER_FROZEN_LINES,
        "evolution_ledger_sha256": LEDGER_FROZEN_SHA256,
        "now_md_lines": NOW_MD_LINES,
        "now_md_bytes": NOW_MD_BYTES,
        "now_md_sha256": NOW_MD_SHA256,
        "upstream_status": dict(FROZEN_UPSTREAM_STATUS),
        "mandatory_tail_lock": dict(MANDATORY_TAIL_LOCK),
        "local_subagent_audit": {
            "max_subagent_count": int(BUDGET_CAPS["max_subagent_count"]),
            "max_subagent_rounds": int(BUDGET_CAPS["max_subagent_rounds"]),
            "subagent_count": int(subagent_count),
            "subagent_rounds": int(subagent_rounds),
            "within_quota": (int(subagent_count) <= 1 and int(subagent_rounds) <= 1),
            "verdict": str(local_audit_verdict),
            "prior_seal_sha256": prior_seal_sha,
            "prior_seal_utc": prior_seal_utc,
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
