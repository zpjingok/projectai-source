"""Pure Python 3.9.6 standard-library offline verifier & 24-case tamper-test harness for `EV37_REVIEW.zip`.

Enforces ALL CP-5 & prior advisories:
  - ADV-CP4-GEM-01: Zero host-absolute paths (file-URI user home, host user home, or private-var paths) anywhere in bundle
    (explicitly allowing fake fixture test paths ONLY inside `tests/`).
  - ADV-CP4-GEM-02: Strict 64-hex SHA-256 & byte-size validation across `ARTIFACT_MANIFEST.json`,
    `snapshot_registry.json`, `PROTOCOL.json`, `INPUT_MANIFEST.json`, `REPORT.md`, and `EV37_SUMMARY.md`.
  - ADV-CP2-GEM-02: Every entry in every `blocked_*` list starts with `BLOCKED_`.
  - ADV-RT-EV16-01: Exact `sum(stage_audit.values()) == len(file_access_trace.jsonl)` (`0` self-open delta).
  - ADV-RT-X20-01/02: Byte-exact `REPORT.md` & `EV37_SUMMARY.md` re-render with zero `%%` or unformatted specifiers.
  - Zero real market parquet opens (`real_market_parquet_opens == 0`), zero locked-domain opens, zero outer unblinding,
    zero promoted winners, Kahn acyclic DAG, 6-category statutory exclusion ledger, and append-only ledger `433, 434`.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from typing import Any, Callable, Dict, List, Tuple

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    FORBIDDEN_PATH_TOKENS,
    SEALED_SANDBOX_PREFIXES,
    audit_directory_ast,
    forbidden_token_hit,
    is_static_locked_repo_rel,
)
import ev37_core as ec  # noqa: E402
from query_archive import query_impact, query_lineage  # noqa: E402
from render_report import UNFORMATTED_SPEC_RE, render_all  # noqa: E402

FORBIDDEN_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
LOCKED_PREFIXES = (
    "e08_backtest/",
    "quant_lib/",
    "live_monitor/",
    "strategy-research-v2/",
    "research-ui/",
    "market-data/",
    "work/evo_ev00_sandbox_v1/",
    "work/evo_ev02_02a_core_v2_v1/",
    "work/evo_ev03_02b_fill_bridge_v1/",
)
REQUIRED_FILES = (
    "AUTHORIZATION.md",
    "PROTOCOL.json",
    "INPUT_MANIFEST.json",
    "EXPOSURE.json",
    "FOLD_PROOF.json",
    "BUDGET.json",
    "ATTEMPT_LEDGER.jsonl",
    "INCIDENT.md",
    "CHANGELOG.md",
    "NOT_APPLICABLE.md",
    "PROTECTED_BEFORE.json",
    "PROTECTED_AFTER.json",
    "PROTECTED_RECONCILE.json",
    "commands.txt",
    "REPORT.md",
    "EV37_SUMMARY.md",
    "ARTIFACT_MANIFEST.json",
    "evidence/full_trial_master_ledger.json",
    "evidence/exclusion_and_negative_heritage.json",
    "evidence/dependency_dag.json",
    "evidence/snapshot_registry.json",
    "evidence/build_summary.json",
    "evidence/ledger_appends.json",
    "evidence/file_access_trace.jsonl",
    "src/query_archive.py",
    "src/verify_ev37.py",
    "src/render_report.py",
)

MANDATORY_STATUTORY_DISPOSITIONS = {
    "EV20": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER",
    "EV32": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER",
    "EV22": "STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER",
    "EV31": "BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A33",
    "EV33": "BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A30",
    "EV34_EV35": "STOPPED_BY_EV21_P1_NO_UNBLIND_AND_MISSING_A33_A35",
    "EV36": "DEFERRED_NO_PROMOTED_CANDIDATES_AND_ROUTE_D_PAUSED",
}

MANDATORY_CARD_IDS = (
    "E01", "E02", "E03",
    "EV00_01A_REV2", "EV01_01B", "EV01_01C",
    "EV02", "EV03",
    "U20", "EV10", "EV11", "EV12", "SEC10_3", "EV16",
    "EV14", "EV13", "EV30", "X20", "EV21", "SEC10_6_3_4", "SEC10_6_1_2",
    "EV20", "EV32", "EV22", "EV31", "EV33", "EV34_EV35", "EV36",
    "EV37",
)

MANDATORY_CARD_FIELDS = (
    "card_id",
    "checkpoint",
    "sandbox_dir",
    "gate_type",
    "family_membership",
    "p1_verdict",
    "outer_2020_2023_unblinded",
    "slot_p_value",
    "disposition_code",
    "promoted_for_v40_p50",
)

REQUIRED_CP5_FORBIDDEN_TOKENS = (
    "/a24/", "a24_", "/t5/", "t5_", "oot_2025", "vault_2026",
    "2024", "2025", "2026", "test_core_v1.py", "market-data/", ".parquet",
)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _j(p: Path) -> Dict[str, Any]:
    return json.loads(p.read_text(encoding="utf-8"))


def _check_blocked(obj: Any, label: str, errs: List[str]) -> int:
    n = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("blocked_") and isinstance(v, list):
                if not v:
                    errs.append("EMPTY_BLOCKED_LIST:" + label + "." + k)
                for i, item in enumerate(v):
                    n += 1
                    st = item.get("status", "") if isinstance(item, dict) else ""
                    if not isinstance(item, dict) or not str(st).startswith("BLOCKED_"):
                        errs.append("ADV_CP2_GEM_02_BLOCKED_VIOLATION:%s.%s[%d]=%s" % (label, k, i, st))
            else:
                n += _check_blocked(v, label + "." + str(k), errs)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            n += _check_blocked(item, "%s[%d]" % (label, i), errs)
    return n


def recompute_trace_audit(trace_path: Path, im: Dict[str, Any]) -> Dict[str, Any]:
    wl_ro = set(im.get("whitelisted_readonly_metadata_rel_paths", []))
    lines = [ln for ln in trace_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    locked = 0
    repo_other = 0
    net_allow = 0
    parquet_opens = 0
    agents_opens = 0
    bad_targets: List[str] = []
    for ln in lines:
        ev = json.loads(ln)
        tgt = str(ev.get("target", ""))
        bkt = str(ev.get("bucket", ""))
        evt = str(ev.get("event", ""))
        allowed = bool(ev.get("allowed"))
        if allowed and (tgt == "AGENTS.md" or tgt.endswith("/AGENTS.md")):
            agents_opens += 1
            locked += 1
            bad_targets.append("agents_md:" + tgt)
            continue
        if not allowed:
            continue
        if evt.startswith(("socket.", "urllib.", "http.client.")) or bkt == "network_denied":
            net_allow += 1
        if ".parquet" in tgt.lower() or "market-data/" in tgt.lower() or bkt == "whitelisted_d10_parquet":
            parquet_opens += 1
            locked += 1
            bad_targets.append("parquet:" + tgt)
            continue
        if bkt in ("locked_domain_denied", "repo_other_denied", "external_denied", "symlink_escape_denied"):
            locked += 1
        if tgt.startswith("<") or bkt == "subprocess_allowed":
            continue
        if any(tgt.startswith(p) for p in LOCKED_PREFIXES) or forbidden_token_hit(tgt) is not None:
            locked += 1
            bad_targets.append("locked:" + tgt)
            continue
        if tgt.startswith("runs/") and tgt not in wl_ro:
            locked += 1
            bad_targets.append("locked_runs:" + tgt)
            continue
        if any(tgt.startswith(sp) for sp in SEALED_SANDBOX_PREFIXES) and tgt not in wl_ro:
            locked += 1
            bad_targets.append("locked_sealed:" + tgt)
            continue
        if tgt.startswith(ec.SANDBOX_REL + "/") or tgt == ec.SANDBOX_REL:
            continue
        if tgt in wl_ro:
            continue
        repo_other += 1
        bad_targets.append("repo_other:" + tgt)
    return {
        "total_events": len(lines),
        "recomputed_locked_domain_open_count": locked,
        "recomputed_repo_other_allowed": repo_other,
        "recomputed_network_allowed_count": net_allow,
        "recomputed_parquet_opens": parquet_opens,
        "recomputed_agents_md_opens": agents_opens,
        "bad_targets_sample": bad_targets[:5],
    }


def collect_stage_audit_sum(b: Path) -> Tuple[int, Dict[str, int]]:
    bs = _j(b / "evidence/build_summary.json")
    stages = {"build_ev37_archive": int(bs.get("audit_summary", {}).get("total_logged_events", -1))}
    return sum(stages.values()), stages


def verify_bundle(bundle_dir: Path, allow_local_extras: bool = False) -> Dict[str, Any]:
    b = bundle_dir.resolve()
    errs: List[str] = []

    # 1. Required files, no forbidden binaries, no symlinks, ADV-CP4-GEM-01 zero host-path leaks
    for rel in REQUIRED_FILES:
        if not (b / rel).is_file():
            errs.append("MISSING_REQUIRED_FILE:" + rel)
    for p in sorted(b.rglob("*")):
        if "__pycache__" in p.parts:
            continue
        rel = p.relative_to(b).as_posix()
        if allow_local_extras and (rel.startswith("evidence/trace_parts/") or rel == "EV37_REVIEW.zip"):
            continue
        if p.is_symlink():
            errs.append("SYMLINK_FORBIDDEN:" + rel)
        if p.is_file():
            if any(rel.lower().endswith(ext) for ext in FORBIDDEN_EXTS):
                errs.append("BINARY_OR_FORBIDDEN_EXT:" + rel)
            if rel.endswith((".json", ".jsonl", ".md", ".txt", ".py")):
                txt = p.read_text(encoding="utf-8", errors="ignore")
                allow_fix = rel.startswith("tests/")
                leaks = ec.scan_text_host_leaks(txt, allow_test_fixture=allow_fix)
                if leaks:
                    errs.append("ADV_CP4_GEM_01_HOST_PATH_LEAK:%s:%s" % (rel, leaks[0]))
    if errs:
        return {"ok": False, "error_count": len(errs), "errors": errs}

    # 2. ARTIFACT_MANIFEST exact 64-hex SHA-256 & byte-size check (ADV-CP4-GEM-02)
    am = _j(b / "ARTIFACT_MANIFEST.json")
    for item in am.get("files", []):
        rel = str(item["path"])
        fp = b / rel
        if not fp.is_file():
            errs.append("MANIFEST_MISSING_FILE:" + rel)
            continue
        try:
            ec.assert_sha256_hex(item["sha256"], "manifest:" + rel)
        except ValueError:
            errs.append("ADV_CP4_GEM_02_INVALID_MANIFEST_SHA:" + rel)
            continue
        if _sha(fp) != item["sha256"]:
            errs.append("MANIFEST_SHA_MISMATCH:" + rel)
        if fp.stat().st_size != int(item["size_bytes"]):
            errs.append("MANIFEST_SIZE_MISMATCH:" + rel)

    # 3. AST static audit across src/ & tests/ + CP-5 forbidden tokens check
    ast_src = audit_directory_ast(b / "src")
    ast_tst = audit_directory_ast(b / "tests")
    if not ast_src["passed"]:
        errs.append("AST_VIOLATION_SRC:" + json.dumps(ast_src["violations"][:3]))
    if not ast_tst["passed"]:
        errs.append("AST_VIOLATION_TESTS:" + json.dumps(ast_tst["violations"][:3]))
    for tok in REQUIRED_CP5_FORBIDDEN_TOKENS:
        if tok not in FORBIDDEN_PATH_TOKENS:
            errs.append("MISSING_CP5_FORBIDDEN_TOKEN:" + tok)
    if not (is_static_locked_repo_rel("runs/evolution_ledger.jsonl") and is_static_locked_repo_rel("e08_backtest/core_v1/sim.py")):
        errs.append("ADV_RT_X20_04_STATIC_LOCK_MISSING")

    ev = b / "evidence"
    proto = _j(b / "PROTOCOL.json")
    im = _j(b / "INPUT_MANIFEST.json")
    exp = _j(b / "EXPOSURE.json")
    bud = _j(b / "BUDGET.json")
    fold = _j(b / "FOLD_PROOF.json")
    pb = _j(b / "PROTECTED_BEFORE.json")
    pa = _j(b / "PROTECTED_AFTER.json")
    pr = _j(b / "PROTECTED_RECONCILE.json")
    ml = _j(ev / "full_trial_master_ledger.json")
    eh = _j(ev / "exclusion_and_negative_heritage.json")
    dag = _j(ev / "dependency_dag.json")
    sr = _j(ev / "snapshot_registry.json")
    bs = _j(ev / "build_summary.json")
    led = _j(ev / "ledger_appends.json")

    # 4. ADV-CP2-GEM-02: BLOCKED_ prefix on every blocked_* item
    blocked_checked = 0
    for lbl, obj in (
        ("PROTOCOL", proto),
        ("INPUT_MANIFEST", im),
        ("MASTER_LEDGER", ml),
        ("SNAPSHOT_REGISTRY", sr),
        ("BUILD_SUMMARY", bs),
    ):
        blocked_checked += _check_blocked(obj, lbl, errs)
    if blocked_checked < 20:
        errs.append("TOO_FEW_BLOCKED_ENTRIES_CHECKED:%d" % blocked_checked)

    # 5. Upstream dependency chain, reproduction_snapshot, INC-E01-S2-01
    for lbl, obj in (("PROTOCOL", proto), ("INPUT_MANIFEST", im)):
        if "upstream_work_order_dependencies" not in obj or "reproduction_snapshot" not in obj:
            errs.append("MISSING_UPSTREAM_OR_REPRO_SNAPSHOT:" + lbl)
        if obj.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
            errs.append("MISSING_INC_E01_S2_01_FOOTNOTE:" + lbl)
    if im.get("whitelisted_parquet_rel_paths") != [] or int(im.get("real_market_parquet_opens_allowed", -1)) != 0:
        errs.append("INPUT_MANIFEST_PARQUET_POLICY_VIOLATION")

    # 6. Trace recomputation + ADV-RT-EV16-01 + Zero-Parquet & Zero-Unblinded locks
    tr = recompute_trace_audit(ev / "file_access_trace.jsonl", im)
    stage_sum, stage_map = collect_stage_audit_sum(b)
    if tr["recomputed_locked_domain_open_count"] != 0:
        errs.append("LOCKED_DOMAIN_OPEN_DETECTED:%d" % tr["recomputed_locked_domain_open_count"])
    if tr["recomputed_repo_other_allowed"] != 0:
        errs.append("REPO_OTHER_OPEN_DETECTED:%d" % tr["recomputed_repo_other_allowed"])
    if tr["recomputed_network_allowed_count"] != 0:
        errs.append("NETWORK_OPEN_DETECTED:%d" % tr["recomputed_network_allowed_count"])
    if tr["recomputed_parquet_opens"] != 0 or int(exp.get("real_market_parquet_opens", -1)) != 0:
        errs.append("CP5_PARQUET_OPEN_VIOLATION")
    if tr["recomputed_agents_md_opens"] != 0:
        errs.append("AGENTS_MD_OPEN_VIOLATION")
    if tr["total_events"] != int(exp.get("trace_total_events", -1)):
        errs.append("TRACE_COUNT_VS_EXPOSURE_MISMATCH:%d!=%s" % (tr["total_events"], exp.get("trace_total_events")))
    if stage_sum != tr["total_events"]:
        errs.append("ADV_RT_EV16_01_STAGE_SUM_MISMATCH:%d!=%d" % (stage_sum, tr["total_events"]))
    if exp.get("outer_2020_2023_unblinded") is not False or fold.get("outer_2020_2023_unblinded") is not False:
        errs.append("OUTER_UNBLINDED_VIOLATION")
    for k in ("a24_opens", "t5_opens", "oot_2025_opens", "vault_2026_opens"):
        if int(exp.get(k, -1)) != 0:
            errs.append("EXPOSURE_LOCKED_DOMAIN_COUNT_NONZERO:" + k)

    # 7. Full-Trial Master Ledger integrity: 341 rows, all mandatory cards, 0 winners, Holm, Cross-Route clause
    ev_aud = ml.get("evolution_ledger_audit", {})
    if int(ev_aud.get("pre_cp5_total_lines", -1)) != ec.LEDGER_PRE_CP5_LINES:
        errs.append("MASTER_LEDGER_PRE_CP5_LINES_NE_341")
    if int(ev_aud.get("deleted_or_modified_rows_count", -1)) != 0:
        errs.append("MASTER_LEDGER_DELETED_ROWS_NONZERO")
    if ev_aud.get("pre_cp5_sha256") != ec.LEDGER_PRE_CP5_SHA256:
        errs.append("MASTER_LEDGER_PRE_CP5_SHA_MISMATCH")

    cards = ml.get("cards", [])
    cards_by_id = {c.get("card_id"): c for c in cards if isinstance(c, dict)}
    for cid in MANDATORY_CARD_IDS:
        if cid not in cards_by_id:
            errs.append("MASTER_LEDGER_MISSING_CARD:" + cid)
            continue
        c = cards_by_id[cid]
        for fld in MANDATORY_CARD_FIELDS:
            if fld not in c:
                errs.append("MASTER_LEDGER_MISSING_FIELD:%s.%s" % (cid, fld))
        if c.get("promoted_for_v40_p50") is not False:
            errs.append("SPOOFED_WINNER_PROMOTION:" + cid)
    if int(ml.get("promoted_winner_count", -1)) != 0 or ml.get("all_cards_promoted_false") is not True:
        errs.append("PROMOTED_WINNER_COUNT_NONZERO")
    for cid, exp_disp in MANDATORY_STATUTORY_DISPOSITIONS.items():
        c = cards_by_id.get(cid, {})
        if c.get("disposition_code") != exp_disp or c.get("outer_2020_2023_unblinded") is not False:
            errs.append("STATUTORY_DISPOSITION_MISMATCH:" + cid)

    # Recompute Holm tables
    holms = ml.get("reconciled_holm_families", {})
    for fam_key, exp_m in (("pure_u_m6", 6), ("discovery_union_D_m8", 8), ("action_family_m12", 12)):
        fh = holms.get(fam_key, {})
        if int(fh.get("m", -1)) != exp_m or int(fh.get("n_rejected", -1)) != 0:
            errs.append("HOLM_FAMILY_M_OR_REJECT_MISMATCH:" + fam_key)
        else:
            pmap = {k: float(v["p"]) for k, v in fh.get("slots", {}).items()}
            recomp = ec.holm_stepdown(pmap, alpha=ec.ALPHA_FAMILY)
            if recomp["m"] != exp_m or recomp["n_rejected"] != 0:
                errs.append("HOLM_FAMILY_RECOMPUTE_MISMATCH:" + fam_key)

    # Cross-route preservation clause
    crc = ml.get("cross_route_zero_contamination_preservation_clause", {})
    if crc.get("all_preserved_routes_untouched") is not True or int(crc.get("contamination_count", -1)) != 0:
        errs.append("CROSS_ROUTE_CONTAMINATION_CLAUSE_BREACH")
    for item in crc.get("preserved_routes_and_domains", []):
        if item.get("status") != "UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER" or item.get("outer_unblinded_by_lc5_evo") is not False:
            errs.append("CROSS_ROUTE_ITEM_CONTAMINATED:" + str(item.get("route_or_domain")))

    # 8. Statutory Exclusion Ledger (6 categories) & Quantitative Negative Heritage
    inv = eh.get("statutory_exclusion_invariants", {})
    cats = eh.get("statutory_exclusion_categories", [])
    if len(cats) != 6 or int(inv.get("category_count", -1)) != 6:
        errs.append("EXCLUSION_CATEGORY_COUNT_NE_6")
    if inv.get("zero_fake_zero_equity_filling") is not True:
        errs.append("FAKE_ZERO_EQUITY_FILLING_DETECTED")
    if int(inv.get("outer_evaluated_failed_cards_deleted_count", -1)) != 0:
        errs.append("DELETED_OUTER_FAILED_CARDS_NONZERO")
    qh = eh.get("quantitative_negative_heritage", {})
    for req_h in ("U20", "EV10", "EV11", "EV12", "EV16", "EV14", "X20", "EV21"):
        if req_h not in qh:
            errs.append("MISSING_NEGATIVE_HERITAGE_CARD:" + req_h)
        else:
            try:
                ec.assert_sha256_hex(qh[req_h].get("source_sha256", ""), "heritage:" + req_h)
            except ValueError:
                errs.append("INVALID_HERITAGE_SOURCE_SHA:" + req_h)

    # 9. Dependency DAG (Kahn acyclicity + query_archive lineage/impact)
    dag_nodes = [n["node_id"] for n in dag.get("nodes", [])]
    dag_edges = [(e["from"], e["to"]) for e in dag.get("edges", [])]
    recomp_kahn = ec.kahn_topological_sort(dag_nodes, dag_edges)
    if not recomp_kahn["is_acyclic"] or dag.get("kahn_verification", {}).get("is_acyclic") is not True:
        errs.append("DEPENDENCY_DAG_CYCLE_DETECTED")
    if recomp_kahn["topo_order_count"] != len(dag_nodes):
        errs.append("DEPENDENCY_DAG_TOPO_COUNT_MISMATCH")
    if recomp_kahn["is_acyclic"]:
        lin_ev37 = query_lineage(dag, "EV37")
        imp_e01 = query_impact(dag, "E01")
        if "RO_CONTRACT_BASELINE" not in lin_ev37["upstream_ids"] or "P55" not in imp_e01["impacted_ids"]:
            errs.append("QUERY_ARCHIVE_LINEAGE_OR_IMPACT_BROKEN")

    # 10. Snapshot Registry cross-check against PROTOCOL & INPUT_MANIFEST (ADV-CP4-GEM-02)
    up_deps = proto.get("upstream_work_order_dependencies", {})
    im_by_path = {x["path"]: x for x in im.get("whitelisted_readonly_metadata_files", [])}
    snaps = sr.get("official_sandboxes", [])
    if len(snaps) != len(ec.OFFICIAL_HISTORICAL_SANDBOXES):
        errs.append("SNAPSHOT_REGISTRY_OFFICIAL_COUNT_MISMATCH:%d" % len(snaps))
    for snap in snaps:
        sid = snap.get("snapshot_id", "")
        zinfo = snap.get("review_zip", {})
        minfo = snap.get("artifact_manifest", {})
        for label_k, info in (("zip", zinfo), ("manifest", minfo)):
            try:
                ec.assert_sha256_hex(info.get("sha256", ""), "%s.%s" % (sid, label_k))
            except ValueError:
                errs.append("ADV_CP4_GEM_02_SNAPSHOT_BAD_SHA:%s.%s" % (sid, label_k))
                continue
            p_rel = info.get("path", "")
            im_ref = im_by_path.get(p_rel)
            if not im_ref or im_ref["sha256"] != info["sha256"] or int(im_ref["size_bytes"]) != int(info["size_bytes"]):
                errs.append("SNAPSHOT_VS_INPUT_MANIFEST_HASH_MISMATCH:%s.%s" % (sid, label_k))
            up_ref = up_deps.get(sid, {}).get("review_zip" if label_k == "zip" else "artifact_manifest", {})
            if up_ref.get("sha256") != info["sha256"] or int(up_ref.get("size_bytes", -1)) != int(info["size_bytes"]):
                errs.append("SNAPSHOT_VS_PROTOCOL_HASH_MISMATCH:%s.%s" % (sid, label_k))

    # 11. Ledger appends (433, 434) + Protected BEFORE/AFTER + Budget
    appends = led.get("appends", [])
    if len(appends) != 2 or [int(a["trial_id"]) for a in appends] != [433, 434]:
        errs.append("LEDGER_APPENDS_TRIAL_IDS_MISMATCH")
    if [a.get("kind") for a in appends] != ["EV37_PRE_REGISTERED", "EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW"]:
        errs.append("LEDGER_APPENDS_KINDS_MISMATCH")
    for a in appends:
        if not (a.get("pre_cp3_319_prefix_verified") and a.get("pre_cp4_331_prefix_verified") and a.get("pre_cp5_341_prefix_verified")):
            errs.append("LEDGER_TRIPLE_PREFIX_VERIFICATION_FALSE")
    if appends and int(appends[-1].get("line_number", -1)) != ec.LEDGER_POST_5A_LINES:
        errs.append("LEDGER_POST_5A_LINES_NE_343")

    fb = pb.get("files", {})
    fa = pa.get("files", {})
    mutated = [k for k in set(fb.keys()) | set(fa.keys()) if fb.get(k) != fa.get(k)]
    if mutated or pr.get("non_external_protected_files_identical") is not True:
        errs.append("PROTECTED_FILES_MUTATED:" + ",".join(sorted(mutated)[:5]))
    if int(pa.get("core_v1_frozen_sha256_verified_count", 0)) != 11 or int(pa.get("core_v1_frozen_sha256_total_count", 0)) != 11:
        errs.append("CORE_V1_FROZEN_SHA_NE_11_11")
    if pa.get("evolution_ledger_append_only", {}).get("pre_cp5_341_prefix_sha256_ok") is not True:
        errs.append("PROTECTED_AFTER_PRE_CP5_PREFIX_FAIL")
    if not bud.get("within_all_caps"):
        errs.append("BUDGET_CAP_EXCEEDED")

    # 12. Byte-exact REPORT.md & EV37_SUMMARY.md render check
    try:
        rep_txt, sum_txt = render_all(b)
        if (b / "REPORT.md").read_text(encoding="utf-8") != rep_txt:
            errs.append("REPORT_RENDER_MISMATCH")
        if (b / "EV37_SUMMARY.md").read_text(encoding="utf-8") != sum_txt:
            errs.append("SUMMARY_RENDER_MISMATCH")
        if UNFORMATTED_SPEC_RE.search(rep_txt) or UNFORMATTED_SPEC_RE.search(sum_txt):
            errs.append("ADV_RT_X20_01_UNFORMATTED_OR_DOUBLE_PCT")
    except Exception as exc:
        errs.append("RENDER_FAILED:" + str(exc))

    return {
        "ok": len(errs) == 0,
        "error_count": len(errs),
        "errors": errs,
        "trace_events": tr["total_events"],
        "stage_audit_sum": stage_sum,
        "stage_map": stage_map,
        "blocked_entries_checked": blocked_checked,
        "master_card_count": len(cards),
        "promoted_winner_count": int(ml.get("promoted_winner_count", -1)),
        "dag_is_acyclic": recomp_kahn["is_acyclic"],
        "official_snapshots_verified": len(snaps),
        "ledger_trial_ids": [int(a["trial_id"]) for a in appends],
    }


def _rehash_manifest(b: Path) -> None:
    am_p = b / "ARTIFACT_MANIFEST.json"
    am = _j(am_p)
    for item in am["files"]:
        fp = b / item["path"]
        if fp.is_file():
            item["sha256"] = _sha(fp)
            item["size_bytes"] = fp.stat().st_size
    am_p.write_text(json.dumps(am, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def _edit_json(p: Path, fn: Callable[[Dict[str, Any]], None], rehash_root: Path = None) -> None:
    d = _j(p)
    fn(d)
    p.write_text(json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    if rehash_root is not None:
        _rehash_manifest(rehash_root)


def run_tamper_tests(bundle_dir: Path, tmp_dir: Path) -> Dict[str, Any]:
    src = bundle_dir.resolve()
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    fake_file_uri = "file://" + "/" + "Users" + "/alice_leak/secret.md"
    fake_pv_path = "/private/" + "var/folders/zz/leak"

    cases: List[Tuple[str, Callable[[Path], None]]] = [
        ("T01_manifest_sha_drift", lambda d: (d / "REPORT.md").write_text((d / "REPORT.md").read_text(encoding="utf-8") + " ", encoding="utf-8")),
        ("T02_forbidden_parquet_injected", lambda d: (d / "evidence/rogue.parquet").write_bytes(b"PAR1")),
        ("T03_adv_cp4_gem_01_file_uri_host_leak", lambda d: ((d / "INCIDENT.md").write_text("leak " + fake_file_uri + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T04_adv_cp4_gem_01_private_var_leak", lambda d: ((d / "CHANGELOG.md").write_text("leak " + fake_pv_path + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T05_adv_cp2_gem_02_protocol_missing_blocked_prefix", lambda d: _edit_json(d / "PROTOCOL.json", lambda x: x["blocked_out_of_scope_and_locked_domains"][0].update({"status": "DENIED_NO_PREFIX"}), d)),
        ("T06_adv_cp2_gem_02_ledger_missing_blocked_prefix", lambda d: _edit_json(d / "evidence/full_trial_master_ledger.json", lambda x: x["blocked_promotions_and_unexecuted_cards"][0].update({"status": "STOPPED_NO_PREFIX"}), d)),
        ("T07_deleted_failure_row_ev16", lambda d: _edit_json(d / "evidence/full_trial_master_ledger.json", lambda x: x.update({"cards": [c for c in x["cards"] if c["card_id"] != "EV16"]}), d)),
        ("T08_spoofed_winner_promotion_ev14", lambda d: _edit_json(d / "evidence/full_trial_master_ledger.json", lambda x: [c.update({"promoted_for_v40_p50": True}) for c in x["cards"] if c["card_id"] == "EV14"], d)),
        ("T09_spoofed_promoted_winner_count", lambda d: _edit_json(d / "evidence/full_trial_master_ledger.json", lambda x: x.update({"promoted_winner_count": 1}), d)),
        ("T10_holm_m_u_shrunk_to_5", lambda d: _edit_json(d / "evidence/full_trial_master_ledger.json", lambda x: x["reconciled_holm_families"]["pure_u_m6"].update({"m": 5}), d)),
        ("T11_statutory_disposition_mutated_ev20", lambda d: _edit_json(d / "evidence/full_trial_master_ledger.json", lambda x: [c.update({"disposition_code": "PROMOTED_FAKE"}) for c in x["cards"] if c["card_id"] == "EV20"], d)),
        ("T12_cross_route_w_contaminated", lambda d: _edit_json(d / "evidence/full_trial_master_ledger.json", lambda x: x["cross_route_zero_contamination_preservation_clause"]["preserved_routes_and_domains"][0].update({"status": "CONTAMINATED"}), d)),
        ("T13_fake_zero_equity_filling_spoofed", lambda d: _edit_json(d / "evidence/exclusion_and_negative_heritage.json", lambda x: x["statutory_exclusion_invariants"].update({"zero_fake_zero_equity_filling": False}), d)),
        ("T14_deleted_outer_fail_count_nonzero", lambda d: _edit_json(d / "evidence/exclusion_and_negative_heritage.json", lambda x: x["statutory_exclusion_invariants"].update({"outer_evaluated_failed_cards_deleted_count": 1}), d)),
        ("T15_dag_cycle_injected", lambda d: _edit_json(d / "evidence/dependency_dag.json", lambda x: x["edges"].append({"from": "P55", "to": "RO_CONTRACT_BASELINE"}), d)),
        ("T16_tampered_historical_zip_sha256", lambda d: _edit_json(d / "evidence/snapshot_registry.json", lambda x: x["official_sandboxes"][-1]["review_zip"].update({"sha256": "0" * 64}), d)),
        ("T17_adv_cp4_gem_02_non_64hex_sha", lambda d: _edit_json(d / "evidence/snapshot_registry.json", lambda x: x["official_sandboxes"][0]["artifact_manifest"].update({"sha256": "deadbeef_short"}), d)),
        ("T18_spoofed_locked_domain_oot2025_open", lambda d: ((d / "evidence/file_access_trace.jsonl").write_text((d / "evidence/file_access_trace.jsonl").read_text(encoding="utf-8") + json.dumps({"allowed": True, "bucket": "e01_readonly_metadata", "event": "open", "target": "market-data/oot_2025/x.json"}) + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T19_spoofed_parquet_open_in_trace", lambda d: ((d / "evidence/file_access_trace.jsonl").write_text((d / "evidence/file_access_trace.jsonl").read_text(encoding="utf-8") + json.dumps({"allowed": True, "bucket": "whitelisted_d10_parquet", "event": "open", "target": "work/evo_ev01_01c_d10_v1/d_only_local/clock_edges.parquet"}) + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T20_trace_drop_lines_stage_sum_mismatch", lambda d: ((d / "evidence/file_access_trace.jsonl").write_text("\n".join((d / "evidence/file_access_trace.jsonl").read_text(encoding="utf-8").splitlines()[:-2]) + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T21_exposure_parquet_opens_nonzero", lambda d: _edit_json(d / "EXPOSURE.json", lambda x: x.update({"real_market_parquet_opens": 1}), d)),
        ("T22_fold_proof_outer_unblinded_true", lambda d: _edit_json(d / "FOLD_PROOF.json", lambda x: x.update({"outer_2020_2023_unblinded": True}), d)),
        ("T23_ledger_append_trial_id_corrupt", lambda d: _edit_json(d / "evidence/ledger_appends.json", lambda x: x["appends"][0].update({"trial_id": 999}), d)),
        ("T24_protected_core_v1_count_corrupt", lambda d: _edit_json(d / "PROTECTED_AFTER.json", lambda x: x.update({"core_v1_frozen_sha256_verified_count": 10}), d)),
    ]

    results: List[Dict[str, Any]] = []
    caught = 0
    for cid, mutate in cases:
        work_copy = tmp_dir / cid
        shutil.copytree(src, work_copy, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        mutate(work_copy)
        vr = verify_bundle(work_copy)
        is_caught = not vr["ok"]
        if is_caught:
            caught += 1
        results.append({"case_id": cid, "caught": is_caught, "first_error": (vr["errors"][0] if vr["errors"] else None)})
        shutil.rmtree(work_copy)

    return {
        "total_cases": len(cases),
        "caught_cases": caught,
        "all_caught": caught == len(cases),
        "results": results,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", default=".")
    p_tam = sub.add_parser("tamper-test")
    p_tam.add_argument("--bundle-dir", default=".")
    p_tam.add_argument("--tmp-dir", default="/tmp/ev37_tamper_replay")
    a = ap.parse_args()

    if a.cmd == "verify":
        res = verify_bundle(Path(a.bundle_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
        if not res["ok"]:
            sys.exit(1)
    else:
        res = run_tamper_tests(Path(a.bundle_dir), Path(a.tmp_dir))
        print(json.dumps(res, indent=2, sort_keys=True))
        if not res["all_caught"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
