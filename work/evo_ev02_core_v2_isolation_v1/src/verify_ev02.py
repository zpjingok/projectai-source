"""Offline pure-stdlib Python 3.9.6 verifier & 16-case tamper-test harness for `EV02_REVIEW.zip`.

Runs in a clean empty `/tmp` extraction directory with ZERO third-party dependencies and ZERO repo access.
Commands:
  /usr/bin/python3 -B src/verify_ev02.py verify --bundle-dir .
  /usr/bin/python3 -B src/verify_ev02.py tamper-test --bundle-dir . --tmp-dir /tmp/ev02_tamper
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.guards import (  # noqa: E402
    D10_ALLOWED_SET,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    T5_FORBIDDEN_SET,
    audit_directory_ast,
    is_forbidden_outcome_column,
    is_forbidden_volume_oi_column,
)
from render_report import render_all  # noqa: E402


FORBIDDEN_EXTENSIONS = (".parquet", ".npz", ".npy", ".pt", ".pkl", ".csv", ".pyc")
REQUIRED_BUNDLE_FILES = (
    "AUTHORIZATION.md",
    "PROTOCOL.json",
    "INPUT_MANIFEST.json",
    "PROTECTED_BEFORE.json",
    "PROTECTED_AFTER.json",
    "PROTECTED_RECONCILE.json",
    "NOT_APPLICABLE.md",
    "ATTEMPT_LEDGER.jsonl",
    "BUDGET.json",
    "EXPOSURE.json",
    "INCIDENT.md",
    "CHANGELOG.md",
    "core_compatibility.md",
    "REPORT.md",
    "EV02_SUMMARY.md",
    "ARTIFACT_MANIFEST.json",
    "evidence/assertions_17.json",
    "evidence/regression_diff.json",
    "evidence/file_access_trace.jsonl",
    "evidence/checks.json",
    "evidence/static_audit.json",
)


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_json(path: Path) -> Dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def verify_bundle(bundle_dir: Path, *, check_manifest: bool = True) -> Tuple[bool, List[str], Dict[str, Any]]:
    errors: List[str] = []
    bdir = bundle_dir.resolve()

    # 1. Required files present
    for rel in REQUIRED_BUNDLE_FILES:
        if not (bdir / rel).is_file():
            errors.append("MISSING_REQUIRED_FILE: " + rel)
    if errors:
        return False, errors, {"errors_count": len(errors)}

    # 2. Scan all files in bundle: no symlinks, no forbidden extensions, no host path leaks
    all_files: List[Path] = []
    host_leak_files: List[str] = []
    for p in sorted(bdir.rglob("*")):
        rel = p.relative_to(bdir).as_posix()
        if p.is_symlink():
            errors.append("FORBIDDEN_SYMLINK: " + rel)
            continue
        if p.is_file():
            if rel.endswith(".zip"):
                continue
            all_files.append(p)
            low = p.name.lower()
            for ext in FORBIDDEN_EXTENSIONS:
                if low.endswith(ext):
                    errors.append("FORBIDDEN_BINARY_OR_PYC_FILE: " + rel)
            host_u = "/" + "Users/"
            host_h = "/" + "home/"
            try:
                txt = p.read_text(encoding="utf-8")
                if host_u in txt or host_h in txt:
                    host_leak_files.append(rel)
            except Exception:
                pass
    if host_leak_files:
        errors.append("HOST_PATH_LEAK: " + ",".join(host_leak_files))

    # 3. Verify ARTIFACT_MANIFEST.json
    manifest = _load_json(bdir / "ARTIFACT_MANIFEST.json")
    if check_manifest:
        m_files = manifest.get("files") or []
        if not isinstance(m_files, list) or len(m_files) < len(REQUIRED_BUNDLE_FILES) - 1:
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

    # 4. Verify PROTOCOL.json & INPUT_MANIFEST.json long-term snapshot fields
    proto = _load_json(bdir / "PROTOCOL.json")
    in_mf = _load_json(bdir / "INPUT_MANIFEST.json")
    for label, doc in (("PROTOCOL.json", proto), ("INPUT_MANIFEST.json", in_mf)):
        deps = doc.get("upstream_work_order_dependencies")
        repro = doc.get("reproduction_snapshot")
        if not isinstance(deps, dict):
            errors.append(label + "_MISSING_UPSTREAM_DEPENDENCIES")
        else:
            for k in (
                "baseline_anchor",
                "01a_rev2_EV00",
                "01b_EV01",
                "01c_EV01",
                "CP1_cloud_gemini_acceptance",
                "core_v1_frozen_reference_static_only",
                "e01_data_bridge_readonly_artifacts",
            ):
                if k not in deps:
                    errors.append(label + "_MISSING_DEP_" + k)
        if not isinstance(repro, dict) or not repro.get("exact_offline_replay_commands") or not repro.get("fixed_random_seeds"):
            errors.append(label + "_MISSING_REPRODUCTION_SNAPSHOT")

    # 5. Verify PROTECTED_BEFORE == PROTECTED_AFTER
    pb = _load_json(bdir / "PROTECTED_BEFORE.json")
    pa_doc = _load_json(bdir / "PROTECTED_AFTER.json")
    if pb.get("files") != pa_doc.get("files"):
        errors.append("PROTECTED_FILES_MUTATED")
    if pb.get("metadata_only_protected_dirs") != pa_doc.get("metadata_only_protected_dirs"):
        errors.append("PROTECTED_METADATA_ONLY_DIRS_MUTATED")
    if pa_doc.get("core_v1_frozen_sha256_verified_count") != 11 or pa_doc.get("core_v1_frozen_sha256_total_count") != 11:
        errors.append("CORE_V1_FROZEN_SHA256_NOT_11_OF_11")
    if pa_doc.get("evolution_ledger_line_count") != 319:
        errors.append("EVOLUTION_LEDGER_LINES_NOT_319")
    for dname in ("work/evo_ev02_02a_core_v2_v1", "work/evo_ev03_02b_fill_bridge_v1"):
        drec = (pa_doc.get("metadata_only_protected_dirs") or {}).get(dname) or {}
        if drec.get("content_read") is not False:
            errors.append("SUPERSEDED_DRAFT_CONTENT_READ_FLAG_VIOLATION: " + dname)

    # 6. Verify static_audit.json
    sa = _load_json(bdir / "evidence" / "static_audit.json")
    if sa.get("test_core_v1_executed") is not False:
        errors.append("LEGACY_TEST_CORE_V1_EXECUTED_MUST_BE_FALSE")
    if sa.get("legacy_suite_status") != "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED":
        errors.append("LEGACY_SUITE_STATUS_MISMATCH")
    if (sa.get("historical_incident_footnote") or {}).get("incident_id") != "INC-E01-S2-01":
        errors.append("MISSING_INC_E01_S2_01_FOOTNOTE")
    if (sa.get("historical_incident_footnote") or {}).get("ev02_new_post_2023_exposure") != 0:
        errors.append("NONZERO_NEW_POST_2023_EXPOSURE")
    if not (sa.get("frozen_sha256_audit") or {}).get("all_match"):
        errors.append("STATIC_AUDIT_FROZEN_MISMATCH")

    # 7. Verify assertions_17.json (strict semantic invariants!)
    a17 = _load_json(bdir / "evidence" / "assertions_17.json")
    a_list = a17.get("assertions") or []
    a_by_id = {x.get("test_id"): x for x in a_list}
    expected_ids = ["test_%02d" % i for i in range(1, 18)]
    if len(a_list) != 17 or sorted(a_by_id.keys()) != expected_ids:
        errors.append("ASSERTIONS_17_MISSING_OR_WRONG_COUNT: %d" % len(a_list))
    if not a17.get("all_17_passed") or a17.get("passed_assertions") != 17:
        errors.append("ASSERTIONS_17_NOT_ALL_PASSED")
    for tid in expected_ids:
        item = a_by_id.get(tid)
        if not item or item.get("passed") is not True:
            errors.append("ASSERTION_FAILED: " + tid)

    # Deep semantic checks on test_02, test_10, test_14, test_15, test_16, test_17
    if "test_02" in a_by_id:
        m02 = a_by_id["test_02"].get("metrics") or {}
        if m02.get("core_v1_diagnosed_dce_p_label") != "585m":
            errors.append("TEST_02_V1_585M_DIAGNOSIS_MISSING")
        if m02.get("core_v2_dce_p_240m_label") != "240m" or m02.get("core_v2_czce_oi_240m_label") != "240m":
            errors.append("TEST_02_V2_240M_INFERENCE_FAILED")
        if m02.get("causal_violations") != 0 or m02.get("adv_01c_rt_01_late_fallback_verified") is not True:
            errors.append("TEST_02_CAUSAL_OR_LATE_FALLBACK_FAILED")

    if "test_10" in a_by_id:
        m10 = a_by_id["test_10"].get("metrics") or {}
        for k in ("synthetic", "czce_oi_lt2024", "dce_p_lt2024"):
            sub = m10.get(k) or {}
            if not sub.get("disjoint_non_empty") or sub.get("overlap_violations") != 0 or int(sub.get("min3_count", 0)) <= 0 or int(sub.get("l0_count", 0)) <= 0:
                errors.append("TEST_10_BRANCH_ISOLATION_BROKEN_" + k)
        if m10.get("negative_loose_mutation_failed_as_expected") is not True:
            errors.append("TEST_10_NEGATIVE_MUTATION_NOT_CAUGHT")

    if "test_14" in a_by_id:
        m14 = a_by_id["test_14"].get("metrics") or {}
        for k in ("synthetic_martingale_32seeds", "czce_oi_lt2024_32seeds", "dce_p_lt2024_32seeds"):
            sub = m14.get(k) or {}
            if (
                sub.get("n_seeds") != 32
                or not sub.get("passed")
                or abs(float(sub.get("mean_nostop_r", 1.0))) > 1e-12
                or abs(float(sub.get("mean_x2_r", 1.0))) > 0.05
                or abs(float(sub.get("z_x2", 99.0))) > 2.5
            ):
                errors.append("TEST_14_TIGHT_TOLERANCE_VIOLATION_" + k)
        if not (m14.get("negative_positive_drift_mutation") or {}).get("failed_as_expected"):
            errors.append("TEST_14_POSITIVE_DRIFT_MUTATION_NOT_CAUGHT")

    if "test_15" in a_by_id:
        m15 = a_by_id["test_15"].get("metrics") or {}
        if m15.get("cut_2026_07_removed") is not True or float(m15.get("peak_port_unbe_r", 99.0)) > 3.0 or int(m15.get("dce_p_admitted_after_independent_release", 0)) != 2:
            errors.append("TEST_15_PORTFOLIO_OR_ADV_EV30_01_FAILED")

    if "test_16" in a_by_id:
        m16 = a_by_id["test_16"].get("metrics") or {}
        if m16.get("live_monitor_imported") is not False or m16.get("live_monitor_cutover_status") != "OUT_OF_SCOPE_REQUIRES_SEPARATE_ZPJ_AUTH":
            errors.append("TEST_16_LIVE_MONITOR_SCOPE_VIOLATION")
        pp = m16.get("parity_pairs") or []
        if len(pp) < 4 or not all(r.get("exact_trade_for_trade_match") for r in pp):
            errors.append("TEST_16_SPEC_PARITY_FAILED")

    # 8. Verify checks.json & independently recount evidence/file_access_trace.jsonl
    chk = _load_json(bdir / "evidence" / "checks.json")
    if not chk.get("overall_pass"):
        errors.append("CHECKS_OVERALL_PASS_FALSE")
    if int(chk.get("sentinels_passed_count", 0)) < 14 or not chk.get("all_sentinels_passed"):
        errors.append("SENTINELS_BELOW_14_OR_FAILED")
    if int(chk.get("max_close_ts_shanghai", D_CUTOFF_SHANGHAI_EXCLUSIVE)) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
        errors.append("POST_2023_MAX_CLOSE_TS_IN_CHECKS")
    if int(chk.get("post_2023_rows_materialized", 1)) != 0:
        errors.append("POST_2023_ROWS_MATERIALIZED_NONZERO")
    if int(chk.get("volume_or_oi_projected_files", 1)) != 0:
        errors.append("VOLUME_OR_OI_PROJECTED_NONZERO")
    if not chk.get("sys_modules_clean") or len(chk.get("sys_modules_forbidden_loaded") or []) > 0:
        errors.append("FORBIDDEN_SYS_MODULES_LOADED")

    # Check every D10 fixture read metadata
    reads = chk.get("d10_fixture_reads") or []
    if len(reads) < 30:
        errors.append("TOO_FEW_D10_FIXTURE_READS")
    for r in reads:
        sym = str(r.get("symbol", ""))
        if sym in T5_FORBIDDEN_SET or sym not in D10_ALLOWED_SET:
            errors.append("NON_D10_OR_T5_SYMBOL_IN_READS: " + sym)
        if int(r.get("max_close_ts_shanghai", D_CUTOFF_SHANGHAI_EXCLUSIVE)) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
            errors.append("POST_2023_TS_IN_READ: " + sym)
        if int(r.get("post_2023_rows_materialized", 1)) != 0:
            errors.append("POST_2023_ROWS_IN_READ: " + sym)
        for col in r.get("projected_columns") or []:
            if is_forbidden_outcome_column(col) or is_forbidden_volume_oi_column(col):
                errors.append("FORBIDDEN_COLUMN_PROJECTED: " + str(col))

    # Independent recount of file_access_trace.jsonl
    trace_lines = [l for l in (bdir / "evidence" / "file_access_trace.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    t_parent = 0
    t_sub = 0
    t_sub_distinct = 0
    t_sub_pq = 0
    t_locked_allowed = 0
    t_repo_other_allowed = 0
    t_net_allowed = 0
    t_unauth_prod = 0
    allowed_prod_buckets = ("sandbox_exclusive", "whitelisted_d10_parquet", "e01_readonly_metadata", "venv_runtime", "system_runtime", "tmpdir_runtime", "subprocess_allowed")
    host_u = "/" + "Users/"
    host_h = "/" + "home/"
    for ln in trace_lines:
        ev = json.loads(ln)
        if host_u in ln or host_h in ln:
            errors.append("HOST_PATH_LEAK_IN_TRACE")
            break
        if ev.get("is_subprocess"):
            t_sub += 1
            if ev.get("os_pid_distinct_from_parent"):
                t_sub_distinct += 1
            if ev.get("allowed") and ev.get("bucket") == "whitelisted_d10_parquet":
                t_sub_pq += 1
        else:
            t_parent += 1
        bkt = ev.get("bucket", "")
        if ev.get("allowed"):
            if bkt == "locked_domain_denied" or "quant_lib" in str(ev.get("target", "")) or "evo_ev02_02a_core_v2_v1" in str(ev.get("target", "")):
                t_locked_allowed += 1
            if bkt == "repo_other_denied":
                t_repo_other_allowed += 1
            if bkt == "network_denied":
                t_net_allowed += 1
            if ev.get("mode") == "production" and bkt not in allowed_prod_buckets:
                t_unauth_prod += 1
    if t_parent <= 0 or t_sub <= 0 or t_sub_distinct != t_sub:
        errors.append("TRACE_MISSING_PARENT_OR_DISTINCT_SUBPROCESS")
    if t_sub_pq != len(reads):
        errors.append("TRACE_SUBPROCESS_PARQUET_OPENS_MISMATCH: %d != %d" % (t_sub_pq, len(reads)))
    if t_locked_allowed != 0:
        errors.append("TRACE_LOCKED_DOMAIN_OPEN_NONZERO: %d" % t_locked_allowed)
    if t_repo_other_allowed != 0:
        errors.append("TRACE_REPO_OTHER_ALLOWED_NONZERO: %d" % t_repo_other_allowed)
    if t_net_allowed != 0:
        errors.append("TRACE_NETWORK_ALLOWED_NONZERO: %d" % t_net_allowed)
    if t_unauth_prod != 0:
        errors.append("TRACE_UNAUTHORIZED_PRODUCTION_OPEN_NONZERO: %d" % t_unauth_prod)

    # 9. Live AST audit of src/ and tests/ + CUT_2026_07 absence check
    ast_src = audit_directory_ast(bdir / "src", rel_base=bdir)
    if not ast_src["passed"]:
        errors.append("AST_VIOLATION_IN_SRC: " + json.dumps(ast_src["violations"][:3]))
    if (bdir / "tests").is_dir():
        ast_tests = audit_directory_ast(bdir / "tests", rel_base=bdir)
        if not ast_tests["passed"]:
            errors.append("AST_VIOLATION_IN_TESTS: " + json.dumps(ast_tests["violations"][:3]))
    port_src = (bdir / "src" / "core_v2" / "portfolio.py").read_text(encoding="utf-8")
    if "CUT_2026_07" in port_src:
        errors.append("CUT_2026_07_PRESENT_IN_CORE_V2_PORTFOLIO")

    # 10. Deterministic report replay diff == 0
    try:
        rep_exp, compat_exp = render_all(bdir)
        if (bdir / "REPORT.md").read_text(encoding="utf-8") != rep_exp:
            errors.append("REPORT_MD_DETERMINISTIC_REPLAY_MISMATCH")
        if (bdir / "core_compatibility.md").read_text(encoding="utf-8") != compat_exp:
            errors.append("CORE_COMPATIBILITY_MD_DETERMINISTIC_REPLAY_MISMATCH")
    except Exception as exc:
        errors.append("REPORT_RENDER_FAILED: " + str(exc))

    # 11. Budget compliance
    bud = _load_json(bdir / "BUDGET.json")
    if not bud.get("within_all_caps"):
        errors.append("BUDGET_NOT_WITHIN_CAPS")
    if float((bud.get("prior_pre_order_draft_sunk_cost") or {}).get("wall_minutes", 0.0)) < 87.85:
        errors.append("BUDGET_MISSING_PRIOR_SUNK_COST")

    # 12. Attempt ledger determinism check (seq_final_1 == seq_final_2)
    led_rows = [json.loads(l) for l in (bdir / "ATTEMPT_LEDGER.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    seq_f1 = [r for r in led_rows if r.get("run_tag") == "seq_final_1"]
    seq_f2 = [r for r in led_rows if r.get("run_tag") == "seq_final_2"]
    if not seq_f1 or not seq_f2:
        errors.append("LEDGER_MISSING_DUAL_DETERMINISTIC_RUNS")
    elif seq_f1[-1].get("deterministic_hashes") != seq_f2[-1].get("deterministic_hashes"):
        errors.append("DUAL_DETERMINISTIC_RUN_HASH_MISMATCH")

    summary = {
        "verified": len(errors) == 0,
        "errors_count": len(errors),
        "errors": errors,
        "assertions_verified": "%d/%d" % (a17.get("passed_assertions", 0), a17.get("total_assertions", 0)),
        "sentinels_verified": "%d/%d" % (chk.get("sentinels_passed_count", 0), chk.get("sentinels_total_count", 0)),
        "trace_parent_events": t_parent,
        "trace_subprocess_events": t_sub,
        "trace_subprocess_parquet_opens": t_sub_pq,
        "locked_domain_open_count": t_locked_allowed,
        "repo_other_allowed": t_repo_other_allowed,
        "ast_src_files_checked": ast_src["files_checked"],
    }
    return len(errors) == 0, errors, summary


def _resign_manifest_entry(case_dir: Path, rel_path: str) -> None:
    """Recompute SHA-256 of `rel_path` inside `ARTIFACT_MANIFEST.json` so semantic tamper checks
    are proven independent of manifest hash checking.
    """
    mf_path = case_dir / "ARTIFACT_MANIFEST.json"
    mf = _load_json(mf_path)
    fp = case_dir / rel_path
    new_sha = _sha256_file(fp)
    new_sz = fp.stat().st_size
    for item in mf.get("files") or []:
        if item.get("path") == rel_path:
            item["sha256"] = new_sha
            item["size_bytes"] = new_sz
    mf_path.write_text(json.dumps(mf, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")


def run_tamper_tests(bundle_dir: Path, tmp_dir: Path) -> Dict[str, Any]:
    bdir = bundle_dir.resolve()
    troot = tmp_dir.resolve()
    if troot.exists():
        shutil.rmtree(troot)
    troot.mkdir(parents=True, exist_ok=True)

    # First verify clean bundle passes!
    clean_ok, clean_errs, _ = verify_bundle(bdir)
    if not clean_ok:
        raise RuntimeError("Clean bundle failed verification before tamper tests: %r" % (clean_errs,))

    def copy_bundle(name: str) -> Path:
        dst = troot / name
        shutil.copytree(bdir, dst, ignore=shutil.ignore_patterns("*.zip", "__pycache__"))
        return dst

    def mutate_json(cdir: Path, rel: str, fn: Callable[[Dict[str, Any]], None], resign: bool = True) -> None:
        p = cdir / rel
        d = _load_json(p)
        fn(d)
        p.write_text(json.dumps(d, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        if resign:
            _resign_manifest_entry(cdir, rel)

    cases: List[Tuple[str, str, Callable[[Path], None]]] = []

    def t01(cdir: Path) -> None:
        p = cdir / "evidence" / "file_access_trace.jsonl"
        p.write_text(
            p.read_text(encoding="utf-8")
            + json.dumps({"allowed": True, "bucket": "locked_domain_denied", "event": "open", "is_subprocess": False, "mode": "production", "os_pid_distinct_from_parent": False, "proc_tag": "parent", "target": "quant_lib/__init__.py"})
            + "\n",
            encoding="utf-8",
        )
        _resign_manifest_entry(cdir, "evidence/file_access_trace.jsonl")

    def t02(cdir: Path) -> None:
        p = cdir / "evidence" / "file_access_trace.jsonl"
        p.write_text(
            p.read_text(encoding="utf-8")
            + json.dumps({"allowed": True, "bucket": "repo_other_denied", "event": "open", "is_subprocess": False, "mode": "production", "os_pid_distinct_from_parent": False, "proc_tag": "parent", "target": "AGENTS.md"})
            + "\n",
            encoding="utf-8",
        )
        _resign_manifest_entry(cdir, "evidence/file_access_trace.jsonl")

    def t03(cdir: Path) -> None:
        mutate_json(cdir, "evidence/checks.json", lambda d: d.__setitem__("max_close_ts_shanghai", 1704067200))

    def t04(cdir: Path) -> None:
        mutate_json(cdir, "evidence/checks.json", lambda d: d["d10_fixture_reads"][0].__setitem__("symbol", "CFFEX.IM"))

    def t05(cdir: Path) -> None:
        mutate_json(cdir, "evidence/checks.json", lambda d: d["d10_fixture_reads"][0]["projected_columns"].append("label"))

    def t06(cdir: Path) -> None:
        mutate_json(cdir, "evidence/assertions_17.json", lambda d: d["assertions"].pop(-1))

    def t07(cdir: Path) -> None:
        def _m(d: Dict[str, Any]) -> None:
            for a in d["assertions"]:
                if a["test_id"] == "test_14":
                    a["metrics"]["dce_p_lt2024_32seeds"]["mean_x2_r"] = 0.08
        mutate_json(cdir, "evidence/assertions_17.json", _m)

    def t08(cdir: Path) -> None:
        def _m(d: Dict[str, Any]) -> None:
            for a in d["assertions"]:
                if a["test_id"] == "test_10":
                    a["metrics"]["dce_p_lt2024"]["overlap_violations"] = 1
        mutate_json(cdir, "evidence/assertions_17.json", _m)

    def t09(cdir: Path) -> None:
        def _m(d: Dict[str, Any]) -> None:
            for a in d["assertions"]:
                if a["test_id"] == "test_02":
                    a["metrics"]["core_v2_dce_p_240m_label"] = "585m"
        mutate_json(cdir, "evidence/assertions_17.json", _m)

    def t10(cdir: Path) -> None:
        mutate_json(cdir, "evidence/static_audit.json", lambda d: d.__setitem__("test_core_v1_executed", True))

    def t11(cdir: Path) -> None:
        p = cdir / "src" / "core_v2" / "sim.py"
        p.write_text(p.read_text(encoding="utf-8") + "\nimport socket\n", encoding="utf-8")
        _resign_manifest_entry(cdir, "src/core_v2/sim.py")

    def t12(cdir: Path) -> None:
        p = cdir / "src" / "core_v2" / "features.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_X = __import__('urllib')\n", encoding="utf-8")
        _resign_manifest_entry(cdir, "src/core_v2/features.py")

    def t13(cdir: Path) -> None:
        p = cdir / "src" / "core_v2" / "portfolio.py"
        p.write_text(p.read_text(encoding="utf-8") + "\nCUT_2026_07 = 1782864000\n", encoding="utf-8")
        _resign_manifest_entry(cdir, "src/core_v2/portfolio.py")

    def t14(cdir: Path) -> None:
        def _m(d: Dict[str, Any]) -> None:
            d["files"]["AGENTS.md"]["working_tree_sha256"] = "0" * 64
        mutate_json(cdir, "PROTECTED_AFTER.json", _m)

    def t15(cdir: Path) -> None:
        def _m(d: Dict[str, Any]) -> None:
            d["files"][0]["sha256"] = "f" * 64
        mutate_json(cdir, "ARTIFACT_MANIFEST.json", _m, resign=False)

    def t16(cdir: Path) -> None:
        p = cdir / "REPORT.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n- Leaked path: " + "/" + "Users/attacker/secret\n", encoding="utf-8")
        _resign_manifest_entry(cdir, "REPORT.md")

    cases = [
        ("T01_locked_domain_open_in_trace", "TRACE_LOCKED_DOMAIN_OPEN_NONZERO", t01),
        ("T02_repo_other_allowed_in_trace", "TRACE_REPO_OTHER_ALLOWED_NONZERO", t02),
        ("T03_post_2023_ts_in_checks", "POST_2023_MAX_CLOSE_TS_IN_CHECKS", t03),
        ("T04_t5_symbol_in_fixture_reads", "NON_D10_OR_T5_SYMBOL_IN_READS", t04),
        ("T05_forbidden_outcome_column_projected", "FORBIDDEN_COLUMN_PROJECTED", t05),
        ("T06_missing_assertion_16_of_17", "ASSERTIONS_17_MISSING_OR_WRONG_COUNT", t06),
        ("T07_weakened_test_14_tolerance", "TEST_14_TIGHT_TOLERANCE_VIOLATION", t07),
        ("T08_test_10_branch_overlap", "TEST_10_BRANCH_ISOLATION_BROKEN", t08),
        ("T09_test_02_585m_regression", "TEST_02_V2_240M_INFERENCE_FAILED", t09),
        ("T10_legacy_test_core_v1_executed_true", "LEGACY_TEST_CORE_V1_EXECUTED_MUST_BE_FALSE", t10),
        ("T11_ast_network_import_injection", "AST_VIOLATION_IN_SRC", t11),
        ("T12_ast_dynamic_import_bypass", "AST_VIOLATION_IN_SRC", t12),
        ("T13_cut_2026_07_reintroduced", "CUT_2026_07_PRESENT_IN_CORE_V2_PORTFOLIO", t13),
        ("T14_protected_file_mutation", "PROTECTED_FILES_MUTATED", t14),
        ("T15_manifest_hash_tamper", "MANIFEST_SHA256_MISMATCH", t15),
        ("T16_host_path_leak_and_report_drift", "HOST_PATH_LEAK", t16),
    ]

    results: List[Dict[str, Any]] = []
    for cid, expected_code, mutator in cases:
        cdir = copy_bundle(cid)
        mutator(cdir)
        ok, errs, _ = verify_bundle(cdir)
        caught_expected = (not ok) and any(expected_code in e for e in errs)
        results.append(
            {
                "case_id": cid,
                "expected_error_code": expected_code,
                "rejected": not ok,
                "matched_expected_code": caught_expected,
                "detected_errors": errs[:4],
            }
        )
        shutil.rmtree(cdir)

    if troot.exists():
        shutil.rmtree(troot)

    return {
        "schema_version": "EV02_TAMPER_TEST_RESULTS_V1",
        "clean_bundle_verified": clean_ok,
        "total_tamper_cases": len(results),
        "caught_tamper_cases": sum(1 for r in results if r["matched_expected_code"]),
        "all_tamper_cases_caught": all(r["matched_expected_code"] for r in results) and len(results) >= 14,
        "cases": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline pure-stdlib verifier & tamper harness for EV02")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", required=True)
    p_ver.add_argument("--skip-manifest", action="store_true")

    p_tmp = sub.add_parser("tamper-test")
    p_tmp.add_argument("--bundle-dir", required=True)
    p_tmp.add_argument("--tmp-dir", required=True)
    p_tmp.add_argument("--out-json", default="")

    args = parser.parse_args()
    if args.cmd == "verify":
        ok, errs, summary = verify_bundle(Path(args.bundle_dir), check_manifest=(not args.skip_manifest))
        print(json.dumps(summary, indent=2, sort_keys=True, ensure_ascii=False))
        if not ok:
            sys.exit(1)
    else:
        res = run_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
        if args.out_json:
            Path(args.out_json).write_text(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False))
        if not res["all_tamper_cases_caught"]:
            sys.exit(1)


if __name__ == "__main__":
    main()
