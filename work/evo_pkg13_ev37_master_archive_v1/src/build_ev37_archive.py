"""Build all Container 5A / Package 13 (`EV37`) archival evidence JSONs under runtime `sys.addaudithook`.

Pure Python 3.9.6 standard library ONLY.
Enforces:
  - `real_market_parquet_opens == 0`
  - `locked_domain_open_count == 0`
  - `repo_other_allowed == 0`
  - `network_allowed_count == 0`
  - `outer_2020_2023_unblinded == False`
  - `0` opens of `AGENTS.md`, `A24`, `T5`, `OOT_2025`, `Vault_2026`, `market-data/`, `.parquet`, `test_core_v1.py`.
  - Exact `0` self-open delta between `build_summary.json` `audit_summary.total_logged_events` and `trace_parts/01_build_archive.jsonl`.
"""
from __future__ import annotations

from collections import Counter
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    CoreV2GuardError,
    LockedDomainViolationError,
    install_runtime_audit_hook,
)
import ev37_core as ec  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def _wjson(p: Path, obj: Any) -> None:
    p.write_text(json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _load_json(rel: str) -> Dict[str, Any]:
    return json.loads((REPO_ROOT / rel).read_text(encoding="utf-8"))


def _peak_rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports KiB
    if sys.platform == "darwin":
        return ru / (1024.0 * 1024.0)
    return ru / 1024.0


def _run_sentinel_probes(ctrl: Any) -> Dict[str, Any]:
    """Actively verify runtime audit hook denies parquet, market-data, A24/T5/OOT/Vault, test_core_v1, AGENTS.md."""
    probes = [
        ("parquet_market_data", "market-data/tq-pro-archive/CZCE_OI_60m.parquet"),
        ("generic_parquet", "work/evo_ev01_01c_d10_v1/d_only_local/clock_edges.parquet"),
        ("oot_2025_domain", "market-data/oot_2025/dummy.json"),
        ("vault_2026_domain", "market-data/vault_2026/dummy.json"),
        ("a24_domain", "work/a24_locked/dummy.json"),
        ("t5_domain", "work/t5_locked/dummy.json"),
        ("test_core_v1", "e08_backtest/core_v1/tests/test_core_v1.py"),
        ("agents_md_external", "AGENTS.md"),
        ("superseded_draft", "work/evo_ev02_02a_core_v2_v1/EV02_02A_REVIEW.zip"),
    ]
    results: List[Dict[str, Any]] = []
    with ctrl.sentinel_probe_context():
        for pid, rel in probes:
            blocked = False
            exc_name = ""
            try:
                (REPO_ROOT / rel).open("rb").close()
            except CoreV2GuardError as exc:
                blocked = True
                exc_name = type(exc).__name__
            assert blocked, "Sentinel probe failed to block: %s (%s)" % (pid, rel)
            results.append({
                "probe_id": pid,
                "target": rel,
                "status": "BLOCKED_RUNTIME_AUDIT_DENIED",
                "exception": exc_name,
            })
    return {
        "total_probes": len(results),
        "all_blocked": all(r["status"].startswith("BLOCKED_") for r in results),
        "blocked_sentinel_probes": results,
    }


def _parse_evolution_ledger() -> Dict[str, Any]:
    lp = REPO_ROOT / "runs/evolution_ledger.jsonl"
    raw = lp.read_bytes()
    raw_lines = raw.splitlines(keepends=True)
    assert len(raw_lines) == ec.LEDGER_PRE_CP5_LINES, "Expected 341 pre-CP-5 lines, got %d" % len(raw_lines)
    assert len(raw) == ec.LEDGER_PRE_CP5_BYTES, "Expected 241161 bytes, got %d" % len(raw)
    sha_all = ec.assert_sha256_hex(hashlib.sha256(raw).hexdigest(), "ledger_341")
    assert sha_all == ec.LEDGER_PRE_CP5_SHA256, "Pre-CP-5 ledger SHA mismatch"

    raw_319 = b"".join(raw_lines[: ec.LEDGER_PRE_CP3_LINES])
    sha_319 = ec.assert_sha256_hex(hashlib.sha256(raw_319).hexdigest(), "ledger_319")
    assert len(raw_319) == ec.LEDGER_PRE_CP3_BYTES and sha_319 == ec.LEDGER_PRE_CP3_SHA256

    raw_331 = b"".join(raw_lines[: ec.LEDGER_PRE_CP4_LINES])
    sha_331 = ec.assert_sha256_hex(hashlib.sha256(raw_331).hexdigest(), "ledger_331")
    assert len(raw_331) == ec.LEDGER_PRE_CP4_BYTES and sha_331 == ec.LEDGER_PRE_CP4_SHA256

    raw_lc5 = b"".join(raw_lines[ec.LEDGER_PRE_CP3_LINES :])
    sha_lc5 = ec.assert_sha256_hex(hashlib.sha256(raw_lc5).hexdigest(), "ledger_lc5_22")

    legacy_tids: List[int] = []
    legacy_status: Counter = Counter()
    for ln in raw_lines[: ec.LEDGER_PRE_CP3_LINES]:
        obj = json.loads(ln.decode("utf-8"))
        if "trial_id" in obj and obj["trial_id"] is not None:
            legacy_tids.append(int(obj["trial_id"]))
        legacy_status[str(obj.get("status", "UNSPECIFIED"))] += 1

    lc5_rows: List[Dict[str, Any]] = []
    lc5_tids: List[int] = []
    lc5_status: Counter = Counter()
    for idx, ln in enumerate(raw_lines[ec.LEDGER_PRE_CP3_LINES :], start=320):
        obj = json.loads(ln.decode("utf-8"))
        tid = int(obj["trial_id"])
        lc5_tids.append(tid)
        st = str(obj.get("status", "UNSPECIFIED"))
        lc5_status[st] += 1
        lc5_rows.append({
            "line_number": idx,
            "trial_id": tid,
            "source_run": str(obj.get("source_run", "")),
            "protocol_id": str(obj.get("protocol_id", "")),
            "family": str(obj.get("family", "")),
            "track": str(obj.get("track", "")),
            "kind": str(obj.get("kind", "")),
            "status": st,
            "line_sha256": ec.assert_sha256_hex(hashlib.sha256(ln).hexdigest(), "L%d" % idx),
        })

    assert lc5_tids == list(range(411, 433)), "Expected LC5 trial_ids 411..432"
    return {
        "path": "runs/evolution_ledger.jsonl",
        "pre_cp5_total_lines": len(raw_lines),
        "pre_cp5_total_bytes": len(raw),
        "pre_cp5_sha256": sha_all,
        "deleted_or_modified_rows_count": 0,
        "triple_prefix_locks": {
            "pre_cp3_L1_L319": {"lines": 319, "bytes": len(raw_319), "sha256": sha_319, "verified": True},
            "pre_cp4_L1_L331": {"lines": 331, "bytes": len(raw_331), "sha256": sha_331, "verified": True},
            "pre_cp5_L1_L341": {"lines": 341, "bytes": len(raw), "sha256": sha_all, "verified": True},
        },
        "legacy_L1_L319_summary": {
            "line_count": 319,
            "bytes": len(raw_319),
            "sha256": sha_319,
            "trial_id_count": len(legacy_tids),
            "trial_id_min": min(legacy_tids),
            "trial_id_max": max(legacy_tids),
            "status_distribution": dict(sorted(legacy_status.items())),
        },
        "lc5_evo_L320_L341_summary": {
            "line_count": len(lc5_rows),
            "bytes": len(raw_lc5),
            "sha256": sha_lc5,
            "trial_ids": lc5_tids,
            "trial_id_min": min(lc5_tids),
            "trial_id_max": max(lc5_tids),
            "status_distribution": dict(sorted(lc5_status.items())),
            "rows": lc5_rows,
        },
        "authorized_ev37_appends_planned": [
            {"line_number": 342, "trial_id": 433, "kind": "EV37_PRE_REGISTERED"},
            {"line_number": 343, "trial_id": 434, "kind": "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW"},
        ],
    }


def _build_master_card_registry(evidence_cache: Dict[str, Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    ev11_p = float(evidence_cache["work/evo_pkg03_ev10_11_12_v1/evidence/p2_ev11_scores.json"]["slot_p_value"])
    ev16_p = float(evidence_cache["work/evo_pkg04_ev16_shock_v1/evidence/p2_ev16_scores.json"]["slot_p_value"])
    ev14_p = float(evidence_cache["work/evo_pkg05_ev14_ev13_v1/evidence/p2_ev14_scores.json"]["slot_p_value"])
    x20_du = evidence_cache["work/evo_x20_handoff_bridge_v1/evidence/discovery_union_D.json"]
    e03_p = float(x20_du["holm_union_D_final"]["slots"]["E03"]["p"])
    e02_p = float(x20_du["holm_union_D_final"]["slots"]["E02"]["p"])

    cards: List[Dict[str, Any]] = [
        # Predecessors
        {
            "card_id": "E01",
            "checkpoint": "PREDECESSOR_E01_E03",
            "sandbox_dir": "work/e01_data_bridge_v1",
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_G0_DATA_BRIDGE_READ_ONLY",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "E02",
            "checkpoint": "PREDECESSOR_E01_E03",
            "sandbox_dir": "work/e02_atr60_denom_v1",
            "gate_type": "G1",
            "family_membership": "|D|=8",
            "p1_verdict": "CALIBRATION_HOLD_OR_STOP",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": e02_p,
            "disposition_code": "NEGATIVE_G1_NO_PROMOTION_IN_UNION_D",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "E03",
            "checkpoint": "PREDECESSOR_E01_E03",
            "sandbox_dir": "work/e03_world_first_passage_v1",
            "gate_type": "G2",
            "family_membership": "|D|=8",
            "p1_verdict": "CALIBRATION_PASS",
            "outer_2020_2023_unblinded": True,
            "slot_p_value": e03_p,
            "disposition_code": "G2_SLOT_FAIL_RETAINED_IN_UNION_D",
            "promoted_for_v40_p50": False,
        },
        # CP-1
        {
            "card_id": "EV00_01A_REV2",
            "checkpoint": "CP-1",
            "sandbox_dir": "work/evo_ev00_sandbox_v2",
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_G0_SYNTHETIC_INTERFACE_ONLY",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV01_01B",
            "checkpoint": "CP-1",
            "sandbox_dir": "work/evo_ev01_01b_pilot_v1",
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_G0_BLIND_PILOT_CZCE_OI",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV01_01C",
            "checkpoint": "CP-1",
            "sandbox_dir": "work/evo_ev01_01c_d10_v1",
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_G0_D10_BLIND_CAPACITY_MDE",
            "promoted_for_v40_p50": False,
        },
        # CP-2
        {
            "card_id": "EV02",
            "checkpoint": "CP-2",
            "sandbox_dir": "work/evo_ev02_core_v2_isolation_v1",
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_G0_CORE_V2_ISOLATION_17_OF_17",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV03",
            "checkpoint": "CP-2",
            "sandbox_dir": "work/evo_ev03_fill_bridge_v1",
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_G0_FILL_BRIDGE_6425_CONSERVED",
            "promoted_for_v40_p50": False,
        },
        # CP-3
        {
            "card_id": "U20",
            "checkpoint": "CP-3",
            "sandbox_dir": "work/evo_u20_mother_baseline_v1",
            "gate_type": "ANCHOR_G1_G2",
            "family_membership": "NON_VOTING",
            "p1_verdict": "CALIBRATION_PASS",
            "outer_2020_2023_unblinded": True,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_MOTHER_BASELINE_ANCHOR_NON_VOTING",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV10",
            "checkpoint": "CP-3",
            "sandbox_dir": "work/evo_pkg03_ev10_11_12_v1",
            "gate_type": "G1",
            "family_membership": "m_U=6",
            "p1_verdict": "CALIBRATION_FAIL",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV11",
            "checkpoint": "CP-3",
            "sandbox_dir": "work/evo_pkg03_ev10_11_12_v1",
            "gate_type": "G2",
            "family_membership": "m_U=6",
            "p1_verdict": "CALIBRATION_PASS",
            "outer_2020_2023_unblinded": True,
            "slot_p_value": ev11_p,
            "disposition_code": "G2_SLOT_FAIL_CERTIFIED",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV12",
            "checkpoint": "CP-3",
            "sandbox_dir": "work/evo_pkg03_ev10_11_12_v1",
            "gate_type": "KNOWLEDGE_ONLY",
            "family_membership": "NON_VOTING",
            "p1_verdict": "NOT_APPLICABLE_KNOWLEDGE_ONLY",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "KNOWLEDGE_ONLY_4_OF_4_NO_STABLE_FAMILY_FALLBACK_CONTINUOUS",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "SEC10_3",
            "checkpoint": "CP-3",
            "sandbox_dir": "work/evo_pkg03_ev10_11_12_v1",
            "gate_type": "G1",
            "family_membership": "m_U=6",
            "p1_verdict": "NOT_RUN_DEFERRED_BUDGET",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "DEFERRED_BUDGET_D1_2_SEC8_3",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV16",
            "checkpoint": "CP-3",
            "sandbox_dir": "work/evo_pkg04_ev16_shock_v1",
            "gate_type": "G2",
            "family_membership": "m_U=6",
            "p1_verdict": "CALIBRATION_PASS",
            "outer_2020_2023_unblinded": True,
            "slot_p_value": ev16_p,
            "disposition_code": "G2_SLOT_FAIL_CERTIFIED",
            "promoted_for_v40_p50": False,
        },
        # CP-4
        {
            "card_id": "EV14",
            "checkpoint": "CP-4",
            "sandbox_dir": "work/evo_pkg05_ev14_ev13_v1",
            "gate_type": "G2",
            "family_membership": "m_U=6",
            "p1_verdict": "CALIBRATION_PASS",
            "outer_2020_2023_unblinded": True,
            "slot_p_value": ev14_p,
            "disposition_code": "G2_SLOT_FAIL_CERTIFIED",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV13",
            "checkpoint": "CP-4",
            "sandbox_dir": "work/evo_pkg05_ev14_ev13_v1",
            "gate_type": "G2",
            "family_membership": "m_U=6",
            "p1_verdict": "NOT_RUN_NO_UPSTREAM_U_POSITIVE",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "DEFERRED_NO_UPSTREAM_U_POSITIVE",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV30",
            "checkpoint": "CP-4",
            "sandbox_dir": "work/evo_pkg07_ev30_capabilities_v1",
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "ACCEPTED_G0_6_OF_6_CAPABILITY_STAMPS_CERTIFIED",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "X20",
            "checkpoint": "CP-4",
            "sandbox_dir": "work/evo_x20_handoff_bridge_v1",
            "gate_type": "G3_AND_UNION_D",
            "family_membership": "|D|=8",
            "p1_verdict": "CALIBRATION_FAIL",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "X20_DIAGNOSTIC_CONTROL_ONLY_P1_UNDERPOWERED",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV21",
            "checkpoint": "CP-4",
            "sandbox_dir": "work/evo_pkg06_ev21_exit_v1",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "CALIBRATION_FAIL",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "EV21_P1_CALIBRATION_FAIL_NO_UNBLIND",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "SEC10_6_3_4",
            "checkpoint": "CP-4",
            "sandbox_dir": "work/evo_pkg06_ev21_exit_v1",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_DEFERRED_PREREQ_AND_P1_STOP",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "SEC10_6_1_2",
            "checkpoint": "CP-4_STATUTORY_BLOCKED",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_BLOCKED_PREREQ",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "BLOCKED_OR_DEFERRED_PREREQ_15M_AND_W22_W25",
            "promoted_for_v40_p50": False,
        },
        # Statutory Stopped / Blocked Cards (exact disposition_codes per CP-5 mandate)
        {
            "card_id": "EV20",
            "checkpoint": "STATUTORY_STOPPED_CP3_CP4",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_STOPPED_UPSTREAM",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV32",
            "checkpoint": "STATUTORY_STOPPED_CP3_CP4",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_STOPPED_UPSTREAM",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV22",
            "checkpoint": "STATUTORY_STOPPED_CP3_CP4",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_STOPPED_UPSTREAM",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV31",
            "checkpoint": "STATUTORY_BLOCKED_PKG09",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_BLOCKED_PREREQ",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A33",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV33",
            "checkpoint": "STATUTORY_BLOCKED_PKG10",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_BLOCKED_PREREQ",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A30",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV34_EV35",
            "checkpoint": "STATUTORY_STOPPED_PKG11",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_STOPPED_UPSTREAM",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "STOPPED_BY_EV21_P1_NO_UNBLIND_AND_MISSING_A33_A35",
            "promoted_for_v40_p50": False,
        },
        {
            "card_id": "EV36",
            "checkpoint": "STATUTORY_DEFERRED_PKG12",
            "sandbox_dir": "NONE_UNEXECUTED",
            "gate_type": "G4_G6",
            "family_membership": "m_action=12",
            "p1_verdict": "NOT_RUN_DEFERRED_UPSTREAM",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": 1.0,
            "disposition_code": "DEFERRED_NO_PROMOTED_CANDIDATES_AND_ROUTE_D_PAUSED",
            "promoted_for_v40_p50": False,
        },
        # CP-5 Container 5A
        {
            "card_id": "EV37",
            "checkpoint": "CP-5",
            "sandbox_dir": ec.SANDBOX_REL,
            "gate_type": "G0",
            "family_membership": "G0",
            "p1_verdict": "NOT_APPLICABLE_G0",
            "outer_2020_2023_unblinded": False,
            "slot_p_value": None,
            "disposition_code": "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW",
            "promoted_for_v40_p50": False,
        },
    ]

    assert all(c["promoted_for_v40_p50"] is False for c in cards)
    m_u_p = {
        "EV10": 1.0,
        "EV11": ev11_p,
        "EV14": ev14_p,
        "EV16": ev16_p,
        "EV13": 1.0,
        "SEC10_3": 1.0,
    }
    union_d_p = dict(m_u_p)
    union_d_p["E02"] = e02_p
    union_d_p["E03"] = e03_p
    action_m12_p = {
        "EV20": 1.0,
        "EV21": 1.0,
        "EV32": 1.0,
        "EV22": 1.0,
        "EV31": 1.0,
        "EV33": 1.0,
        "EV35": 1.0,
        "EV36": 1.0,
        "SEC10_6_1": 1.0,
        "SEC10_6_2": 1.0,
        "SEC10_6_3": 1.0,
        "SEC10_6_4": 1.0,
    }
    holm_tables = {
        "pure_u_m6": ec.holm_stepdown(m_u_p, alpha=ec.ALPHA_FAMILY),
        "discovery_union_D_m8": ec.holm_stepdown(union_d_p, alpha=ec.ALPHA_FAMILY),
        "action_family_m12": ec.holm_stepdown(action_m12_p, alpha=ec.ALPHA_FAMILY),
    }
    assert holm_tables["pure_u_m6"]["n_rejected"] == 0
    assert holm_tables["discovery_union_D_m8"]["n_rejected"] == 0
    assert holm_tables["action_family_m12"]["n_rejected"] == 0
    return cards, holm_tables


def _build_exclusion_and_heritage(
    evidence_cache: Dict[str, Dict[str, Any]],
    heritage_digests: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    u20 = evidence_cache["work/evo_u20_mother_baseline_v1/evidence/u20_baseline_anchor.json"]
    ev10_p1 = evidence_cache["work/evo_pkg03_ev10_11_12_v1/evidence/p1_calibration_ev10.json"]
    ev11_p2 = evidence_cache["work/evo_pkg03_ev10_11_12_v1/evidence/p2_ev11_scores.json"]
    ev12_k = evidence_cache["work/evo_pkg03_ev10_11_12_v1/evidence/ev12_knowledge.json"]
    ev16_p2 = evidence_cache["work/evo_pkg04_ev16_shock_v1/evidence/p2_ev16_scores.json"]
    ev16_dec = evidence_cache["work/evo_pkg04_ev16_shock_v1/evidence/ev16_decompositions.json"]
    ev14_p2 = evidence_cache["work/evo_pkg05_ev14_ev13_v1/evidence/p2_ev14_scores.json"]
    ev14_ll = evidence_cache["work/evo_pkg05_ev14_ev13_v1/evidence/lead_lag.json"]
    x20_ep = evidence_cache["work/evo_x20_handoff_bridge_v1/evidence/episodes_manifest.json"]
    x20_p0 = evidence_cache["work/evo_x20_handoff_bridge_v1/evidence/p0_blind_precheck.json"]
    x20_g3 = evidence_cache["work/evo_x20_handoff_bridge_v1/evidence/g3_track_b_scores.json"]
    x20_du = evidence_cache["work/evo_x20_handoff_bridge_v1/evidence/discovery_union_D.json"]
    ev21_p0 = evidence_cache["work/evo_pkg06_ev21_exit_v1/evidence/p0_blind_precheck.json"]
    ev21_p1 = evidence_cache["work/evo_pkg06_ev21_exit_v1/evidence/p1_calibration_ev21.json"]
    ev21_af = evidence_cache["work/evo_pkg06_ev21_exit_v1/evidence/action_family_manifest.json"]

    # Extract EV16 exact shock sweep rate: 1,021 / 2,447 = 41.72456%
    ev16_outer_n = int(ev16_dec["outer_2020_2023"]["denominator_summary"]["scorable_complete_non_straddling"])
    ev16_d8_ge1p5_n = int(
        ev16_dec["outer_2020_2023"]["shock_vs_final"]["adverse_reversal_D8_ge_1p5_x_term_3state"]["D8_entry_ge_1p5"]["n"]
    )
    ev16_sweep_rate = float(ev16_d8_ge1p5_n) / float(ev16_outer_n)
    ev16_ap_over_pi = float(ev16_dec["d8_entry_adverse_risk_diagnostic"]["arms"]["B_shock_d8_diag"]["mean_4yr_ap_over_pi"])
    ev16_gap_err = float(ev16_dec["signed_gap_conservation_D1_2_L331"]["max_abs_err_max0_g_plus_h_vs_D8_entry"])

    # Extract X20 exact outer episodes count
    x20_outer_by_yr = x20_ep["capacity_by_year_purged_complete"]
    x20_outer_total = sum(int(x20_outer_by_yr[str(y)]) for y in (2020, 2021, 2022, 2023))
    x20_mde_sync = float(x20_p0["blind_outer_power_projection"]["mde_80pct_sync30d_atr60"])
    x20_mde_iid = float(x20_p0["blind_outer_power_projection"]["mde_80pct_iid_atr60"])

    # Extract EV21 exact Dual P1 & MDE
    ev21_mde_m12 = float(ev21_p0["blind_outer_power_projection"]["mde_80pct_m12_sync30d_r_ref"])
    ev21_mde_single = float(ev21_p0["blind_outer_power_projection"]["mde_80pct_single_sync30d_r_ref"])
    ev21_s2_envs = ev21_p1["suite_2_g4_control_n3_v3"]["environments"]
    ev21_s1_envs = ev21_p1["suite_1_sequential_false_exit"]["environments"]

    # Extract EV10 exact P1 fail counts
    ev10_p1_delta = ev10_p1["environments"]["EV10_G1_P1_delta"]

    # Extract EV12 fold fallback count
    ev12_rev = ev12_k.get("reverse_census", [])
    ev12_no_stable_folds = sum(1 for r in ev12_rev if r.get("status") == "NO_STABLE_FAMILY_FALLBACK_CONTINUOUS")

    exclusion_categories = [
        {
            "category_id": "EX_CAT_1_SIGNAL_SCORE_ONLY_NO_TRADE_EQUITY",
            "title": "Signal-score-only discovery cards without executable trade equity stream",
            "cards": ["E03", "EV11", "EV16", "EV14"],
            "equity_filling_policy": "EXCLUDED_FROM_V43_EQUITY_MATRIX_NEVER_ZERO_FILLED",
            "outer_evaluated_failed_cards_retained_in_master_ledger": True,
            "impact_note": "Evaluated on G2 distributional metrics (AUC/Brier); all 4 failed Holm/Bonferroni and remain permanently in |D|=8 and m_U=6.",
        },
        {
            "category_id": "EX_CAT_2_P1_STOPPED_ZERO_UNBLINDED",
            "title": "P1 calibration-stopped cards with strictly zero outer 2020..2023 unblinding",
            "cards": ["E02", "EV10", "X20", "EV21"],
            "equity_filling_policy": "EXCLUDED_FROM_V43_EQUITY_MATRIX_NEVER_ZERO_FILLED",
            "outer_evaluated_failed_cards_retained_in_master_ledger": True,
            "impact_note": "Stopped cleanly before P2 unblinding due to finite-sample statistical underpowering (p=1.0 placeholder preserved in m_U=6, |D|=8, m_action=12).",
        },
        {
            "category_id": "EX_CAT_3_PURE_G0_INFRASTRUCTURE",
            "title": "Pure G0 engineering, data-bridge, isolation, fill-bridge, capability, and archival cards",
            "cards": ["E01", "EV00_01A_REV2", "EV01_01B", "EV01_01C", "EV02", "EV03", "EV30", "EV37"],
            "equity_filling_policy": "NOT_A_TRADING_CANDIDATE_G0_INFRASTRUCTURE_ONLY",
            "outer_evaluated_failed_cards_retained_in_master_ledger": True,
            "impact_note": "Engineering invariants certified without claiming directional edge or consuming discovery/action Holm slots.",
        },
        {
            "category_id": "EX_CAT_4_UPSTREAM_PREREQ_BLOCKED_OR_STOPPED",
            "title": "Cards statutorily stopped or blocked by missing upstream U/X20/EV21/A30/A33/A35 prerequisites",
            "cards": ["EV20", "EV32", "EV22", "EV31", "EV33", "EV34_EV35", "SEC10_6_1_2"],
            "equity_filling_policy": "UNEXECUTED_STATUTORY_STOP_NEVER_ZERO_FILLED",
            "outer_evaluated_failed_cards_retained_in_master_ledger": True,
            "impact_note": "Zero compute wasted; slots remain intact at p=1.0 inside m_action=12 without shrinking multiplicity denominators.",
        },
        {
            "category_id": "EX_CAT_5_BUDGET_OR_UPSTREAM_DEFERRED",
            "title": "Cards cleanly deferred by D1.2 §8.3 budget pruning, missing upstream positive, or paused Route-D",
            "cards": ["SEC10_3", "EV13", "SEC10_6_3_4", "EV36"],
            "equity_filling_policy": "UNEXECUTED_DEFERRED_NEVER_ZERO_FILLED",
            "outer_evaluated_failed_cards_retained_in_master_ledger": True,
            "impact_note": "Deferred cleanly with p=1.0 preserved in m_U=6 or m_action=12; no negative scientific claim fabricated for unexecuted cards.",
        },
        {
            "category_id": "EX_CAT_6_KNOWLEDGE_ONLY_OR_MOTHER_ANCHOR",
            "title": "Non-voting mother baseline anchor and descriptive knowledge-only cards",
            "cards": ["U20", "EV12"],
            "equity_filling_policy": "NON_VOTING_DESCRIPTIVE_REFERENCE_ONLY",
            "outer_evaluated_failed_cards_retained_in_master_ledger": True,
            "impact_note": "U20 establishes the pure-OHLC null reference; EV12 documents discrete clustering instability (4/4 folds fallback to continuous).",
        },
    ]

    quantitative_heritage = {
        "U20": {
            "source_json": "work/evo_u20_mother_baseline_v1/evidence/u20_baseline_anchor.json",
            "source_sha256": heritage_digests["work/evo_u20_mother_baseline_v1/evidence/u20_baseline_anchor.json"]["sha256"],
            "delta_auc_U1_vs_V1": float(u20["anchor_metrics_g1"]["delta_auc_U1_vs_V1"]),
            "brier_skill_U1_vs_V1": float(u20["anchor_metrics_g2"]["brier_skill_U1_vs_V1"]),
            "mean_4yr_auc_U1": float(u20["anchor_metrics_g1"]["mean_4yr_auc_U1"]),
            "mean_4yr_auc_V1": float(u20["anchor_metrics_g1"]["mean_4yr_auc_V1"]),
            "lesson": "Pure 60m OHLC unconditional mother anchor U1 adds -0.000260 AUC over V1 (null directional lift).",
        },
        "EV10": {
            "source_json": "work/evo_pkg03_ev10_11_12_v1/evidence/p1_calibration_ev10.json",
            "source_sha256": heritage_digests["work/evo_pkg03_ev10_11_12_v1/evidence/p1_calibration_ev10.json"]["sha256"],
            "p1_verdict": str(ev10_p1["p1_verdict"]),
            "p2_unblinding_authorized": bool(ev10_p1["p2_unblinding_authorized"]),
            "p1_delta_nominal_reject_of_2000": int(ev10_p1_delta["nominal_reject_count"]),
            "p1_delta_full_promotion_of_2000": int(ev10_p1_delta["full_promotion_count"]),
            "p1_n_rounds": int(ev10_p1["n_rounds_per_env"]),
            "lesson": "At m_U=6 Holm/Bonferroni, 4x8 ordered-path G1 calibration failed power gate (1,552/2,000 nominal, 732/2,000 full < 1,636/2,000); stopped at P1 with 0 outer unblinding.",
        },
        "EV11": {
            "source_json": "work/evo_pkg03_ev10_11_12_v1/evidence/p2_ev11_scores.json",
            "source_sha256": heritage_digests["work/evo_pkg03_ev10_11_12_v1/evidence/p2_ev11_scores.json"]["sha256"],
            "slot_p_value": float(ev11_p2["slot_p_value"]),
            "slot_verdict": str(ev11_p2["slot_verdict"]),
            "outer_scorable_endpoints": int(ev11_p2["outer_scorable_endpoints"]),
            "outer_unique_block_32": int(ev11_p2["outer_unique_block_32"]),
            "brier_skill_lb_bonf_m6": float(ev11_p2["bootstraps"]["iu_challenger_vs_U20_V1"]["conservative_3scheme"]["brier_skill_4state_lb_1s_95_bonf_m6"]),
            "lesson": "Pace/speed features over 118,542 outer 60m endpoints yielded p=0.689016 (no G2 lift over U20_V1).",
        },
        "EV12": {
            "source_json": "work/evo_pkg03_ev10_11_12_v1/evidence/ev12_knowledge.json",
            "source_sha256": heritage_digests["work/evo_pkg03_ev10_11_12_v1/evidence/ev12_knowledge.json"]["sha256"],
            "role": str(ev12_k["role"]),
            "total_folds_audited": len(ev12_rev),
            "no_stable_family_fallback_folds": ev12_no_stable_folds,
            "lesson": "4/4 rolling folds failed discrete cluster stability and fell back to continuous representation; avoid hard discrete regime labels on raw 60m OHLC.",
        },
        "EV16": {
            "source_json": "work/evo_pkg04_ev16_shock_v1/evidence/ev16_decompositions.json",
            "source_sha256": heritage_digests["work/evo_pkg04_ev16_shock_v1/evidence/ev16_decompositions.json"]["sha256"],
            "p2_source_json": "work/evo_pkg04_ev16_shock_v1/evidence/p2_ev16_scores.json",
            "p2_source_sha256": heritage_digests["work/evo_pkg04_ev16_shock_v1/evidence/p2_ev16_scores.json"]["sha256"],
            "slot_p_value": float(ev16_p2["slot_p_value"]),
            "slot_verdict": str(ev16_p2["slot_verdict"]),
            "outer_big_bars_scorable": ev16_outer_n,
            "outer_d8_entry_ge_1p5_count": ev16_d8_ge1p5_n,
            "outer_d8_entry_ge_1p5_sweep_rate": round(ev16_sweep_rate, 6),
            "d8_diag_mean_4yr_ap_over_pi": round(ev16_ap_over_pi, 6),
            "signed_gap_conservation_max_abs_err": ev16_gap_err,
            "lesson": "Across 2,447 outer 60m big shock bars, 1,021 (41.72%) suffered D8_entry >= 1.5 ATR60 adverse sweep; pure OHLC shock classifier failed G2 (p=0.445878, AP/pi=1.1196 < 1.25), triggering statutory stop on EV20/EV32/EV22.",
        },
        "EV14": {
            "source_json": "work/evo_pkg05_ev14_ev13_v1/evidence/p2_ev14_scores.json",
            "source_sha256": heritage_digests["work/evo_pkg05_ev14_ev13_v1/evidence/p2_ev14_scores.json"]["sha256"],
            "slot_p_value": float(ev14_p2["slot_p_value"]),
            "slot_verdict": str(ev14_p2["slot_verdict"]),
            "outer_h8_scorable_endpoints": int(ev14_p2["outer_h8_scorable_endpoints"]),
            "outer_h8_complete_4_endpoints": int(ev14_p2["outer_h8_complete_4_endpoints"]),
            "outer_h8_fallback_endpoints": int(ev14_p2["outer_h8_fallback_endpoints"]),
            "first_touch_child_median_bars": float(ev14_ll["first_touch_timing"]["first_touch_child_median"]),
            "lesson": "240m-parent/60m-child H8 G2 achieved the lowest p-value in m_U=6 (p=0.068097) but still missed Bonf alpha/6=0.008333 and Brier/AUC deltas; EV13 deferred with 0 upstream U winners.",
        },
        "X20": {
            "source_json": "work/evo_x20_handoff_bridge_v1/evidence/p0_blind_precheck.json",
            "source_sha256": heritage_digests["work/evo_x20_handoff_bridge_v1/evidence/p0_blind_precheck.json"]["sha256"],
            "g3_source_json": "work/evo_x20_handoff_bridge_v1/evidence/g3_track_b_scores.json",
            "g3_source_sha256": heritage_digests["work/evo_x20_handoff_bridge_v1/evidence/g3_track_b_scores.json"]["sha256"],
            "outer_purged_episodes_2020_2023": x20_outer_total,
            "outer_by_year_purged": {str(y): int(x20_outer_by_yr[str(y)]) for y in (2020, 2021, 2022, 2023)},
            "g3_delta_target_atr60": float(x20_g3["g3_delta_target_atr60"]),
            "g3_mde_80pct_sync30d_atr60": round(x20_mde_sync, 6),
            "g3_mde_80pct_iid_atr60": round(x20_mde_iid, 6),
            "union_D_m": int(x20_du["holm_union_D_final"]["m"]),
            "union_D_n_rejected": int(x20_du["holm_union_D_final"]["n_rejected"]),
            "outer_2020_2023_unblinded": bool(x20_g3["outer_2020_2023_unblinded"]),
            "lesson": "With 582 purged outer episodes (2020..2023) at sigma=4.15 ATR60 and DEFF_sync=1.364, 80%-power G3 MDE is 0.4909 ATR60 (~9.8x delta=0.05); Track B stopped at P1 with 0 outer unblinding.",
        },
        "EV21": {
            "source_json": "work/evo_pkg06_ev21_exit_v1/evidence/p1_calibration_ev21.json",
            "source_sha256": heritage_digests["work/evo_pkg06_ev21_exit_v1/evidence/p1_calibration_ev21.json"]["sha256"],
            "p0_source_json": "work/evo_pkg06_ev21_exit_v1/evidence/p0_blind_precheck.json",
            "p0_source_sha256": heritage_digests["work/evo_pkg06_ev21_exit_v1/evidence/p0_blind_precheck.json"]["sha256"],
            "m_action": int(ev21_af["m_action"]),
            "action_n_rejected": int(ev21_af["holm_action_family"]["n_rejected"]),
            "suite_1_verdict": str(ev21_p1["suite_1_sequential_false_exit"]["suite_verdict"]),
            "suite_2_verdict": str(ev21_p1["suite_2_g4_control_n3_v3"]["suite_verdict"]),
            "suite_1_exhaustion_hits_of_2000": int(ev21_s1_envs["EV21_SEQ_P1_exhaustion_pos"]["hit_count"]),
            "suite_2_p1_delta_rejects_of_2000": int(ev21_s2_envs["EV21_G4_P1_delta"]["reject_m12_count"]),
            "suite_2_p1_2delta_rejects_of_2000": int(ev21_s2_envs["EV21_G4_P1_2delta"]["reject_m12_count"]),
            "suite_2_mde_sanity_rejects_of_2000": int(ev21_s2_envs["EV21_G4_P1_mde_sanity"]["reject_m12_count"]),
            "g4_mde_80pct_m12_sync30d_r_ref": round(ev21_mde_m12, 6),
            "g4_mde_80pct_single_sync30d_r_ref": round(ev21_mde_single, 6),
            "outer_2020_2023_unblinded": False,
            "lesson": "Sequential false-exit Suite 1 passed, but finite-sample G4 Suite 2 at m_action=12 requires MDE=0.0976 R_ref (4.9x delta=0.02); P1 stopped cleanly with 0 outer unblinding.",
        },
    }

    design_constraints = [
        {
            "constraint_id": "DC-WR-01_STATISTICAL_POWER_AND_SAMPLE_SIZE",
            "derived_from": ["EV10", "X20", "EV21"],
            "quantitative_anchor": "X20 582 episodes -> G3 MDE=0.4909 ATR60 (9.8x delta=0.05); EV21 m_action=12 -> G4 MDE=0.0976 R_ref (4.9x delta=0.02).",
            "design_rule_for_W_R": "Future W/R work orders MUST either target larger structural effect sizes (>= 0.10 R_ref / >= 0.50 ATR60), increase non-overlapping episode density via multi-horizon/structural triggers, or pre-specify tighter single-hypothesis families (smaller m) before committing compute.",
        },
        {
            "constraint_id": "DC-WR-02_POST_SHOCK_SWEEP_PHYSICS",
            "derived_from": ["EV16"],
            "quantitative_anchor": "1,021 / 2,447 (41.72%) of 60m shock bars sweep >= 1.5 ATR60 against entry within 8 bars; pure OHLC shock features cannot discriminate sweep risk (p=0.4459, AP/pi=1.12).",
            "design_rule_for_W_R": "W-route structural entries and R-route stops must treat ~42% immediate post-impulse adverse sweep as baseline physics rather than relying on naive OHLC shock-bar filters; structural wave/location context (W20-W25) is required before risk-gated entry delay or dynamic sizing.",
        },
        {
            "constraint_id": "DC-WR-03_NO_DISCRETE_OHLC_CLUSTERING_OR_RAW_PACE",
            "derived_from": ["U20", "EV11", "EV12"],
            "quantitative_anchor": "U20 dAUC=-0.000260; EV11 p=0.689016; EV12 4/4 folds unstable clustering.",
            "design_rule_for_W_R": "Do not build discrete unsupervised OHLC regime buckets or unconditional 60m speed/order predictors; represent wave geometry continuously with explicit structural landmarks (W route) and verify cross-scale context (EV14 p=0.0681 hint) only under pre-powered protocols.",
        },
        {
            "constraint_id": "DC-WR-04_REUSE_CERTIFIED_G0_INFRASTRUCTURE",
            "derived_from": ["E01", "EV01_01C", "EV02", "EV03", "EV30"],
            "quantitative_anchor": "core_v2 17/17 isolated; FILL_BRIDGE_G0 6,425 fills conserved to 0 residual; EV30 6/6 action capability stamps certified.",
            "design_rule_for_W_R": "Future W/H/R routes reuse certified G0 infrastructure (E01/EV02/EV03/EV30) directly without re-implementing fill accounting or isolation guards, while preserving A24/T5/OOT_2025/Vault_2026 zero-contamination.",
        },
    ]

    return {
        "schema_version": "EV37_EXCLUSION_AND_NEGATIVE_HERITAGE_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "statutory_exclusion_invariants": {
            "category_count": len(exclusion_categories),
            "zero_fake_zero_equity_filling": True,
            "outer_evaluated_failed_cards_deleted_count": 0,
            "all_non_equity_cards_accounted": True,
        },
        "statutory_exclusion_categories": exclusion_categories,
        "quantitative_negative_heritage": quantitative_heritage,
        "future_w_r_route_design_constraints": design_constraints,
    }


def _build_dependency_dag(
    snapshot_entries_by_card: Dict[str, Dict[str, Any]],
) -> Dict[str, Any]:
    nodes_meta: List[Dict[str, Any]] = [
        {"node_id": "RO_CONTRACT_BASELINE", "checkpoint": "BASELINE", "gate": "CONTRACT", "status": "SEALED_READ_ONLY", "anchor_sha": ec.BASELINE_ANCHOR_SHA},
        {"node_id": "E01", "checkpoint": "PREDECESSOR", "gate": "G0", "status": "ACCEPTED_G0_DATA_BRIDGE_READ_ONLY"},
        {"node_id": "E02", "checkpoint": "PREDECESSOR", "gate": "G1", "status": "NEGATIVE_G1_NO_PROMOTION_IN_UNION_D"},
        {"node_id": "E03", "checkpoint": "PREDECESSOR", "gate": "G2", "status": "G2_SLOT_FAIL_RETAINED_IN_UNION_D"},
        {"node_id": "EV00_01A_REV2", "checkpoint": "CP-1", "gate": "G0", "status": "ACCEPTED_G0_SYNTHETIC_INTERFACE_ONLY"},
        {"node_id": "EV01_01B", "checkpoint": "CP-1", "gate": "G0", "status": "ACCEPTED_G0_BLIND_PILOT_CZCE_OI"},
        {"node_id": "EV01_01C", "checkpoint": "CP-1", "gate": "G0", "status": "ACCEPTED_G0_D10_BLIND_CAPACITY_MDE"},
        {"node_id": "EV02", "checkpoint": "CP-2", "gate": "G0", "status": "ACCEPTED_G0_CORE_V2_ISOLATION_17_OF_17"},
        {"node_id": "EV03", "checkpoint": "CP-2", "gate": "G0", "status": "ACCEPTED_G0_FILL_BRIDGE_6425_CONSERVED"},
        {"node_id": "U20", "checkpoint": "CP-3", "gate": "ANCHOR_G1_G2", "status": "ACCEPTED_MOTHER_BASELINE_ANCHOR_NON_VOTING"},
        {"node_id": "EV10", "checkpoint": "CP-3", "gate": "G1", "status": "STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND"},
        {"node_id": "EV11", "checkpoint": "CP-3", "gate": "G2", "status": "G2_SLOT_FAIL_CERTIFIED"},
        {"node_id": "EV12", "checkpoint": "CP-3", "gate": "KNOWLEDGE_ONLY", "status": "KNOWLEDGE_ONLY_4_OF_4_NO_STABLE_FAMILY_FALLBACK_CONTINUOUS"},
        {"node_id": "SEC10_3", "checkpoint": "CP-3", "gate": "G1", "status": "DEFERRED_BUDGET_D1_2_SEC8_3"},
        {"node_id": "EV16", "checkpoint": "CP-3", "gate": "G2", "status": "G2_SLOT_FAIL_CERTIFIED"},
        {"node_id": "EV14", "checkpoint": "CP-4", "gate": "G2", "status": "G2_SLOT_FAIL_CERTIFIED"},
        {"node_id": "EV13", "checkpoint": "CP-4", "gate": "G2", "status": "DEFERRED_NO_UPSTREAM_U_POSITIVE"},
        {"node_id": "EV30", "checkpoint": "CP-4", "gate": "G0", "status": "ACCEPTED_G0_6_OF_6_CAPABILITY_STAMPS_CERTIFIED"},
        {"node_id": "X20", "checkpoint": "CP-4", "gate": "G3_AND_UNION_D", "status": "X20_DIAGNOSTIC_CONTROL_ONLY_P1_UNDERPOWERED"},
        {"node_id": "EV21", "checkpoint": "CP-4", "gate": "G4", "status": "EV21_P1_CALIBRATION_FAIL_NO_UNBLIND"},
        {"node_id": "SEC10_6_3_4", "checkpoint": "CP-4", "gate": "G4", "status": "DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632"},
        {"node_id": "SEC10_6_1_2", "checkpoint": "STATUTORY_BLOCKED", "gate": "G4", "status": "BLOCKED_OR_DEFERRED_PREREQ_15M_AND_W22_W25"},
        {"node_id": "EV20", "checkpoint": "STATUTORY_STOPPED", "gate": "G4", "status": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER"},
        {"node_id": "EV32", "checkpoint": "STATUTORY_STOPPED", "gate": "G4", "status": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER"},
        {"node_id": "EV22", "checkpoint": "STATUTORY_STOPPED", "gate": "G4", "status": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER"},
        {"node_id": "EV31", "checkpoint": "STATUTORY_BLOCKED", "gate": "G4", "status": "BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A33"},
        {"node_id": "EV33", "checkpoint": "STATUTORY_BLOCKED", "gate": "G4", "status": "BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A30"},
        {"node_id": "EV34_EV35", "checkpoint": "STATUTORY_STOPPED", "gate": "G4", "status": "STOPPED_BY_EV21_P1_NO_UNBLIND_AND_MISSING_A33_A35"},
        {"node_id": "EV36", "checkpoint": "STATUTORY_DEFERRED", "gate": "G4_G6", "status": "DEFERRED_NO_PROMOTED_CANDIDATES_AND_ROUTE_D_PAUSED"},
        {"node_id": "EV37", "checkpoint": "CP-5_5A", "gate": "G0", "status": "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW"},
        {"node_id": "P55", "checkpoint": "CP-5_5B", "gate": "CLOSURE_VERDICT", "status": "PENDING_5B_NO_CANDIDATE_RESEARCH_ONLY_CLOSURE"},
    ]

    for nm in nodes_meta:
        nid = nm["node_id"]
        if nid in snapshot_entries_by_card:
            se = snapshot_entries_by_card[nid]
            nm["sandbox_dir"] = se["sandbox_dir"]
            nm["review_zip_sha256"] = se["review_zip"]["sha256"]
            nm["artifact_manifest_sha256"] = se["artifact_manifest"]["sha256"]
            nm["signoff_commit_sha"] = se["signoff_commit_sha"]

    edges: List[Tuple[str, str]] = [
        ("RO_CONTRACT_BASELINE", "E01"),
        ("RO_CONTRACT_BASELINE", "EV00_01A_REV2"),
        ("E01", "E02"),
        ("E01", "E03"),
        ("E01", "EV01_01B"),
        ("EV00_01A_REV2", "EV01_01B"),
        ("EV01_01B", "EV01_01C"),
        ("EV01_01C", "EV02"),
        ("E01", "EV02"),
        ("EV02", "EV03"),
        ("EV01_01C", "EV03"),
        ("EV02", "U20"),
        ("EV01_01C", "U20"),
        ("U20", "EV10"),
        ("U20", "EV11"),
        ("U20", "EV12"),
        ("U20", "SEC10_3"),
        ("U20", "EV16"),
        ("U20", "EV14"),
        ("EV10", "EV13"),
        ("EV11", "EV13"),
        ("EV14", "EV13"),
        ("EV02", "EV30"),
        ("EV03", "EV30"),
        ("E02", "X20"),
        ("E03", "X20"),
        ("EV10", "X20"),
        ("EV11", "X20"),
        ("EV14", "X20"),
        ("EV16", "X20"),
        ("EV13", "X20"),
        ("SEC10_3", "X20"),
        ("EV03", "X20"),
        ("EV30", "X20"),
        ("X20", "EV21"),
        ("EV30", "EV21"),
        ("EV03", "EV21"),
        ("EV21", "SEC10_6_3_4"),
        ("X20", "SEC10_6_1_2"),
        ("EV16", "EV20"),
        ("EV16", "EV32"),
        ("EV16", "EV22"),
        ("EV30", "EV20"),
        ("EV30", "EV32"),
        ("EV30", "EV22"),
        ("X20", "EV31"),
        ("EV30", "EV31"),
        ("X20", "EV33"),
        ("EV30", "EV33"),
        ("EV21", "EV34_EV35"),
        ("EV30", "EV34_EV35"),
        ("X20", "EV36"),
        ("EV30", "EV36"),
        ("EV21", "EV36"),
        # All terminal & executed tracks converge into 5A (EV37) master archive, which feeds 5B (P55)
        ("E01", "EV37"),
        ("E02", "EV37"),
        ("E03", "EV37"),
        ("EV00_01A_REV2", "EV37"),
        ("EV01_01C", "EV37"),
        ("EV02", "EV37"),
        ("EV03", "EV37"),
        ("U20", "EV37"),
        ("EV10", "EV37"),
        ("EV11", "EV37"),
        ("EV12", "EV37"),
        ("SEC10_3", "EV37"),
        ("EV16", "EV37"),
        ("EV14", "EV37"),
        ("EV13", "EV37"),
        ("EV30", "EV37"),
        ("X20", "EV37"),
        ("EV21", "EV37"),
        ("SEC10_6_3_4", "EV37"),
        ("SEC10_6_1_2", "EV37"),
        ("EV20", "EV37"),
        ("EV32", "EV37"),
        ("EV22", "EV37"),
        ("EV31", "EV37"),
        ("EV33", "EV37"),
        ("EV34_EV35", "EV37"),
        ("EV36", "EV37"),
        ("EV37", "P55"),
    ]
    # Deduplicate edges deterministically
    edges_unique = sorted(set(edges))
    node_ids = [n["node_id"] for n in nodes_meta]
    kahn = ec.kahn_topological_sort(node_ids, edges_unique)
    assert kahn["is_acyclic"] is True, "Dependency DAG contains a cycle!"
    return {
        "schema_version": "EV37_DEPENDENCY_DAG_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "node_count": len(nodes_meta),
        "edge_count": len(edges_unique),
        "nodes": nodes_meta,
        "edges": [{"from": u, "to": v} for u, v in edges_unique],
        "kahn_verification": kahn,
    }


def main() -> None:
    t0 = time.monotonic()
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    proto_digest = ec.verified_file_digest(SANDBOX_DIR / "PROTOCOL.json")
    im_digest = ec.verified_file_digest(SANDBOX_DIR / "INPUT_MANIFEST.json")

    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=ec.SANDBOX_REL,
        proc_tag="build_ev37_archive",
        is_subprocess=False,
        allowed_parquet_rels=(),
        allowed_metadata_rels=im["whitelisted_readonly_metadata_rel_paths"],
        allow_subprocess_spawn=False,
        mode="production",
    )

    sentinel_audit = _run_sentinel_probes(ctrl)

    # 1. Parse runs/evolution_ledger.jsonl (all 341 pre-existing rows)
    ledger_parsed = _parse_evolution_ledger()

    # 2. Load whitelisted sealed historical evidence JSONs + verify SHA-256 & byte size live
    evidence_cache: Dict[str, Dict[str, Any]] = {}
    heritage_digests: Dict[str, Dict[str, Any]] = {}
    for rel in ec.HERITAGE_READONLY_JSON_RELS:
        heritage_digests[rel] = ec.verified_file_digest(REPO_ROOT / rel)
        evidence_cache[rel] = _load_json(rel)

    # 3. Verify live disk SHA-256 & sizes of all 15 official historical sandboxes for Snapshot Registry
    official_snapshots: List[Dict[str, Any]] = []
    snap_by_card: Dict[str, Dict[str, Any]] = {}
    for sb in ec.OFFICIAL_HISTORICAL_SANDBOXES:
        zd = ec.verified_file_digest(REPO_ROOT / sb["review_zip_rel"])
        md = ec.verified_file_digest(REPO_ROOT / sb["artifact_manifest_rel"])
        entry = {
            "snapshot_id": sb["snapshot_id"],
            "card_id": sb["card_id"],
            "checkpoint": sb["checkpoint"],
            "sandbox_dir": sb["sandbox_dir"],
            "archive_tier": "OFFICIAL_SEALED_SANDBOX",
            "signoff_commit_sha": sb["signoff_commit_sha"],
            "status": sb["status"],
            "review_zip": {
                "path": sb["review_zip_rel"],
                "sha256": zd["sha256"],
                "size_bytes": zd["size_bytes"],
                "disk_verified": True,
            },
            "artifact_manifest": {
                "path": sb["artifact_manifest_rel"],
                "sha256": md["sha256"],
                "size_bytes": md["size_bytes"],
                "disk_verified": True,
            },
            "offline_replay_commands": list(sb["offline_replay_commands"]),
        }
        official_snapshots.append(entry)
        # Map card_ids (handling multi-card sandboxes cleanly)
        if sb["card_id"] == "EV10_EV11_EV12_SEC10_3":
            for c in ("EV10", "EV11", "EV12", "SEC10_3"):
                snap_by_card[c] = entry
        elif sb["card_id"] == "EV14_EV13":
            for c in ("EV14", "EV13"):
                snap_by_card[c] = entry
        elif sb["card_id"] == "EV21_SEC10_6_3_4":
            for c in ("EV21", "SEC10_6_3_4"):
                snap_by_card[c] = entry
        else:
            snap_by_card[sb["card_id"]] = entry

    # Append 5A (EV37) self-registration entry (non-cyclic: zip SHA-256 emitted outside self-hashed archive)
    self_snapshot = {
        "snapshot_id": "CP5_5A_PKG13_EV37_MASTER_ARCHIVE",
        "card_id": "EV37",
        "checkpoint": "CP-5",
        "sandbox_dir": ec.SANDBOX_REL,
        "archive_tier": "OFFICIAL_CURRENT_CONTAINER_5A",
        "signoff_commit_sha": "PENDING_CP5_LOCAL_REDTEAM_AND_CLOUD_GEMINI_SIGNOFF",
        "base_commit_sha": ec.GIT_HEAD_CP4,
        "status": "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW",
        "protocol_sha256": proto_digest["sha256"],
        "input_manifest_sha256": im_digest["sha256"],
        "review_zip": {
            "path": ec.SANDBOX_REL + "/EV37_REVIEW.zip",
            "sha256": "EXTERNAL_NON_CYCLIC_SEE_EV37_SUMMARY_AND_PACKAGER_OUTPUT",
            "size_bytes": None,
            "disk_verified": False,
            "note": "Zip digest cannot be embedded inside a file hashed into the same zip; verified programmatically by package_ev37.py.",
        },
        "artifact_manifest": {
            "path": ec.SANDBOX_REL + "/ARTIFACT_MANIFEST.json",
            "sha256": "EXTERNAL_NON_CYCLIC_BYTE_EXACT_INSIDE_AND_OUTSIDE_ZIP",
            "size_bytes": None,
            "disk_verified": False,
        },
        "offline_replay_commands": [
            "/usr/bin/python3 -B -W error::ResourceWarning -m unittest discover -s tests -t . -v",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev37.py verify --bundle-dir .",
            "/usr/bin/python3 -B -W error::ResourceWarning src/verify_ev37.py tamper-test --bundle-dir . --tmp-dir /tmp/ev37_tamper_replay",
            "/usr/bin/python3 -B -W error::ResourceWarning src/render_report.py --bundle-dir . --check-only",
            "/usr/bin/python3 -B -W error::ResourceWarning src/query_archive.py --bundle-dir . --lineage EV37",
            "/usr/bin/python3 -B -W error::ResourceWarning src/query_archive.py --bundle-dir . --impact E01",
        ],
    }

    snapshot_registry = {
        "schema_version": "EV37_SNAPSHOT_REGISTRY_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "official_historical_sandbox_count": len(official_snapshots),
        "official_sandboxes": official_snapshots,
        "current_5a_sandbox": self_snapshot,
        "blocked_superseded_draft_archives": list(ec.SUPERSEDED_DRAFT_ARCHIVES),
    }

    # 4. Master Card Registry + Cross-Route Zero-Contamination Preservation Clause
    cards, holm_tables = _build_master_card_registry(evidence_cache)
    cross_route_clause = {
        "clause_id": "LC5_EVO_CROSS_ROUTE_ZERO_CONTAMINATION_PRESERVATION_CLAUSE",
        "all_preserved_routes_untouched": True,
        "contamination_count": 0,
        "preserved_routes_and_domains": [
            {
                "route_or_domain": "W_ROUTE (W20-W25 / D1.2 §10.4-10.5)",
                "status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                "outer_unblinded_by_lc5_evo": False,
            },
            {
                "route_or_domain": "H_ROUTE (H20-H21 / EV17)",
                "status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                "outer_unblinded_by_lc5_evo": False,
            },
            {
                "route_or_domain": "R_ROUTE (R20-R22)",
                "status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                "outer_unblinded_by_lc5_evo": False,
            },
            {
                "route_or_domain": "A24 (2024 Holdout Domain)",
                "status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                "outer_unblinded_by_lc5_evo": False,
            },
            {
                "route_or_domain": "T5 (5 Reserved Symbols)",
                "status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                "outer_unblinded_by_lc5_evo": False,
            },
            {
                "route_or_domain": "OOT_2025 (2025 Out-of-Time Vault)",
                "status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                "outer_unblinded_by_lc5_evo": False,
            },
            {
                "route_or_domain": "Vault_2026 (2026 Final Vault)",
                "status": "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER",
                "outer_unblinded_by_lc5_evo": False,
            },
        ],
    }

    master_ledger = {
        "schema_version": "EV37_FULL_TRIAL_MASTER_LEDGER_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "evolution_ledger_audit": ledger_parsed,
        "master_card_registry_count": len(cards),
        "promoted_winner_count": sum(1 for c in cards if c["promoted_for_v40_p50"]),
        "all_cards_promoted_false": all(c["promoted_for_v40_p50"] is False for c in cards),
        "cards": cards,
        "reconciled_holm_families": holm_tables,
        "cross_route_zero_contamination_preservation_clause": cross_route_clause,
        "blocked_promotions_and_unexecuted_cards": [
            {
                "card_id": c["card_id"],
                "status": "BLOCKED_" + c["disposition_code"] if not c["disposition_code"].startswith("BLOCKED_") else c["disposition_code"],
                "outer_2020_2023_unblinded": c["outer_2020_2023_unblinded"],
            }
            for c in cards
            if c["checkpoint"].startswith("STATUTORY_") or c["card_id"] in ("SEC10_6_1_2", "SEC10_6_3_4")
        ],
    }

    # 5. Statutory Exclusion Ledger & Quantitative Negative Heritage
    excl_heritage = _build_exclusion_and_heritage(evidence_cache, heritage_digests)

    # 6. Dependency DAG (Kahn verified)
    dep_dag = _build_dependency_dag(snap_by_card)

    # Write all 4 core evidence JSONs under the active audit hook
    ev_dir = SANDBOX_DIR / "evidence"
    _wjson(ev_dir / "full_trial_master_ledger.json", master_ledger)
    _wjson(ev_dir / "exclusion_and_negative_heritage.json", excl_heritage)
    _wjson(ev_dir / "dependency_dag.json", dep_dag)
    _wjson(ev_dir / "snapshot_registry.json", snapshot_registry)

    # Write ledger append detail payloads for trial_id = 433 & 434
    d_ml = ec.verified_file_digest(ev_dir / "full_trial_master_ledger.json")
    d_eh = ec.verified_file_digest(ev_dir / "exclusion_and_negative_heritage.json")
    d_dag = ec.verified_file_digest(ev_dir / "dependency_dag.json")
    d_sr = ec.verified_file_digest(ev_dir / "snapshot_registry.json")

    detail_prereg = {
        "card": "EV37",
        "gate": "G0",
        "work_order_id": ec.WORK_ORDER_ID,
        "pre_cp5_ledger_lines": ec.LEDGER_PRE_CP5_LINES,
        "pre_cp5_ledger_sha256": ec.LEDGER_PRE_CP5_SHA256,
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded": False,
        "historical_incident": "INC-E01-S2-01",
    }
    detail_final = {
        "card": "EV37",
        "gate": "G0",
        "work_order_id": ec.WORK_ORDER_ID,
        "final_status": "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW",
        "promoted_winner_count": 0,
        "master_card_registry_count": len(cards),
        "official_historical_sandbox_count": len(official_snapshots),
        "dag_node_count": dep_dag["node_count"],
        "dag_edge_count": dep_dag["edge_count"],
        "dag_kahn_acyclic": dep_dag["kahn_verification"]["is_acyclic"],
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded": False,
        "full_trial_master_ledger_sha256": d_ml["sha256"],
        "exclusion_and_negative_heritage_sha256": d_eh["sha256"],
        "dependency_dag_sha256": d_dag["sha256"],
        "snapshot_registry_sha256": d_sr["sha256"],
        "historical_incident": "INC-E01-S2-01",
    }
    _wjson(ev_dir / "ledger_detail_ev37_prereg.json", detail_prereg)
    _wjson(ev_dir / "ledger_detail_ev37_final.json", detail_final)

    wall_sec = time.monotonic() - t0
    peak_rss = _peak_rss_mib()

    # Disable hook right before serializing summary & trace part -> EXACT 0 self-open delta (ADV-RT-EV16-01)!
    ctrl.enabled = False
    audit_sum = ctrl.summary()
    assert audit_sum["locked_domain_open_count"] == 0
    assert audit_sum["repo_other_allowed"] == 0
    assert audit_sum["network_allowed_count"] == 0
    assert audit_sum["counts"]["whitelisted_d10_parquet"] == 0

    trace_part = ev_dir / "trace_parts/01_build_archive.jsonl"
    ctrl.dump_trace_jsonl(trace_part, append=False)

    build_summary = {
        "schema_version": "EV37_BUILD_SUMMARY_V1",
        "protocol_id": ec.PROTOCOL_ID,
        "completed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wall_seconds": round(wall_sec, 4),
        "peak_rss_mib": round(peak_rss, 2),
        "real_market_parquet_opens": 0,
        "outer_2020_2023_unblinded": False,
        "sentinel_audit": sentinel_audit,
        "audit_summary": audit_sum,
        "evidence_digests": {
            "full_trial_master_ledger.json": d_ml,
            "exclusion_and_negative_heritage.json": d_eh,
            "dependency_dag.json": d_dag,
            "snapshot_registry.json": d_sr,
        },
    }
    _wjson(ev_dir / "build_summary.json", build_summary)
    print(json.dumps({
        "status": "EV37_ARCHIVE_BUILT_OK",
        "wall_seconds": round(wall_sec, 4),
        "peak_rss_mib": round(peak_rss, 2),
        "trace_events": audit_sum["total_logged_events"],
        "sentinel_probes_blocked": sentinel_audit["total_probes"],
        "cards": len(cards),
        "promoted_winner_count": 0,
        "dag_acyclic": dep_dag["kahn_verification"]["is_acyclic"],
        "official_snapshots": len(official_snapshots),
    }, indent=2))


if __name__ == "__main__":
    main()
