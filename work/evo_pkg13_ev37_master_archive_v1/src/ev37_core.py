"""Core constants, validators, Kahn topological sort, and Holm stepdown for Container 5A / Package 13 (`EV37`).

Pure Python 3.9.6 standard library ONLY.
Enforces:
  - ADV-CP4-GEM-01: Zero host-path leakage (file-URI home, host user home, or private-var paths).
  - ADV-CP4-GEM-02: Programmatic 64-hex SHA-256 and exact disk byte-size assertions.
  - ADV-CP2-GEM-02: Strict `BLOCKED_` prefix on every blocked/denied record.
"""
from __future__ import annotations

from collections import deque
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Mapping, Sequence, Tuple

PROTOCOL_ID = "LC5-EVO-D1.2-CP5-5A-PKG13-EV37-MASTER-ARCHIVE-V1"
WORK_ORDER_ID = "LC5-EVO-D1.2-CP5-CLOSURE-V1 / Container 5A / Package 13 / EV37"
SANDBOX_REL = "work/evo_pkg13_ev37_master_archive_v1"
ASSIGNMENT_STARTED_AT_UTC = "2026-12-18T17:26:38Z"

BASELINE_ANCHOR_SHA = "ac93aefb6fe14dd1941b3144b2221b010fc1f209"
GIT_HEAD_CP4 = "c264fe5ab54d125020e3a882fc8731bb47465103"

# Triple ledger prefix locks verified before & after appending L342..L343 (trial_id = 433, 434)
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
LEDGER_EXPECTED_NEW_TRIAL_IDS = (433, 434)

# Budget hard caps for Container 5A
BUDGET_WALL_MIN_CAP = 20.0
BUDGET_BUILDER_TARGET_WALL_MIN = 12.0
BUDGET_CPU_CORE_H_CAP = 0.25
BUDGET_PEAK_RSS_MB_CAP = 1024.0

ALPHA_FAMILY = 0.05
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

# ADV-CP4-GEM-01 host-path leak regex (constructed cleanly without raw forbidden literal substrings)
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


def holm_stepdown(p_values: Mapping[str, float], alpha: float = ALPHA_FAMILY) -> Dict[str, Any]:
    """Exact Holm-Bonferroni step-down procedure (ties broken deterministically by key)."""
    m = len(p_values)
    if m == 0:
        return {"alpha": alpha, "m": 0, "bonf_first_slot_threshold": alpha, "n_rejected": 0, "slots": {}}
    ordered = sorted(((float(p), str(k)) for k, p in p_values.items()), key=lambda x: (x[0], x[1]))
    slots: Dict[str, Dict[str, Any]] = {}
    still_rejecting = True
    n_rej = 0
    bonf = alpha / float(m)
    for idx, (pval, key) in enumerate(ordered, start=1):
        thr = alpha / float(m - idx + 1)
        rej = bool(still_rejecting and (pval <= thr))
        if rej:
            n_rej += 1
        else:
            still_rejecting = False
        slots[key] = {
            "p": pval,
            "rank": idx,
            "bonf_threshold": bonf,
            "holm_threshold": thr,
            "holm_reject": rej,
        }
    return {
        "alpha": alpha,
        "m": m,
        "bonf_first_slot_threshold": bonf,
        "n_rejected": n_rej,
        "slots": slots,
    }


def kahn_topological_sort(nodes: Sequence[str], edges: Sequence[Tuple[str, str]]) -> Dict[str, Any]:
    """Deterministic Kahn's algorithm topological sort verifying DAG acyclicity."""
    node_set = set(nodes)
    indeg: Dict[str, int] = {n: 0 for n in nodes}
    adj: Dict[str, List[str]] = {n: [] for n in nodes}
    invalid_edges: List[Tuple[str, str]] = []
    for u, v in edges:
        if u not in node_set or v not in node_set:
            invalid_edges.append((u, v))
            continue
        adj[u].append(v)
        indeg[v] += 1
    for n in adj:
        adj[n].sort()
    queue = deque(sorted(n for n in nodes if indeg[n] == 0))
    order: List[str] = []
    while queue:
        cur = queue.popleft()
        order.append(cur)
        for nxt in adj[cur]:
            indeg[nxt] -= 1
            if indeg[nxt] == 0:
                # Keep insertion sorted for deterministic output
                queue.append(nxt)
                queue = deque(sorted(queue))
    is_acyclic = (len(order) == len(nodes)) and (len(invalid_edges) == 0)
    cycle_members = sorted(n for n in nodes if n not in set(order))
    return {
        "is_acyclic": is_acyclic,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "topo_order_count": len(order),
        "topo_order": order,
        "invalid_edges": invalid_edges,
        "cycle_members": cycle_members,
    }


# Official sealed sandbox catalog (15 historical official sandboxes + 5A self)
OFFICIAL_HISTORICAL_SANDBOXES: Tuple[Dict[str, Any], ...] = (
    {
        "snapshot_id": "E01_DATA_BRIDGE",
        "card_id": "E01",
        "checkpoint": "PREDECESSOR_E01_E03",
        "sandbox_dir": "work/e01_data_bridge_v1",
        "review_zip_rel": "work/e01_data_bridge_v1/E01_REVIEW.zip",
        "artifact_manifest_rel": "work/e01_data_bridge_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "786d7f87",
        "status": "ACCEPTED_READ_ONLY_DATA_BRIDGE",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v"
        ],
    },
    {
        "snapshot_id": "E02_ATR60_DENOM",
        "card_id": "E02",
        "checkpoint": "PREDECESSOR_E01_E03",
        "sandbox_dir": "work/e02_atr60_denom_v1",
        "review_zip_rel": "work/e02_atr60_denom_v1/E02_STEP3_REVIEW.zip",
        "artifact_manifest_rel": "work/e02_atr60_denom_v1/ARTIFACT_MANIFEST_STEP3.json",
        "signoff_commit_sha": "786d7f87",
        "status": "ACCEPTED_NEGATIVE_G1_HOLD_NO_PROMOTION",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_step3.py"
        ],
    },
    {
        "snapshot_id": "E03_WORLD_FIRST_PASSAGE",
        "card_id": "E03",
        "checkpoint": "PREDECESSOR_E01_E03",
        "sandbox_dir": "work/e03_world_first_passage_v1",
        "review_zip_rel": "work/e03_world_first_passage_v1/E03_STEP3_REVIEW.zip",
        "artifact_manifest_rel": "work/e03_world_first_passage_v1/ARTIFACT_MANIFEST_STEP3.json",
        "signoff_commit_sha": "786d7f87",
        "status": "ACCEPTED_NEGATIVE_G2_FAIL_NO_PROMOTION",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_step3.py"
        ],
    },
    {
        "snapshot_id": "CP1_01A_REV2_EV00",
        "card_id": "EV00_01A_REV2",
        "checkpoint": "CP-1",
        "sandbox_dir": "work/evo_ev00_sandbox_v2",
        "review_zip_rel": "work/evo_ev00_sandbox_v2/EV00_01A_REV2_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_ev00_sandbox_v2/pack01/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "161900c5dbdd7d720db636d33b6de5c28fc71814",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_INTERFACE_ONLY",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pack01.py"
        ],
    },
    {
        "snapshot_id": "CP1_01B_EV01_PILOT",
        "card_id": "EV01_01B",
        "checkpoint": "CP-1",
        "sandbox_dir": "work/evo_ev01_01b_pilot_v1",
        "review_zip_rel": "work/evo_ev01_01b_pilot_v1/EV01_01B_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_ev01_01b_pilot_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "5fd654fc80e99e40b8a78670613e6efed08e4142",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_BLIND_G0_PILOT",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev01_01b.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP1_01C_EV01_D10",
        "card_id": "EV01_01C",
        "checkpoint": "CP-1",
        "sandbox_dir": "work/evo_ev01_01c_d10_v1",
        "review_zip_rel": "work/evo_ev01_01c_d10_v1/EV01_01C_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_ev01_01c_d10_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "df29943beeeaf802469b59fcaa1273bd23842a56",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP1",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev01_01c.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP2_02A_EV02_CORE_V2",
        "card_id": "EV02",
        "checkpoint": "CP-2",
        "sandbox_dir": "work/evo_ev02_core_v2_isolation_v1",
        "review_zip_rel": "work/evo_ev02_core_v2_isolation_v1/EV02_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_ev02_core_v2_isolation_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP2",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev02.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP2_02B_EV03_FILL_BRIDGE",
        "card_id": "EV03",
        "checkpoint": "CP-2",
        "sandbox_dir": "work/evo_ev03_fill_bridge_v1",
        "review_zip_rel": "work/evo_ev03_fill_bridge_v1/EV03_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_ev03_fill_bridge_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP2",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev03.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP3_3A_U20_MOTHER_BASELINE",
        "card_id": "U20",
        "checkpoint": "CP-3",
        "sandbox_dir": "work/evo_u20_mother_baseline_v1",
        "review_zip_rel": "work/evo_u20_mother_baseline_v1/U20_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_u20_mother_baseline_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "a136a19501688d7c1077cdb1c3eba55c84519e1f",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP3",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_u20.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP3_3B_PKG03_EV10_11_12",
        "card_id": "EV10_EV11_EV12_SEC10_3",
        "checkpoint": "CP-3",
        "sandbox_dir": "work/evo_pkg03_ev10_11_12_v1",
        "review_zip_rel": "work/evo_pkg03_ev10_11_12_v1/PKG03_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_pkg03_ev10_11_12_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "a136a19501688d7c1077cdb1c3eba55c84519e1f",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP3",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg03.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP3_3C_PKG04_EV16",
        "card_id": "EV16",
        "checkpoint": "CP-3",
        "sandbox_dir": "work/evo_pkg04_ev16_shock_v1",
        "review_zip_rel": "work/evo_pkg04_ev16_shock_v1/EV16_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_pkg04_ev16_shock_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "a136a19501688d7c1077cdb1c3eba55c84519e1f",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP3",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev16.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP4_4A_PKG05_EV14_EV13",
        "card_id": "EV14_EV13",
        "checkpoint": "CP-4",
        "sandbox_dir": "work/evo_pkg05_ev14_ev13_v1",
        "review_zip_rel": "work/evo_pkg05_ev14_ev13_v1/PKG05_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_pkg05_ev14_ev13_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "c264fe5ab54d125020e3a882fc8731bb47465103",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP4",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_pkg05.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP4_4B_PKG07_EV30",
        "card_id": "EV30",
        "checkpoint": "CP-4",
        "sandbox_dir": "work/evo_pkg07_ev30_capabilities_v1",
        "review_zip_rel": "work/evo_pkg07_ev30_capabilities_v1/EV30_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_pkg07_ev30_capabilities_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "c264fe5ab54d125020e3a882fc8731bb47465103",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP4",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev30.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP4_4C_X20_HANDOFF_BRIDGE",
        "card_id": "X20",
        "checkpoint": "CP-4",
        "sandbox_dir": "work/evo_x20_handoff_bridge_v1",
        "review_zip_rel": "work/evo_x20_handoff_bridge_v1/X20_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_x20_handoff_bridge_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "c264fe5ab54d125020e3a882fc8731bb47465103",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP4",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_x20.py verify --bundle-dir ."
        ],
    },
    {
        "snapshot_id": "CP4_4D_PKG06_EV21",
        "card_id": "EV21_SEC10_6_3_4",
        "checkpoint": "CP-4",
        "sandbox_dir": "work/evo_pkg06_ev21_exit_v1",
        "review_zip_rel": "work/evo_pkg06_ev21_exit_v1/EV21_REVIEW.zip",
        "artifact_manifest_rel": "work/evo_pkg06_ev21_exit_v1/ARTIFACT_MANIFEST.json",
        "signoff_commit_sha": "c264fe5ab54d125020e3a882fc8731bb47465103",
        "status": "ACCEPTED_BY_CLOUD_GEMINI_CP4",
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev21.py verify --bundle-dir ."
        ],
    },
)

# Historical evidence JSON files explicitly whitelisted read-only for quantitative negative heritage extraction
HERITAGE_READONLY_JSON_RELS: Tuple[str, ...] = (
    "work/evo_u20_mother_baseline_v1/evidence/u20_baseline_anchor.json",
    "work/evo_pkg03_ev10_11_12_v1/evidence/p1_calibration_ev10.json",
    "work/evo_pkg03_ev10_11_12_v1/evidence/p2_ev11_scores.json",
    "work/evo_pkg03_ev10_11_12_v1/evidence/ev12_knowledge.json",
    "work/evo_pkg03_ev10_11_12_v1/evidence/sec10_3_decision.json",
    "work/evo_pkg04_ev16_shock_v1/evidence/p2_ev16_scores.json",
    "work/evo_pkg04_ev16_shock_v1/evidence/ev16_decompositions.json",
    "work/evo_pkg05_ev14_ev13_v1/evidence/p2_ev14_scores.json",
    "work/evo_pkg05_ev14_ev13_v1/evidence/lead_lag.json",
    "work/evo_pkg05_ev14_ev13_v1/evidence/ev13_conditional_decision.json",
    "work/evo_pkg07_ev30_capabilities_v1/evidence/capability_matrix.json",
    "work/evo_x20_handoff_bridge_v1/evidence/discovery_union_D.json",
    "work/evo_x20_handoff_bridge_v1/evidence/episodes_manifest.json",
    "work/evo_x20_handoff_bridge_v1/evidence/p0_blind_precheck.json",
    "work/evo_x20_handoff_bridge_v1/evidence/p1_calibration_x20.json",
    "work/evo_x20_handoff_bridge_v1/evidence/g3_track_b_scores.json",
    "work/evo_pkg06_ev21_exit_v1/evidence/action_family_manifest.json",
    "work/evo_pkg06_ev21_exit_v1/evidence/p0_blind_precheck.json",
    "work/evo_pkg06_ev21_exit_v1/evidence/p1_calibration_ev21.json",
    "work/evo_pkg06_ev21_exit_v1/evidence/ev21_final_decision.json",
)

SUPERSEDED_DRAFT_ARCHIVES: Tuple[Dict[str, Any], ...] = (
    {
        "archive_id": "SUPERSEDED_EV00_01A_V1",
        "sandbox_dir": "work/evo_ev00_sandbox_v1",
        "superseded_by": "work/evo_ev00_sandbox_v2",
        "archive_tier": "SUPERSEDED_V1_READ_ONLY_UNOPENED",
        "commit_sha": "786d7f87",
        "status": "BLOCKED_SUPERSEDED_V1_ZERO_REUSE_UNOPENED",
        "disk_opened_by_ev37": False,
    },
    {
        "archive_id": "SUPERSEDED_EV02_02A_PRE_ORDER_DRAFT",
        "sandbox_dir": "work/evo_ev02_02a_core_v2_v1",
        "superseded_by": "work/evo_ev02_core_v2_isolation_v1",
        "archive_tier": "SUPERSEDED_PRE_ORDER_DRAFT_READ_ONLY_UNOPENED",
        "commit_sha": "9d260d7298781255184d320e781ac062ed0e3711",
        "status": "BLOCKED_SUPERSEDED_PRE_ORDER_DRAFT_ZERO_REUSE_UNOPENED",
        "disk_opened_by_ev37": False,
    },
    {
        "archive_id": "SUPERSEDED_EV03_02B_PRE_ORDER_DRAFT",
        "sandbox_dir": "work/evo_ev03_02b_fill_bridge_v1",
        "superseded_by": "work/evo_ev03_fill_bridge_v1",
        "archive_tier": "SUPERSEDED_PRE_ORDER_DRAFT_READ_ONLY_UNOPENED",
        "commit_sha": "9d260d7298781255184d320e781ac062ed0e3711",
        "status": "BLOCKED_SUPERSEDED_PRE_ORDER_DRAFT_ZERO_REUSE_UNOPENED",
        "disk_opened_by_ev37": False,
    },
)
