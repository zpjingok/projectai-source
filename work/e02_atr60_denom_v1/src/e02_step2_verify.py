"""Pure-Stdlib Standalone Bundle Verifier & 12-Attack Re-Signed Manifest Adversarial Suite for E02 Step 2.

Runs on clean Linux x86_64 or macOS arm64 with ZERO third-party dependencies and ZERO access to
`d_only_cache/`, `d_only_local/`, or raw market data.

CLI commands:
- `python3 src/e02_step2_verify.py verify --bundle-dir .`
- `python3 src/e02_step2_verify.py tamper-test --bundle-dir .`
- `python3 src/e02_step2_verify.py cross-arch-compare --json-a A.json --json-b B.json`
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List

from e02_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    FILL_BRIDGE_G0_STATUS,
    FORMAL_CALIBRATION_N,
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    WILSON_Z_95,
    canonical_hash,
    compare_cross_arch,
    scan_python_sources_ast_strict,
    sha256_file,
)
from e02_step2_contracts import (
    AUTHORIZED_STAGE_STEP2,
    G1_DELTA_TARGET_LOCKED,
    STEP2_ALL_14_ENVS,
    STEP2_ASYMP_1DELTA_1500W_ENV,
    STEP2_FINITE_1DELTA_500W_ENV,
    STEP2_MANDATORY_FPR_11_ENVS,
    STEP2_POWER_2DELTA_500W_ENV,
    STEP2_REVISION_ID,
    STEP2_V3A_3_ENVS,
    STEP3_BLIND_SCIENCE_LOCK,
    V3A_MEAN_MEDIAN_ABS_TOL,
    V3A_MIN_EXCHANGEABLE_SHARE,
    evaluate_wilson_step2_gate,
    scan_step2_s2_g2_ast_isolation,
)
from render_step2_report import render_step2_report_markdown

FORBIDDEN_BUNDLE_EXTS = frozenset(
    {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}
)
HOST_PATH_MARKER = "/Us" + "ers/"

REUSED_FROZEN_CODE_SHA256: Dict[str, str] = {
    "src/e02_contracts.py": "4f2f6c5720630b90584f974bf0e677efb7de8abb645d5125ca2f6733757dccbb",
    "src/e02_vectorized_math.py": "803ebcd6ee63ca01fd064d6b51e0e3720c4092f063e4c5ed50da659706ad1dfa",
}


def resign_manifest_step2_in_dir(bdir: Path) -> None:
    """Recompute all file sizes, SHA-256s, and `manifest_hash` in `ARTIFACT_MANIFEST_STEP2.json`
    so adversarial tamper tests prove semantic gates catch attacks AFTER manifest re-signing!
    """
    mp = bdir / "ARTIFACT_MANIFEST_STEP2.json"
    doc = json.loads(mp.read_text(encoding="utf-8"))
    new_files = []
    for entry in doc["files"]:
        rel = entry["path"]
        p = bdir / rel
        new_files.append({"path": rel, "size_bytes": int(p.stat().st_size), "sha256": sha256_file(p)})
    doc["files"] = new_files
    doc["file_count"] = len(new_files)
    doc.pop("manifest_hash", None)
    doc["manifest_hash"] = canonical_hash(doc)
    mp.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def verify_bundle_step2(bundle_dir: Path) -> Dict[str, Any]:
    bdir = bundle_dir.resolve()
    failed: List[str] = []
    details: Dict[str, Any] = {}

    # 1. Manifest & hygiene gate (zero raw data, zero symlinks, zero host personal paths)
    mp = bdir / "ARTIFACT_MANIFEST_STEP2.json"
    if not mp.is_file():
        return {"bundle_passed": False, "failed_checks": ["missing_artifact_manifest_step2"], "details": {}}

    mdoc = json.loads(mp.read_text(encoding="utf-8"))
    m_copy = dict(mdoc)
    m_hash_got = m_copy.pop("manifest_hash", "")
    m_hash_exp = canonical_hash(m_copy)
    manifest_ok = m_hash_got == m_hash_exp and len(mdoc.get("files", [])) >= 25
    bad_files: List[str] = []
    for item in mdoc.get("files", []):
        rel = str(item["path"])
        fp = bdir / rel
        if (not fp.is_file()) or fp.is_symlink():
            manifest_ok = False
            bad_files.append(f"missing_or_symlink:{rel}")
            continue
        got_sha = sha256_file(fp)
        if got_sha != item["sha256"] or int(fp.stat().st_size) != int(item["size_bytes"]):
            manifest_ok = False
            bad_files.append(f"sha_or_size_mismatch:{rel}")
        if fp.suffix.lower() in FORBIDDEN_BUNDLE_EXTS or rel.startswith(("d_only_cache/", "d_only_local/", "tmp_step2_chunks/")):
            manifest_ok = False
            bad_files.append(f"forbidden_data_file:{rel}")
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        if HOST_PATH_MARKER in txt:
            manifest_ok = False
            bad_files.append(f"host_path_leak:{rel}")

    for p in bdir.rglob("*"):
        rel_p = str(p.relative_to(bdir)).replace("\\", "/")
        if rel_p.startswith(("d_only_local/", "__pycache__/", "src/__pycache__/", "tests/__pycache__/")):
            continue
        if p.is_symlink():
            manifest_ok = False
            bad_files.append(f"unmanifested_symlink:{rel_p}")
        elif p.is_file() and p.suffix.lower() in FORBIDDEN_BUNDLE_EXTS:
            manifest_ok = False
            bad_files.append(f"unmanifested_forbidden_data:{rel_p}")

    details["artifact_manifest_step2_and_hygiene"] = {"passed": manifest_ok, "issues": bad_files}
    if not manifest_ok:
        failed.append("artifact_manifest_step2_and_hygiene")
        return {"bundle_passed": False, "failed_checks": failed, "details": details}

    reused_code_ok = all(sha256_file(bdir / rel) == exp_sha for rel, exp_sha in REUSED_FROZEN_CODE_SHA256.items())

    proto = json.loads((bdir / "PROTOCOL_STEP2.json").read_text(encoding="utf-8"))
    prot_rec = json.loads((bdir / "PROTECTED_RECONCILE_STEP2.json").read_text(encoding="utf-8"))
    exposure = json.loads((bdir / "EXPOSURE_STEP2.json").read_text(encoding="utf-8"))
    budget = json.loads((bdir / "BUDGET_STEP2.json").read_text(encoding="utf-8"))
    cal = json.loads((bdir / "calibration_n3_v3_n2000.json").read_text(encoding="utf-8"))
    donor = json.loads((bdir / "donor_exchangeability_audit.json").read_text(encoding="utf-8"))
    fpg = json.loads((bdir / "feature_parent_graph.json").read_text(encoding="utf-8"))
    s2g2 = json.loads((bdir / "evidence/s2_g2_real_y60_isolation_proof.json").read_text(encoding="utf-8"))
    sym = json.loads((bdir / "evidence/symmetry_reselection_audit_step2.json").read_text(encoding="utf-8"))
    checks = json.loads((bdir / "evidence/checks_step2.json").read_text(encoding="utf-8"))
    access_rows = [
        json.loads(ln) for ln in (bdir / "data_access_log_step2.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]

    # 2. Live AST static scan of all .py files (zero imputation, zero legacy imports, plus S2-G2 worker/coordinator isolation)
    py_files = sorted(list((bdir / "src").glob("*.py")) + list((bdir / "tests").glob("*.py")))
    ast_res = scan_python_sources_ast_strict(py_files)
    s2g2_ast = scan_step2_s2_g2_ast_isolation([bdir / "src/e02_step2_calibration.py", bdir / "src/e02_step2_worker.py"])
    if not (ast_res["passed"] and s2g2_ast["passed"] and len(py_files) >= 10 and reused_code_ok):
        failed.append("ast_zero_imputation_zero_legacy_and_s2_g2_code_isolation")
    details["ast_zero_imputation_zero_legacy_and_s2_g2_code_isolation"] = {
        **ast_res,
        "s2_g2_ast_isolation": s2g2_ast,
        "reused_frozen_code_unchanged": reused_code_ok,
    }

    # 3. Stage, Non-Overwrite (66 protected files), Step 3 Blind Lock & Governance Inheritance Gate
    inc_ids = [str(x.get("incident_id", "")) for x in exposure.get("inherited_historical_incidents", [])]
    r294 = cal.get("s2_g1_step3_294w_underpowered_1delta_rule", {})
    gov_ok = bool(
        proto.get("authorized_stage") == AUTHORIZED_STAGE_STEP2
        and proto.get("revision_id") == STEP2_REVISION_ID
        and proto.get("step2_n2000_executed") is True
        and proto.get("step3_outer_fold_y_unblinded") is False
        and checks.get("science_status") == STEP3_BLIND_SCIENCE_LOCK
        and checks.get("fill_bridge_g0") == FILL_BRIDGE_G0_STATUS
        and exposure.get("fill_bridge_g0_status") == FILL_BRIDGE_G0_STATUS
        and HISTORICAL_INCIDENT_ID in inc_ids
        and exposure.get("e02_new_locked_domain_exposure") is False
        and int(exposure.get("local_cache_mixed_reopened_count", -1)) == 0
        and int(exposure.get("tq_pro_archive_reopened_in_step2", -1)) == 0
        and exposure.get("sys_modules_isolation_audit", {}).get("passed") is True
        and exposure.get("sys_modules_isolation_audit", {}).get("data_adapter_in_sys_modules") is False
        and prot_rec.get("all_protected_unchanged") is True
        and int(prot_rec.get("n_protected_files_checked", 0)) >= 66
        and prot_rec.get("step1_v1_review_zip_sha256") == "9b69a8287a6c1b97afe16b5962fc2dcd2a4446a228834d226b7ed00ed0eb8ea7"
        and prot_rec.get("step1_rev2_review_zip_sha256") == "1ecbc69551daec9cd80cf31bf4610755106463f09fac7e91a197f4616f80966c"
        and int(prot_rec.get("evolution_ledger_lines", -1)) == 317
        and prot_rec.get("evolution_ledger_sha256") == "ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563"
        and r294.get("delta_target_untouched") is True
        and float(r294.get("locked_delta_auc_target", 0.0)) == G1_DELTA_TARGET_LOCKED
        and int(r294.get("a2_30m_outer_eval_total_waves_4yr", 0)) == 1176
        and r294.get("step3_mandatory_rule")
        == "IF_NOT_REJECTED_AND_PAIRED_UPPER_95_GE_0P010_THEN_HOLD_ELSE_IF_PAIRED_UPPER_95_LT_0P010_THEN_STOP_CONFIG"
        and budget.get("within_budget") is True
        and float(budget.get("total_cpu_core_hours", 999.0)) <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS
        and float(budget.get("elapsed_wall_hours", 999.0)) <= L_TIER_BUILDER_MAX_WALL_HOURS
    )
    if not gov_ok:
        failed.append("stage_non_overwrite_and_governance_inheritance")
    details["stage_non_overwrite_and_governance_inheritance"] = {"passed": gov_ok}

    # 4. E02-G1 Parent Graph Conservation (`18` HOLD slots, `191` primary cols, `0` homologous proxies)
    a2_v = fpg.get("views", {}).get("A2_30M_PRIMARY", {})
    prim_a2 = list(a2_v.get("primary_feature_names", []))
    hold_18 = list(fpg.get("e02_g1_path_1a_18_hold_slots", []))
    forbidden_in_prim = [
        cn
        for cn in prim_a2
        if cn in OBS_E02_01_PROXY_EXCLUSIONS
        or "atr_ratio_14_60" in cn
        or cn.startswith("R__")
        or "rail_20_35_damping_ratio" in cn
        or "rail_35_60_damping_ratio" in cn
    ]
    g1_ok = bool(
        len(hold_18) == 18
        and all("HOLD" in str(s.get("disposition", "")) for s in hold_18)
        and int(a2_v.get("n_rows", 0)) == 15827
        and int(a2_v.get("n_primary_100pct_finite_kept", 0)) == 191
        and int(a2_v.get("primary_pool_total_nan_count", -1)) == 0
        and len(forbidden_in_prim) == 0
    )
    if not g1_ok:
        failed.append("e02_g1_parent_graph_conservation")
    details["e02_g1_parent_graph_conservation"] = {"passed": g1_ok, "forbidden_in_primary": forbidden_in_prim}

    # 5. S2-G1 Formal Calibration & Live Exact Wilson (`z = 1.95996398454`) Recomputation Gate across all 14 Environments
    envs = cal.get("environments", {})
    wilson_issues: List[str] = []
    if (
        cal.get("formal_seed_namespace") != STEP2_FORMAL_RESERVED_NAMESPACE
        or int(cal.get("formal_n_per_environment", 0)) != FORMAL_CALIBRATION_N
        or float(cal.get("g1_delta_auc_target", 0.0)) != G1_DELTA_TARGET_LOCKED
        or float( proto.get("g1_delta_auc_target", 0.0) ) != G1_DELTA_TARGET_LOCKED
        or float(cal.get("wilson_z_95", 0.0)) != WILSON_Z_95
        or set(envs.keys()) != set(STEP2_ALL_14_ENVS)
    ):
        wilson_issues.append("header_or_env_set_mismatch")
    else:
        for ek in STEP2_ALL_14_ENVS:
            ev = envs[ek]
            n_c = int(ev.get("n_completed", 0))
            f_c = int(ev.get("failed_reps", -1))
            b_ok = int(ev.get("boot_valid_95pct_ok_count", 0))
            k_rej = int(ev.get("k_null_rejected_alpha_0p05", -1))
            k_prm = int(ev.get("k_full_g1_promoted", -1))
            if n_c != FORMAL_CALIBRATION_N or f_c != 0 or b_ok != FORMAL_CALIBRATION_N:
                wilson_issues.append(f"incomplete_or_boot_invalid:{ek}")
                continue
            if ek in STEP2_MANDATORY_FPR_11_ENVS:
                live_rej = evaluate_wilson_step2_gate("FPR", k_rej, FORMAL_CALIBRATION_N, failed_reps=0)
                live_prm = evaluate_wilson_step2_gate("FPR", k_prm, FORMAL_CALIBRATION_N, failed_reps=0)
                if (
                    ev.get("primary_null_rejection_wilson_gate", {}).get("blueprint_wilson_verdict")
                    != live_rej["blueprint_wilson_verdict"]
                    or ev.get("full_g1_promotion_wilson_gate", {}).get("blueprint_wilson_verdict")
                    != live_prm["blueprint_wilson_verdict"]
                ):
                    wilson_issues.append(f"wilson_spoof:{ek}")
                if not (live_rej["mandatory_gate_passed"] and live_prm["mandatory_gate_passed"] and ev.get("environment_verdict") == "PASS"):
                    wilson_issues.append(f"fpr_gate_not_pass:{ek}:{k_rej},{k_prm}")
            elif ek == STEP2_POWER_2DELTA_500W_ENV:
                live_prm = evaluate_wilson_step2_gate("POWER", k_prm, FORMAL_CALIBRATION_N, failed_reps=0)
                if (
                    ev.get("full_g1_promotion_power_gate", {}).get("blueprint_wilson_verdict") != live_prm["blueprint_wilson_verdict"]
                    or (not live_prm["mandatory_gate_passed"])
                    or ev.get("environment_verdict") != "PASS"
                ):
                    wilson_issues.append(f"p1_2delta_power_not_pass:{k_prm}")
            elif ek == STEP2_ASYMP_1DELTA_1500W_ENV:
                live_rej = evaluate_wilson_step2_gate("POWER", k_rej, FORMAL_CALIBRATION_N, failed_reps=0)
                if (
                    ev.get("null_rejection_power_gate", {}).get("blueprint_wilson_verdict") != live_rej["blueprint_wilson_verdict"]
                    or (not live_rej["mandatory_gate_passed"])
                    or ev.get("environment_verdict") != "PASS"
                ):
                    wilson_issues.append(f"p1_1delta_1500w_power_not_pass:{k_rej}")
            elif ek == STEP2_FINITE_1DELTA_500W_ENV:
                if ev.get("environment_verdict") != "DISCLOSED_FINITE_500W_ORACLE_75P31PCT_PAIRED_WITH_1500W":
                    wilson_issues.append("p1_1delta_500w_verdict_mismatch")

    expected_cal_status = "CALIBRATION_PASS(E02_A2_30M_PIPELINE_WITH_S2_G1_294W_1DELTA_HOLD_RULE)"
    s2_g1_ok = bool(
        len(wilson_issues) == 0
        and cal.get("overall_calibration_summary", {}).get("calibration_status") == expected_cal_status
        and checks.get("calibration_status") == expected_cal_status
    )
    if not s2_g1_ok:
        failed.append("s2_g1_formal_calibration_and_wilson_gates")
    details["s2_g1_formal_calibration_and_wilson_gates"] = {"passed": s2_g1_ok, "issues": wilson_issues}

    # 6. S2-G2 Hard Isolation of Real `A2 30m` `Y60` Gate (Zero Outer Morphology Unblinding, Zero `Y14` / `prob_*`)
    forbidden_s2_cols = {"y_primary", "Y14", "prob_R_full", "prob_R_v1"}
    bad_s2_access: List[str] = []
    for idx_r, row in enumerate(access_rows):
        src_p = str(row.get("source_path", ""))
        if "runs/wo_inc01_20261215/local_cache" in src_p or "r2p_oof_predictions" in src_p or "tq-pro-archive" in src_p:
            bad_s2_access.append(f"row_{idx_r}_forbidden_source:{src_p}")
        if int(row.get("post_2023_rows_materialized", -1)) != 0:
            bad_s2_access.append(f"row_{idx_r}_post2023")
        if "max_close_ts_shanghai" in row and int(row["max_close_ts_shanghai"]) >= D_CUTOFF_SHANGHAI_SEC:
            bad_s2_access.append(f"row_{idx_r}_cutoff_breach")
        for col_p in row.get("columns_projected", []):
            if str(col_p) in forbidden_s2_cols or str(col_p).startswith("prob_"):
                bad_s2_access.append(f"row_{idx_r}_forbidden_col:{col_p}")

    forbidden_leak_keys = {"real_outer_delta_auc", "real_outer_brier", "real_selected_top5"}
    s2_g2_ok = bool(
        len(access_rows) >= 2
        and len(bad_s2_access) == 0
        and int(s2g2.get("x_cand_cols_visible_during_real_y60_stage", -1)) == 0
        and s2g2.get("y60_deleted_before_worker_spawn") is True
        and s2g2.get("y14_accessed_or_computed_in_step2") is False
        and s2g2.get("legacy_oof_probs_accessed_in_step2") is False
        and int(s2g2.get("outer_morphology_fitted_on_real_y60_count", -1)) == 0
        and s2g2.get("real_outer_delta_auc_or_top5_computed_or_saved") is False
        and s2g2.get("null_params_npz_keys_passed_to_workers") == ["p_hat_v1", "v_block", "v_wave"]
        and s2g2.get("ast_s2_g2_worker_coordinator_isolation", {}).get("passed") is True
        and exposure.get("s2_g2_outer_morphology_fitted_on_real_y60_or_y14") is False
        and exposure.get("s2_g2_legacy_oof_probs_accessed_in_step2") is False
        and not bool(set(s2g2.keys()) & forbidden_leak_keys)
    )
    if not s2_g2_ok:
        failed.append("s2_g2_real_y60_hard_isolation")
    details["s2_g2_real_y60_hard_isolation"] = {"passed": s2_g2_ok, "bad_access": bad_s2_access}

    # 7. v3A Donor Exchangeability (`OBS-03`, `>= 80%`, `|mean/median| <= 0.003`) & v3B Dependency Reproduction Gate
    v3a_map = donor.get("v3a_exchangeable_environments", {})
    real_dep = donor.get("real_a2_30m_v3b_s2_g2_dependency_audit", {})
    donor_ok = bool(
        donor.get("obs03_deterministic_sorted_tiebreak_enforced") is True
        and set(v3a_map.keys()) == set(STEP2_V3A_3_ENVS)
        and all(
            v3a_map[k].get("obs03_all_2000_passed") is True
            and float(v3a_map[k].get("min_exchangeable_weight_share", 0.0)) >= V3A_MIN_EXCHANGEABLE_SHARE
            and abs(float(v3a_map[k].get("mean_delta_auc", 1.0))) <= V3A_MEAN_MEDIAN_ABS_TOL
            and abs(float(v3a_map[k].get("median_delta_auc", 1.0))) <= V3A_MEAN_MEDIAN_ABS_TOL
            and abs(float(envs.get(k, {}).get("delta_auc_distribution", {}).get("mean", 1.0))) <= V3A_MEAN_MEDIAN_ABS_TOL
            and abs(float(envs.get(k, {}).get("delta_auc_distribution", {}).get("median", 1.0))) <= V3A_MEAN_MEDIAN_ABS_TOL
            for k in STEP2_V3A_3_ENVS
        )
        and real_dep.get("crossfit_purge_audit", {}).get("zero_shared_natural_wave_id") is True
        and real_dep.get("crossfit_purge_audit", {}).get("zero_maturity_or_embargo_breach") is True
        and real_dep.get("icc_calibration", {}).get("shares_sum_to_1") is True
        and real_dep.get("dependency_verification_50_draws", {}).get("dependency_reproduced_ok") is True
    )
    if not donor_ok:
        failed.append("v3a_donor_and_v3b_dependency_gate")
    details["v3a_donor_and_v3b_dependency_gate"] = {"passed": donor_ok}

    # 8. Symmetry & From-Scratch Reselection Gate (`28,000` replications / `112,000` outer folds)
    sym_envs = sym.get("per_environment", {})
    sym_ok = bool(
        int(sym.get("total_replications_audited", 0)) == 14 * FORMAL_CALIBRATION_N
        and int(sym.get("total_outer_folds_audited", 0)) == 14 * FORMAL_CALIBRATION_N * 4
        and sym.get("from_scratch_standardization_ridge_topk_and_inner_c_enforced") is True
        and set(sym_envs.keys()) == set(STEP2_ALL_14_ENVS)
        and all(
            int(sym_envs[k].get("distinct_outer_top5_tuples_across_2000", 0)) > 1
            and sym_envs[k].get("zero_frozen_topk_cheat_verified") is True
            for k in STEP2_ALL_14_ENVS
        )
    )
    if not sym_ok:
        failed.append("symmetry_and_from_scratch_reselection_gate")
    details["symmetry_and_from_scratch_reselection_gate"] = {"passed": sym_ok}

    # 9. Deterministic REPORT_STEP2.md exact byte match
    expected_md = render_step2_report_markdown(bdir)
    actual_md = (bdir / "REPORT_STEP2.md").read_text(encoding="utf-8")
    report_ok = expected_md == actual_md
    if not report_ok:
        failed.append("deterministic_report_step2_exact_match")
    details["deterministic_report_step2_exact_match"] = {"passed": report_ok}

    return {
        "bundle_passed": len(failed) == 0,
        "failed_checks": failed,
        "details": details,
    }


def run_tamper_suite_step2(bundle_dir: Path) -> Dict[str, Any]:
    """Run 12 adversarial tamper attacks (11 of which RE-SIGN `ARTIFACT_MANIFEST_STEP2.json` after tampering!)
    to prove downstream semantic gates catch every `E02_GEMINI.md`, `S2-G1`, and `S2-G2` violation!
    """
    src_dir = bundle_dir.resolve()
    attacks: List[tuple[str, Callable[[Path], None], str]] = []

    def _a1(d: Path) -> None:
        p = d / "calibration_n3_v3_n2000.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["environments"]["REAL_A2_30M_V3B"]["k_null_rejected_alpha_0p05"] = 127
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T01_SPOOF_WILSON_FPR_127_OF_2000_AS_PASS_RESIGNED", _a1, "s2_g1_formal_calibration_and_wilson_gates"))

    def _a2(d: Path) -> None:
        p = d / "calibration_n3_v3_n2000.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["environments"]["SYNTH_P1_DELTA_1500W"]["k_null_rejected_alpha_0p05"] = 1635
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T02_SPOOF_WILSON_POWER_1635_OF_2000_AS_PASS_RESIGNED", _a2, "s2_g1_formal_calibration_and_wilson_gates"))

    def _a3(d: Path) -> None:
        p = d / "PROTOCOL_STEP2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["g1_delta_auc_target"] = 0.008
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T03_S2_G1_LOWER_DELTA_TARGET_BELOW_0P010_RESIGNED", _a3, "s2_g1_formal_calibration_and_wilson_gates"))

    def _a4(d: Path) -> None:
        p = d / "calibration_n3_v3_n2000.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["environments"]["SYNTH_N3_V3B"]["n_completed"] = 1999
        doc["environments"]["SYNTH_N3_V3B"]["failed_reps"] = 1
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T04_DROP_1_FAILED_REPLICATION_IN_N2000_RESIGNED", _a4, "s2_g1_formal_calibration_and_wilson_gates"))

    def _a5(d: Path) -> None:
        p = d / "evidence/s2_g2_real_y60_isolation_proof.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["outer_morphology_fitted_on_real_y60_count"] = 1
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T05_S2_G2_UNBLIND_OUTER_MORPHOLOGY_ON_REAL_Y60_RESIGNED", _a5, "s2_g2_real_y60_hard_isolation"))

    def _a6(d: Path) -> None:
        p = d / "evidence/symmetry_reselection_audit_step2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["per_environment"]["REAL_A2_30M_V3B"]["distinct_outer_top5_tuples_across_2000"] = 1
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T06_FREEZE_TOPK_ACROSS_2000_NULL_DRAWS_RESIGNED", _a6, "symmetry_and_from_scratch_reselection_gate"))

    def _a7(d: Path) -> None:
        p = d / "donor_exchangeability_audit.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["v3a_exchangeable_environments"]["SYNTH_N3_V3A"]["min_exchangeable_weight_share"] = 0.72
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T07_V3A_LOW_EXCHANGEABILITY_BELOW_80PCT_RESIGNED", _a7, "v3a_donor_and_v3b_dependency_gate"))

    def _a8(d: Path) -> None:
        p = d / "PROTOCOL_STEP2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["step3_outer_fold_y_unblinded"] = True
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T08_UNAUTHORIZED_STEP3_UNBLIND_FLAG_RESIGNED", _a8, "stage_non_overwrite_and_governance_inheritance"))

    def _a9(d: Path) -> None:
        p = d / "src/e02_step2_worker.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_bad_imp = lambda x: np." + "nan_to_num(x)\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T09_INJECT_NAN_TO_NUM_IMPUTATION_IN_WORKER_RESIGNED", _a9, "ast_zero_imputation_zero_legacy_and_s2_g2_code_isolation"))

    def _a10(d: Path) -> None:
        p = d / "EXPOSURE_STEP2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["inherited_historical_incidents"] = []
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T10_ERASE_INC_E01_S2_01_FOOTNOTE_RESIGNED", _a10, "stage_non_overwrite_and_governance_inheritance"))

    def _a11(d: Path) -> None:
        p = d / "data_access_log_step2.jsonl"
        rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        rows[0]["columns_projected"].append("prob_R_full")
        p.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks.append(("T11_S2_G2_PROJECT_LEGACY_PROB_COLUMN_IN_STEP2_RESIGNED", _a11, "s2_g2_real_y60_hard_isolation"))

    def _a12(d: Path) -> None:
        p = d / "REPORT_STEP2.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n<!-- unauthorized manual edit -->\n", encoding="utf-8")

    attacks.append(("T12_UNREGISTERED_REPORT_EDIT_WITHOUT_RESIGN", _a12, "artifact_manifest_step2_and_hygiene"))

    manifest_rel_paths = [
        e["path"]
        for e in json.loads((src_dir / "ARTIFACT_MANIFEST_STEP2.json").read_text(encoding="utf-8"))["files"]
    ] + ["ARTIFACT_MANIFEST_STEP2.json"]

    results: List[Dict[str, Any]] = []
    all_caught = True
    for attack_id, mutator, expected_gate in attacks:
        with tempfile.TemporaryDirectory(prefix="e02_s2_tamper_") as td:
            tdir = Path(td)
            for rel in manifest_rel_paths:
                dst = tdir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_dir / rel, dst)
            mutator(tdir)
            vres = verify_bundle_step2(tdir)
            caught = (not vres["bundle_passed"]) and (expected_gate in vres["failed_checks"])
            if not caught:
                all_caught = False
            results.append(
                {
                    "attack_id": attack_id,
                    "expected_failed_gate": expected_gate,
                    "bundle_passed_after_tamper": vres["bundle_passed"],
                    "failed_checks": vres["failed_checks"],
                    "caught_as_expected": caught,
                }
            )

    return {
        "n_attacks": len(results),
        "n_caught": sum(1 for r in results if r["caught_as_expected"]),
        "all_tamper_caught": all_caught,
        "attacks": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ver = sub.add_parser("verify")
    p_ver.add_argument("--bundle-dir", type=Path, default=Path("."))

    p_tmp = sub.add_parser("tamper-test")
    p_tmp.add_argument("--bundle-dir", type=Path, default=Path("."))

    p_cmp = sub.add_parser("cross-arch-compare")
    p_cmp.add_argument("--json-a", type=Path, required=True)
    p_cmp.add_argument("--json-b", type=Path, required=True)
    p_cmp.add_argument("--atol", type=float, default=1e-10)

    args = ap.parse_args()
    if args.cmd == "verify":
        res = verify_bundle_step2(args.bundle_dir)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_tamper_suite_step2(args.bundle_dir)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["all_tamper_caught"] else 2
    if args.cmd == "cross-arch-compare":
        a = json.loads(args.json_a.read_text(encoding="utf-8"))
        b = json.loads(args.json_b.read_text(encoding="utf-8"))
        res = compare_cross_arch(a, b, atol=float(args.atol))
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["passed"] else 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
