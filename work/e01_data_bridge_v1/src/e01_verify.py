"""Independent Step 1 verifier, zero-raw-data sanitizer, OBS-01/OBS-02 recomputation check,
and tamper detector for E01 Step 1.

Pure Python >= 3.9 standard library ONLY (zero third-party dependencies).
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    DOMESTIC_ALLOWED_10,
    FORBIDDEN_NPZ_KEYS,
    audit_first_passage_boundary_rational,
    canonical_hash,
    compare_cross_arch,
    compute_leg_0t_cost_safe,
    validate_prewarm_eval_mask,
)

FORBIDDEN_BUNDLE_PATTERNS = (
    "/Users/",
)
FORBIDDEN_RAW_DATA_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pth", ".ckpt")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_artifact_manifest(bundle_dir: Path) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    files_meta: Dict[str, Dict[str, Any]] = {}
    excluded_dirs = {"tmp", "__pycache__"}
    excluded_files = {"E01_STEP1_REVIEW.zip", "ARTIFACT_MANIFEST.json", ".DS_Store"}

    for root, dirs, files in os.walk(bundle_dir):
        dirs[:] = sorted(d for d in dirs if d not in excluded_dirs)
        for fn in sorted(files):
            if fn in excluded_files or fn.endswith(".pyc") or fn.endswith(".zip"):
                continue
            fp = Path(root) / fn
            rel = str(fp.relative_to(bundle_dir)).replace("\\", "/")
            files_meta[rel] = {"size_bytes": fp.stat().st_size, "sha256": sha256_file(fp)}

    manifest = {
        "schema_version": "E01_STEP1_ARTIFACT_MANIFEST_V1",
        "excludes": ["E01_STEP1_REVIEW.zip", "ARTIFACT_MANIFEST.json", "tmp/", "__pycache__/"],
        "file_count": len(files_meta),
        "files": files_meta,
    }
    (bundle_dir / "ARTIFACT_MANIFEST.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def verify_step1_bundle(bundle_dir: Path, check_manifest: bool = True) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    checks: Dict[str, Dict[str, Any]] = {}

    # 1. Sanitization, zero raw data files, zero symlinks, zero /Users/
    san_err: List[Dict[str, Any]] = []
    scanned = 0
    for root, dirs, files in os.walk(bundle_dir):
        dirs[:] = [d for d in dirs if d not in ("tmp", "__pycache__")]
        for d in dirs:
            if (Path(root) / d).is_symlink():
                san_err.append({"code": "SYMLINK_FORBIDDEN", "path": d})
        for fn in files:
            if fn.endswith(".zip"):
                continue
            fp = Path(root) / fn
            rel = str(fp.relative_to(bundle_dir)).replace("\\", "/")
            if fp.is_symlink():
                san_err.append({"code": "SYMLINK_FORBIDDEN", "path": rel})
                continue
            if fp.suffix.lower() in FORBIDDEN_RAW_DATA_EXTS:
                san_err.append({"code": "RAW_DATA_OR_WEIGHT_FILE_FORBIDDEN_IN_BUNDLE", "path": rel})
                continue
            if fp.suffix in (".py", ".json", ".jsonl", ".md", ".txt"):
                scanned += 1
                txt = fp.read_text(encoding="utf-8", errors="replace")
                if rel != "src/e01_verify.py":
                    for pat in FORBIDDEN_BUNDLE_PATTERNS:
                        if pat in txt:
                            san_err.append({"code": "PERSONAL_ABSOLUTE_PATH_LEAK", "path": rel, "pattern": pat})
    checks["sanitization_and_zero_raw_data"] = {"passed": len(san_err) == 0, "files_scanned": scanned, "errors": san_err[:20]}

    # 2. Manifest SHA-256 verification
    if check_manifest:
        m_err: List[Dict[str, Any]] = []
        mp = bundle_dir / "ARTIFACT_MANIFEST.json"
        if not mp.exists():
            m_err.append({"code": "MISSING_MANIFEST"})
        else:
            m = _load_json(mp)
            entries = m.get("files", {})
            if "E01_STEP1_REVIEW.zip" in entries:
                m_err.append({"code": "ZIP_SELF_IN_MANIFEST"})
            for rel, meta in sorted(entries.items()):
                fp = bundle_dir / rel
                if not fp.exists():
                    m_err.append({"code": "MANIFEST_FILE_MISSING", "path": rel})
                    continue
                if sha256_file(fp) != meta.get("sha256") or fp.stat().st_size != meta.get("size_bytes"):
                    m_err.append({"code": "MANIFEST_HASH_OR_SIZE_MISMATCH", "path": rel})
        checks["artifact_manifest"] = {"passed": len(m_err) == 0, "errors": m_err[:20]}

    # 3. Protocol, Exposure & Step-1-only verdict enforcement
    pv_err: List[Dict[str, Any]] = []
    proto = _load_json(bundle_dir / "PROTOCOL.json")
    results = _load_json(bundle_dir / "results.json")
    exposure = _load_json(bundle_dir / "EXPOSURE.json")

    if proto.get("authorized_steps") != ["STEP_1"]:
        pv_err.append({"code": "PROTOCOL_STEP_SCOPE_EXPANDED", "actual": proto.get("authorized_steps")})
    if results.get("step2_executed") is not False or results.get("step3_executed") is not False:
        pv_err.append({"code": "UNAUTHORIZED_STEP2_OR_STEP3_EXECUTION"})
    exp_verdict = {
        "engineering": "E01_STEP1_READY",
        "calibration": "CALIBRATION_NOT_RUN",
        "fill_bridge_g0": "NOT_RUN_STATIC_AUDIT_ONLY",
        "review": "PENDING_INDEPENDENT_REVIEW",
    }
    if results.get("verdict") != exp_verdict:
        pv_err.append({"code": "FORBIDDEN_OR_INFLATED_VERDICT", "expected": exp_verdict, "actual": results.get("verdict")})
    for k in ("real_ohlc_rows_read", "real_subbar_rows_read", "real_2024_plus_rows_read", "npz_payload_bytes_read", "npz_im_member_opens", "npz_im_bytes_read", "transfer_5_symbols_accessed", "gold_silver_accessed", "global_ledger_writes"):
        if exposure.get(k) != 0:
            pv_err.append({"code": "EXPOSURE_ZERO_PAYLOAD_BREACH", "field": k, "value": exposure.get(k)})
    checks["protocol_exposure_and_verdict"] = {"passed": len(pv_err) == 0, "errors": pv_err[:20]}

    # 4. data_access_log.jsonl strict zero-payload & allowed-mode audit
    dal_err: List[Dict[str, Any]] = []
    dal_path = bundle_dir / "data_access_log.jsonl"
    allowed_modes = {
        "PARQUET_FOOTER_ONLY",
        "ZIP_CENTRAL_DIR_AND_ALLOWED_NPY_HEADER_ONLY",
        "CONT_QUOTES_CALENDAR_MANIFEST_NO_OHLC",
        "STATIC_AST_SOURCE_ONLY",
    }
    dal_rows = [json.loads(ln) for ln in dal_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not dal_rows:
        dal_err.append({"code": "EMPTY_DATA_ACCESS_LOG"})
    for idx, row in enumerate(dal_rows):
        if row.get("operation_mode") not in allowed_modes:
            dal_err.append({"code": "DISALLOWED_STEP1_OPERATION_MODE", "idx": idx, "mode": row.get("operation_mode")})
        for zf_key in ("ohlc_rows_read", "data_rows_materialized", "post_2023_rows_materialized", "npz_payload_bytes_read", "im_bytes_read"):
            if row.get(zf_key, 0) != 0:
                dal_err.append({"code": "NONZERO_PAYLOAD_READ_IN_STEP1", "idx": idx, "field": zf_key, "val": row.get(zf_key)})
        src_p = str(row.get("source_path", ""))
        if any(bad in src_p for bad in ("CFFEX_IM", "CZCE_SH", "GFEX_lc", "SHFE_ao", "SHFE_br", "SHFE_au", "SHFE_ag", "mt4")):
            dal_err.append({"code": "FORBIDDEN_SYMBOL_OR_MARKET_IN_ACCESS_LOG", "idx": idx, "source": src_p})
    checks["data_access_log_zero_payload"] = {"passed": len(dal_err) == 0, "entries_checked": len(dal_rows), "errors": dal_err[:20]}

    # 5. source_manifest.json hash & zero-I/M check
    sm_err: List[Dict[str, Any]] = []
    sm = _load_json(bundle_dir / "source_manifest.json")
    sm_copy = dict(sm)
    saved_h = sm_copy.pop("manifest_hash", None)
    if canonical_hash(sm_copy) != saved_h:
        sm_err.append({"code": "SOURCE_MANIFEST_HASH_MISMATCH"})
    if sm.get("tq_pro_archive_d10", {}).get("whitelisted_symbols_scanned") != list(DOMESTIC_ALLOWED_10):
        sm_err.append({"code": "WHITELIST_10_MISMATCH"})
    lc = sm.get("local_cache", {})
    if lc.get("total_im_member_opens") != 0 or lc.get("total_im_bytes_read") != 0 or lc.get("total_npz_payload_bytes_read") != 0:
        sm_err.append({"code": "LOCAL_CACHE_IM_OR_PAYLOAD_BREACH"})
    checks["source_manifest_integrity"] = {"passed": len(sm_err) == 0, "errors": sm_err[:20]}

    # 6. Independent recomputation of OBS-01, OBS-02, 0t cost trap, and prewarm mask checks
    hc_err: List[Dict[str, Any]] = []
    hc = _load_json(bundle_dir / "evidence/sentinel_and_hc_synthetic_checks.json")
    hc_copy = dict(hc)
    hc_h = hc_copy.pop("checks_hash", None)
    if canonical_hash(hc_copy) != hc_h:
        hc_err.append({"code": "SYNTHETIC_HC_HASH_MISMATCH"})
    if not hc.get("all_passed", False):
        hc_err.append({"code": "SYNTHETIC_HC_NOT_ALL_PASSED"})

    # Independent OBS-01 recompute on non-dyadic scale k=13.7
    recomp_obs01 = audit_first_passage_boundary_rational(1, "100", "110", "100", "4", "4", scale_factor="13.7")
    if recomp_obs01["resolved_authoritative_state"] != "CLEAN_ADVANCE" or recomp_obs01["u_exact_fraction"] != "3/2":
        hc_err.append({"code": "OBS01_RECOMP_FAIL"})

    # Independent OBS-02 recompute
    cmp_ok = compare_cross_arch({"x": 1.0, "s": "A"}, {"x": 1.0 + 1e-12, "s": "A"})
    cmp_bad = compare_cross_arch({"x": 1.0, "s": "A"}, {"x": 1.0 + 5e-10, "s": "A"})
    if (not cmp_ok["passed"]) or cmp_bad["passed"]:
        hc_err.append({"code": "OBS02_RECOMP_FAIL"})

    # Independent 0t trap recompute
    c0 = compute_leg_0t_cost_safe(0.25, 0.25, 1.0, False, 1.03, legacy_primary_1t_preset_price=1.2575)
    if not c0["legacy_1t_preset_trap_detected"]:
        hc_err.append({"code": "COST_0T_TRAP_RECOMP_FAIL"})

    checks["obs01_obs02_and_hc_recompute"] = {"passed": len(hc_err) == 0, "errors": hc_err[:20]}

    # 7. Required Step 1 plan & fill_bridge audit presence
    req_err: List[Dict[str, Any]] = []
    for req_file in ("PRELOAD_ISOLATION_PLAN.md", "fill_bridge_test_domain_audit.json", "REPORT.md"):
        if not (bundle_dir / req_file).is_file():
            req_err.append({"code": "MISSING_REQUIRED_STEP1_ARTIFACT", "path": req_file})
    fb = _load_json(bundle_dir / "fill_bridge_test_domain_audit.json")
    if fb.get("core_v1_tests_executed") is not False:
        req_err.append({"code": "CORE_V1_TESTS_EXECUTED_IN_STEP1"})
    checks["step1_deliverables_and_fill_bridge_boundary"] = {"passed": len(req_err) == 0, "errors": req_err[:20]}

    all_passed = all(c["passed"] for c in checks.values())
    failed = [k for k, v in checks.items() if not v["passed"]]
    return {
        "verifier": "src/e01_verify.py",
        "bundle_passed": all_passed,
        "failed_checks": failed,
        "checks": checks,
    }


def run_step1_tamper_tests(bundle_dir: Path, tmp_root: Path) -> Dict[str, Any]:
    """Run 6 isolated tamper attacks against Step 1 bundle; ALL must fail verify_step1_bundle with non-zero exit."""
    bundle_dir = Path(bundle_dir).resolve()
    tmp_root = Path(tmp_root).resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    attacks_spec = [
        ("T01_NONZERO_OHLC_READ", "Set ohlc_rows_read=1 in data_access_log.jsonl"),
        ("T02_NONZERO_IM_OPEN", "Set total_im_member_opens=1 in source_manifest.json"),
        ("T03_INFLATE_STEP1_TO_STEP3_PASS", "Inflate results.json verdict to E01_DATA_BRIDGE_PASS"),
        ("T04_INJECT_RAW_PARQUET_IN_BUNDLE", "Drop a dummy .parquet file inside bundle"),
        ("T05_INJECT_PERSONAL_ABS_PATH", "Inject synthetic personal home absolute path into PRELOAD_ISOLATION_PLAN.md"),
        ("T06_TAMPER_PROTOCOL_SCOPE", "Expand PROTOCOL.json authorized_steps to include STEP_2"),
    ]
    out: List[Dict[str, Any]] = []
    for aid, desc in attacks_spec:
        wc = tmp_root / f"e01_tamper_{aid}"
        if wc.exists():
            shutil.rmtree(wc)
        shutil.copytree(bundle_dir, wc, ignore=shutil.ignore_patterns("tmp", "__pycache__", "*.zip"))

        if aid == "T01_NONZERO_OHLC_READ":
            p = wc / "data_access_log.jsonl"
            rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            rows[0]["ohlc_rows_read"] = 1
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        elif aid == "T02_NONZERO_IM_OPEN":
            p = wc / "source_manifest.json"
            d = json.loads(p.read_text(encoding="utf-8"))
            d["local_cache"]["total_im_member_opens"] = 1
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T03_INFLATE_STEP1_TO_STEP3_PASS":
            p = wc / "results.json"
            d = json.loads(p.read_text(encoding="utf-8"))
            d["verdict"]["engineering"] = "E01_DATA_BRIDGE_PASS"
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T04_INJECT_RAW_PARQUET_IN_BUNDLE":
            (wc / "evidence/leaked_raw.parquet").write_bytes(b"PAR1")
        elif aid == "T05_INJECT_PERSONAL_ABS_PATH":
            p = wc / "PRELOAD_ISOLATION_PLAN.md"
            p.write_text(p.read_text(encoding="utf-8") + "\n/Users/fake/path\n", encoding="utf-8")
        elif aid == "T06_TAMPER_PROTOCOL_SCOPE":
            p = wc / "PROTOCOL.json"
            d = json.loads(p.read_text(encoding="utf-8"))
            d["authorized_steps"] = ["STEP_1", "STEP_2"]
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")

        v_with = verify_step1_bundle(wc, check_manifest=True)
        v_no = verify_step1_bundle(wc, check_manifest=False)
        detected = (not v_with["bundle_passed"]) and (not v_no["bundle_passed"])
        out.append(
            {
                "attack_id": aid,
                "description": desc,
                "exit_code": 0 if v_with["bundle_passed"] else 2,
                "failed_checks_with_manifest": v_with["failed_checks"],
                "failed_checks_semantic_only": v_no["failed_checks"],
                "passed_tamper_test": detected,
            }
        )
        shutil.rmtree(wc)

    return {
        "schema_version": "E01_STEP1_TAMPER_TESTS_V1",
        "n_attacks": len(out),
        "n_detected": sum(1 for r in out if r["passed_tamper_test"]),
        "all_detected": all(r["passed_tamper_test"] for r in out),
        "attacks": out,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Independent verifier for E01 Step 1 bundle.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_v = sub.add_parser("verify")
    p_v.add_argument("--bundle-dir", default=".")
    p_v.add_argument("--skip-manifest", action="store_true")

    p_t = sub.add_parser("tamper-test")
    p_t.add_argument("--bundle-dir", default=".")
    p_t.add_argument("--tmp-dir", default="tmp")

    p_c = sub.add_parser("cross-arch-compare")
    p_c.add_argument("--orig-json", required=True)
    p_c.add_argument("--replay-json", required=True)
    p_c.add_argument("--atol", type=float, default=1e-10)
    p_c.add_argument("--rtol", type=float, default=1e-10)

    args = parser.parse_args(argv)
    if args.cmd == "verify":
        rep = verify_step1_bundle(Path(args.bundle_dir), check_manifest=not args.skip_manifest)
        print(json.dumps({"bundle_passed": rep["bundle_passed"], "failed_checks": rep["failed_checks"]}, indent=2))
        return 0 if rep["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_step1_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
        print(json.dumps({"all_detected": res["all_detected"], "n_detected": res["n_detected"], "n_attacks": res["n_attacks"]}, indent=2))
        return 0 if res["all_detected"] else 2
    if args.cmd == "cross-arch-compare":
        a = _load_json(Path(args.orig_json))
        b = _load_json(Path(args.replay_json))
        res = compare_cross_arch(a, b, atol=args.atol, rtol=args.rtol)
        print(json.dumps(res, indent=2))
        return 0 if res["passed"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
