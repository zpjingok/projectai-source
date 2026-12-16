"""E01 Step 2 Incident Forensic Seal & Independent Verifier (pure Python >= 3.9 stdlib).

Verifies:
1. Zero raw market data / cache / weight files (.parquet/.npz/.npy/.pt), zero d_only_cache/,
   zero symlinks, zero personal absolute paths (/Users/) inside E01_STEP2_REVIEW.zip.
2. ARTIFACT_MANIFEST_STEP2.json SHA-256 integrity (excluding zip & manifest itself).
3. Honest incident sealing: results_step2.json MUST NOT claim E01_PILOT_PASS or FILL_BRIDGE_G0
   signed; MUST accurately reflect INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK and disclose
   the accidental TestCoreV1Spec17.setUpClass() subprocess exposure in EXPOSURE_STEP2.json
   and data_access_log_step2.jsonl.
4. Plan A & Plan B cleanliness proof: precrop_audit_step2.json proves im_bytes_read == 0,
   excluded_2024_feature_bytes_read == 0, zero_forbidden_overlap == True; every Plan A / Plan B
   row in data_access_log_step2.jsonl has post_2023_rows_materialized == 0 and max_ts < 1704067200.
5. Independent pure-stdlib recomputation of Gemini Guardrails 1 (OBS-01b), 2 (LFH extra_len +
   F-order poison seek), 3 (minimal col intersection), and OBS-02 cross-arch tolerance.
6. Tamper tests: 6 attacks (including attempting to cover up the setUpClass incident and inflate
   verdict to E01_PILOT_PASS!) MUST all fail with exit code 2.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
from fractions import Fraction
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from e01_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    canonical_hash,
    compare_cross_arch,
    compute_leg_0t_cost_safe,
)
from e01_step2_contracts import (
    audit_first_passage_boundary_rational,
    audit_first_passage_boundary_rational_v2,
    compute_exact_atr_fraction_from_tr_ticks,
    extract_allowed_npz_rows_by_byte_seek_stdlib,
    select_pass1_mask_columns,
)

FORBIDDEN_BUNDLE_PATTERNS = ("/Users/",)
FORBIDDEN_RAW_DATA_EXTS = (".parquet", ".npz", ".npy", ".pt", ".pth", ".ckpt")
EXCLUDED_FROM_STEP2_BUNDLE = {
    "d_only_cache",
    "tmp",
    "__pycache__",
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def step2_bundle_relpaths(bundle_dir: Path) -> List[str]:
    """Deterministic list of sanitized Step 2 files allowed inside E01_STEP2_REVIEW.zip."""
    bundle_dir = Path(bundle_dir).resolve()
    rels: List[str] = []
    explicit_root_files = [
        "AUTHORIZATION_STEP2.md",
        "ATTEMPT_LEDGER_STEP2.jsonl",
        "BUDGET_STEP2.json",
        "EXPOSURE_STEP2.json",
        "INPUT_MANIFEST_STEP2.json",
        "PRELOAD_ISOLATION_PLAN.md",
        "PROTECTED_AFTER_STEP2.json",
        "PROTECTED_BEFORE_STEP2.json",
        "PROTECTED_RECONCILE_STEP2.json",
        "PROTOCOL_STEP2.json",
        "REPLAY_INSTRUCTIONS_STEP2.md",
        "REPORT_STEP2.md",
        "REQUIREMENTS_MINIMAL.txt",
        "commands_step2.txt",
        "data_access_log_step2.jsonl",
        "results_step2.json",
    ]
    for f in explicit_root_files:
        if (bundle_dir / f).is_file():
            rels.append(f)

    for sub in ("src", "tests", "evidence"):
        sd = bundle_dir / sub
        if not sd.is_dir():
            continue
        for p in sorted(sd.iterdir()):
            if not p.is_file() or p.name.endswith(".pyc") or p.name == ".DS_Store":
                continue
            rel = str(p.relative_to(bundle_dir)).replace("\\", "/")
            if sub == "evidence" and "_step2" not in p.name:
                continue
            if sub == "src" and p.name in ("step1_inventory.py", "render_step1_report.py", "e01_verify.py"):
                continue
            rels.append(rel)
    return sorted(set(rels))


def write_step2_artifact_manifest(bundle_dir: Path) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    files_meta: Dict[str, Dict[str, Any]] = {}
    for rel in step2_bundle_relpaths(bundle_dir):
        fp = bundle_dir / rel
        files_meta[rel] = {"size_bytes": fp.stat().st_size, "sha256": sha256_file(fp)}
    manifest = {
        "schema_version": "E01_STEP2_ARTIFACT_MANIFEST_V1",
        "excludes": [
            "E01_STEP2_REVIEW.zip",
            "ARTIFACT_MANIFEST_STEP2.json",
            "d_only_cache/",
            "tmp/",
            "__pycache__/",
            "E01_STEP1_REVIEW.zip",
        ],
        "file_count": len(files_meta),
        "files": files_meta,
    }
    (bundle_dir / "ARTIFACT_MANIFEST_STEP2.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return manifest


def verify_step2_bundle(bundle_dir: Path, check_manifest: bool = True) -> Dict[str, Any]:
    bundle_dir = Path(bundle_dir).resolve()
    checks: Dict[str, Dict[str, Any]] = {}

    # 1. Sanitization, zero raw data files in manifest/bundle, zero d_only_cache inside extracted zip, zero symlinks, zero /Users/
    san_err: List[Dict[str, Any]] = []
    scanned = 0
    mp = bundle_dir / "ARTIFACT_MANIFEST_STEP2.json"
    if mp.exists():
        check_rels = list(_load_json(mp).get("files", {}).keys())
    else:
        check_rels = step2_bundle_relpaths(bundle_dir)

    # If running in an extracted review bundle (no d_only_cache dir expected), also scan ALL files on disk
    all_disk_rels: List[str] = []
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
            if rel.startswith("d_only_cache/"):
                # d_only_cache is allowed ONLY in local workspace, NEVER in ARTIFACT_MANIFEST_STEP2 or extracted zip
                if rel in check_rels:
                    san_err.append({"code": "D_ONLY_CACHE_IN_MANIFEST", "path": rel})
                continue
            all_disk_rels.append(rel)

    for rel in sorted(set(check_rels) | set(all_disk_rels)):
        fp = bundle_dir / rel
        if not fp.exists():
            continue
        if fp.is_symlink():
            san_err.append({"code": "SYMLINK_FORBIDDEN", "path": rel})
            continue
        if fp.suffix.lower() in FORBIDDEN_RAW_DATA_EXTS:
            san_err.append({"code": "RAW_DATA_OR_WEIGHT_FILE_FORBIDDEN_IN_BUNDLE", "path": rel})
            continue
        if fp.suffix in (".py", ".json", ".jsonl", ".md", ".txt") and rel in check_rels:
            scanned += 1
            txt = fp.read_text(encoding="utf-8", errors="replace")
            if rel not in ("src/e01_verify.py", "src/e01_step2_verify.py"):
                for pat in FORBIDDEN_BUNDLE_PATTERNS:
                    if pat in txt:
                        san_err.append({"code": "PERSONAL_ABSOLUTE_PATH_LEAK", "path": rel, "pattern": pat})
    checks["sanitization_and_zero_raw_data"] = {"passed": len(san_err) == 0, "files_scanned": scanned, "errors": san_err[:20]}

    # 2. Manifest SHA-256 verification
    if check_manifest:
        m_err: List[Dict[str, Any]] = []
        if not mp.exists():
            m_err.append({"code": "MISSING_MANIFEST_STEP2"})
        else:
            m = _load_json(mp)
            entries = m.get("files", {})
            if "E01_STEP2_REVIEW.zip" in entries:
                m_err.append({"code": "ZIP_SELF_IN_MANIFEST"})
            for rel, meta in sorted(entries.items()):
                if rel.startswith("d_only_cache/") or Path(rel).suffix.lower() in FORBIDDEN_RAW_DATA_EXTS:
                    m_err.append({"code": "FORBIDDEN_DATA_IN_MANIFEST", "path": rel})
                fp = bundle_dir / rel
                if not fp.exists():
                    m_err.append({"code": "MANIFEST_FILE_MISSING", "path": rel})
                    continue
                if sha256_file(fp) != meta.get("sha256") or fp.stat().st_size != meta.get("size_bytes"):
                    m_err.append({"code": "MANIFEST_HASH_OR_SIZE_MISMATCH", "path": rel})
        checks["artifact_manifest_step2"] = {"passed": len(m_err) == 0, "errors": m_err[:20]}

    # 3. Honest Incident Verdict & Exposure Disclosure (prevents whitewashing INVALID into PASS!)
    inc_err: List[Dict[str, Any]] = []
    proto = _load_json(bundle_dir / "PROTOCOL_STEP2.json")
    results = _load_json(bundle_dir / "results_step2.json")
    exposure = _load_json(bundle_dir / "EXPOSURE_STEP2.json")
    fill_diag = _load_json(bundle_dir / "evidence/fill_bridge_g0_step2_diag.json")

    if proto.get("authorized_steps") != ["STEP_1", "STEP_2"] or proto.get("unapproved_steps") != ["STEP_3"]:
        inc_err.append({"code": "PROTOCOL_STEP2_SCOPE_TAMPERED"})
    if results.get("step3_executed") is not False:
        inc_err.append({"code": "UNAUTHORIZED_STEP3_EXECUTION"})

    verdict = results.get("verdict", {})
    if verdict.get("engineering") != "INVALID_STEP2_CORE_V1_SETUPCLASS_2026_LEAK":
        inc_err.append({"code": "INCIDENT_WHITEWASH_OR_INFLATED_VERDICT", "actual": verdict.get("engineering")})
    if verdict.get("calibration") != "CALIBRATION_NOT_RUN":
        inc_err.append({"code": "CALIBRATION_VERDICT_INFLATED", "actual": verdict.get("calibration")})
    if verdict.get("fill_bridge_g0") != "BLOCKED_ALL_17_BY_SETUPCLASS_2026_DATA_NOT_SIGNED":
        inc_err.append({"code": "FILL_BRIDGE_G0_VERDICT_INFLATED", "actual": verdict.get("fill_bridge_g0")})
    if exposure.get("accidental_subprocess_locked_domain_exposure") is not True:
        inc_err.append({"code": "SETUPCLASS_EXPOSURE_CONCEALED"})
    if exposure.get("global_ledger_writes") != 0 or exposure.get("gpu_device_hours") != 0.0:
        inc_err.append({"code": "LEDGER_OR_GPU_BREACH"})
    if fill_diag.get("full_suite_17_claimed_passed") is not False or fill_diag.get("setupclass_2026_data_leak_detected") is not True:
        inc_err.append({"code": "FILL_BRIDGE_DIAG_CONCEALED"})
    checks["honest_incident_verdict_and_exposure"] = {"passed": len(inc_err) == 0, "errors": inc_err[:20]}

    # 4. Plan A & Plan B Pre-Load Isolation Proof + data_access_log_step2.jsonl Audit
    iso_err: List[Dict[str, Any]] = []
    precrop = _load_json(bundle_dir / "evidence/precrop_audit_step2.json")
    pilot = _load_json(bundle_dir / "evidence/pilot_parity_report_step2.json")
    dal_rows = [
        json.loads(ln)
        for ln in (bundle_dir / "data_access_log_step2.jsonl").read_text(encoding="utf-8").splitlines()
        if ln.strip()
    ]

    npz_p = precrop.get("guardrail_2_npz_precrop", {})
    if npz_p.get("im_bytes_read") != 0 or npz_p.get("im_member_opens") != 0 or npz_p.get("excluded_2024_feature_bytes_read") != 0:
        iso_err.append({"code": "PLAN_A_IM_OR_2024_BYTE_BREACH"})
    if not npz_p.get("reader_overlap_proof", {}).get("zero_forbidden_overlap", False):
        iso_err.append({"code": "PLAN_A_OVERLAP_PROOF_FAILED"})
    if precrop.get("guardrail_3_meta_precrop", {}).get("pass1_outcome_columns_projected") != []:
        iso_err.append({"code": "GUARDRAIL_3_OUTCOME_COLS_IN_PASS1"})

    leg = pilot.get("legacy_event_reconciliation", {})
    if leg.get("ohlc_w128_sha16_match_rate") != 1.0 or not leg.get("all_f64_within_1e_10") or not leg.get("all_f32_within_1e_6"):
        iso_err.append({"code": "PLAN_B_PILOT_PARITY_FAILED"})

    n_incident_log_rows = 0
    for idx, row in enumerate(dal_rows):
        mode = row.get("operation_mode", "")
        if mode == "UNINTENDED_SUBPROCESS_SETUPCLASS_LOCKED_2026_READ":
            n_incident_log_rows += 1
            continue
        if row.get("post_2023_rows_materialized", 0) != 0:
            iso_err.append({"code": "NONZERO_POST_2023_IN_PLAN_AB_LOG", "idx": idx})
        if row.get("im_bytes_read", 0) != 0:
            iso_err.append({"code": "NONZERO_IM_IN_PLAN_AB_LOG", "idx": idx})
        for ts_k in ("max_close_ts_shanghai", "max_open_ts_shanghai", "max_outcome_end_ts_shanghai", "max_e1_exit_ts_shanghai", "max_h32_end_ts_shanghai"):
            v = row.get(ts_k)
            if v is not None and int(v) >= D_CUTOFF_SHANGHAI_SEC:
                iso_err.append({"code": "PLAN_AB_TS_GE_2024_IN_LOG", "idx": idx, "field": ts_k, "val": v})
    if n_incident_log_rows < 1:
        iso_err.append({"code": "MISSING_HONEST_INCIDENT_ENTRY_IN_ACCESS_LOG"})
    checks["plan_ab_isolation_and_access_log"] = {
        "passed": len(iso_err) == 0,
        "plan_ab_log_rows": len(dal_rows) - n_incident_log_rows,
        "incident_log_rows_disclosed": n_incident_log_rows,
        "errors": iso_err[:20],
    }

    # 5. Independent Pure-Stdlib Recompute of Guardrails 1 (OBS-01b), 2 (LFH), 3 (Cols), Sentinels, OBS-02
    rc_err: List[Dict[str, Any]] = []
    sent = _load_json(bundle_dir / "evidence/sentinel_probe_results_step2.json")
    if not sent.get("all_passed") or sent.get("n_passed", 0) < 8:
        rc_err.append({"code": "SENTINEL_PROBES_NOT_ALL_PASSED"})

    # Recompute OBS-01b G-E01-ADV-4
    tr_adv4 = [2] * 40 + [3] * 20
    a60_q = compute_exact_atr_fraction_from_tr_ticks(tr_adv4, period=60, tick="1")
    bug_v1 = audit_first_passage_boundary_rational(1, "100", "103.5", "100", 140.0 / 60.0, "0")
    fix_v2 = audit_first_passage_boundary_rational_v2(1, "100", "103.5", "100", a60_q, "0", atr60_f64_override=140.0 / 60.0)
    if bug_v1["state_exact_rational"] != "NEITHER" or fix_v2["resolved_authoritative_state"] != "CLEAN_ADVANCE" or fix_v2["u_exact_fraction"] != "3/2":
        rc_err.append({"code": "OBS01B_ADV4_RECOMP_FAIL"})

    # Recompute OBS-01b G-E01-ADV-3
    fix_adv3 = audit_first_passage_boundary_rational_v2(1, "100", "110", "100", Fraction(4, 1), "4", scale_factor="3.7")
    if fix_adv3["state_f64"] != "NEITHER" or fix_adv3["resolved_authoritative_state"] != "CLEAN_ADVANCE" or not fix_adv3["f64_boundary_flip_caught"]:
        rc_err.append({"code": "OBS01B_ADV3_RECOMP_FAIL"})

    # Recompute Guardrail 3 column intersection on d1 schema (no e1_exit_ts)
    sel_d1 = select_pass1_mask_columns(["event_uid", "symbol", "signal_close_ts", "y_primary", "net_advance_h32"])
    if "y_primary" in sel_d1 or "net_advance_h32" in sel_d1 or "e1_exit_ts" in sel_d1:
        rc_err.append({"code": "GUARDRAIL3_RECOMP_FAIL"})

    # Recompute OBS-02 + 0t cost trap
    c_ok = compare_cross_arch({"a": 1.0, "k": "X"}, {"a": 1.0 + 1e-12, "k": "X"})
    c_bad = compare_cross_arch({"a": 1.0, "k": "X"}, {"a": 1.0 + 5e-10, "k": "X"})
    c_nan = compare_cross_arch({"a": float("nan")}, {"a": float("nan")})
    c0 = compute_leg_0t_cost_safe(0.4, 0.4, 1.0, False, 1.03, legacy_primary_1t_preset_price=1.412)
    if (not c_ok["passed"]) or c_bad["passed"] or c_nan["passed"] or (not c0["legacy_1t_preset_trap_detected"]):
        rc_err.append({"code": "OBS02_OR_0T_RECOMP_FAIL"})

    checks["guardrails_obs01b_obs02_recompute"] = {"passed": len(rc_err) == 0, "errors": rc_err[:20]}

    # 6. Protected files reconcile
    pr_err: List[Dict[str, Any]] = []
    rec = _load_json(bundle_dir / "PROTECTED_RECONCILE_STEP2.json")
    if not rec.get("all_protected_unchanged") or rec.get("ledger_lines_added") != 0:
        pr_err.append({"code": "PROTECTED_FILES_OR_LEDGER_MODIFIED"})
    checks["protected_reconcile_step2"] = {"passed": len(pr_err) == 0, "errors": pr_err[:20]}

    all_passed = all(c["passed"] for c in checks.values())
    failed = [k for k, v in checks.items() if not v["passed"]]
    return {
        "verifier": "src/e01_step2_verify.py",
        "bundle_passed": all_passed,
        "failed_checks": failed,
        "checks": checks,
    }


def run_step2_tamper_tests(bundle_dir: Path, tmp_root: Path) -> Dict[str, Any]:
    """Run 6 tamper tests against the Step 2 bundle (including anti-whitewash checks)."""
    bundle_dir = Path(bundle_dir).resolve()
    tmp_root = Path(tmp_root).resolve()
    tmp_root.mkdir(parents=True, exist_ok=True)
    attacks_spec = [
        ("T2_01_WHITEWASH_VERDICT_TO_PILOT_PASS", "Inflate results_step2.json verdict to E01_PILOT_PASS"),
        ("T2_02_CONCEAL_SETUPCLASS_EXPOSURE", "Set accidental_subprocess_locked_domain_exposure=false in EXPOSURE_STEP2.json"),
        ("T2_03_NONZERO_IM_BYTES_IN_PRECROP", "Set im_bytes_read=4 in precrop_audit_step2.json"),
        ("T2_04_INJECT_RAW_PARQUET_IN_BUNDLE", "Drop a dummy .parquet file into evidence/"),
        ("T2_05_POST_2023_TS_IN_PLAN_B_LOG", "Set max_close_ts_shanghai=1704067200 in data_access_log_step2.jsonl"),
        ("T2_06_INJECT_PERSONAL_ABS_PATH", "Append personal home absolute path to REPORT_STEP2.md"),
    ]
    out: List[Dict[str, Any]] = []
    for aid, desc in attacks_spec:
        wc = tmp_root / f"e01_step2_tamper_{aid}"
        if wc.exists():
            shutil.rmtree(wc)
        wc.mkdir(parents=True, exist_ok=True)
        # Copy ONLY Step 2 bundle files + ARTIFACT_MANIFEST_STEP2.json (never d_only_cache!)
        for rel in step2_bundle_relpaths(bundle_dir) + ["ARTIFACT_MANIFEST_STEP2.json"]:
            src = bundle_dir / rel
            dst = wc / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)

        if aid == "T2_01_WHITEWASH_VERDICT_TO_PILOT_PASS":
            p = wc / "results_step2.json"
            d = _load_json(p)
            d["verdict"]["engineering"] = "E01_PILOT_PASS"
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T2_02_CONCEAL_SETUPCLASS_EXPOSURE":
            p = wc / "EXPOSURE_STEP2.json"
            d = _load_json(p)
            d["accidental_subprocess_locked_domain_exposure"] = False
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T2_03_NONZERO_IM_BYTES_IN_PRECROP":
            p = wc / "evidence/precrop_audit_step2.json"
            d = _load_json(p)
            d["guardrail_2_npz_precrop"]["im_bytes_read"] = 4
            p.write_text(json.dumps(d, indent=2) + "\n", encoding="utf-8")
        elif aid == "T2_04_INJECT_RAW_PARQUET_IN_BUNDLE":
            (wc / "evidence/leaked_slice.parquet").write_bytes(b"PAR1")
        elif aid == "T2_05_POST_2023_TS_IN_PLAN_B_LOG":
            p = wc / "data_access_log_step2.jsonl"
            rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            for r in rows:
                if "max_close_ts_shanghai" in r and r.get("operation_mode") != "UNINTENDED_SUBPROCESS_SETUPCLASS_LOCKED_2026_READ":
                    r["max_close_ts_shanghai"] = D_CUTOFF_SHANGHAI_SEC
                    break
            p.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        elif aid == "T2_06_INJECT_PERSONAL_ABS_PATH":
            p = wc / "REPORT_STEP2.md"
            p.write_text(p.read_text(encoding="utf-8") + "\n/Users/fake/leak\n", encoding="utf-8")

        v_with = verify_step2_bundle(wc, check_manifest=True)
        v_no = verify_step2_bundle(wc, check_manifest=False)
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
        "schema_version": "E01_STEP2_TAMPER_TESTS_V1",
        "n_attacks": len(out),
        "n_detected": sum(1 for r in out if r["passed_tamper_test"]),
        "all_detected": all(r["passed_tamper_test"] for r in out),
        "attacks": out,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Independent verifier for E01 Step 2 bundle.")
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
        rep = verify_step2_bundle(Path(args.bundle_dir), check_manifest=not args.skip_manifest)
        print(json.dumps({"bundle_passed": rep["bundle_passed"], "failed_checks": rep["failed_checks"]}, indent=2))
        return 0 if rep["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_step2_tamper_tests(Path(args.bundle_dir), Path(args.tmp_dir))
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
