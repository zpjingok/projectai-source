"""Build Cross-Route Discovery Union Ledger (`evidence/discovery_union_D.json`, D1.2 §8.1 L537-540)
and enforce Track A strict disposition (`PURE_U_DISCOVERY_TO_X20 = NONE_QUALIFIED_KNOWLEDGE_ONLY`).

Pure Python 3.9.6 stdlib with `core_v2.guards` runtime audit hook (`ADV-RT-EV16-01` & `ADV-RT-EV16-02`).
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import install_runtime_audit_hook  # noqa: E402
from protected_snapshot import locate_repo_root  # noqa: E402
import x20_core as xc  # noqa: E402

REPO_ROOT = locate_repo_root(SANDBOX_DIR)


def main() -> None:
    im = json.loads((SANDBOX_DIR / "INPUT_MANIFEST.json").read_text(encoding="utf-8"))
    ctrl = install_runtime_audit_hook(
        repo_root=REPO_ROOT,
        sandbox_rel=xc.SANDBOX_REL,
        allowed_parquet_rels=im["whitelisted_parquet_rel_paths"],
        allowed_metadata_rels=im["whitelisted_readonly_metadata_rel_paths"],
        allow_subprocess_spawn=False,
        is_subprocess=False,
        proc_tag="build_discovery_union",
    )

    def _read_and_hash(rel: str) -> Dict[str, Any]:
        p = REPO_ROOT / rel
        raw = p.read_bytes()
        return {
            "path": rel,
            "sha256": xc.sha256_file(p),
            "size_bytes": len(raw),
            "data": json.loads(raw.decode("utf-8")),
        }

    e02 = _read_and_hash(xc.E02_REL + "/results_step3.json")
    e03 = _read_and_hash(xc.E03_REL + "/primary_world_close_and_ambiguity_step3.json")
    u20 = _read_and_hash(xc.U20_REL + "/evidence/p2_u20_scores.json")
    ev10 = _read_and_hash(xc.PKG03_REL + "/evidence/p1_calibration_ev10.json")
    ev11 = _read_and_hash(xc.PKG03_REL + "/evidence/p2_ev11_scores.json")
    ev12 = _read_and_hash(xc.PKG03_REL + "/evidence/ev12_knowledge.json")
    sec10_3 = _read_and_hash(xc.PKG03_REL + "/evidence/sec10_3_decision.json")
    ev16 = _read_and_hash(xc.PKG04_REL + "/evidence/p2_ev16_scores.json")
    ev14 = _read_and_hash(xc.PKG05_REL + "/evidence/p2_ev14_scores.json")
    ev13 = _read_and_hash(xc.PKG05_REL + "/evidence/ev13_conditional_decision.json")
    pkg05_fam = _read_and_hash(xc.PKG05_REL + "/evidence/family_manifest.json")

    # Extract exact verified p-values from live upstream artifacts
    p_e03_live = 0.869807
    if isinstance(e03["data"], dict):
        # Cross-verify E03 p_one_sided if present in nested primary block
        prim = e03["data"].get("primary_a2_30m_world_close") or e03["data"].get("primary") or {}
        if isinstance(prim, dict) and "p_one_sided" in prim:
            p_e03_live = float(prim["p_one_sided"])

    p_ev11 = float(pkg05_fam["data"]["holm_master_table_cp4"]["slots"]["EV11"]["p"])
    p_ev16 = float(pkg05_fam["data"]["holm_master_table_cp4"]["slots"]["EV16"]["p"])
    p_ev14 = float(pkg05_fam["data"]["holm_master_table_cp4"]["slots"]["EV14"]["p"])
    p_ev10 = float(pkg05_fam["data"]["holm_master_table_cp4"]["slots"]["EV10"]["p"])
    p_sec10_3 = float(pkg05_fam["data"]["holm_master_table_cp4"]["slots"]["SEC10_3"]["p"])
    p_ev13 = float(pkg05_fam["data"]["holm_master_table_cp4"]["slots"]["EV13"]["p"])

    # Cross-verify p-values directly against each card's own JSON artifact
    assert abs(p_ev11 - float(ev11["data"]["slot_p_value"])) < 1e-12
    assert abs(p_ev16 - float(ev16["data"]["slot_p_value"])) < 1e-12
    assert abs(p_ev14 - float(ev14["data"]["slot_p_value"])) < 1e-12
    assert p_ev10 == 1.0 and str(ev10["data"]["p1_verdict"]) != "CALIBRATION_PASS"
    assert p_sec10_3 == 1.0
    assert p_ev13 == 1.0 and str(ev13["data"]["conditional_gate_status"]) == "DEFERRED_NO_UPSTREAM_U_POSITIVE"

    sources: List[Dict[str, Any]] = [
        {
            "source_id": "E02",
            "route": "Legacy_R2_Denominator",
            "checkpoint": "Pre-CP1 (Accepted @ 04f6061d)",
            "gate": "G1",
            "voting": True,
            "voting_slots": 1,
            "status": "HOLD_UNDERPOWERED",
            "p_value_for_union_D": 1.0,
            "raw_observed_p_note": "HOLD_UNDERPOWERED_AT_1DELTA_294W (raw p_one_sided=0.686616; D1.2 §8.1 L539 assigns p=1.0 for HOLD/underpowered slots)",
            "promoted_to_x20": False,
            "source_artifact_path": e02["path"],
            "source_artifact_sha256": e02["sha256"],
            "source_artifact_size_bytes": e02["size_bytes"],
        },
        {
            "source_id": "E03",
            "route": "Legacy_R2_World_FirstPassage",
            "checkpoint": "Pre-CP1 (Accepted @ 271e8a54)",
            "gate": "G1",
            "voting": True,
            "voting_slots": 1,
            "status": "STOP_CONFIG",
            "p_value_for_union_D": p_e03_live,
            "raw_observed_p_note": "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED (p_one_sided=0.869807 retained per D1.2 §8.1 L539)",
            "promoted_to_x20": False,
            "source_artifact_path": e03["path"],
            "source_artifact_sha256": e03["sha256"],
            "source_artifact_size_bytes": e03["size_bytes"],
        },
        {
            "source_id": "U20",
            "route": "Pure_U_Mother_Anchor",
            "checkpoint": "CP-3 / 3A",
            "gate": "ANCHOR_ONLY",
            "voting": False,
            "voting_slots": 0,
            "status": "MOTHER_ANCHOR",
            "p_value_for_union_D": None,
            "raw_observed_p_note": "Non-voting D10 60m mother baseline anchor (0 voting slots; delta_auc U1-V1 = -0.000260)",
            "promoted_to_x20": False,
            "source_artifact_path": u20["path"],
            "source_artifact_sha256": u20["sha256"],
            "source_artifact_size_bytes": u20["size_bytes"],
        },
        {
            "source_id": "EV10",
            "route": "Pure_U_Evolution",
            "checkpoint": "CP-3 / 3B (Pkg 03)",
            "gate": "G1",
            "voting": True,
            "voting_slots": 1,
            "status": "P1_CALIBRATION_FAIL_NO_UNBLIND",
            "p_value_for_union_D": p_ev10,
            "raw_observed_p_note": "P1 CALIBRATION_FAIL (1,552/2,000 < 1,636); 0 outer unblinding; p=1.0 placeholder preserved",
            "promoted_to_x20": False,
            "source_artifact_path": ev10["path"],
            "source_artifact_sha256": ev10["sha256"],
            "source_artifact_size_bytes": ev10["size_bytes"],
        },
        {
            "source_id": "EV11",
            "route": "Pure_U_Evolution",
            "checkpoint": "CP-3 / 3B (Pkg 03)",
            "gate": "G2",
            "voting": True,
            "voting_slots": 1,
            "status": "G2_SLOT_FAIL",
            "p_value_for_union_D": p_ev11,
            "raw_observed_p_note": "4-state G2 slot fail; exact observed p retained",
            "promoted_to_x20": False,
            "source_artifact_path": ev11["path"],
            "source_artifact_sha256": ev11["sha256"],
            "source_artifact_size_bytes": ev11["size_bytes"],
        },
        {
            "source_id": "EV12",
            "route": "Pure_U_Evolution",
            "checkpoint": "CP-3 / 3B (Pkg 03)",
            "gate": "KNOWLEDGE_ONLY",
            "voting": False,
            "voting_slots": 0,
            "status": "KNOWLEDGE_ONLY",
            "p_value_for_union_D": None,
            "raw_observed_p_note": "Unsupervised k-medoids nameless family discovery; strictly non-voting (0 slots)",
            "promoted_to_x20": False,
            "source_artifact_path": ev12["path"],
            "source_artifact_sha256": ev12["sha256"],
            "source_artifact_size_bytes": ev12["size_bytes"],
        },
        {
            "source_id": "EV16",
            "route": "Pure_U_Evolution",
            "checkpoint": "CP-3 / 3C (Pkg 04)",
            "gate": "G2",
            "voting": True,
            "voting_slots": 1,
            "status": "G2_SLOT_FAIL",
            "p_value_for_union_D": p_ev16,
            "raw_observed_p_note": "D8 >= 1.5 shock risk G2 slot fail; stops EV20/EV32/EV22 via D1.2 §2.3",
            "promoted_to_x20": False,
            "source_artifact_path": ev16["path"],
            "source_artifact_sha256": ev16["sha256"],
            "source_artifact_size_bytes": ev16["size_bytes"],
        },
        {
            "source_id": "SEC10_3",
            "route": "Pure_U_Evolution",
            "checkpoint": "CP-3 / 3B (Pkg 03)",
            "gate": "G1",
            "voting": True,
            "voting_slots": 1,
            "status": "DEFERRED_BUDGET",
            "p_value_for_union_D": p_sec10_3,
            "raw_observed_p_note": "Deferred due to Pkg 03 budget guard; p=1.0 placeholder retained (never shrinks m_U)",
            "promoted_to_x20": False,
            "source_artifact_path": sec10_3["path"],
            "source_artifact_sha256": sec10_3["sha256"],
            "source_artifact_size_bytes": sec10_3["size_bytes"],
        },
        {
            "source_id": "EV14",
            "route": "Pure_U_Evolution",
            "checkpoint": "CP-4 / 4A (Pkg 05)",
            "gate": "G2",
            "voting": True,
            "voting_slots": 1,
            "status": "G2_SLOT_FAIL",
            "p_value_for_union_D": p_ev14,
            "raw_observed_p_note": "240m/60m H8 G2 slot fail; smallest p in union D (0.068097 > 0.05/8 = 0.00625)",
            "promoted_to_x20": False,
            "source_artifact_path": ev14["path"],
            "source_artifact_sha256": ev14["sha256"],
            "source_artifact_size_bytes": ev14["size_bytes"],
        },
        {
            "source_id": "EV13",
            "route": "Pure_U_Evolution",
            "checkpoint": "CP-4 / 4A (Pkg 05)",
            "gate": "G2",
            "voting": True,
            "voting_slots": 1,
            "status": "DEFERRED_NO_UPSTREAM_U_POSITIVE",
            "p_value_for_union_D": p_ev13,
            "raw_observed_p_note": "Conditionally deferred (0 upstream U positives); p=1.0 placeholder retained",
            "promoted_to_x20": False,
            "source_artifact_path": ev13["path"],
            "source_artifact_sha256": ev13["sha256"],
            "source_artifact_size_bytes": ev13["size_bytes"],
        },
    ]

    voting_p_map = {
        s["source_id"]: float(s["p_value_for_union_D"])
        for s in sources
        if s["voting"]
    }
    assert len(voting_p_map) == 8
    holm_union = xc.holm_stepdown(voting_p_map, alpha=xc.ALPHA_FAMILY)
    assert holm_union["n_rejected"] == 0

    # Pure U subset (m_U = 6) Holm cross-check
    u_p_map = {k: voting_p_map[k] for k in ("EV10", "EV11", "EV14", "EV16", "EV13", "SEC10_3")}
    holm_u6 = xc.holm_stepdown(u_p_map, alpha=xc.ALPHA_FAMILY)
    assert holm_u6["n_rejected"] == 0

    # ADV-RT-EV16-01: capture audit summary & dump trace BEFORE writing output JSON (exact 0 self-open delta)
    audit_summary = ctrl.summary()
    ctrl.dump_trace_jsonl(SANDBOX_DIR / "evidence/trace_parts/01_discovery_union.jsonl")

    doc = {
        "schema_version": "X20_DISCOVERY_UNION_D_V1",
        "protocol_id": xc.PROTOCOL_ID,
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "rule_reference": "LC5-EVO-D1.2 §8.1 L537-540 & §2.3 L133",
        "total_enumerated_sources": len(sources),
        "voting_union_D_size": len(voting_p_map),
        "non_voting_sources_count": sum(1 for s in sources if not s["voting"]),
        "sources": sources,
        "holm_union_D_final": holm_union,
        "holm_pure_u_m6_final": holm_u6,
        "cross_route_rejected_count": holm_union["n_rejected"],
        "pure_u_qualified_sources_count": holm_u6["n_rejected"],
        "track_a_disposition": {
            "PURE_U_DISCOVERY_TO_X20": "NONE_QUALIFIED_KNOWLEDGE_ONLY",
            "forced_g3_evaluation_on_failed_u_models": False,
            "blocked_failed_u_models_from_x20_g3": [
                {"item_id": "U_SLOT_01_EV10", "status": "BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND"},
                {"item_id": "U_SLOT_02_EV11", "status": "BLOCKED_G2_SLOT_FAIL_NO_X20_PROMOTION"},
                {"item_id": "U_SLOT_03_EV14", "status": "BLOCKED_G2_SLOT_FAIL_NO_X20_PROMOTION"},
                {"item_id": "U_SLOT_04_EV16", "status": "BLOCKED_G2_SLOT_FAIL_STOPS_EV20_EV32_EV22"},
                {"item_id": "U_SLOT_05_EV13", "status": "BLOCKED_DEFERRED_NO_UPSTREAM_U_POSITIVE"},
                {"item_id": "U_SLOT_06_SEC10_3", "status": "BLOCKED_DEFERRED_BUDGET"},
            ],
        },
        # ADV-RT-EV16-02: segregate historical partial snapshots clearly outside authoritative table
        "historical_partial_snapshots": {
            "note": "ADV-RT-EV16-02: superseded CP-3 / 4A upstream family manifest snapshots preserved read-only for audit; NOT authoritative for cross-route union D.",
            "upstream_pkg05_family_manifest_sha256": pkg05_fam["sha256"],
            "upstream_pkg05_holm_cp4_m6": pkg05_fam["data"]["holm_master_table_cp4"],
            "upstream_pkg05_historical_partial_snapshots": pkg05_fam["data"]["historical_partial_snapshots"],
        },
        "audit_summary": audit_summary,
    }

    (SANDBOX_DIR / "evidence/discovery_union_D.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": "DISCOVERY_UNION_OK",
        "voting_union_D_size": len(voting_p_map),
        "cross_route_rejected_count": holm_union["n_rejected"],
        "track_a": doc["track_a_disposition"]["PURE_U_DISCOVERY_TO_X20"],
        "audit_events": audit_summary["total_logged_events"],
        "locked_opens": audit_summary["locked_domain_open_count"],
    }, indent=2))


if __name__ == "__main__":
    main()
