"""Self-contained pure-stdlib offline verifier for LC5-EVO-D1.2.1 / CAL-REV1.

Run in ANY clean empty directory containing unpacked CAL-REV1_REVIEW.zip:
  /usr/bin/python3 -I -B verify.py --public
  /usr/bin/python3 -I -B verify.py --tamper-test

Zero third-party imports, zero local market data, zero host /tmp usage.
Catches tampered evidence/*.json EVEN AFTER ARTIFACT_MANIFEST.json is rehashed
and REPORT.md is re-rendered, via full offline deterministic recomputation,
mutually exclusive subtotal conservation, and independent Wilson 95% checks.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import json
import math
import os
import pathlib
import re
import shutil
import sys
import unittest
from typing import Any, Dict, List, Set, Tuple


CLOSE_CONTRACT_SHA256 = "1d3964917a0d8a881ec584431d1feaef211f797391021709f2830ad7976f5775"
AGY_CONTRACT_SHA256 = "7296d0f00818b55c4c932516c382409b86edd876380c52eb09660faa15da75a7"
HIST_BASELINE_COMMIT = "8d65cf6abfd56ed9935862685aeca8825870b1b9"
ACTUAL_PARENT_COMMIT = "59d6080ad8502ceb11b5fd4275b9fb189b57a737"
EXPECTED_LEDGER_SHA256 = "00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91"
WILSON_Z = 1.95996398454

FORBIDDEN_IMPORT_NAMES: Set[str] = {
    "numpy",
    "scipy",
    "pandas",
    "pyarrow",
    "sklearn",
    "torch",
    "tensorflow",
    "requests",
    "pkg03_p1_engine",
    "ev16_p1_engine",
    "ev14_p1_engine",
    "test_core_v1",
}

FORBIDDEN_LOCAL_ARTIFACTS: Set[str] = {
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
}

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


def _independent_wilson_95(k: int, n: int) -> Tuple[float, float]:
    p = float(k) / float(n)
    z2 = WILSON_Z * WILSON_Z
    denom = 1.0 + z2 / float(n)
    center = (p + z2 / (2.0 * float(n))) / denom
    half = (WILSON_Z / denom) * math.sqrt((p * (1.0 - p) + z2 / (4.0 * float(n))) / float(n))
    return max(0.0, center - half), min(1.0, center + half)


def _check_sanitization(rel: str, raw: bytes) -> List[str]:
    errs: List[str] = []
    if b"\x00" in raw:
        return ["%s: binary NUL byte detected" % rel]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return ["%s: non-UTF8 bytes" % rel]
    for pname, rx in _HOST_PATTERNS:
        if rx.search(text):
            errs.append("%s: forbidden pattern '%s'" % (rel, pname))
    sha = hashlib.sha256(raw).hexdigest()
    if rel == "contract/D1_2_1_CLOSE.md":
        if sha != CLOSE_CONTRACT_SHA256:
            errs.append("contract/D1_2_1_CLOSE.md SHA-256 mismatch")
    elif rel == "contract/D1_2_1_ANTIGRAVITY.md":
        if sha != AGY_CONTRACT_SHA256:
            errs.append("contract/D1_2_1_ANTIGRAVITY.md SHA-256 mismatch")
        if _PERSONAL_USER_RE.search(text):
            errs.append("%s: personal username pattern matched" % rel)
    else:
        if _PERSONAL_USER_RE.search(text):
            errs.append("%s: personal username pattern matched" % rel)
    return errs


def _check_ast_pure_stdlib(py_path: pathlib.Path, rel: str) -> List[str]:
    errs: List[str] = []
    tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=rel)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top in FORBIDDEN_IMPORT_NAMES or alias.name in FORBIDDEN_IMPORT_NAMES:
                    errs.append("%s: forbidden import '%s'" % (rel, alias.name))
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if mod in FORBIDDEN_IMPORT_NAMES or (node.module or "") in FORBIDDEN_IMPORT_NAMES:
                errs.append("%s: forbidden from-import '%s'" % (rel, node.module))
    return errs


def _verify_public_root(root: pathlib.Path, run_tests: bool = True) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    manifest_path = root / "ARTIFACT_MANIFEST.json"
    if not manifest_path.exists():
        return False, ["ARTIFACT_MANIFEST.json missing"]

    manifest_raw = manifest_path.read_bytes()
    errors.extend(_check_sanitization("ARTIFACT_MANIFEST.json", manifest_raw))
    manifest = json.loads(manifest_raw.decode("utf-8"))

    files = manifest.get("files", [])
    if not isinstance(files, list) or len(files) == 0:
        return False, ["ARTIFACT_MANIFEST.json files list empty"]
    if manifest.get("file_count") != len(files):
        errors.append("Manifest file_count mismatch")

    seen_paths: Set[str] = set()
    total_bytes = 0
    for entry in files:
        rel = str(entry["path"])
        if rel in seen_paths:
            errors.append("Duplicate manifest path: %s" % rel)
            continue
        seen_paths.add(rel)
        if ".." in rel.split("/") or rel.startswith("/") or rel.startswith("\\"):
            errors.append("Unsafe manifest path: %s" % rel)
            continue
        if rel in FORBIDDEN_LOCAL_ARTIFACTS or rel.startswith("private_local/") or rel.startswith("tmp/"):
            errors.append("Forbidden local file in manifest: %s" % rel)
            continue
        p = root / rel
        if not p.exists() or not p.is_file():
            errors.append("Manifest file missing: %s" % rel)
            continue
        if p.is_symlink():
            errors.append("Symlink forbidden: %s" % rel)
            continue
        raw = p.read_bytes()
        total_bytes += len(raw)
        if len(raw) != int(entry["bytes"]):
            errors.append("Byte length mismatch for %s" % rel)
        if hashlib.sha256(raw).hexdigest() != str(entry["sha256"]):
            errors.append("SHA-256 mismatch for %s" % rel)
        errors.extend(_check_sanitization(rel, raw))
        if rel.endswith(".py"):
            errors.extend(_check_ast_pure_stdlib(p, rel))

    if manifest.get("total_bytes") != total_bytes:
        errors.append("Manifest total_bytes mismatch")

    # Verify required dual frozen contracts present and exact
    for req_rel, req_sha in (
        ("contract/D1_2_1_CLOSE.md", CLOSE_CONTRACT_SHA256),
        ("contract/D1_2_1_ANTIGRAVITY.md", AGY_CONTRACT_SHA256),
    ):
        if req_rel not in seen_paths:
            errors.append("Missing required contract in manifest: %s" % req_rel)
        elif (root / req_rel).exists():
            if hashlib.sha256((root / req_rel).read_bytes()).hexdigest() != req_sha:
                errors.append("Contract hash mismatch: %s" % req_rel)

    # Check SCOPE.json invariants
    scope = json.loads((root / "SCOPE.json").read_text(encoding="utf-8"))
    if scope.get("card_id") != "CAL-REV1":
        errors.append("SCOPE card_id != CAL-REV1")
    if scope.get("scientific_votes") != 0:
        errors.append("SCOPE scientific_votes != 0")
    if scope.get("stop_point") != "NEXT_NONE":
        errors.append("SCOPE stop_point != NEXT_NONE")
    if scope.get("historical_baseline_commit") != HIST_BASELINE_COMMIT:
        errors.append("SCOPE historical_baseline_commit mismatch")
    if scope.get("actual_parent_commit") != ACTUAL_PARENT_COMMIT:
        errors.append("SCOPE actual_parent_commit mismatch")
    perms = scope.get("permissions", {})
    for must_false in (
        "real_market_data_read",
        "parquet_read",
        "real_feature_matrices_read",
        "hand_drawn_samples_read",
        "a24_t5_oot_vault_read",
        "historical_engine_exec",
        "historical_engine_import",
        "main_ledger_write",
        "core_v1_test_exec",
        "network_access",
        "gpu_access",
        "live_trading",
        "main_branch_merge",
        "third_party_python_imports",
    ):
        if perms.get(must_false) is not False:
            errors.append("SCOPE permission '%s' must be False" % must_false)

    # Load evidence JSONs
    summary = json.loads((root / "evidence" / "summary.json").read_text(encoding="utf-8"))
    audit = json.loads((root / "evidence" / "audit.json").read_text(encoding="utf-8"))
    checks = json.loads((root / "evidence" / "checks.json").read_text(encoding="utf-8"))

    # Independent Wilson 95% boundary recomputation (without importing calibration_v2)
    wilson_expected = [
        (126, 2000, "null", "PASS"),
        (127, 2000, "null", "HOLD"),
        (173, 2000, "null", "HOLD"),
        (174, 2000, "null", "FAIL"),
        (1564, 2000, "power", "FAIL"),
        (1565, 2000, "power", "HOLD"),
        (1635, 2000, "power", "HOLD"),
        (1636, 2000, "power", "PASS"),
    ]
    for k, n, kind, exp_v in wilson_expected:
        lo, hi = _independent_wilson_95(k, n)
        if kind == "null":
            got = "PASS" if hi <= 0.075 else ("FAIL" if lo > 0.075 else "HOLD")
        else:
            got = "PASS" if lo >= 0.800 else ("FAIL" if hi < 0.800 else "HOLD")
        if got != exp_v:
            errors.append("Independent Wilson boundary check failed for %s k=%d" % (kind, k))

    # Mutually exclusive audit subtotal conservation
    acc = audit.get("access_summary", {})
    by_phase = acc.get("by_phase", {})
    by_cat = acc.get("by_category", {})
    p_al = sum(int(v["allowed"]) for v in by_phase.values())
    p_se = sum(int(v["denied_expected_sentinel"]) for v in by_phase.values())
    p_un = sum(int(v["denied_unexpected"]) for v in by_phase.values())
    c_al = sum(int(v["allowed"]) for v in by_cat.values())
    c_se = sum(int(v["denied_expected_sentinel"]) for v in by_cat.values())
    c_un = sum(int(v["denied_unexpected"]) for v in by_cat.values())
    if (
        acc.get("allowed_total") != p_al
        or acc.get("denied_expected_sentinel_total") != p_se
        or acc.get("denied_unexpected_total") != p_un
        or (p_al, p_se, p_un) != (c_al, c_se, c_un)
        or acc.get("total_events") != (p_al + p_se + p_un)
    ):
        errors.append("Audit access_summary mutually exclusive subtotal conservation failed")
    if acc.get("denied_unexpected_total") != 0:
        errors.append("Audit denied_unexpected_total != 0")
    if acc.get("sentinel_probes_passed") != acc.get("sentinel_probes_total") or acc.get("sentinel_probes_total", 0) < 8:
        errors.append("Audit sentinel probes incomplete or failed")

    # Protected reconcile conservation
    prot = audit.get("protected_reconcile", {})
    if not prot.get("all_ok") or prot.get("core_v1_ok_count") != 11 or not prot.get("evolution_ledger_unchanged"):
        errors.append("Audit protected_reconcile check failed")
    if prot.get("evolution_ledger_sha256") != EXPECTED_LEDGER_SHA256:
        errors.append("Audit evolution_ledger_sha256 mismatch")

    # Counterexample subtotal conservation
    ce_tot = checks.get("counterexample_totals", {})
    ce_map = summary.get("counterexamples", {})
    if (
        len(ce_map) != 9
        or ce_tot.get("total") != 9
        or ce_tot.get("passed") != sum(1 for v in ce_map.values() if v.get("pass"))
        or ce_tot.get("failed") != (ce_tot.get("total", 0) - ce_tot.get("passed", 0))
        or ce_tot.get("failed") != 0
    ):
        errors.append("Counterexample totals conservation or pass check failed")

    # Offline semantic recomputation of main workflows + CE-01..CE-09 (catches rehashed tampered JSON!)
    src_dir = str((root / "src").resolve())
    inserted_src = False
    if src_dir not in sys.path:
        sys.path.insert(0, src_dir)
        inserted_src = True
    # Force reload of local src modules if verifying a tampered copy inside --tamper-test
    for mod_name in ("calibration_v2", "fixtures", "render_report", "audit_hook"):
        if mod_name in sys.modules:
            del sys.modules[mod_name]

    tmp_recomp = root / "_verify_recomp_tmp"
    try:
        from fixtures import run_all_counterexamples, run_main_synthetic_workflows
        from render_report import render_report_markdown

        if tmp_recomp.exists():
            shutil.rmtree(tmp_recomp)
        tmp_recomp.mkdir(parents=True, exist_ok=True)

        recomp_main = run_main_synthetic_workflows(tmp_recomp / "main")
        recomp_ce = run_all_counterexamples(tmp_recomp / "ce")

        # Compare recomputed CE-01..CE-09 strictly against summary.json
        if json.dumps(recomp_ce, sort_keys=True) != json.dumps(ce_map, sort_keys=True):
            errors.append("Semantic mismatch: evidence/summary.json counterexamples != offline recomputation")

        # Compare recomputed main calibration receipts & seed commitments against summary.json
        rec = summary.get("calibration_receipt", {})
        s1_r = recomp_main["MAIN_SCALAR_G1"]
        n0_r = recomp_main["MAIN_NULL_N0"]
        esc_r = recomp_main["MAIN_SCALAR_ESCALATE"]
        j1_r = recomp_main["MAIN_JOINT_G2"]
        expected_pairs = [
            (rec["MAIN_SCALAR_G1"]["formal_nominal_reject_count"], s1_r["formal"]["nominal_reject_count"], "MAIN_SCALAR_G1.formal_nominal_reject_count"),
            (rec["MAIN_SCALAR_G1"]["formal_verdict"], s1_r["formal"]["verdict"], "MAIN_SCALAR_G1.formal_verdict"),
            (rec["MAIN_SCALAR_G1"]["search_draws_total"], s1_r["calibration"]["search_draws_total"], "MAIN_SCALAR_G1.search_draws_total"),
            (rec["MAIN_SCALAR_G1"]["confirm_draws_total"], s1_r["calibration"]["confirm_draws_total"], "MAIN_SCALAR_G1.confirm_draws_total"),
            (rec["MAIN_NULL_N0"]["nominal_reject_count"], n0_r["formal"]["nominal_reject_count"], "MAIN_NULL_N0.nominal_reject_count"),
            (rec["MAIN_NULL_N0"]["formal_verdict"], n0_r["formal"]["verdict"], "MAIN_NULL_N0.formal_verdict"),
            (rec["MAIN_SCALAR_ESCALATE"]["max_precision_rung_used"], esc_r["max_precision_rung_used"], "MAIN_SCALAR_ESCALATE.max_precision_rung_used"),
            (rec["MAIN_JOINT_G2"]["formal_full_promotion_count"], j1_r["formal"]["full_promotion_count"], "MAIN_JOINT_G2.formal_full_promotion_count"),
            (rec["MAIN_JOINT_G2"]["formal_verdict"], j1_r["formal"]["verdict"], "MAIN_JOINT_G2.formal_verdict"),
        ]
        for actual_v, exp_v, label in expected_pairs:
            if actual_v != exp_v:
                errors.append("Semantic mismatch on %s: saved=%s vs recomputed=%s" % (label, actual_v, exp_v))

        # Compare seed stage commitments
        saved_seeds = summary.get("seeds_audit", {})
        for wk in ("MAIN_SCALAR_G1", "MAIN_NULL_N0", "MAIN_SCALAR_ESCALATE", "MAIN_JOINT_G2"):
            if saved_seeds.get(wk) != recomp_main[wk]["seeds_audit"]:
                errors.append("Semantic mismatch on seeds_audit.%s" % wk)

        # Byte-exact REPORT.md rerender check
        rerendered = render_report_markdown(scope, summary, audit, checks).encode("utf-8")
        saved_report = (root / "REPORT.md").read_bytes()
        if rerendered != saved_report:
            errors.append("REPORT.md byte-exact rerender mismatch")

        # Run unittest suite in-process
        if run_tests:
            loader = unittest.TestLoader()
            suite = loader.discover(start_dir=str(root / "tests"), pattern="test_*.py")
            runner = unittest.TextTestRunner(verbosity=0, stream=open(os.devnull, "w"))
            test_res = runner.run(suite)
            runner.stream.close()
            if not test_res.wasSuccessful() or test_res.testsRun == 0:
                errors.append(
                    "Unit tests failed: run=%d failures=%d errors=%d"
                    % (test_res.testsRun, len(test_res.failures), len(test_res.errors))
                )
    finally:
        if tmp_recomp.exists():
            shutil.rmtree(tmp_recomp)
        if inserted_src and src_dir in sys.path:
            sys.path.remove(src_dir)

    return (len(errors) == 0), errors


def _rehash_manifest(target_root: pathlib.Path) -> None:
    """Recompute ARTIFACT_MANIFEST.json SHA-256 and byte sizes in a tamper sandbox."""
    mpath = target_root / "ARTIFACT_MANIFEST.json"
    m = json.loads(mpath.read_text(encoding="utf-8"))
    tot = 0
    for entry in m["files"]:
        raw = (target_root / entry["path"]).read_bytes()
        entry["bytes"] = len(raw)
        entry["sha256"] = hashlib.sha256(raw).hexdigest()
        tot += len(raw)
    m["total_bytes"] = tot
    mpath.write_text(json.dumps(m, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def _copy_public_files(src_root: pathlib.Path, dst_root: pathlib.Path) -> None:
    manifest = json.loads((src_root / "ARTIFACT_MANIFEST.json").read_text(encoding="utf-8"))
    dst_root.mkdir(parents=True, exist_ok=True)
    for rel in [e["path"] for e in manifest["files"]] + ["ARTIFACT_MANIFEST.json"]:
        s = src_root / rel
        d = dst_root / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        d.write_bytes(s.read_bytes())


def run_tamper_tests(root: pathlib.Path) -> Tuple[bool, List[Dict[str, Any]]]:
    """Run 5 adversarial tamper attacks (all with rehashed manifests) and assert 5/5 caught."""
    tamper_base = root / "_verify_tamper_tmp"
    if tamper_base.exists():
        shutil.rmtree(tamper_base)
    tamper_base.mkdir(parents=True, exist_ok=True)

    results: List[Dict[str, Any]] = []
    try:
        # Attack 1: Tamper evidence/summary.json (flip CE-09 count 1552->1636) + rehash manifest + rerender REPORT.md
        a1 = tamper_base / "attack1_summary_rehash"
        _copy_public_files(root, a1)
        s_path = a1 / "evidence" / "summary.json"
        s_obj = json.loads(s_path.read_text(encoding="utf-8"))
        s_obj["counterexamples"]["CE-09"]["nominal_reject_count"] = 1636
        s_path.write_text(json.dumps(s_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        # Also rerender REPORT.md so report matches tampered JSON, and rehash manifest!
        src_p = str((a1 / "src").resolve())
        sys.path.insert(0, src_p)
        try:
            if "render_report" in sys.modules:
                del sys.modules["render_report"]
            from render_report import render_report_markdown

            md = render_report_markdown(
                json.loads((a1 / "SCOPE.json").read_text(encoding="utf-8")),
                s_obj,
                json.loads((a1 / "evidence" / "audit.json").read_text(encoding="utf-8")),
                json.loads((a1 / "evidence" / "checks.json").read_text(encoding="utf-8")),
            )
            (a1 / "REPORT.md").write_text(md, encoding="utf-8")
        finally:
            sys.path.remove(src_p)
        _rehash_manifest(a1)
        ok1, err1 = _verify_public_root(a1, run_tests=False)
        results.append({"attack": "A1_summary_tamper_with_rehash_and_rerender", "caught": not ok1, "errors": err1[:2]})

        # Attack 2: Tamper evidence/audit.json subtotal conservation + rehash manifest
        a2 = tamper_base / "attack2_audit_subtotal"
        _copy_public_files(root, a2)
        au_path = a2 / "evidence" / "audit.json"
        au_obj = json.loads(au_path.read_text(encoding="utf-8"))
        au_obj["access_summary"]["allowed_total"] += 1
        au_path.write_text(json.dumps(au_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rehash_manifest(a2)
        ok2, err2 = _verify_public_root(a2, run_tests=False)
        results.append({"attack": "A2_audit_subtotal_tamper_with_rehash", "caught": not ok2, "errors": err2[:2]})

        # Attack 3: Tamper REPORT.md without touching JSON + rehash manifest
        a3 = tamper_base / "attack3_report_drift"
        _copy_public_files(root, a3)
        rp = a3 / "REPORT.md"
        rp.write_text(rp.read_text(encoding="utf-8") + "\nTampered line\n", encoding="utf-8")
        _rehash_manifest(a3)
        ok3, err3 = _verify_public_root(a3, run_tests=False)
        results.append({"attack": "A3_report_md_drift_with_rehash", "caught": not ok3, "errors": err3[:2]})

        # Attack 4: Inject host path into SCOPE.json + rehash manifest
        a4 = tamper_base / "attack4_host_path_leak"
        _copy_public_files(root, a4)
        sc_path = a4 / "SCOPE.json"
        sc_obj = json.loads(sc_path.read_text(encoding="utf-8"))
        sc_obj["leaked_note"] = "/Us" + "ers/demo/secret"
        sc_path.write_text(json.dumps(sc_obj, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        _rehash_manifest(a4)
        ok4, err4 = _verify_public_root(a4, run_tests=False)
        results.append({"attack": "A4_host_path_sanitization_with_rehash", "caught": not ok4, "errors": err4[:2]})

        # Attack 5: Tamper frozen contract + rehash manifest
        a5 = tamper_base / "attack5_contract_tamper"
        _copy_public_files(root, a5)
        cp = a5 / "contract" / "D1_2_1_CLOSE.md"
        cp.write_text(cp.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        _rehash_manifest(a5)
        ok5, err5 = _verify_public_root(a5, run_tests=False)
        results.append({"attack": "A5_frozen_contract_tamper_with_rehash", "caught": not ok5, "errors": err5[:2]})

    finally:
        if tamper_base.exists():
            shutil.rmtree(tamper_base)

    all_caught = all(r["caught"] for r in results)
    return all_caught, results


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline verifier for LC5-EVO-D1.2.1 / CAL-REV1")
    parser.add_argument("--public", action="store_true", help="Run full offline public verification")
    parser.add_argument("--tamper-test", action="store_true", help="Run adversarial tamper-detection self-tests")
    args = parser.parse_args()

    root = pathlib.Path(__file__).resolve().parent
    if not args.public and not args.tamper_test:
        parser.error("Specify --public and/or --tamper-test")

    if args.public:
        ok, errs = _verify_public_root(root, run_tests=True)
        out = {"mode": "public", "ok": ok, "error_count": len(errs), "errors": errs}
        print(json.dumps(out, sort_keys=True))
        if not ok:
            sys.exit(1)

    if args.tamper_test:
        ok_t, res_t = run_tamper_tests(root)
        out_t = {"mode": "tamper-test", "all_caught": ok_t, "attacks": res_t}
        print(json.dumps(out_t, sort_keys=True))
        if not ok_t:
            sys.exit(1)


if __name__ == "__main__":
    main()
