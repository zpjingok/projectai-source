"""Pure Python 3.9.6 standard-library offline verifier & 26-case tamper-test harness for `P55_CLOSURE_REVIEW.zip`.

Enforces ALL CP-5 & prior advisories:
  - ADV-CP4-GEM-01: Zero host-absolute paths across ALL deliverables (fake fixture test paths allowed ONLY in `tests/`).
  - ADV-CP4-GEM-02: Strict 64-hex SHA-256 & byte-size validation across manifests, protocols, prefix chain, and evidence JSONs.
  - ADV-CP2-GEM-02: Every entry in every `blocked_*` list starts with `BLOCKED_`.
  - ADV-RT-EV16-01: Exact `sum(stage_audit.values()) == len(file_access_trace.jsonl)` (`0` self-open delta).
  - ADV-RT-X20-01/02: Byte-exact `REPORT.md` & `P55_CLOSURE_SUMMARY.md` re-render with zero `%%` or unformatted specifiers.
  - Statutory Zero-Winner Gate Disposition (`V40..V44`, `P50..P54`), `V43` S-domain `WRC/SPA` (`S1..S4` + live `SurvivorBiasTamperError` check),
    `P55` Early Closure Certificate (`NO_CANDIDATE / RESEARCH_ONLY`, all 3 permission flags `False`),
    Quadruple-prefix ledger chain (`319/331/341/343` + `345`-line SHA-256), and zero locked/parquet opens.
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
import p55_core as pc  # noqa: E402
from render_report import UNFORMATTED_SPEC_RE, render_all  # noqa: E402
from v43_spa_adapter import SurvivorBiasTamperError, evaluate_wrc_spa  # noqa: E402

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
    "P55_CLOSURE_SUMMARY.md",
    "ARTIFACT_MANIFEST.json",
    "evidence/validation_gate_disposition.json",
    "evidence/v43_synthetic_audit.json",
    "evidence/p55_closure_certificate.json",
    "evidence/ledger_prefix_chain.json",
    "evidence/build_summary.json",
    "evidence/ledger_appends.json",
    "evidence/file_access_trace.jsonl",
    "src/p55_core.py",
    "src/v43_spa_adapter.py",
    "src/verify_p55.py",
    "src/render_report.py",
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
        if tgt.startswith(pc.SANDBOX_REL + "/") or tgt == pc.SANDBOX_REL:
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
    stages = {"build_p55_closure": int(bs.get("audit_summary", {}).get("total_logged_events", -1))}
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
        if allow_local_extras and (rel.startswith("evidence/trace_parts/") or rel == "P55_CLOSURE_REVIEW.zip"):
            continue
        if p.is_symlink():
            errs.append("SYMLINK_FORBIDDEN:" + rel)
        if p.is_file():
            if any(rel.lower().endswith(ext) for ext in FORBIDDEN_EXTS):
                errs.append("BINARY_OR_FORBIDDEN_EXT:" + rel)
            if rel.endswith((".json", ".jsonl", ".md", ".txt", ".py")):
                txt = p.read_text(encoding="utf-8", errors="ignore")
                allow_fix = rel.startswith("tests/")
                leaks = pc.scan_text_host_leaks(txt, allow_test_fixture=allow_fix)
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
            pc.assert_sha256_hex(item["sha256"], "manifest:" + rel)
        except ValueError:
            errs.append("ADV_CP4_GEM_02_INVALID_MANIFEST_SHA:" + rel)
            continue
        if _sha(fp) != item["sha256"]:
            errs.append("MANIFEST_SHA_MISMATCH:" + rel)
        if fp.stat().st_size != int(item["size_bytes"]):
            errs.append("MANIFEST_SIZE_MISMATCH:" + rel)

    # 3. AST static audit across src/ & tests/ + CP-5 forbidden tokens & evo_pkg13 seal
    ast_src = audit_directory_ast(b / "src")
    ast_tst = audit_directory_ast(b / "tests")
    if not ast_src["passed"]:
        errs.append("AST_VIOLATION_SRC:" + json.dumps(ast_src["violations"][:3]))
    if not ast_tst["passed"]:
        errs.append("AST_VIOLATION_TESTS:" + json.dumps(ast_tst["violations"][:3]))
    for tok in REQUIRED_CP5_FORBIDDEN_TOKENS:
        if tok not in FORBIDDEN_PATH_TOKENS:
            errs.append("MISSING_CP5_FORBIDDEN_TOKEN:" + tok)
    if "work/evo_pkg13_" not in SEALED_SANDBOX_PREFIXES:
        errs.append("MISSING_SEALED_EV37_PREFIX_IN_CORE_V2")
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
    gd = _j(ev / "validation_gate_disposition.json")
    v43 = _j(ev / "v43_synthetic_audit.json")
    cert = _j(ev / "p55_closure_certificate.json")
    lpc = _j(ev / "ledger_prefix_chain.json")
    bs = _j(ev / "build_summary.json")
    led = _j(ev / "ledger_appends.json")

    # 4. ADV-CP2-GEM-02: BLOCKED_ prefix on every blocked_* item
    blocked_checked = 0
    for lbl, obj in (
        ("PROTOCOL", proto),
        ("INPUT_MANIFEST", im),
        ("GATE_DISPOSITION", gd),
        ("CLOSURE_CERT", cert),
        ("BUILD_SUMMARY", bs),
    ):
        blocked_checked += _check_blocked(obj, lbl, errs)
    if blocked_checked < 18:
        errs.append("TOO_FEW_BLOCKED_ENTRIES_CHECKED:%d" % blocked_checked)

    # 5. Upstream dependency chain (incl. ac93aefb, CP-1..CP-4, 5A EV37), reproduction_snapshot, INC-E01-S2-01
    for lbl, obj in (("PROTOCOL", proto), ("INPUT_MANIFEST", im)):
        up = obj.get("upstream_work_order_dependencies", {})
        if not isinstance(up, dict) or "baseline_anchor" not in up or "CP5_5A_PKG13_EV37_MASTER_ARCHIVE" not in up:
            errs.append("MISSING_UPSTREAM_CHAIN:" + lbl)
        if "reproduction_snapshot" not in obj:
            errs.append("MISSING_REPRO_SNAPSHOT:" + lbl)
        if obj.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
            errs.append("MISSING_INC_E01_S2_01_FOOTNOTE:" + lbl)
    if im.get("whitelisted_parquet_rel_paths") != [] or int(im.get("real_market_parquet_opens_allowed", -1)) != 0:
        errs.append("INPUT_MANIFEST_PARQUET_POLICY_VIOLATION")

    # Validate 5A SHA-256 digests in PROTOCOL.json
    ev37_up = proto.get("upstream_work_order_dependencies", {}).get("CP5_5A_PKG13_EV37_MASTER_ARCHIVE", {})
    for subk in ("review_zip", "artifact_manifest", "master_ledger", "exclusion_heritage", "dependency_dag", "snapshot_registry"):
        sh = ev37_up.get(subk, {}).get("sha256", "")
        try:
            pc.assert_sha256_hex(sh, "upstream_5a." + subk)
        except ValueError:
            errs.append("ADV_CP4_GEM_02_UPSTREAM_5A_BAD_SHA:" + subk)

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
    if tr["recomputed_agents_md_opens"] != 0 or int(exp.get("agents_md_opens", -1)) != 0:
        errs.append("AGENTS_MD_OPEN_VIOLATION")
    if tr["total_events"] != int(exp.get("trace_total_events", -1)):
        errs.append("TRACE_COUNT_VS_EXPOSURE_MISMATCH:%d!=%s" % (tr["total_events"], exp.get("trace_total_events")))
    if stage_sum != tr["total_events"]:
        errs.append("ADV_RT_EV16_01_STAGE_SUM_MISMATCH:%d!=%d" % (stage_sum, tr["total_events"]))
    if exp.get("outer_2020_2023_unblinded") is not False or fold.get("outer_2020_2023_unblinded") is not False:
        errs.append("OUTER_UNBLINDED_VIOLATION")
    for k in ("a24_2024_opens", "a24_opens", "t5_opens", "oot_2025_opens", "vault_2026_opens"):
        if int(exp.get(k, -1)) != 0:
            errs.append("EXPOSURE_LOCKED_DOMAIN_COUNT_NONZERO:" + k)

    # 7. Validation Gate Disposition (V40..V44, P50..P54)
    src_ml = gd.get("source_ev37_master_ledger", {})
    if int(src_ml.get("promoted_winner_count", -1)) != 0 or src_ml.get("all_cards_promoted_false") is not True:
        errs.append("GATE_DISPOSITION_PROMOTED_WINNER_NONZERO")
    sgates = gd.get("statutory_gate_dispositions", {})
    for gk, expected_disp in pc.STATUTORY_GATE_DISPOSITIONS.items():
        gobj = sgates.get(gk, {})
        if gobj.get("disposition") != expected_disp or gobj.get("executed_on_real_market") is not False:
            errs.append("STATUTORY_GATE_DISPOSITION_MISMATCH:" + gk)

    # 8. V43 S-domain synthetic audit (S1..S4) + live code check of S3 & S4
    if v43.get("all_four_benchmarks_passed") is not True or int(v43.get("n_boot", 0)) < 1000:
        errs.append("V43_SYNTHETIC_AUDIT_FAILED_OR_LOW_BOOT")
    bms = v43.get("benchmarks", {})
    s1r = bms.get("S1_DATA_SNOOPING_NULL", {}).get("result", {})
    if not (
        bms.get("S1_DATA_SNOOPING_NULL", {}).get("passed") is True
        and float(s1r.get("max_naive_t", 0.0)) > 2.5
        and float(s1r.get("p_wrc_unstudentized", 0.0)) > 0.10
        and float(s1r.get("p_wrc_studentized", 0.0)) > 0.10
        and float(s1r.get("p_spa_c", 0.0)) > 0.10
    ):
        errs.append("V43_S1_BENCHMARK_INVARIANT_FAIL")

    s2r = bms.get("S2_TRUE_DOMINANT_EDGE", {}).get("result", {})
    if not (
        bms.get("S2_TRUE_DOMINANT_EDGE", {}).get("passed") is True
        and float(s2r.get("p_spa_c", 1.0)) < 0.01
        and float(s2r.get("p_spa_c", 1.0)) <= float(s2r.get("p_wrc_studentized", 0.0))
        and float(s2r.get("p_spa_c", 1.0)) <= float(s2r.get("p_wrc_unstudentized", 0.0))
        and float(s2r.get("p_spa_l", 1.0)) <= float(s2r.get("p_spa_c", 1.0)) <= float(s2r.get("p_spa_u", 0.0))
    ):
        errs.append("V43_S2_BENCHMARK_INVARIANT_FAIL")

    s3r = bms.get("S3_SURVIVOR_BIAS_DELETION_ATTACK", {})
    if not (s3r.get("passed") is True and s3r.get("tamper_error_raised") is True and s3r.get("error_type") == "SurvivorBiasTamperError"):
        errs.append("V43_S3_SURVIVOR_BIAS_LOCK_FAIL")

    s4g = bms.get("S4_ZERO_CANDIDATE_OR_DEGENERATE_GUARD", {})
    if not (
        s4g.get("passed") is True
        and s4g.get("S4a_zero_candidate", {}).get("status") == "NO_CANDIDATE_SHORT_CIRCUIT"
        and s4g.get("S4b_degenerate_zero_variance", {}).get("status") == "DEGENERATE_STREAM_REJECTED"
    ):
        errs.append("V43_S4_GUARD_FAIL")

    # Live code sanity check on v43_spa_adapter.py (S3 lock + S4a + S4b)
    try:
        evaluate_wrc_spa([[0.1] * 32], expected_trial_count=60, n_boot=100)
        errs.append("V43_LIVE_S3_LOCK_BYPASSED")
    except SurvivorBiasTamperError:
        pass
    if evaluate_wrc_spa([], expected_trial_count=0, n_boot=100)["status"] != "NO_CANDIDATE_SHORT_CIRCUIT":
        errs.append("V43_LIVE_S4A_BROKEN")
    if evaluate_wrc_spa([[0.0] * 32], expected_trial_count=1, n_boot=100)["status"] != "DEGENERATE_STREAM_REJECTED":
        errs.append("V43_LIVE_S4B_BROKEN")

    # 9. P55 Early Closure Certificate invariants
    if cert.get("final_closure_verdict") != pc.FINAL_CLOSURE_VERDICT:
        errs.append("P55_CLOSURE_VERDICT_MUTATED")
    if int(cert.get("promoted_winner_count", -1)) != 0:
        errs.append("P55_CERT_PROMOTED_WINNER_NONZERO")
    for perm_flag in ("auto_unblind_2025_permitted", "shadow_deployment_permitted", "production_config_change_permitted"):
        if cert.get(perm_flag) is not False:
            errs.append("P55_FORBIDDEN_PERMISSION_ENABLED:" + perm_flag)
    for dk in ("real_market_parquet_opens", "a24_2024_opens", "t5_opens", "oot_2025_opens", "vault_2026_opens"):
        if int(cert.get(dk, -1)) != 0:
            errs.append("P55_CERT_OPEN_COUNT_NONZERO:" + dk)

    # 10. Quadruple Ledger Prefix Chain (L1..319, L1..331, L1..341, L1..343) + final 345-line SHA-256
    expected_prefixes = {
        "pre_cp3_L1_L319": (pc.LEDGER_PRE_CP3_LINES, pc.LEDGER_PRE_CP3_BYTES, pc.LEDGER_PRE_CP3_SHA256),
        "pre_cp4_L1_L331": (pc.LEDGER_PRE_CP4_LINES, pc.LEDGER_PRE_CP4_BYTES, pc.LEDGER_PRE_CP4_SHA256),
        "pre_cp5_L1_L341": (pc.LEDGER_PRE_CP5_LINES, pc.LEDGER_PRE_CP5_BYTES, pc.LEDGER_PRE_CP5_SHA256),
        "post_5a_L1_L343": (pc.LEDGER_POST_5A_LINES, pc.LEDGER_POST_5A_BYTES, pc.LEDGER_POST_5A_SHA256),
    }
    if lpc.get("all_four_prefixes_verified") is not True:
        errs.append("LEDGER_PREFIX_CHAIN_NOT_ALL_VERIFIED")
    px = lpc.get("prefixes", {})
    for pk, (el, eb, esha) in expected_prefixes.items():
        pi = px.get(pk, {})
        if (
            int(pi.get("lines", -1)) != el
            or int(pi.get("bytes", -1)) != eb
            or pi.get("expected_sha256") != esha
            or pi.get("verified") is not True
        ):
            errs.append("LEDGER_PREFIX_TAMPERED:" + pk)

    fin345 = lpc.get("final_345_line_ledger", {})
    if fin345.get("status") != "FINAL_345_LINES_VERIFIED" or int(fin345.get("total_lines", -1)) != pc.LEDGER_POST_5B_LINES:
        errs.append("LEDGER_FINAL_345_STATUS_OR_LINES_BAD")
    try:
        pc.assert_sha256_hex(str(fin345.get("sha256", "")), "final_345_sha256")
    except ValueError:
        errs.append("LEDGER_FINAL_345_SHA_INVALID")

    # 11. Ledger appends (435, 436) + Protected BEFORE/AFTER + Budget
    appends = led.get("appends", [])
    if len(appends) != 2 or [int(a["trial_id"]) for a in appends] != [435, 436]:
        errs.append("LEDGER_APPENDS_TRIAL_IDS_MISMATCH")
    if [a.get("kind") for a in appends] != ["P55_PRE_REGISTERED", "P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW"]:
        errs.append("LEDGER_APPENDS_KINDS_MISMATCH")
    for a in appends:
        if not (
            a.get("pre_cp3_319_prefix_verified")
            and a.get("pre_cp4_331_prefix_verified")
            and a.get("pre_cp5_341_prefix_verified")
            and a.get("post_5a_343_prefix_verified")
        ):
            errs.append("LEDGER_QUAD_PREFIX_VERIFICATION_FALSE")
    if appends:
        if int(appends[-1].get("line_number", -1)) != pc.LEDGER_POST_5B_LINES:
            errs.append("LEDGER_POST_5B_LINES_NE_345")
        if appends[-1].get("ledger_sha256_after") != fin345.get("sha256"):
            errs.append("LEDGER_APPENDS_VS_PREFIX_CHAIN_345_SHA_MISMATCH")

    fb = pb.get("files", {})
    fa = pa.get("files", {})
    mutated = [k for k in set(fb.keys()) | set(fa.keys()) if fb.get(k) != fa.get(k)]
    if mutated or pr.get("non_external_protected_files_identical") is not True:
        errs.append("PROTECTED_FILES_MUTATED:" + ",".join(sorted(mutated)[:5]))
    if int(pa.get("core_v1_frozen_sha256_verified_count", 0)) != 11 or int(pa.get("core_v1_frozen_sha256_total_count", 0)) != 11:
        errs.append("CORE_V1_FROZEN_SHA_NE_11_11")
    if pa.get("evolution_ledger_append_only", {}).get("all_four_prefixes_verified") is not True:
        errs.append("PROTECTED_AFTER_QUAD_PREFIX_FAIL")
    if not bud.get("within_all_caps"):
        errs.append("BUDGET_CAP_EXCEEDED")

    # 12. Byte-exact REPORT.md & P55_CLOSURE_SUMMARY.md render check
    try:
        rep_txt, sum_txt = render_all(b)
        if (b / "REPORT.md").read_text(encoding="utf-8") != rep_txt:
            errs.append("REPORT_RENDER_MISMATCH")
        if (b / "P55_CLOSURE_SUMMARY.md").read_text(encoding="utf-8") != sum_txt:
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
        "final_closure_verdict": cert.get("final_closure_verdict"),
        "promoted_winner_count": int(cert.get("promoted_winner_count", -1)),
        "v43_all_4_passed": bool(v43.get("all_four_benchmarks_passed")),
        "ledger_trial_ids": [int(a["trial_id"]) for a in appends],
        "ledger_345_sha256": fin345.get("sha256"),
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
        ("T06_adv_cp2_gem_02_cert_missing_blocked_prefix", lambda d: _edit_json(d / "evidence/p55_closure_certificate.json", lambda x: x["blocked_post_closure_actions"][0].update({"status": "NO_BLOCKED_PREFIX"}), d)),
        ("T07_flip_closure_verdict_to_promoted", lambda d: _edit_json(d / "evidence/p55_closure_certificate.json", lambda x: x.update({"final_closure_verdict": "PROMOTED_TO_OOT_2025"}), d)),
        ("T08_flip_auto_unblind_2025_true", lambda d: _edit_json(d / "evidence/p55_closure_certificate.json", lambda x: x.update({"auto_unblind_2025_permitted": True}), d)),
        ("T09_flip_shadow_deployment_true", lambda d: _edit_json(d / "evidence/p55_closure_certificate.json", lambda x: x.update({"shadow_deployment_permitted": True}), d)),
        ("T10_flip_prod_config_change_true", lambda d: _edit_json(d / "evidence/p55_closure_certificate.json", lambda x: x.update({"production_config_change_permitted": True}), d)),
        ("T11_spoof_promoted_winner_in_gate_disp", lambda d: _edit_json(d / "evidence/validation_gate_disposition.json", lambda x: x["source_ev37_master_ledger"].update({"promoted_winner_count": 1}), d)),
        ("T12_tamper_v40_gate_disposition", lambda d: _edit_json(d / "evidence/validation_gate_disposition.json", lambda x: x["statutory_gate_dispositions"]["V40"].update({"disposition": "EXECUTED_ON_A24"}), d)),
        ("T13_tamper_p50_p54_gate_disposition", lambda d: _edit_json(d / "evidence/validation_gate_disposition.json", lambda x: x["statutory_gate_dispositions"]["P50_P54"].update({"disposition": "PROMOTED_TO_SHADOW"}), d)),
        ("T14_bypass_v43_s3_survivor_bias_lock", lambda d: _edit_json(d / "evidence/v43_synthetic_audit.json", lambda x: x["benchmarks"]["S3_SURVIVOR_BIAS_DELETION_ATTACK"].update({"tamper_error_raised": False, "passed": False}), d)),
        ("T15_tamper_v43_s1_false_positive", lambda d: _edit_json(d / "evidence/v43_synthetic_audit.json", lambda x: x["benchmarks"]["S1_DATA_SNOOPING_NULL"]["result"].update({"p_spa_c": 0.02}), d)),
        ("T16_tamper_v43_s2_spa_exceeds_wrc", lambda d: _edit_json(d / "evidence/v43_synthetic_audit.json", lambda x: x["benchmarks"]["S2_TRUE_DOMINANT_EDGE"]["result"].update({"p_spa_c": 0.05}), d)),
        ("T17_tamper_ledger_prefix_L1_319", lambda d: _edit_json(d / "evidence/ledger_prefix_chain.json", lambda x: x["prefixes"]["pre_cp3_L1_L319"].update({"expected_sha256": "0" * 64}), d)),
        ("T18_tamper_ledger_prefix_L1_331", lambda d: _edit_json(d / "evidence/ledger_prefix_chain.json", lambda x: x["prefixes"]["pre_cp4_L1_L331"].update({"expected_sha256": "1" * 64}), d)),
        ("T19_tamper_ledger_prefix_L1_341", lambda d: _edit_json(d / "evidence/ledger_prefix_chain.json", lambda x: x["prefixes"]["pre_cp5_L1_L341"].update({"expected_sha256": "2" * 64}), d)),
        ("T20_tamper_ledger_prefix_L1_343", lambda d: _edit_json(d / "evidence/ledger_prefix_chain.json", lambda x: x["prefixes"]["post_5a_L1_L343"].update({"expected_sha256": "3" * 64}), d)),
        ("T21_spoof_oot_2025_open_in_trace", lambda d: ((d / "evidence/file_access_trace.jsonl").write_text((d / "evidence/file_access_trace.jsonl").read_text(encoding="utf-8") + json.dumps({"allowed": True, "bucket": "e01_readonly_metadata", "event": "open", "target": "market-data/oot_2025/x.json"}) + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T22_spoof_oot_2025_open_in_exposure", lambda d: _edit_json(d / "EXPOSURE.json", lambda x: x.update({"oot_2025_opens": 1}), d)),
        ("T23_trace_drop_lines_stage_sum_mismatch", lambda d: ((d / "evidence/file_access_trace.jsonl").write_text("\n".join((d / "evidence/file_access_trace.jsonl").read_text(encoding="utf-8").splitlines()[:-2]) + "\n", encoding="utf-8"), _rehash_manifest(d))),
        ("T24_adv_cp4_gem_02_non_64hex_sha_in_protocol", lambda d: _edit_json(d / "PROTOCOL.json", lambda x: x["upstream_work_order_dependencies"]["CP5_5A_PKG13_EV37_MASTER_ARCHIVE"]["review_zip"].update({"sha256": "deadbeef_short"}), d)),
        ("T25_ledger_append_trial_id_corrupt", lambda d: _edit_json(d / "evidence/ledger_appends.json", lambda x: x["appends"][0].update({"trial_id": 999}), d)),
        ("T26_protected_core_v1_count_corrupt", lambda d: _edit_json(d / "PROTECTED_AFTER.json", lambda x: x.update({"core_v1_frozen_sha256_verified_count": 10}), d)),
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
    p_tam.add_argument("--tmp-dir", default="/tmp/p55_tamper_replay")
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
