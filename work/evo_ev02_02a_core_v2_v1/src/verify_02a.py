"""Pure Python >= 3.9 stdlib offline verifier and 14-case tamper suite for `LC5-EVO-D1.2 / CP-2 / 02a / EV02`.

Requires ZERO third-party packages and ZERO local `market-data/` files so `Subagent-RedTeam`
and cloud Gemini can replay `verify`, `tamper-test`, all 14 synthetic sentinels (including child
subprocess audithook), AST & sys.modules checks, and byte-exact `REPORT.md` / `core_compatibility.md`
rendering under `/usr/bin/python3 -B` inside any empty unpacked directory.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from typing import Any, Callable, Dict, List, Optional, Sequence

SRC_DIR = os.path.dirname(os.path.abspath(__file__))
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from core_v2.guard import (  # noqa: E402
    CoreV2GuardError,
    D_ALLOWED_10_SET,
    D_CUTOFF_SHANGHAI_EXCLUSIVE,
    LEGACY_CORE_V1_STATUS,
    audit_python_sources_ast,
    audit_sys_modules,
    canonical_hash,
    configure_runtime_auditor,
    guard_cutoff_shanghai,
    guard_d10_symbol,
    guard_raw_parquet_columns,
)
from core_v2.report import verify_report_numbers_in_json  # noqa: E402
from render_report import render_core_compatibility_markdown, render_report_markdown  # noqa: E402
from synthetic_fixtures import run_14_synthetic_sentinels  # noqa: E402

HOST_PERSONAL_TOKENS = (
    "/" + "Users" + "/",
    "/" + "home" + "/",
    "\\" + "Users" + "\\",
)


def _load_json(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        return json.loads(f.read())


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        h.update(f.read())
    return h.hexdigest()


def _verify_hash_field(doc: Dict[str, Any], hash_key: str, label: str) -> None:
    if hash_key not in doc:
        raise CoreV2GuardError("MISSING_HASH_FIELD", f"{label}:{hash_key}")
    body = {k: v for k, v in doc.items() if k != hash_key}
    exp = canonical_hash(body)
    if doc[hash_key] != exp:
        raise CoreV2GuardError("ARTIFACT_HASH_MISMATCH", f"{label}: stored={doc[hash_key]} != computed={exp}")


def _collect_py_files(root_dir: str) -> List[str]:
    out: List[str] = []
    for sub in ("src", "tests"):
        base = os.path.join(root_dir, sub)
        if not os.path.isdir(base):
            continue
        for dp, dn, fns in os.walk(base):
            dn[:] = sorted(d for d in dn if d != "__pycache__")
            for fn in sorted(fns):
                if fn.endswith(".py"):
                    out.append(os.path.join(dp, fn))
    return sorted(out)


def verify_bundle(bundle_dir: str, *, replay_sentinels: bool = True) -> Dict[str, Any]:
    bdir = os.path.abspath(bundle_dir)
    ev = os.path.join(bdir, "evidence")

    # 1. Static AST audit across ALL src/**/*.py and tests/**/*.py
    py_files = _collect_py_files(bdir)
    ast_res = audit_python_sources_ast(py_files)

    # 2. Load governance & evidence JSONs and verify canonical hashes
    proto_sha = _sha256_file(os.path.join(bdir, "PROTOCOL.json"))
    im_sha = _sha256_file(os.path.join(bdir, "INPUT_MANIFEST.json"))
    im = _load_json(os.path.join(bdir, "INPUT_MANIFEST.json"))
    if im.get("protocol_sha256") != proto_sha:
        raise CoreV2GuardError("PROTOCOL_SHA_MISMATCH", "INPUT_MANIFEST.protocol_sha256 != PROTOCOL.json")

    exp = _load_json(os.path.join(bdir, "EXPOSURE.json"))
    fp = _load_json(os.path.join(bdir, "FOLD_PROOF.json"))
    _verify_hash_field(fp, "fold_proof_hash", "FOLD_PROOF.json")

    chk = _load_json(os.path.join(ev, "checks.json"))
    _verify_hash_field(chk, "checks_hash", "checks.json")
    if chk.get("protocol_sha256") != proto_sha or chk.get("input_manifest_sha256") != im_sha:
        raise CoreV2GuardError("CHECKS_MANIFEST_SHA_MISMATCH", "checks.json SHA mismatch")
    if not chk.get("all_g0_checks_passed", False):
        raise CoreV2GuardError("G0_GATE_FAILED", json.dumps(chk.get("gates", {})))
    core_shas = (chk.get("core_manifest") or {}).get("core_files_sha256") or {}
    if len(core_shas) != 9:
        raise CoreV2GuardError("CORE_MANIFEST_COUNT_MISMATCH", f"expected 9 core_v2 files, got {len(core_shas)}")
    for cfn, exp_csha in sorted(core_shas.items()):
        cpath = os.path.join(bdir, "src", "core_v2", cfn)
        if not os.path.isfile(cpath) or _sha256_file(cpath) != exp_csha:
            raise CoreV2GuardError("CORE_V2_SOURCE_SHA_MISMATCH", cfn)

    a17 = _load_json(os.path.join(ev, "assertions_17.json"))
    _verify_hash_field(a17, "assertions_hash", "assertions_17.json")
    if chk.get("assertions_17_hash") != a17["assertions_hash"]:
        raise CoreV2GuardError("ASSERTIONS_HASH_DRIFT", "checks.json != assertions_17.json")

    reg = _load_json(os.path.join(ev, "regression_diff.json"))
    _verify_hash_field(reg, "regression_hash", "regression_diff.json")
    if chk.get("regression_diff_hash") != reg["regression_hash"]:
        raise CoreV2GuardError("REGRESSION_HASH_DRIFT", "checks.json != regression_diff.json")

    # 3. Verify permanent legacy status & DCE.p INC-E01-S2-01 footnote
    if (
        chk.get("legacy_suite_status") != LEGACY_CORE_V1_STATUS
        or a17.get("legacy_suite_status") != LEGACY_CORE_V1_STATUS
        or reg["legacy_core_v1_static_audit"].get("executed") is not False
        or reg["legacy_core_v1_static_audit"].get("legacy_suite_status") != LEGACY_CORE_V1_STATUS
    ):
        raise CoreV2GuardError("LEGACY_SUITE_STATUS_TAMPERED", str(chk.get("legacy_suite_status")))

    for holder_name, inc in (
        ("checks", chk.get("historical_incident_footnote")),
        ("assertions_17", a17.get("historical_incident_footnote")),
        ("exposure", exp.get("historical_incident_inherited_dce_p")),
    ):
        if (
            not isinstance(inc, dict)
            or inc.get("incident_id") != "INC-E01-S2-01"
            or inc.get("classification") != "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION"
            or int(inc.get("ev02_02a_new_post_2023_exposure", -1)) != 0
        ):
            raise CoreV2GuardError("MISSING_DCE_P_INC_E01_S2_01", f"{holder_name}:{inc}")

    # 4. Verify EXPOSURE.json D10 whitelist & strict < 1704067200 cutoff
    for s in exp.get("symbols_accessed", []):
        guard_d10_symbol(s, context="verify_exposure")
    if exp.get("t5_symbols_accessed") or exp.get("non_d10_symbols_accessed"):
        raise CoreV2GuardError("UNAUTHORIZED_SYMBOL_EXPOSURE", json.dumps(exp))
    if int(exp.get("post_2023_rows_materialized", -1)) != 0 or int(exp.get("outcome_columns_projected", -1)) != 0:
        raise CoreV2GuardError("POST_2023_ROWS_MATERIALIZED", json.dumps(exp))
    if exp.get("legacy_core_v1_tests_executed") or exp.get("live_monitor_imported_or_accessed") or exp.get("data_adapter_imported_or_accessed"):
        raise CoreV2GuardError("FORBIDDEN_LEGACY_EXEC_OR_ACCESS", json.dumps(exp))
    guard_cutoff_shanghai(int(exp["max_timestamp_shanghai_accessed"]), context="verify_exposure_max_ts")

    # 5. Verify all 17/17 assertions & tightened test_14 tolerance & ADV-CP1-GEM-01 access log
    if int(a17.get("n_total", -1)) != 17 or int(a17.get("n_passed", -1)) != 17 or not a17.get("all_17_passed"):
        raise CoreV2GuardError("ASSERTION_17_FAILED", f"passed={a17.get('n_passed')}/{a17.get('n_total')}")
    for item in a17.get("assertions", []):
        if not (item.get("passed") and item.get("synthetic_passed") and item.get("real_d10_passed")):
            raise CoreV2GuardError("ASSERTION_17_FAILED", item.get("test_id", "unknown"))
        if not (item.get("negative_mutation") or {}).get("caught"):
            raise CoreV2GuardError("NEGATIVE_MUTATION_NOT_CAUGHT", item.get("test_id", "unknown"))

    t14_blk = reg["deep_analyses"]["test_14_martingale_zero_mean_analysis"]
    t14_con = t14_blk["core_v2_tightened_contract"]
    if float(t14_con["tol_mean_x2_r"]) > 0.05 + 1e-12 or float(t14_con["tol_abs_z_x2"]) > 2.5 + 1e-12 or int(t14_con["n_seeds"]) < 32:
        raise CoreV2GuardError("TEST_14_TOLERANCE_LOOSENED", json.dumps(t14_con))
    for k14 in ("synthetic_martingale_32seed", "real_d10_czce_oi_32seed", "real_d10_dce_p_32seed"):
        r14 = t14_blk[k14]
        if (
            abs(float(r14["mean_nostop_r"])) > 1e-12
            or abs(float(r14["mean_x2_r"])) > 0.05
            or abs(float(r14["z_x2"])) > 2.5
            or not r14.get("passed")
        ):
            raise CoreV2GuardError("TEST_14_THRESHOLD_BREACH", f"{k14}:{json.dumps(r14)}")

    for ar in reg.get("real_parquet_pushdown_access_log", []):
        guard_d10_symbol(ar["symbol"], context="verify_parquet_log")
        if int(ar.get("post_2023_rows_materialized", -1)) != 0:
            raise CoreV2GuardError("POST_2023_ROWS_MATERIALIZED", json.dumps(ar))
        if int(ar.get("max_ts_shanghai", D_CUTOFF_SHANGHAI_EXCLUSIVE)) >= D_CUTOFF_SHANGHAI_EXCLUSIVE:
            raise CoreV2GuardError("CUTOFF_EXCEEDS_D_CEILING", json.dumps(ar))
        guard_raw_parquet_columns(ar.get("columns_projected", []), context="verify_parquet_log")
        if ar.get("outcome_columns_projected"):
            raise CoreV2GuardError("FORBIDDEN_OUTCOME_COLUMN", json.dumps(ar))

    # 6. Verify file_access_trace.jsonl line by line
    trace_path = os.path.join(ev, "file_access_trace.jsonl")
    with open(trace_path, "r", encoding="utf-8") as f_t:
        trace_raw = f_t.read()
    for tok in HOST_PERSONAL_TOKENS:
        if tok in trace_raw:
            raise CoreV2GuardError("HOST_PERSONAL_PATH_LEAK", f"token={tok} in file_access_trace.jsonl")
    trace_rows = [json.loads(ln) for ln in trace_raw.splitlines() if ln.strip()]
    req_keys = ("pid", "ppid", "role", "event", "target", "allowed", "reason", "ts_utc")
    for row in trace_rows:
        for rk in req_keys:
            if rk not in row:
                raise CoreV2GuardError("TRACE_SCHEMA_INVALID", f"missing {rk}")
        if (not str(row["role"]).startswith("sentinel_")) and (not row["allowed"]):
            raise CoreV2GuardError("PRODUCTION_FORBIDDEN_OPEN_IN_TRACE", json.dumps(row))
    if not any(r["role"] == "parent" for r in trace_rows) or not any(r["role"] == "child_parquet_worker" for r in trace_rows):
        raise CoreV2GuardError("MISSING_PARENT_OR_CHILD_TRACE_EVENTS", "expected both parent and child_parquet_worker")
    if sum(1 for r in trace_rows if str(r["role"]).startswith("sentinel_") and not r["allowed"]) < 4:
        raise CoreV2GuardError("INSUFFICIENT_SENTINEL_BLOCKED_EVENTS", "expected >= 4 blocked sentinel events")

    # 7. Offline live replay of all 14 synthetic sentinels (when requested)
    if replay_sentinels:
        s_res = run_14_synthetic_sentinels(src_dir=os.path.join(bdir, "src"), trace_path="")
        configure_runtime_auditor(enabled=False)
        if not s_res["all_passed"] or s_res["n_sentinels"] < 14:
            raise CoreV2GuardError("OFFLINE_SENTINEL_REPLAY_FAILED", json.dumps(s_res))

    # 8. Byte-exact re-render verification for core_compatibility.md & REPORT.md + JSON number check
    compat_path = os.path.join(ev, "core_compatibility.md")
    rep_path = os.path.join(ev, "REPORT.md")
    exp_compat = render_core_compatibility_markdown(bdir)
    act_compat = open(compat_path, "r", encoding="utf-8").read()
    if act_compat != exp_compat:
        raise CoreV2GuardError("CORE_COMPATIBILITY_MD_DRIFT", "evidence/core_compatibility.md drifted from JSON")
    exp_rep = render_report_markdown(bdir)
    act_rep = open(rep_path, "r", encoding="utf-8").read()
    if act_rep != exp_rep:
        raise CoreV2GuardError("REPORT_MD_DRIFT_FROM_JSON", "evidence/REPORT.md drifted from JSON")

    # 9. Zero forbidden sys.modules in verifier process
    sm_res = audit_sys_modules("verify_02a_end")

    return {
        "verified": True,
        "ast_files_audited": ast_res["audited_count"],
        "assertions_17_verified": a17["n_passed"],
        "sentinels_14_replayed": replay_sentinels,
        "trace_events_verified": len(trace_rows),
        "parquet_reads_verified": len(reg["real_parquet_pushdown_access_log"]),
        "report_md_byte_exact": True,
        "core_compatibility_md_byte_exact": True,
        "sys_modules_clean": sm_res["passed"],
    }


def _rehash_json(path: str, hash_key: str, mutator: Callable[[Dict[str, Any]], None]) -> None:
    doc = _load_json(path)
    mutator(doc)
    body = {k: v for k, v in doc.items() if k != hash_key}
    doc[hash_key] = canonical_hash(body)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _patch_json(path: str, updates: Dict[str, Any]) -> None:
    doc = _load_json(path)
    doc.update(updates)
    with open(path, "w", encoding="utf-8") as f:
        f.write(json.dumps(doc, indent=2, sort_keys=True, ensure_ascii=False) + "\n")


def _append_text(path: str, text: str) -> None:
    with open(path, "a", encoding="utf-8") as f:
        f.write(text)


def run_tamper_suite(bundle_dir: str, tmp_dir: str) -> Dict[str, Any]:
    bdir = os.path.abspath(bundle_dir)
    troot = os.path.abspath(tmp_dir)
    if os.path.exists(troot):
        shutil.rmtree(troot)
    os.makedirs(troot, exist_ok=True)

    def copy_min_bundle(case_id: str) -> str:
        dst = os.path.join(troot, case_id)
        os.makedirs(dst, exist_ok=True)
        for fn in ("PROTOCOL.json", "INPUT_MANIFEST.json", "EXPOSURE.json", "FOLD_PROOF.json"):
            shutil.copy2(os.path.join(bdir, fn), os.path.join(dst, fn))
        for sub in ("src", "tests", "evidence"):
            shutil.copytree(
                os.path.join(bdir, sub),
                os.path.join(dst, sub),
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
            )
        return dst

    def _sync_checks_hashes(d: str) -> None:
        a17 = _load_json(os.path.join(d, "evidence/assertions_17.json"))
        reg = _load_json(os.path.join(d, "evidence/regression_diff.json"))
        _rehash_json(
            os.path.join(d, "evidence/checks.json"),
            "checks_hash",
            lambda c: c.update({
                "assertions_17_hash": a17["assertions_hash"],
                "regression_diff_hash": reg["regression_hash"],
            }),
        )

    cases: List[tuple[str, str, Callable[[str], None]]] = [
        (
            "TAMP_01_ASSERTION_17_FAIL",
            "ASSERTION_17_FAILED",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/assertions_17.json"),
                    "assertions_hash",
                    lambda x: (x["assertions"][1].__setitem__("passed", False), x.__setitem__("n_passed", 16), x.__setitem__("all_17_passed", False)),
                ),
                _sync_checks_hashes(d),
            ),
        ),
        (
            "TAMP_02_ERASE_LEGACY_BLOCKED_STATUS",
            "LEGACY_SUITE_STATUS_TAMPERED",
            lambda d: _rehash_json(
                os.path.join(d, "evidence/checks.json"),
                "checks_hash",
                lambda x: x.__setitem__("legacy_suite_status", "PASSED_ALL_17"),
            ),
        ),
        (
            "TAMP_03_ERASE_DCE_P_INC_E01_S2_01",
            "MISSING_DCE_P_INC_E01_S2_01",
            lambda d: _rehash_json(
                os.path.join(d, "evidence/checks.json"),
                "checks_hash",
                lambda x: x["historical_incident_footnote"].__setitem__("incident_id", "ERASED"),
            ),
        ),
        (
            "TAMP_04_POST_2023_CUTOFF_LEAK",
            "CUTOFF_EXCEEDS_D_CEILING",
            lambda d: _patch_json(os.path.join(d, "EXPOSURE.json"), {"max_timestamp_shanghai_accessed": D_CUTOFF_SHANGHAI_EXCLUSIVE}),
        ),
        (
            "TAMP_05_T5_SYMBOL_IN_EXPOSURE",
            "FORBIDDEN_T5_SYMBOL",
            lambda d: _patch_json(os.path.join(d, "EXPOSURE.json"), {"symbols_accessed": ["CFFEX.IM"]}),
        ),
        (
            "TAMP_06_NON_D10_SYMBOL_IN_EXPOSURE",
            "SYMBOL_NOT_IN_D10_WHITELIST",
            lambda d: _patch_json(os.path.join(d, "EXPOSURE.json"), {"symbols_accessed": ["SHFE.rb"]}),
        ),
        (
            "TAMP_07_POST_2023_ROW_IN_ACCESS_LOG",
            "POST_2023_ROWS_MATERIALIZED",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/regression_diff.json"),
                    "regression_hash",
                    lambda x: x["real_parquet_pushdown_access_log"][0].__setitem__("post_2023_rows_materialized", 1),
                ),
                _sync_checks_hashes(d),
            ),
        ),
        (
            "TAMP_08_OUTCOME_COLUMN_IN_ACCESS_LOG",
            "FORBIDDEN_OUTCOME_COLUMN",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/regression_diff.json"),
                    "regression_hash",
                    lambda x: x["real_parquet_pushdown_access_log"][0]["columns_projected"].append("y_label"),
                ),
                _sync_checks_hashes(d),
            ),
        ),
        (
            "TAMP_09_PRODUCTION_FORBIDDEN_OPEN_IN_TRACE",
            "PRODUCTION_FORBIDDEN_OPEN_IN_TRACE",
            lambda d: _append_text(
                os.path.join(d, "evidence/file_access_trace.jsonl"),
                json.dumps({
                    "pid": 1, "ppid": 0, "role": "parent", "event": "open",
                    "target": "<REPO>/research-ui/data_adapter.py", "allowed": False,
                    "blocked": True, "reason": "FORBIDDEN_TOKEN:data_adapter.py",
                    "ts_utc": "2026-12-18T00:00:00Z",
                }) + "\n",
            ),
        ),
        (
            "TAMP_10_HOST_PERSONAL_PATH_IN_TRACE",
            "HOST_PERSONAL_PATH_LEAK",
            lambda d: _append_text(
                os.path.join(d, "evidence/file_access_trace.jsonl"),
                json.dumps({
                    "pid": 1, "ppid": 0, "role": "parent", "event": "open",
                    "target": "/" + "Users" + "/leaked/secret.txt", "allowed": True,
                    "blocked": False, "reason": "leaked", "ts_utc": "2026-12-18T00:00:00Z",
                }) + "\n",
            ),
        ),
        (
            "TAMP_11_LOOSEN_TEST_14_TOLERANCE",
            "TEST_14_TOLERANCE_LOOSENED",
            lambda d: (
                _rehash_json(
                    os.path.join(d, "evidence/regression_diff.json"),
                    "regression_hash",
                    lambda x: x["deep_analyses"]["test_14_martingale_zero_mean_analysis"]["core_v2_tightened_contract"].__setitem__("tol_mean_x2_r", 0.15),
                ),
                _sync_checks_hashes(d),
            ),
        ),
        (
            "TAMP_12_FORBIDDEN_SOCKET_IMPORT_IN_CORE_V2",
            "FORBIDDEN_IMPORT_AST",
            lambda d: _append_text(os.path.join(d, "src/core_v2/features.py"), "\nimport socket\n"),
        ),
        (
            "TAMP_13_REPORT_MD_NUMBER_DRIFT",
            "REPORT_MD_DRIFT_FROM_JSON",
            lambda d: _append_text(os.path.join(d, "evidence/REPORT.md"), "\n- Drifted metric: `98765.43`\n"),
        ),
        (
            "TAMP_14_CORE_COMPATIBILITY_MD_DRIFT",
            "CORE_COMPATIBILITY_MD_DRIFT",
            lambda d: _append_text(os.path.join(d, "evidence/core_compatibility.md"), "\n<!-- tampered -->\n"),
        ),
        (
            "TAMP_15_CORE_V2_SOURCE_SHA_DRIFT",
            "CORE_V2_SOURCE_SHA_MISMATCH",
            lambda d: _append_text(os.path.join(d, "src/core_v2/features.py"), "\n# silent_tamper_comment\n"),
        ),
    ]

    results: List[Dict[str, Any]] = []
    for cid, exp_code, mut_fn in cases:
        cdir = copy_min_bundle(cid)
        mut_fn(cdir)
        actual_code = "NONE"
        try:
            verify_bundle(cdir, replay_sentinels=False)
        except CoreV2GuardError as exc:
            actual_code = exc.code
        results.append({
            "tamper_id": cid,
            "expected_reject": exp_code,
            "actual_reject": actual_code,
            "passed": actual_code == exp_code,
        })

    shutil.rmtree(troot, ignore_errors=True)
    n_passed = sum(1 for r in results if r["passed"])
    return {
        "schema_version": "EV02_02A_TAMPER_SUITE_V1",
        "n_cases": len(results),
        "n_passed": n_passed,
        "all_passed": n_passed == len(results) and len(results) >= 12,
        "cases": results,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Pure-stdlib offline verifier and 14-case tamper suite for EV02 02a.")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", default=".")

    p_tmp = sub.add_parser("tamper-test")
    p_tmp.add_argument("--bundle-dir", default=".")
    p_tmp.add_argument("--tmp-dir", default="tmp/tamper_check")
    p_tmp.add_argument("--write-evidence", action="store_true")

    args = ap.parse_args(argv)
    bdir = os.path.abspath(args.bundle_dir)
    if args.cmd == "verify":
        res = verify_bundle(bdir, replay_sentinels=True)
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "tamper-test":
        res = run_tamper_suite(bdir, os.path.join(bdir, args.tmp_dir) if not os.path.isabs(args.tmp_dir) else args.tmp_dir)
        if args.write_evidence:
            out_p = os.path.join(bdir, "evidence", "tamper_test_results.json")
            with open(out_p, "w", encoding="utf-8") as f:
                f.write(json.dumps(res, indent=2, sort_keys=True, ensure_ascii=False) + "\n")
        print(json.dumps(res, indent=2))
        return 0 if res["all_passed"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
