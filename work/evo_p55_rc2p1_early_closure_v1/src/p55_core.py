"""Core constants, validators, and digest guards for Container 5B (`V40-V43` + `P55` Early Closure).

Pure Python 3.9.6 standard library ONLY.
Enforces:
  - ADV-CP4-GEM-01: Zero host-path leakage (file-URI home, host user home, or private-var paths).
  - ADV-CP4-GEM-02: Programmatic 64-hex SHA-256 and exact disk byte-size assertions.
  - ADV-CP2-GEM-02: Strict `BLOCKED_` prefix on every blocked/denied record.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Tuple

PROTOCOL_ID = "LC5-EVO-D1.2-CP5-5B-P55-EARLY-CLOSURE-V1"
WORK_ORDER_ID = "LC5-EVO-D1.2-CP5-CLOSURE-V1 / Container 5B / V40-V43 & P55 Early Closure"
SANDBOX_REL = "work/evo_p55_rc2p1_early_closure_v1"
ASSIGNMENT_STARTED_AT_UTC = "2026-12-18T17:44:41Z"

BASELINE_ANCHOR_SHA = "ac93aefb6fe14dd1941b3144b2221b010fc1f209"
GIT_HEAD_CP4 = "c264fe5ab54d125020e3a882fc8731bb47465103"

# Quadruple ledger prefix locks verified before & after appending L344..L345 (trial_id = 435, 436)
LEDGER_PRE_CP3_LINES = 319
LEDGER_PRE_CP3_BYTES = 212541
LEDGER_PRE_CP3_SHA256 = "3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a"

LEDGER_PRE_CP4_LINES = 331
LEDGER_PRE_CP4_BYTES = 227694
LEDGER_PRE_CP4_SHA256 = "8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f"

LEDGER_PRE_CP5_LINES = 341
LEDGER_PRE_CP5_BYTES = 241161
LEDGER_PRE_CP5_SHA256 = "a24e8d8de2aa13ceaf3f85e7b78c491f76aa853e9ad4fb431d89d75bcf8d48f3"

LEDGER_POST_5A_LINES = 343
LEDGER_POST_5A_BYTES = 243412
LEDGER_POST_5A_SHA256 = "ba1f74b138713c7b535ff9ce1b4bd386674b9b9fc6ab7ab0ccdf37b33dfffd0b"

LEDGER_POST_5B_LINES = 345
LEDGER_EXPECTED_NEW_TRIAL_IDS = (435, 436)

# Budget hard caps for Container 5B
BUDGET_WALL_MIN_CAP = 25.0
BUDGET_BUILDER_TARGET_WALL_MIN = 16.0
BUDGET_REDTEAM_RESERVE_WALL_MIN = 9.0
BUDGET_CPU_CORE_H_CAP = 0.35
BUDGET_PEAK_RSS_MB_CAP = 1024.0

# Statutory closure & gate disposition constants
FINAL_CLOSURE_VERDICT = "NO_CANDIDATE / RESEARCH_ONLY"
STATUTORY_GATE_DISPOSITIONS: Dict[str, str] = {
    "V40": "NOT_RUN_LOCKED_ZERO_QUALIFIED_CANDIDATES",
    "V41": "NOT_RUN_NO_CANDIDATE_G0_BRIDGE_READY_IN_EV03_EV30",
    "V42": "NOT_RUN_NO_CANDIDATE_G0_BRIDGE_READY_IN_EV03_EV30",
    "V43": "D_DOMAIN_ZERO_PROMOTED_CANDIDATE_S_DOMAIN_ADAPTER_CERTIFIED",
    "V44": "FOLDED_INTO_EV37_EXCLUSION_LEDGER_AND_P55",
    "P50_P54": "NOT_RUN_SEALED_BY_P55_EARLY_CLOSURE",
}

EV37_READONLY_INPUT_RELS: Tuple[str, ...] = (
    "work/evo_pkg13_ev37_master_archive_v1/ARTIFACT_MANIFEST.json",
    "work/evo_pkg13_ev37_master_archive_v1/EV37_REVIEW.zip",
    "work/evo_pkg13_ev37_master_archive_v1/PROTOCOL.json",
    "work/evo_pkg13_ev37_master_archive_v1/evidence/full_trial_master_ledger.json",
    "work/evo_pkg13_ev37_master_archive_v1/evidence/exclusion_and_negative_heritage.json",
    "work/evo_pkg13_ev37_master_archive_v1/evidence/dependency_dag.json",
    "work/evo_pkg13_ev37_master_archive_v1/evidence/snapshot_registry.json",
)

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

# ADV-CP4-GEM-01 host-path leak regex (constructed without raw forbidden literal substrings)
_U_TOK = "/" + "Users" + "/"
_H_TOK = "/" + "home" + "/"
_PV_TOK = "/private/" + "var/"
_WU_TOK = "\\" + "Users" + "\\"
HOST_PATH_LEAK_RE = re.compile(
    r"(?:file://" + re.escape(_U_TOK) + r"|" + re.escape(_U_TOK) + r"[^/\s\"']+|"
    + re.escape(_H_TOK) + r"[^/\s\"']+|" + re.escape(_PV_TOK) + r"|" + re.escape(_WU_TOK) + r")"
)
TEST_WHITELISTED_FAKE_PREFIX = _U_TOK + "alice_fixture/"


def assert_sha256_hex(h: str, context: str = "") -> str:
    """ADV-CP4-GEM-02: Enforce strict 64-lowercase-hex SHA-256."""
    if not isinstance(h, str) or not SHA256_HEX_RE.fullmatch(h):
        raise ValueError("ADV-CP4-GEM-02 invalid 64-hex SHA-256 (%s): %r" % (context, h))
    return h


def verified_file_digest(path: Path) -> Dict[str, Any]:
    """ADV-CP4-GEM-02: Programmatically compute & assert SHA-256 (64-hex) and exact disk byte size."""
    if not path.is_file():
        raise FileNotFoundError("Expected file missing for digest: " + str(path))
    h = hashlib.sha256()
    total = 0
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
            total += len(chunk)
    digest = assert_sha256_hex(h.hexdigest(), context=str(path.name))
    disk_size = os.path.getsize(str(path))
    assert disk_size == total, "ADV-CP4-GEM-02 size mismatch for %s: %d != %d" % (path.name, disk_size, total)
    return {"sha256": digest, "size_bytes": disk_size}


def canonical_hash(obj: Any) -> str:
    raw = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return assert_sha256_hex(hashlib.sha256(raw).hexdigest(), context="canonical_hash")


def scan_text_host_leaks(text: str, allow_test_fixture: bool = False) -> List[str]:
    """ADV-CP4-GEM-01: Return all host-path leak matches in `text`."""
    hits: List[str] = []
    for m in HOST_PATH_LEAK_RE.finditer(text):
        val = m.group(0)
        tail = text[m.start() : m.start() + len(TEST_WHITELISTED_FAKE_PREFIX)]
        if allow_test_fixture and tail == TEST_WHITELISTED_FAKE_PREFIX:
            continue
        hits.append(val)
    return hits


def verify_ledger_quad_prefixes(raw: bytes) -> Dict[str, Any]:
    """Verify all 4 immutable prefixes (L1..319, L1..331, L1..341, L1..343) of runs/evolution_ledger.jsonl."""
    checks = [
        ("pre_cp3_L1_L319", LEDGER_PRE_CP3_LINES, LEDGER_PRE_CP3_BYTES, LEDGER_PRE_CP3_SHA256),
        ("pre_cp4_L1_L331", LEDGER_PRE_CP4_LINES, LEDGER_PRE_CP4_BYTES, LEDGER_PRE_CP4_SHA256),
        ("pre_cp5_L1_L341", LEDGER_PRE_CP5_LINES, LEDGER_PRE_CP5_BYTES, LEDGER_PRE_CP5_SHA256),
        ("post_5a_L1_L343", LEDGER_POST_5A_LINES, LEDGER_POST_5A_BYTES, LEDGER_POST_5A_SHA256),
    ]
    out: Dict[str, Any] = {}
    all_ok = True
    for name, nlines, nbytes, exp_sha in checks:
        ok = (len(raw) >= nbytes) and (hashlib.sha256(raw[:nbytes]).hexdigest() == exp_sha)
        all_ok = all_ok and ok
        out[name] = {
            "lines": nlines,
            "bytes": nbytes,
            "expected_sha256": exp_sha,
            "verified": ok,
        }
    lines = raw.decode("utf-8").splitlines()
    return {
        "all_four_prefixes_verified": all_ok,
        "prefixes": out,
        "current_total_lines": len(lines),
        "current_total_bytes": len(raw),
        "current_sha256": assert_sha256_hex(hashlib.sha256(raw).hexdigest(), "evolution_ledger"),
    }
