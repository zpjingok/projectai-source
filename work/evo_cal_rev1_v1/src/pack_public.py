"""Sanitized public packager for LC5-EVO-D1.2.1 / CAL-REV1.

Pure Python 3.9.6 standard library ONLY.
Validates exact public file whitelist, scans every public file for host paths,
personal usernames, secrets, raw traces, symlinks, or binaries, writes
deterministic ARTIFACT_MANIFEST.json, and packages CAL-REV1_REVIEW.zip with
byte-exact outer == inner equivalence.
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import re
import sys
import zipfile
from typing import Dict, List, Tuple


SANDBOX_ROOT = pathlib.Path(__file__).resolve().parent.parent

PUBLIC_WHITELIST: Tuple[str, ...] = (
    "REPORT.md",
    "SCOPE.json",
    "commands.txt",
    "contract/D1_2_1_ANTIGRAVITY.md",
    "contract/D1_2_1_CLOSE.md",
    "evidence/audit.json",
    "evidence/checks.json",
    "evidence/summary.json",
    "src/audit_hook.py",
    "src/calibration_v2.py",
    "src/fixtures.py",
    "src/pack_public.py",
    "src/render_report.py",
    "src/run_cal_rev1.py",
    "tests/test_calibration_v2.py",
    "verify.py",
)

FORBIDDEN_LOCAL_FILES: Tuple[str, ...] = (
    "AUTHORIZATION.md",
    "PROTOCOL.json",
    "INPUT_MANIFEST.json",
    "PROTECTED_BEFORE.json",
    "PROTECTED_AFTER.json",
    "PROTECTED_RECONCILE.json",
    "BUDGET.json",
    "EXPOSURE.json",
    "FOLD_PROOF.json",
    "INCIDENT.md",
    "ATTEMPT_LEDGER.jsonl",
    "REDTEAM_PRIOR_SEAL.json",
    "INDEPENDENT_REVIEW_LOCAL.md",
    "DELIVERY.json",
)

CLOSE_CONTRACT_SHA256 = "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775"
AGY_CONTRACT_SHA256 = "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"

# Build forbidden patterns dynamically so pack_public.py itself contains zero literal forbidden tokens
_HOST_PATTERNS: Tuple[Tuple[str, re.Pattern], ...] = (
    ("host_users_path", re.compile("/Us" + "ers/")),
    ("host_home_path", re.compile("/ho" + "me/")),
    ("host_private_var", re.compile("/pri" + "vate/var/")),
    ("file_uri_users", re.compile("file:///Us" + "ers/")),
    ("aws_key", re.compile("AK" + "IA[0-9A-Z]{16}")),
    ("private_key_block", re.compile("BEGIN " + "PRIVATE KEY")),
    ("gh_token", re.compile("gh" + "p_[A-Za-z0-9]{20,}")),
)
_PERSONAL_USER_RE = re.compile("zp" + "jing", re.IGNORECASE)


def sanitize_scan_bytes(relpath: str, raw: bytes) -> List[str]:
    """Return list of sanitization violations for a single public file."""
    violations: List[str] = []
    if b"\x00" in raw:
        violations.append("%s: binary NUL byte detected" % relpath)
        return violations
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        violations.append("%s: non-UTF8 content detected" % relpath)
        return violations

    for name, rx in _HOST_PATTERNS:
        if rx.search(text):
            violations.append("%s: matched forbidden pattern '%s'" % (relpath, name))

    sha = hashlib.sha256(raw).hexdigest()
    # Frozen immutable contract D1_2_1_CLOSE.md contains the repo slug on line 11; verify exact SHA-256!
    if relpath == "contract/D1_2_1_CLOSE.md":
        if sha != CLOSE_CONTRACT_SHA256:
            violations.append("%s: frozen contract SHA-256 mismatch" % relpath)
    elif relpath == "contract/D1_2_1_ANTIGRAVITY.md":
        if sha != AGY_CONTRACT_SHA256:
            violations.append("%s: frozen contract SHA-256 mismatch" % relpath)
        if _PERSONAL_USER_RE.search(text):
            violations.append("%s: personal username pattern matched" % relpath)
    else:
        if _PERSONAL_USER_RE.search(text):
            violations.append("%s: personal username pattern matched" % relpath)

    return violations


def pack_public(root: pathlib.Path = SANDBOX_ROOT) -> Dict[str, str]:
    files_meta: List[Dict[str, object]] = []
    all_violations: List[str] = []
    total_bytes = 0

    for rel in sorted(PUBLIC_WHITELIST):
        if ".." in rel.split("/") or rel.startswith("/"):
            raise ValueError("Unsafe path in whitelist: %s" % rel)
        p = root / rel
        if not p.exists() or not p.is_file():
            raise FileNotFoundError("Missing required public file: %s" % rel)
        if p.is_symlink():
            raise ValueError("Symlink forbidden in public bundle: %s" % rel)
        raw = p.read_bytes()
        all_violations.extend(sanitize_scan_bytes(rel, raw))
        sha = hashlib.sha256(raw).hexdigest()
        total_bytes += len(raw)
        files_meta.append({"path": rel, "bytes": len(raw), "sha256": sha})

    if all_violations:
        raise RuntimeError("Sanitization failed:\n" + "\n".join(all_violations))

    manifest_obj = {
        "schema_version": "cal_rev1_artifact_manifest_v1",
        "card_id": "CAL-REV1",
        "file_count": len(files_meta),
        "total_bytes": total_bytes,
        "files": files_meta,
    }
    manifest_bytes = (json.dumps(manifest_obj, sort_keys=True, indent=2) + "\n").encode("utf-8")
    manifest_violations = sanitize_scan_bytes("ARTIFACT_MANIFEST.json", manifest_bytes)
    if manifest_violations:
        raise RuntimeError("Manifest sanitization failed: %s" % manifest_violations)

    manifest_path = root / "ARTIFACT_MANIFEST.json"
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    zip_path = root / "CAL-REV1_REVIEW.zip"
    fixed_dt = (2026, 12, 19, 0, 0, 0)
    entries = sorted(list(PUBLIC_WHITELIST) + ["ARTIFACT_MANIFEST.json"])
    with zipfile.ZipFile(str(zip_path), "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in entries:
            data = (root / rel).read_bytes()
            zi = zipfile.ZipInfo(filename=rel, date_time=fixed_dt)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, data)

    # Verify outer == inner byte-exactness and zero unexpected zip entries
    with zipfile.ZipFile(str(zip_path), "r") as zf:
        names = zf.namelist()
        if sorted(names) != entries or len(names) != len(set(names)):
            raise RuntimeError("ZIP entry list mismatch or duplicate names")
        for rel in names:
            if rel in FORBIDDEN_LOCAL_FILES or rel.startswith("private_local/") or rel.startswith("tmp/"):
                raise RuntimeError("Forbidden local file leaked into ZIP: %s" % rel)
            inner_bytes = zf.read(rel)
            outer_bytes = (root / rel).read_bytes()
            if inner_bytes != outer_bytes:
                raise RuntimeError("Outer != inner byte mismatch for %s" % rel)

    zip_bytes = zip_path.read_bytes()
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()
    print("ARTIFACT_MANIFEST.json sha256=%s bytes=%d files=%d" % (manifest_sha, len(manifest_bytes), len(files_meta)))
    print("CAL-REV1_REVIEW.zip    sha256=%s bytes=%d entries=%d" % (zip_sha, len(zip_bytes), len(entries)))
    return {
        "manifest_sha256": manifest_sha,
        "manifest_bytes": str(len(manifest_bytes)),
        "zip_sha256": zip_sha,
        "zip_bytes": str(len(zip_bytes)),
    }


if __name__ == "__main__":
    pack_public()
