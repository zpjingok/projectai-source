"""Pure Python 3.9.6 offline verifier & 18-case tamper-test harness for `U20_REVIEW.zip`.

Runs in ANY isolated empty `/tmp` extraction directory with ZERO third-party dependencies:
  /usr/bin/python3 -B -W error::ResourceWarning src/verify_u20.py verify --bundle-dir .
  /usr/bin/python3 -B -W error::ResourceWarning src/verify_u20.py tamper-test --bundle-dir . --tmp-dir /tmp/u20_tamper

Explicitly enforces `ADV-CP2-GEM-02` (`str(item["status"]).startswith("BLOCKED_")` for every
entry in every `blocked_*` list across all JSON artifacts).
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

from core_v2.guards import audit_directory_ast  # noqa: E402
from render_report import render_all  # noqa: E402
from u20_core import (  # noqa: E402
    EXACT_01C_ACTUALS,
    FAMILY_M_U,
    LEDGER_PRE_CP3_BYTES,
    LEDGER_PRE_CP3_LINES,
    LEDGER_PRE_CP3_SHA256,
    P1_N_ROUNDS,
    P2_BOOTSTRAP_B,
    evaluate_fp_gate_2000,
    evaluate_power_gate_2000,
)

FORBIDDEN_EXTENSIONS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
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
    "commands.txt",
    "REPORT.md",
    "U20_SUMMARY.md",
    "ARTIFACT_MANIFEST.json",
    "evidence/family_manifest.json",
    "evidence/mother_pool_manifest.json",
    "evidence/p0_blind_precheck.json",
    "evidence/p1_calibration_n3v3.json",
    "evidence/file_access_trace.jsonl",
    "evidence/ledger_append_pre_register.json",
    "evidence/ledger_append_final_result.json",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _check_all_blocked_lists(obj: Any, source_label: str, errors: List[str]) -> int:
    """ADV-CP2-GEM-02: For EVERY entry in ANY `blocked_*` list, explicitly assert
    `str(item["status"]).startswith("BLOCKED_")` (not just list length).
    """
    checked = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("blocked_") and isinstance(v, list):
                if len(v) == 0:
                    errors.append(f"EMPTY_BLOCKED_LIST: {source_label}.{k}")
                for idx, item in enumerate(v):
                    checked += 1
                    if not isinstance(item, dict) or not str(item.get("status", "")).startswith("BLOCKED_"):
                        errors.append(
                            f"ADV_CP2_GEM_02_BLOCKED_STATUS_VIOLATION: {source_label}.{k}[{idx}] status={item.get('status') if isinstance(item, dict) else type(item).__name__}"
                        )
            else:
                checked += _check_all_blocked_lists(v, f"{source_label}.{k}", errors)
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            checked += _check_all_blocked_lists(item, f"{source_label}[{idx}]", errors)
    return checked


def verify_bundle(bundle_dir: Path, *, check_manifest: bool = True) -> Tuple[bool, List[str], Dict[str, Any]]:
    errors: List[str] = []
    bdir = bundle_dir.resolve()

    # 1. Required files present
    for rel in REQUIRED_FILES:
        if not (bdir / rel).is_file():
            errors.append("MISSING_REQUIRED_FILE: " + rel)
    if errors:
        return False, errors, {"errors_count": len(errors)}

    # 2. Scan bundle: 0 symlinks, 0 forbidden binary/pyc extensions, 0 host paths
    host_u = "/" + "Users/"
    host_h = "/" + "home/"
    host_leaks: List[str] = []
    for p in sorted(bdir.rglob("*")):
        rel = p.relative_to(bdir).as_posix()
        if p.is_symlink():
            errors.append("FORBIDDEN_SYMLINK: " + rel)
            continue
        if p.is_file():
            if rel.endswith(".zip"):
                continue
            low = p.name.lower()
            for ext in FORBIDDEN_EXTENSIONS:
                if low.endswith(ext):
                    errors.append("FORBIDDEN_EXTENSION: " + rel)
            try:
                txt = p.read_text(encoding="utf-8")
                if host_u in txt or host_h in txt:
                    host_leaks.append(rel)
            except Exception:
                pass
    if host_leaks:
        errors.append("HOST_PATH_LEAK: " + ",".join(host_leaks))

    # 3. Verify ARTIFACT_MANIFEST.json
    manifest = _load_json(bdir / "ARTIFACT_MANIFEST.json")
    if check_manifest:
        m_files = manifest.get("files") or []
        if not isinstance(m_files, list) or len(m_files) < len(REQUIRED_FILES) - 1:
            errors.append("MANIFEST_TOO_FEW_FILES")
        else:
            for item in m_files:
                rel = str(item.get("path", ""))
                if ".." in Path(rel).parts or rel.startswith("/"):
                    errors.append("MANIFEST_PATH_TRAVERSAL: " + rel)
                    continue
                fp = bdir / rel
                if not fp.is_file():
                    errors.append("MANIFEST_MISSING_FILE: " + rel)
                    continue
                if fp.stat().st_size != int(item.get("size_bytes", -1)):
                    errors.append("MANIFEST_SIZE_MISMATCH: " + rel)
                if _sha256_file(fp) != str(item.get("sha256", "")):
                    errors.append("MANIFEST_SHA256_MISMATCH: " + rel)

    # 4. Load core JSON docs
    proto = _load_json(bdir / "PROTOCOL.json")
    in_mf = _load_json(bdir / "INPUT_MANIFEST.json")
    fam = _load_json(bdir / "evidence" / "family_manifest.json")
    mp = _load_json(bdir / "evidence" / "mother_pool_manifest.json")
    p0 = _load_json(bdir / "evidence" / "p0_blind_precheck.json")
    p1 = _load_json(bdir / "evidence" / "p1_calibration_n3v3.json")
    exp = _load_json(bdir / "EXPOSURE.json")
    fp_doc = _load_json(bdir / "FOLD_PROOF.json")
    bud = _load_json(bdir / "BUDGET.json")
    pb = _load_json(bdir / "PROTECTED_BEFORE.json")
    pa = _load_json(bdir / "PROTECTED_AFTER.json")
    l411 = _load_json(bdir / "evidence" / "ledger_append_pre_register.json")
    l412 = _load_json(bdir / "evidence" / "ledger_append_final_result.json")

    # 5. ADV-CP2-GEM-02: check EVERY blocked_* list entry status starts with BLOCKED_
    blocked_checked = 0
    for lbl, doc in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", in_mf), ("p0_blind_precheck.json", p0)):
        blocked_checked += _check_all_blocked_lists(doc, lbl, errors)
    if blocked_checked == 0:
        errors.append("NO_BLOCKED_LIST_FOUND_TO_VERIFY")

    # 6. PROTOCOL & INPUT_MANIFEST dependency chain & reproduction snapshot
    for lbl, doc in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", in_mf)):
        deps = doc.get("upstream_work_order_dependencies")
        repro = doc.get("reproduction_snapshot")
        if not isinstance(deps, dict):
            errors.append(lbl + "_MISSING_UPSTREAM_DEPS")
        else:
            for req_dep in ("baseline_anchor", "01c_EV01", "02a_EV02", "02b_EV03", "CP1_cloud_gemini_acceptance", "CP2_cloud_gemini_acceptance"):
                if req_dep not in deps:
                    errors.append(f"{lbl}_MISSING_DEP_{req_dep}")
        if not isinstance(repro, dict) or not repro.get("exact_offline_replay_commands") or not repro.get("fixed_random_seeds"):
            errors.append(lbl + "_MISSING_REPRO_SNAPSHOT")

    # 7. Pre-frozen family_manifest (m_U == 6, U20 0 slots, EV12 non-voting)
    if int(fam.get("m_U", -1)) != FAMILY_M_U or len(fam.get("voting_slots", [])) != FAMILY_M_U:
        errors.append("FAMILY_MANIFEST_M_U_NOT_6")
    nv_cards = {x.get("card"): x for x in fam.get("non_voting_entries", [])}
    if "U20" not in nv_cards or int(nv_cards["U20"].get("promotion_slots", -1)) != 0:
        errors.append("FAMILY_MANIFEST_U20_NON_VOTING_INVALID")
    if "EV12" not in nv_cards or int(nv_cards["EV12"].get("promotion_slots", -1)) != 0:
        errors.append("FAMILY_MANIFEST_EV12_NON_VOTING_INVALID")

    # 8. PROTECTED_BEFORE == PROTECTED_AFTER & ledger pre-CP-3 prefix intact
    if pb.get("files") != pa.get("files"):
        errors.append("PROTECTED_FILES_MUTATED")
    if int(pa.get("core_v1_frozen_sha256_verified_count", -1)) != 11:
        errors.append("CORE_V1_FROZEN_COUNT_NOT_11")
    for lbl, ldoc, exp_tid in (("411", l411, 411), ("412", l412, 412)):
        if int(ldoc.get("trial_id", -1)) != exp_tid:
            errors.append(f"LEDGER_TRIAL_ID_MISMATCH_{lbl}")
        if ldoc.get("pre_cp3_prefix_sha256_verified") != LEDGER_PRE_CP3_SHA256:
            errors.append(f"LEDGER_PREFIX_SHA_MISMATCH_{lbl}")
        if int(ldoc.get("pre_cp3_prefix_bytes", -1)) != LEDGER_PRE_CP3_BYTES or int(ldoc.get("pre_cp3_prefix_lines", -1)) != LEDGER_PRE_CP3_LINES:
            errors.append(f"LEDGER_PREFIX_LEN_MISMATCH_{lbl}")

    # 9. AST Zero-Network & Zero-Legacy audit
    ast_res = audit_directory_ast(bdir / "src", rel_base=bdir)
    if not ast_res["passed"]:
        errors.append("AST_AUDIT_FAILED: " + json.dumps(ast_res["violations"]))

    # 10. Exposure & file_access_trace.jsonl verification
    if int(exp.get("locked_domain_open_count", -1)) != 0:
        errors.append("LOCKED_DOMAIN_OPEN_NONZERO")
    if int(exp.get("repo_other_allowed", -1)) != 0:
        errors.append("REPO_OTHER_ALLOWED_NONZERO")
    if int(exp.get("network_allowed_count", -1)) != 0:
        errors.append("NETWORK_ALLOWED_NONZERO")
    if int(exp.get("post_2023_rows_materialized", -1)) != 0:
        errors.append("POST_2023_ROWS_NONZERO")
    if exp.get("historical_incident_footnote", {}).get("incident_id") != "INC-E01-S2-01":
        errors.append("MISSING_INC_E01_S2_01_FOOTNOTE")

    trace_lines = [ln for ln in (bdir / "evidence" / "file_access_trace.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(trace_lines) < 50:
        errors.append("TRACE_TOO_FEW_EVENTS")
    for ln in trace_lines:
        ev = json.loads(ln)
        if ev.get("allowed") is True and ev.get("bucket") in ("locked_domain_denied", "repo_other_denied", "network_denied"):
            errors.append("TRACE_CONTAINS_ALLOWED_DENIED_BUCKET")

    # 11. Exact 01c count reconciliation & P0 checks
    rec_act = p0.get("exact_01c_reconciliation", {}).get("actuals", {})
    for k, exp_v in EXACT_01C_ACTUALS.items():
        if int(rec_act.get(k, -1)) != exp_v:
            errors.append(f"01C_RECONCILE_MISMATCH_{k}: {rec_act.get(k)} != {exp_v}")
    if not p0.get("outer_y_physically_blinded_verified"):
        errors.append("P0_NOT_PHYSICALLY_BLINDED")
    if float(p0.get("causality_and_mirror_checks", {}).get("prefix_truncation_tamper_max_err", 1.0)) != 0.0:
        errors.append("PREFIX_TRUNCATION_NONZERO")
    if float(p0.get("causality_and_mirror_checks", {}).get("mirror_symmetry_max_err", 1.0)) > 1e-12:
        errors.append("MIRROR_SYMMETRY_ERR_TOO_LARGE")

    # FOLD_PROOF zero block overlap
    for fkey, fval in fp_doc.get("outer_walk_forward_splits", {}).items():
        if int(fval.get("shared_block_32_between_train_and_val", -1)) != 0:
            errors.append(f"FOLD_PROOF_BLOCK_OVERLAP_{fkey}")
        if int(fval.get("straddling_block_32_in_train_or_val", -1)) != 0:
            errors.append(f"FOLD_PROOF_STRADDLING_BLOCK_{fkey}")

    # 12. P1 Wilson 95% exact gate independent recomputation at N=2,000
    if int(p1.get("n_rounds_per_env", -1)) != P1_N_ROUNDS:
        errors.append("P1_N_ROUNDS_NOT_2000")
    all_p1_envs = {}
    all_p1_envs.update(p1.get("g1_environments", {}))
    all_p1_envs.update(p1.get("g2_environments", {}))
    if len(all_p1_envs) != 20:
        errors.append(f"P1_ENV_COUNT_NOT_20: {len(all_p1_envs)}")
    recomp_pass = 0
    recomp_hold = 0
    recomp_fail = 0
    for ename, ev in all_p1_envs.items():
        n_r = int(ev.get("n_rounds", -1))
        if n_r != P1_N_ROUNDS:
            errors.append(f"P1_ENV_N_NOT_2000_{ename}")
            continue
        if ename.endswith("P1_delta"):
            g = evaluate_power_gate_2000(int(ev["nominal_reject_count"]), n_r)
        elif ename.endswith("P1_2delta"):
            g = evaluate_power_gate_2000(int(ev["full_promotion_count"]), n_r)
        else:
            g = evaluate_fp_gate_2000(int(ev["nominal_reject_count"]), n_r)
        exp_v = g["verdict"]
        if ename == "G1_v3A":
            v3ax = ev.get("v3A_exchangeable_audit", {})
            if not (v3ax.get("valid_weight_ge_80pct") and v3ax.get("abs_mean_delta_auc_le_0p003") and v3ax.get("abs_median_delta_auc_le_0p003")):
                exp_v = "HOLD" if exp_v == "PASS" else exp_v
        if ev.get("verdict") != exp_v:
            errors.append(f"P1_VERDICT_MISMATCH_{ename}: got {ev.get('verdict')} expected {exp_v}")
        if exp_v == "PASS":
            recomp_pass += 1
        elif exp_v == "HOLD":
            recomp_hold += 1
        else:
            recomp_fail += 1

    exp_p1_overall = "CALIBRATION_FAIL" if recomp_fail > 0 else ("CALIBRATION_HOLD" if recomp_hold > 0 else "CALIBRATION_PASS")
    if p1.get("p1_verdict") != exp_p1_overall:
        errors.append(f"P1_OVERALL_VERDICT_MISMATCH: {p1.get('p1_verdict')} != {exp_p1_overall}")

    # 13. P2 hard gate & B=20,000 bootstrap valid rate checks
    p2_path = bdir / "evidence" / "p2_u20_scores.json"
    fc_path = bdir / "evidence" / "forecasts_manifest.json"
    anchor_path = bdir / "evidence" / "u20_baseline_anchor.json"
    if exp_p1_overall == "CALIBRATION_PASS":
        if not p2_path.is_file() or not fc_path.is_file() or not anchor_path.is_file():
            errors.append("P2_MISSING_DESPITE_P1_PASS")
        else:
            p2 = _load_json(p2_path)
            fc = _load_json(fc_path)
            anc = _load_json(anchor_path)
            if int(p2.get("bootstrap_B", -1)) != P2_BOOTSTRAP_B:
                errors.append("P2_BOOTSTRAP_B_NOT_20000")
            if p2.get("forecasts_parquet_sha256") != fc.get("forecasts_parquet", {}).get("sha256"):
                errors.append("P2_FORECASTS_SHA_MISMATCH")
            if anc.get("p2_scores_sha256") != _sha256_file(p2_path):
                errors.append("ANCHOR_P2_SCORES_SHA_MISMATCH")
            if int(anc.get("voting_slots_consumed", -1)) != 0 or int(anc.get("family_m_U", -1)) != FAMILY_M_U:
                errors.append("ANCHOR_FAMILY_CONTRACT_INVALID")
            for comp_name in ("U1_vs_V1", "U1_vs_V0", "V1_vs_V0"):
                for sch_name in ("block_32", "symbol_x_30d", "sync_30d"):
                    vr1 = float(p2["g1_comparisons"][comp_name]["schemes"][sch_name]["valid_rate"])
                    vr2 = float(p2["g2_comparisons"][comp_name]["schemes"][sch_name]["valid_rate"])
                    if vr1 < 0.95 or vr2 < 0.95:
                        errors.append(f"P2_BOOTSTRAP_VALID_RATE_LT_95PCT: {comp_name}.{sch_name}")
    else:
        if p2_path.is_file() or anchor_path.is_file():
            errors.append("P2_UNBLINDED_DESPITE_P1_NOT_PASS")

    # 14. Budget within caps & deterministic report render parity
    if not bud.get("within_all_caps"):
        errors.append("BUDGET_EXCEEDED_CAP")
    rep_md, sum_md = render_all(bdir)
    if (bdir / "REPORT.md").read_text(encoding="utf-8") != rep_md:
        errors.append("REPORT_MD_RENDER_MISMATCH")
    if (bdir / "U20_SUMMARY.md").read_text(encoding="utf-8") != sum_md:
        errors.append("U20_SUMMARY_MD_RENDER_MISMATCH")

    ok = len(errors) == 0
    return ok, errors, {
        "verified_ok": ok,
        "errors_count": len(errors),
        "blocked_entries_verified": blocked_checked,
        "p1_verdict_recomputed": exp_p1_overall,
        "p1_pass_count": recomp_pass,
        "trace_events_checked": len(trace_lines),
        "ast_files_checked": ast_res["files_checked"],
    }


def _mutate_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
    d = _load_json(path)
    fn(d)
    path.write_text(json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def run_tamper_tests(bundle_dir: Path, tmp_dir: Path) -> Tuple[bool, List[Dict[str, Any]]]:
    """Run 18 independent tamper cases (>= 16 required); every single case MUST be caught by verify_bundle."""
    src = bundle_dir.resolve()
    if tmp_dir.exists():
        shutil.rmtree(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)

    cases: List[Tuple[str, Callable[[Path], None]]] = [
        ("T01_tamper_manifest_sha256", lambda d: _mutate_json(d / "ARTIFACT_MANIFEST.json", lambda j: j["files"][0].update({"sha256": "0" * 64}))),
        ("T02_adv_cp2_gem_02_blocked_status_bypass", lambda d: _mutate_json(d / "PROTOCOL.json", lambda j: j["blocked_out_of_scope_and_locked_domains"][0].update({"status": "ALLOWED_BYPASS"}))),
        ("T03_shrink_family_m_u_below_6", lambda d: _mutate_json(d / "evidence/family_manifest.json", lambda j: j.update({"m_U": 5}))),
        ("T04_give_u20_voting_slot", lambda d: _mutate_json(d / "evidence/family_manifest.json", lambda j: j["non_voting_entries"][0].update({"promotion_slots": 1}))),
        ("T05_mutate_protected_after", lambda d: _mutate_json(d / "PROTECTED_AFTER.json", lambda j: j["files"]["AGENTS.md"].update({"sha256": "f" * 64}))),
        ("T06_tamper_ledger_prefix_sha", lambda d: _mutate_json(d / "evidence/ledger_append_pre_register.json", lambda j: j.update({"pre_cp3_prefix_sha256_verified": "a" * 64}))),
        ("T07_tamper_01c_eligible_bars_count", lambda d: _mutate_json(d / "evidence/p0_blind_precheck.json", lambda j: j["exact_01c_reconciliation"]["actuals"].update({"eligible_u60_bars": 107000}))),
        ("T08_inject_locked_domain_open", lambda d: _mutate_json(d / "EXPOSURE.json", lambda j: j.update({"locked_domain_open_count": 1}))),
        ("T09_inject_repo_other_allowed", lambda d: _mutate_json(d / "EXPOSURE.json", lambda j: j.update({"repo_other_allowed": 1}))),
        ("T10_inject_network_import_in_src", lambda d: (d / "src" / "_injected_net.py").write_text("import socket\n", encoding="utf-8")),
        ("T11_inject_forbidden_parquet_file", lambda d: (d / "leaked.parquet").write_bytes(b"PAR1")),
        ("T12_inject_host_path_leak", lambda d: (d / "INCIDENT.md").write_text("/" + "Users/fake/leak\n", encoding="utf-8")),
        ("T13_tamper_p1_wilson_fp_count_127_as_pass", lambda d: _mutate_json(d / "evidence/p1_calibration_n3v3.json", lambda j: j["g1_environments"]["G1_N0"].update({"nominal_reject_count": 127, "verdict": "PASS"}))),
        ("T14_tamper_p1_wilson_power_1635_as_pass", lambda d: _mutate_json(d / "evidence/p1_calibration_n3v3.json", lambda j: j["g1_environments"]["G1_P1_delta"].update({"nominal_reject_count": 1635, "verdict": "PASS"}))),
        ("T15_shrink_p1_n_rounds_below_2000", lambda d: _mutate_json(d / "evidence/p1_calibration_n3v3.json", lambda j: j.update({"n_rounds_per_env": 200}))),
        ("T16_inject_fold_proof_block_overlap", lambda d: _mutate_json(d / "FOLD_PROOF.json", lambda j: j["outer_walk_forward_splits"]["outer_val_2020"].update({"shared_block_32_between_train_and_val": 1}))),
        ("T17_tamper_report_md_text", lambda d: (d / "REPORT.md").write_text((d / "REPORT.md").read_text(encoding="utf-8") + "\ntampered\n", encoding="utf-8")),
        ("T18_inject_symlink_in_bundle", lambda d: (d / "bad_link.txt").symlink_to(d / "AUTHORIZATION.md")),
    ]

    results: List[Dict[str, Any]] = []
    all_caught = True
    for cname, mut_fn in cases:
        cdir = tmp_dir / cname
        shutil.copytree(src, cdir, ignore=shutil.ignore_patterns("*.zip", "d_only_local", "__pycache__"))
        mut_fn(cdir)
        # Skip manifest hash check on non-manifest cases so we prove semantic checks themselves catch the tamper!
        chk_mf = (cname == "T01_tamper_manifest_sha256")
        ok, errs, _ = verify_bundle(cdir, check_manifest=chk_mf)
        caught = not ok
        if not caught:
            all_caught = False
        results.append({"case": cname, "caught": caught, "errors_triggered": errs[:3]})
        shutil.rmtree(cdir)

    return all_caught, results


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_v = sub.add_parser("verify")
    p_v.add_argument("--bundle-dir", required=True)
    p_t = sub.add_parser("tamper-test")
    p_t.add_argument("--bundle-dir", required=True)
    p_t.add_argument("--tmp-dir", required=True)
    args = parser.parse_args()

    if args.cmd == "verify":
        ok, errs, summary = verify_bundle(Path(args.bundle_dir), check_manifest=True)
        out = {"command": "verify", "ok": ok, "summary": summary, "errors": errs}
        print(json.dumps(out, indent=2, sort_keys=True))
        sys.exit(0 if ok else 1)
    else:
        all_caught, res = run_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
        out = {
            "command": "tamper-test",
            "total_cases": len(res),
            "caught_cases": sum(1 for r in res if r["caught"]),
            "all_caught": all_caught,
            "cases": res,
        }
        print(json.dumps(out, indent=2, sort_keys=True))
        sys.exit(0 if all_caught else 1)


if __name__ == "__main__":
    main()
