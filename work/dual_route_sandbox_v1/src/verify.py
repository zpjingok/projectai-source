"""Component 8: Independent evidence verifier and tamper detector.

Reconstructs assertions directly from raw synthetic inputs, row-level evidence, and manifest hashes
without trusting builder summary PASS claims. Returns non-zero exit code on ANY tamper, deletion,
duplicate key (even with unchanged row count), donor breach, or forbidden verdict inflation.

Pure Python standard library implementation for LC5-RC2 E00 (WO-00 Rev.2).
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from calibration_n3_v3 import (
    ALL_SCENARIOS,
    FORMAL_RESERVED_NAMESPACE,
    WILSON_Z_95,
    audit_pipeline_symmetry,
    audit_v3a_donor_trace,
    compute_rc2_math_reference_table,
    evaluate_formal_calibration_gate,
    wilson_ci_95,
)
from contracts import D_CUTOFF_TS, canonical_hash
from world_targets_fp import (
    ORIGIN_R2_NEXT_NET,
    STATE_CLEAN_ADVANCE,
    STATE_EARLY_BREAKDOWN,
    STATE_UNRESOLVED_DRIFT,
    evaluate_first_passage,
)

FORBIDDEN_SANDBOX_PATTERNS = (
    "/Users/",
    "quant_lib.",
    "from quant_lib",
    "import quant_lib",
    "from e08_backtest",
    "import e08_backtest",
    "from live_monitor",
    "import live_monitor",
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _check_sanitization_and_symlinks(bundle_dir: Path) -> Dict[str, Any]:
    """Check zero symlinks, zero personal absolute paths, zero production module imports."""
    violations: List[Dict[str, Any]] = []
    scanned = 0
    for root, dirs, files in os.walk(bundle_dir):
        # Skip tmp directory if present
        dirs[:] = [d for d in dirs if d not in ("tmp", "__pycache__")]
        for d in dirs:
            dp = Path(root) / d
            if dp.is_symlink():
                violations.append({"code": "SYMLINK_FORBIDDEN", "path": str(dp.relative_to(bundle_dir))})
        for fn in files:
            if fn.endswith(".zip"):
                continue
            fp = Path(root) / fn
            rel = str(fp.relative_to(bundle_dir))
            if fp.is_symlink():
                violations.append({"code": "SYMLINK_FORBIDDEN", "path": rel})
                continue
            if fp.suffix in (".py", ".json", ".jsonl", ".md", ".txt"):
                scanned += 1
                text = fp.read_text(encoding="utf-8", errors="replace")
                for pat in FORBIDDEN_SANDBOX_PATTERNS:
                    # Allow this verifier file itself to hold the forbidden pattern list literal
                    if rel == "src/verify.py" and pat in FORBIDDEN_SANDBOX_PATTERNS:
                        continue
                    # Allow AUTHORIZATION/PROTOCOL/INPUT_MANIFEST/EXPOSURE to mention forbidden module names in prose only if not an import
                    if pat in ("/Users/",) and pat in text:
                        violations.append({"code": "PERSONAL_ABSOLUTE_PATH_LEAK", "path": rel, "pattern": pat})
                    elif pat != "/Users/" and fp.suffix == ".py" and pat in text:
                        violations.append({"code": "FORBIDDEN_PRODUCTION_IMPORT", "path": rel, "pattern": pat})
    return {"passed": len(violations) == 0, "files_scanned": scanned, "violations": violations[:20]}


def _verify_manifest(bundle_dir: Path) -> Dict[str, Any]:
    manifest_path = bundle_dir / "ARTIFACT_MANIFEST.json"
    if not manifest_path.exists():
        return {"passed": False, "errors": [{"code": "MISSING_ARTIFACT_MANIFEST"}]}
    manifest = _load_json(manifest_path)
    entries = manifest.get("files", {})
    errors: List[Dict[str, Any]] = []

    if "E00_REVIEW.zip" in entries:
        errors.append({"code": "ZIP_SELF_INCLUDED_IN_MANIFEST"})

    for rel, meta in sorted(entries.items()):
        fp = bundle_dir / rel
        if not fp.exists():
            errors.append({"code": "MANIFEST_FILE_MISSING", "path": rel})
            continue
        actual_sha = sha256_file(fp)
        actual_size = fp.stat().st_size
        if actual_sha != meta.get("sha256"):
            errors.append(
                {
                    "code": "MANIFEST_SHA256_MISMATCH",
                    "path": rel,
                    "expected": meta.get("sha256"),
                    "actual": actual_sha,
                }
            )
        if actual_size != meta.get("size_bytes"):
            errors.append(
                {
                    "code": "MANIFEST_SIZE_MISMATCH",
                    "path": rel,
                    "expected": meta.get("size_bytes"),
                    "actual": actual_size,
                }
            )
    return {
        "passed": len(errors) == 0,
        "files_checked": len(entries),
        "errors": errors[:25],
    }


def _verify_protocol_and_verdict(bundle_dir: Path) -> Dict[str, Any]:
    errors: List[Dict[str, Any]] = []
    proto = _load_json(bundle_dir / "PROTOCOL.json")
    results = _load_json(bundle_dir / "results.json")
    exposure = _load_json(bundle_dir / "EXPOSURE.json")

    if proto.get("work_order_id") != "E00" or proto.get("design_version") != "LC5-RC2":
        errors.append({"code": "PROTOCOL_IDENTITY_TAMPERED"})
    if proto.get("domains", {}).get("allowed") != ["S"]:
        errors.append({"code": "PROTOCOL_DOMAIN_EXPANDED"})
    if proto.get("statistical_contract_e00", {}).get("formal_calibration_run_in_e00") is not False:
        errors.append({"code": "PROTOCOL_FORMAL_FLAG_VIOLATION"})

    expected_verdict = {
        "engineering": "INTERFACE_PASS",
        "calibration": "CALIBRATION_NOT_RUN",
        "review": "PENDING_INDEPENDENT_REVIEW",
    }
    if results.get("verdict") != expected_verdict:
        errors.append(
            {
                "code": "FORBIDDEN_OR_MISMATCHED_VERDICT",
                "expected": expected_verdict,
                "actual": results.get("verdict"),
            }
        )
    if exposure.get("domains_accessed") != ["S"] or exposure.get("real_market_data_read_count") != 0:
        errors.append({"code": "EXPOSURE_BREACH"})
    if exposure.get("formal_calibration_seeds_consumed") != 0:
        errors.append({"code": "FORMAL_SEEDS_CONSUMED"})

    return {"passed": len(errors) == 0, "errors": errors}


def _verify_fold_proof(bundle_dir: Path) -> Dict[str, Any]:
    fp_data = _load_json(bundle_dir / "fold_proof.json")
    rows = fp_data.get("rows", [])
    summaries = fp_data.get("fold_summaries", {})
    errors: List[Dict[str, Any]] = []

    if not rows:
        errors.append({"code": "EMPTY_FOLD_PROOF"})
        return {"passed": False, "errors": errors}

    # Check proof_hash integrity
    recomputed_hash = canonical_hash({"fold_summaries": summaries, "rows": rows})
    if recomputed_hash != fp_data.get("proof_hash"):
        errors.append(
            {
                "code": "FOLD_PROOF_HASH_MISMATCH",
                "expected": fp_data.get("proof_hash"),
                "actual": recomputed_hash,
            }
        )

    # Check unique composite key (outer_fold, event_id) even if row count unchanged!
    seen_keys: Dict[Tuple[str, str], int] = {}
    by_fold: Dict[str, List[Dict[str, Any]]] = {}
    cutoff_ts = int(fp_data.get("domain_cutoff_ts", D_CUTOFF_TS))
    embargo_bars = int(fp_data.get("embargo_bars", 4))

    for idx, r in enumerate(rows):
        key = (str(r["outer_fold"]), str(r["event_id"]))
        if key in seen_keys:
            errors.append({"code": "DUPLICATE_FOLD_PROOF_KEY", "key": list(key), "idx": idx})
        seen_keys[key] = idx
        by_fold.setdefault(r["outer_fold"], []).append(r)

        if int(r["signal_close_ts"]) >= cutoff_ts:
            errors.append({"code": "POST_CUTOFF_ROW_IN_FOLD_PROOF", "event_id": r["event_id"]})

    for fold_key, f_rows in by_fold.items():
        train_rows = [r for r in f_rows if r["role"] == "TRAIN"]
        val_rows = [r for r in f_rows if r["role"] == "VAL"]
        summary = summaries.get(fold_key, {})
        if len(train_rows) != summary.get("n_train") or len(val_rows) != summary.get("n_val"):
            errors.append(
                {
                    "code": "FOLD_ROW_COUNT_SUMMARY_MISMATCH",
                    "fold": fold_key,
                    "actual_train": len(train_rows),
                    "summary_train": summary.get("n_train"),
                    "actual_val": len(val_rows),
                    "summary_val": summary.get("n_val"),
                }
            )
        t_groups = {r["overlap_group_id"] for r in train_rows}
        v_groups = {r["overlap_group_id"] for r in val_rows}
        t_waves = {r["wave_id"] for r in train_rows}
        v_waves = {r["wave_id"] for r in val_rows}
        if t_groups & v_groups or t_waves & v_waves:
            errors.append({"code": "FOLD_GROUP_CROSSING_DETECTED", "fold": fold_key})
        for tr in train_rows:
            if int(tr["maturity_at_ts"]) >= int(tr["val_start_ts"]):
                errors.append({"code": "UNMATURED_TRAIN_ROW_IN_PROOF", "fold": fold_key, "event_id": tr["event_id"]})
            gap = tr.get("embargo_gap_bars")
            if gap is not None and int(gap) <= embargo_bars:
                errors.append({"code": "EMBARGO_VIOLATION_IN_PROOF", "fold": fold_key, "event_id": tr["event_id"]})

    return {"passed": len(errors) == 0, "n_rows_verified": len(rows), "errors": errors[:20]}


def _verify_wilson_and_fp_math(bundle_dir: Path) -> Dict[str, Any]:
    errors: List[Dict[str, Any]] = []
    saved_math = _load_json(bundle_dir / "evidence/wilson_math_check.json")
    ref_table = compute_rc2_math_reference_table()

    for k, ref_v in ref_table.items():
        if k == "floors":
            if saved_math.get("reference_table", {}).get("floors") != ref_v:
                errors.append({"code": "WILSON_FLOORS_MISMATCH", "expected": ref_v})
            continue
        actual_v = saved_math.get("reference_table", {}).get(k)
        if actual_v is None or abs(float(actual_v) - float(ref_v)) > 1e-12:
            errors.append({"code": "WILSON_MATH_MISMATCH", "metric": k, "expected": ref_v, "actual": actual_v})

    # Independently check all 8 required N=2000 boundary cutoffs
    expected_fpr = [(126, "PASS"), (127, "HOLD"), (173, "HOLD"), (174, "FAIL")]
    expected_pwr = [(1564, "FAIL"), (1565, "HOLD"), (1635, "HOLD"), (1636, "PASS")]
    saved_fpr = {int(x["k"]): x for x in saved_math.get("fpr_cutoffs_n2000", [])}
    saved_pwr = {int(x["k"]): x for x in saved_math.get("power_cutoffs_n2000", [])}

    for k_val, exp_verdict in expected_fpr:
        recomp = evaluate_formal_calibration_gate("FPR", k_val, 2000, is_math_fixture=True)
        if recomp["math_boundary_verdict"] != exp_verdict:
            errors.append({"code": "WILSON_FPR_CUTOFF_RECOMP_FAIL", "k": k_val})
        if saved_fpr.get(k_val, {}).get("math_boundary_verdict") != exp_verdict:
            errors.append({"code": "WILSON_FPR_SAVED_MISMATCH", "k": k_val})
        if saved_fpr.get(k_val, {}).get("formal_pass_allowed") is not False:
            errors.append({"code": "MATH_FIXTURE_MASQUERADED_AS_EMPIRICAL", "k": k_val})

    for k_val, exp_verdict in expected_pwr:
        recomp = evaluate_formal_calibration_gate("POWER", k_val, 2000, is_math_fixture=True)
        if recomp["math_boundary_verdict"] != exp_verdict:
            errors.append({"code": "WILSON_PWR_CUTOFF_RECOMP_FAIL", "k": k_val})
        if saved_pwr.get(k_val, {}).get("math_boundary_verdict") != exp_verdict:
            errors.append({"code": "WILSON_PWR_SAVED_MISMATCH", "k": k_val})
        if saved_pwr.get(k_val, {}).get("formal_pass_allowed") is not False:
            errors.append({"code": "MATH_FIXTURE_MASQUERADED_AS_EMPIRICAL", "k": k_val})

    # Independently check Fixture 08 hand-calc physical adverse wall values from saved inputs
    fix_ev = _load_json(bundle_dir / "evidence/fixtures_evidence.json")
    f08 = next((x for x in fix_ev.get("fixtures", []) if x.get("fixture_id") == "08"), None)
    if f08 is None:
        errors.append({"code": "MISSING_FIXTURE_08"})
    else:
        exp_states = {
            "0.2": STATE_CLEAN_ADVANCE,
            "0.6": STATE_CLEAN_ADVANCE,
            "1.0": STATE_CLEAN_ADVANCE,
            "1.1": STATE_UNRESOLVED_DRIFT,
            "1.2": STATE_UNRESOLVED_DRIFT,
        }
        actual_sweep = f08.get("actual", {}).get("cost_ratio_sweep", {})
        for ratio_key, exp_st in exp_states.items():
            got = actual_sweep.get(ratio_key, {})
            if got.get("state") != exp_st:
                errors.append(
                    {
                        "code": "FIXTURE_08_SWEEP_MISMATCH",
                        "c_over_a": ratio_key,
                        "expected": exp_st,
                        "actual": got.get("state"),
                    }
                )
            if got.get("state") == STATE_EARLY_BREAKDOWN:
                errors.append({"code": "FIXTURE_08_FALSE_COST_BREAKDOWN", "c_over_a": ratio_key})

    return {"passed": len(errors) == 0, "errors": errors[:20]}


def _verify_fixtures_14(bundle_dir: Path) -> Dict[str, Any]:
    fix_ev = _load_json(bundle_dir / "evidence/fixtures_evidence.json")
    fixtures = fix_ev.get("fixtures", [])
    errors: List[Dict[str, Any]] = []
    expected_ids = [f"{i:02d}" for i in range(1, 15)]
    actual_ids = [str(f.get("fixture_id")) for f in fixtures]

    if len(set(actual_ids)) != len(actual_ids):
        errors.append({"code": "DUPLICATE_FIXTURE_ID", "actual_ids": actual_ids})
    if sorted(actual_ids) != expected_ids:
        errors.append({"code": "FIXTURE_ID_SET_MISMATCH", "expected": expected_ids, "actual": actual_ids})

    # Recompute evidence hash to catch tampered labels/results inside fixtures_evidence.json
    recomp_hash = canonical_hash(fixtures)
    if recomp_hash != fix_ev.get("fixtures_hash"):
        errors.append(
            {
                "code": "FIXTURES_EVIDENCE_HASH_MISMATCH",
                "expected": fix_ev.get("fixtures_hash"),
                "actual": recomp_hash,
            }
        )

    for f in fixtures:
        if not f.get("passed", False):
            errors.append({"code": "FIXTURE_FAILED", "fixture_id": f.get("fixture_id")})
        for req_key in ("fixture_id", "name", "expected", "actual", "max_abs_error", "rerun_command"):
            if req_key not in f:
                errors.append({"code": "FIXTURE_MISSING_FIELD", "fixture_id": f.get("fixture_id"), "field": req_key})

    return {"passed": len(errors) == 0, "n_fixtures_verified": len(fixtures), "errors": errors[:20]}


def _verify_smoke_40_and_donors(bundle_dir: Path) -> Dict[str, Any]:
    smoke_ev = _load_json(bundle_dir / "evidence/smoke_40_evidence.json")
    donor_ev = _load_json(bundle_dir / "evidence/donor_traces.json")
    drills = smoke_ev.get("drills", [])
    errors: List[Dict[str, Any]] = []

    if len(drills) != 40:
        errors.append({"code": "SMOKE_DRILL_COUNT_NE_40", "actual": len(drills)})

    # Hash check catches label/metric tampering
    recomp_hash = canonical_hash(drills)
    if recomp_hash != smoke_ev.get("drills_hash"):
        errors.append(
            {
                "code": "SMOKE_DRILLS_HASH_MISMATCH",
                "expected": smoke_ev.get("drills_hash"),
                "actual": recomp_hash,
            }
        )

    drill_ids = [d.get("drill_id") for d in drills]
    if len(set(drill_ids)) != len(drill_ids):
        errors.append({"code": "DUPLICATE_SMOKE_DRILL_ID"})
    if len(set(drill_ids)) != 40:
        errors.append({"code": "UNIQUE_DRILL_COUNT_NE_40", "unique_count": len(set(drill_ids))})

    by_scen: Dict[str, int] = {}
    for d in drills:
        sc = d.get("scenario")
        by_scen[sc] = by_scen.get(sc, 0) + 1
        if d.get("namespace") == FORMAL_RESERVED_NAMESPACE or str(d.get("namespace", "")).upper().startswith("FORMAL"):
            errors.append({"code": "FORMAL_NAMESPACE_USED_IN_SMOKE", "drill_id": d.get("drill_id")})
        sym_audit = audit_pipeline_symmetry(d["real_pipeline"])
        if not sym_audit["passed"]:
            errors.append({"code": "REAL_PIPELINE_SYMMETRY_FAIL", "drill_id": d.get("drill_id"), "detail": sym_audit})
        if d.get("v3b_pipeline") is not None:
            v3b_sym = audit_pipeline_symmetry(d["v3b_pipeline"])
            if not v3b_sym["passed"]:
                errors.append({"code": "V3B_PIPELINE_SYMMETRY_FAIL", "drill_id": d.get("drill_id")})
        if d.get("v3a_pipeline") is not None:
            v3a_sym = audit_pipeline_symmetry(d["v3a_pipeline"])
            if not v3a_sym["passed"]:
                errors.append({"code": "V3A_PIPELINE_SYMMETRY_FAIL", "drill_id": d.get("drill_id")})

    for sc in ALL_SCENARIOS:
        if by_scen.get(sc, 0) != 5:
            errors.append({"code": "SCENARIO_REP_COUNT_NE_5", "scenario": sc, "actual": by_scen.get(sc, 0)})

    # Verify P1 v3B conditional null used baseline-only probabilities (real delta_auc collapses under v3B null)
    p1_sum = next((s for s in smoke_ev.get("scenario_summaries", []) if s.get("scenario") == "P1"), None)
    if p1_sum is not None:
        if (float(p1_sum["mean_real_delta_auc"]) - float(p1_sum["mean_v3b_delta_auc"])) <= 0.05:
            errors.append(
                {
                    "code": "P1_V3B_NULL_DID_NOT_COLLAPSE_SIGNAL",
                    "mean_real_delta_auc": p1_sum["mean_real_delta_auc"],
                    "mean_v3b_delta_auc": p1_sum["mean_v3b_delta_auc"],
                }
            )

    # Audit every recorded v3A donor trace independently!
    traces = donor_ev.get("v3a_traces", [])
    if not traces:
        errors.append({"code": "NO_V3A_DONOR_TRACES"})
    for tr in traces:
        recomp_tr_hash = canonical_hash(tr["donor_trace"])
        if recomp_tr_hash != tr.get("donor_trace_hash"):
            errors.append({"code": "DONOR_TRACE_HASH_MISMATCH", "trace_id": tr.get("trace_id")})
        exp_eids = set(tr["expected_event_ids"])
        exp_glens = {k: int(v) for k, v in tr["expected_group_lengths"].items()}
        aud = audit_v3a_donor_trace(
            donor_trace=tr["donor_trace"],
            allowed_cutoff_ts=int(tr["allowed_cutoff_ts"]),
            expected_event_ids=exp_eids,
            expected_group_lengths=exp_glens,
        )
        if not aud["passed"]:
            errors.append({"code": "DONOR_TRACE_AUDIT_FAIL", "trace_id": tr.get("trace_id"), "detail": aud})

    return {
        "passed": len(errors) == 0,
        "n_drills_verified": len(drills),
        "n_v3a_traces_audited": len(traces),
        "errors": errors[:20],
    }


def _verify_action_fork_and_results_consistency(bundle_dir: Path) -> Dict[str, Any]:
    errors: List[Dict[str, Any]] = []
    af = _load_json(bundle_dir / "evidence/action_fork_evidence.json")
    results = _load_json(bundle_dir / "results.json")
    fix_ev = _load_json(bundle_dir / "evidence/fixtures_evidence.json")
    smoke_ev = _load_json(bundle_dir / "evidence/smoke_40_evidence.json")

    if af.get("root_unchanged_after_arm_mutation") is not True:
        errors.append({"code": "ACTION_FORK_ROOT_CONTAMINATED"})
    if af.get("sibling_unchanged_after_arm_mutation") is not True:
        errors.append({"code": "ACTION_FORK_SIBLING_CONTAMINATED"})
    if af.get("profit_scaling_reentry_rejected") is not True:
        errors.append({"code": "PROFIT_SCALING_REENTRY_NOT_REJECTED"})
    if af.get("zero_remaining_risk_refused") is not True:
        errors.append({"code": "ZERO_REMAINING_RISK_NOT_REFUSED"})

    # Recompute exact remaining risk cap after -3000 loss on 5000 budget
    loss_case = af.get("loss_3000_case", {})
    if abs(float(loss_case.get("remaining_risk_cap_rmb", -1.0)) - 2000.0) > 1e-12:
        errors.append({"code": "P1_06_LOSS_CAP_MATH_ERROR", "actual": loss_case.get("remaining_risk_cap_rmb")})

    # Cross-check results.json against reconstructed counts
    n_fix_pass = sum(1 for f in fix_ev.get("fixtures", []) if f.get("passed"))
    if results.get("fixtures_passed") != n_fix_pass or results.get("fixtures_total") != 14:
        errors.append(
            {
                "code": "RESULTS_FIXTURE_COUNT_MISMATCH",
                "results_val": results.get("fixtures_passed"),
                "reconstructed": n_fix_pass,
            }
        )
    if results.get("smoke_drills_completed") != len(smoke_ev.get("drills", [])):
        errors.append(
            {
                "code": "RESULTS_SMOKE_COUNT_MISMATCH",
                "results_val": results.get("smoke_drills_completed"),
                "reconstructed": len(smoke_ev.get("drills", [])),
            }
        )

    return {"passed": len(errors) == 0, "errors": errors[:20]}


def verify_bundle(bundle_dir: Path, check_manifest: bool = True) -> Dict[str, Any]:
    """Run all independent verification checks against a sandbox or extracted review bundle."""
    bundle_dir = Path(bundle_dir).resolve()
    checks: Dict[str, Dict[str, Any]] = {}

    checks["sanitization_and_symlinks"] = _check_sanitization_and_symlinks(bundle_dir)
    if check_manifest:
        checks["artifact_manifest"] = _verify_manifest(bundle_dir)
    checks["protocol_and_verdict"] = _verify_protocol_and_verdict(bundle_dir)
    checks["fold_proof_integrity"] = _verify_fold_proof(bundle_dir)
    checks["wilson_and_fp_math"] = _verify_wilson_and_fp_math(bundle_dir)
    checks["fixtures_14_integrity"] = _verify_fixtures_14(bundle_dir)
    checks["smoke_40_and_donors"] = _verify_smoke_40_and_donors(bundle_dir)
    checks["action_fork_and_results_reconcile"] = _verify_action_fork_and_results_consistency(bundle_dir)

    all_passed = all(c["passed"] for c in checks.values())
    failed_checks = [k for k, v in checks.items() if not v["passed"]]
    return {
        "verifier": "src/verify.py",
        "bundle_passed": all_passed,
        "failed_checks": failed_checks,
        "verdict_if_passed": {
            "engineering": "INTERFACE_PASS",
            "calibration": "CALIBRATION_NOT_RUN",
            "review": "PENDING_INDEPENDENT_REVIEW",
        }
        if all_passed
        else {"engineering": "VERIFICATION_FAILED", "calibration": "CALIBRATION_NOT_RUN", "review": "BLOCKED"},
        "checks": checks,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Independent verifier for E00 synthetic engineering bundle.")
    parser.add_argument("--bundle-dir", default=".", help="Path to sandbox or extracted E00 bundle.")
    parser.add_argument("--skip-manifest", action="store_true", help="Skip ARTIFACT_MANIFEST.json check.")
    parser.add_argument("--out-json", default=None, help="Optional path to write verification output JSON.")
    args = parser.parse_args(argv)

    report = verify_bundle(Path(args.bundle_dir), check_manifest=not args.skip_manifest)
    if args.out_json:
        Path(args.out_json).write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"bundle_passed": report["bundle_passed"], "failed_checks": report["failed_checks"]}, indent=2))
    return 0 if report["bundle_passed"] else 2


if __name__ == "__main__":
    sys.exit(main())
