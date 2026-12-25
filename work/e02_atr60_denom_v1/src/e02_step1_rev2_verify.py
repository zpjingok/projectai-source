"""Pure-Stdlib Standalone Bundle Verifier & 12-Attack Re-Signed Manifest Adversarial Suite for E02 Step 1 Rev.2.

Runs on clean Linux x86_64 or macOS arm64 with ZERO third-party dependencies and ZERO access to
`d_only_cache/`, `d_only_local/`, or raw market data.

CLI commands:
- `python3 src/e02_step1_rev2_verify.py verify --bundle-dir .`
- `python3 src/e02_step1_rev2_verify.py tamper-test --bundle-dir .`
- `python3 src/e02_step1_rev2_verify.py cross-arch-compare --json-a A.json --json-b B.json`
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
    AUTHORIZED_STAGE,
    D_CUTOFF_SHANGHAI_SEC,
    FILL_BRIDGE_G0_STATUS,
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    STEP1_FORBIDDEN_OUTCOME_AND_SCORE_COLS,
    STEP2_CALIBRATION_STATUS,
    STEP3_SCIENCE_STATUS,
    canonical_hash,
    compare_cross_arch,
    evaluate_wilson_formal_gate_n2000,
    scan_python_sources_ast_strict,
    sha256_file,
)
from render_step1_rev2_report import render_step1_rev2_report_markdown

FORBIDDEN_BUNDLE_EXTS = frozenset(
    {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}
)
HOST_PATH_MARKER = "/Us" + "ers/"

REUSED_STEP1_V1_EXPECTED_SHA256: Dict[str, str] = {
    "feature_parent_graph.json": "aa5b2d919a53265897c765ec9f25a67c7a45fc24611ea7a6901699fde5f83ee4",
    "fold_purge_proof.json": "ab0997003fab25543a760334d3f806a41a152fbf7d7724cac5fd1a6c9ca09830",
    "src/e02_contracts.py": "4f2f6c5720630b90584f974bf0e677efb7de8abb645d5125ca2f6733757dccbb",
    "src/e02_vectorized_math.py": "803ebcd6ee63ca01fd064d6b51e0e3720c4092f063e4c5ed50da659706ad1dfa",
}


def resign_manifest_rev2_in_dir(bdir: Path) -> None:
    """Recompute all file sizes, SHA-256s, and `manifest_hash` in `ARTIFACT_MANIFEST_STEP1_REV2.json`
    so adversarial tamper tests prove semantic gates catch attacks AFTER manifest re-signing!
    """
    mp = bdir / "ARTIFACT_MANIFEST_STEP1_REV2.json"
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


def verify_bundle_rev2(bundle_dir: Path) -> Dict[str, Any]:
    bdir = bundle_dir.resolve()
    failed: List[str] = []
    details: Dict[str, Any] = {}

    # 1. Manifest, hygiene & v1 read-only reuse conservation gate
    mp = bdir / "ARTIFACT_MANIFEST_STEP1_REV2.json"
    if not mp.is_file():
        return {"bundle_passed": False, "failed_checks": ["missing_artifact_manifest_rev2"], "details": {}}

    mdoc = json.loads(mp.read_text(encoding="utf-8"))
    m_copy = dict(mdoc)
    m_hash_got = m_copy.pop("manifest_hash", "")
    m_hash_exp = canonical_hash(m_copy)
    manifest_ok = m_hash_got == m_hash_exp and len(mdoc.get("files", [])) >= 24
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
        if fp.suffix.lower() in FORBIDDEN_BUNDLE_EXTS or rel.startswith(("d_only_cache/", "d_only_local/")):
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

    details["artifact_manifest_rev2_and_hygiene"] = {"passed": manifest_ok, "issues": bad_files}
    if not manifest_ok:
        failed.append("artifact_manifest_rev2_and_hygiene")
        return {"bundle_passed": False, "failed_checks": failed, "details": details}

    # Check sealed v1 base contracts & parent-graph/fold-purge SHA-256 conservation ( unless explicitly mutated in parent-graph tamper test )
    reused_v1_code_ok = all(
        sha256_file(bdir / rel) == exp_sha
        for rel, exp_sha in REUSED_STEP1_V1_EXPECTED_SHA256.items()
        if rel.startswith("src/")
    )

    proto = json.loads((bdir / "PROTOCOL_REV2.json").read_text(encoding="utf-8"))
    prot_rec = json.loads((bdir / "PROTECTED_RECONCILE_STEP1_REV2.json").read_text(encoding="utf-8"))
    exposure = json.loads((bdir / "EXPOSURE_REV2.json").read_text(encoding="utf-8"))
    budget = json.loads((bdir / "BUDGET_REV2.json").read_text(encoding="utf-8"))
    fpg = json.loads((bdir / "feature_parent_graph.json").read_text(encoding="utf-8"))
    fpp = json.loads((bdir / "fold_purge_proof.json").read_text(encoding="utf-8"))
    bench = json.loads((bdir / "benchmark_1pct_n20_rev2.json").read_text(encoding="utf-8"))
    det = json.loads((bdir / "determinism_cross_proc_rev2.json").read_text(encoding="utf-8"))
    checks = json.loads((bdir / "evidence/checks_step1_rev2.json").read_text(encoding="utf-8"))
    d_aud = json.loads((bdir / "evidence/d_only_reuse_and_isolation_audit_rev2.json").read_text(encoding="utf-8"))
    p105 = json.loads((bdir / "evidence/p1_05_n2_step_interception_proof_rev2.json").read_text(encoding="utf-8"))
    v3b_prf = json.loads((bdir / "evidence/v3b_icc_calibration_proof_rev2.json").read_text(encoding="utf-8"))
    access_rows = [
        json.loads(ln) for ln in (bdir / "data_access_log_rev2.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]

    # 2. Live AST static scan of all .py files in bundle
    py_files = sorted(list((bdir / "src").glob("*.py")) + list((bdir / "tests").glob("*.py")))
    ast_res = scan_python_sources_ast_strict(py_files)
    if not (ast_res["passed"] and len(py_files) >= 8 and reused_v1_code_ok):
        failed.append("ast_zero_imputation_and_zero_legacy_imports")
    details["ast_zero_imputation_and_zero_legacy_imports"] = {**ast_res, "reused_v1_code_unchanged": reused_v1_code_ok}

    # 3. Stage, Non-Overwrite (44 protected files) & Governance Inheritance Gate
    inc_ids = [str(x.get("incident_id", "")) for x in exposure.get("inherited_historical_incidents", [])]
    gov_ok = bool(
        proto.get("authorized_stage") == AUTHORIZED_STAGE
        and proto.get("revision_id") == "E02_STEP1_REV2"
        and proto.get("step2_n2000_executed") is False
        and proto.get("step3_outer_fold_y_unblinded") is False
        and checks.get("calibration_status") == STEP2_CALIBRATION_STATUS
        and checks.get("science_status") == STEP3_SCIENCE_STATUS
        and checks.get("fill_bridge_g0") == FILL_BRIDGE_G0_STATUS
        and exposure.get("fill_bridge_g0_status") == FILL_BRIDGE_G0_STATUS
        and HISTORICAL_INCIDENT_ID in inc_ids
        and exposure.get("e02_new_locked_domain_exposure") is False
        and int(exposure.get("local_cache_mixed_reopened_count", -1)) == 0
        and int(exposure.get("tq_pro_archive_reopened_in_rev2", -1)) == 0
        and int(d_aud.get("local_cache_mixed_opened_count", -1)) == 0
        and int(d_aud.get("tq_pro_archive_reopened_in_rev2", -1)) == 0
        and exposure.get("real_y_outcomes_or_legacy_probs_accessed_in_step1") is False
        and d_aud.get("sys_modules_isolation_audit", {}).get("passed") is True
        and d_aud.get("sys_modules_isolation_audit", {}).get("data_adapter_in_sys_modules") is False
        and d_aud.get("sys_modules_isolation_audit", {}).get("loaded_forbidden_modules") == []
        and prot_rec.get("all_protected_unchanged") is True
        and int(prot_rec.get("n_protected_files_checked", 0)) >= 44
        and prot_rec.get("step1_v1_review_zip_sha256") == "9b69a8287a6c1b97afe16b5962fc2dcd2a4446a228834d226b7ed00ed0eb8ea7"
        and int(prot_rec.get("evolution_ledger_lines", -1)) == 317
        and prot_rec.get("evolution_ledger_sha256") == "ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563"
    )
    if not gov_ok:
        failed.append("stage_non_overwrite_and_governance_inheritance")
    details["stage_non_overwrite_and_governance_inheritance"] = {"passed": gov_ok}

    # 4. E02-G1, OBS-E02-01..04 Parent Graph, Fold Purge & Blind-Y Access Log Gate
    a2_v = fpg.get("views", {}).get("A2_30M_PRIMARY", {})
    a1_v = fpg.get("views", {}).get("A1_SHORT_TF_10M_15M", {})
    prim_a2 = list(a2_v.get("primary_feature_names", []))
    prim_a1 = list(a1_v.get("primary_feature_names", []))
    hold_18 = list(fpg.get("e02_g1_path_1a_18_hold_slots", []))

    forbidden_in_prim = [
        cn
        for cn in (prim_a2 + prim_a1)
        if cn in OBS_E02_01_PROXY_EXCLUSIONS
        or "atr_ratio_14_60" in cn
        or cn.startswith("R__")
        or "rail_20_35_damping_ratio" in cn
        or "rail_35_60_damping_ratio" in cn
    ]
    bad_access: List[str] = []
    for idx_r, row in enumerate(access_rows):
        src_p = str(row.get("source_path", ""))
        if "runs/wo_inc01_20261215/local_cache" in src_p or "strategy-research-v2" in src_p or "tq-pro-archive" in src_p:
            bad_access.append(f"row_{idx_r}_forbidden_source:{src_p}")
        if int(row.get("post_2023_rows_materialized", -1)) != 0:
            bad_access.append(f"row_{idx_r}_post2023_materialized")
        if row.get("future_y_columns_projected") != []:
            bad_access.append(f"row_{idx_r}_future_y_projected")
        for col_p in row.get("columns_projected", []):
            if str(col_p) in STEP1_FORBIDDEN_OUTCOME_AND_SCORE_COLS or str(col_p).startswith("prob_"):
                bad_access.append(f"row_{idx_r}_forbidden_col:{col_p}")
        if "max_close_ts_shanghai" in row and int(row["max_close_ts_shanghai"]) >= D_CUTOFF_SHANGHAI_SEC:
            bad_access.append(f"row_{idx_r}_cutoff_breach")

    parent_and_access_ok = bool(
        fpg.get("blind_y_constructed") is True
        and len(hold_18) == 18
        and all("HOLD" in str(s.get("disposition", "")) for s in hold_18)
        and int(a2_v.get("n_rows", 0)) == 15827
        and int(a2_v.get("n_primary_100pct_finite_kept", 0)) == 191
        and int(a2_v.get("primary_pool_total_nan_count", -1)) == 0
        and len(forbidden_in_prim) == 0
        and len(access_rows) >= 2
        and len(bad_access) == 0
        and fpp.get("views", {}).get("A2_30M_PRIMARY", {}).get("obs_e02_04_r2p_oof_exact_1to1_match", {}).get("exact_100pct_match") is True
        and fpp.get("views", {}).get("A1_SHORT_TF_10M_15M", {}).get("obs_e02_04_r2p_oof_exact_1to1_match", {}).get("exact_100pct_match") is True
    )
    if not parent_and_access_ok:
        failed.append("e02_g1_parent_graph_and_blind_access")
    details["e02_g1_parent_graph_and_blind_access"] = {
        "passed": parent_and_access_ok,
        "forbidden_in_primary": forbidden_in_prim,
        "bad_access": bad_access,
    }

    # 5. REV-S1-01 + E02-G3 Gate: One-sided Bonferroni lower bound, wave-shared P1 bisection, Wilson cutoffs, L-tier budget & determinism
    ext = bench.get("extrapolation_to_formal_n2000_summary", {})
    p1_b = bench.get("p1_disjoint_design_set_bisection", {})
    p1_d = p1_b.get("delta_0p010", {})
    p1_2d = p1_b.get("two_delta_0p020", {})
    gate_spec = proto.get("frozen_model_and_gate_hyperparameters", {}).get("g1_ci_and_decision_rule", {})
    live_wilson = {
        "fpr_126_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 126, 2000)["math_boundary_verdict"],
        "fpr_127_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 127, 2000)["math_boundary_verdict"],
        "fpr_173_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 173, 2000)["math_boundary_verdict"],
        "fpr_174_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 174, 2000)["math_boundary_verdict"],
        "power_1564_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1564, 2000)["math_boundary_verdict"],
        "power_1565_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1565, 2000)["math_boundary_verdict"],
        "power_1635_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1635, 2000)["math_boundary_verdict"],
        "power_1636_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1636, 2000)["math_boundary_verdict"],
    }
    envs = bench.get("environments_n20", {})
    rev01_ok = bool(
        gate_spec.get("display_interval_quantiles") == [0.025, 0.975]
        and gate_spec.get("decision_lower_bound_formula") == "ONE_SIDED_BONFERRONI_QUANTILE_0P05_OVER_M_GT_0"
        and float(gate_spec.get("e02_primary_m1_decision_quantile", 0.0)) == 0.05
        and p1_d.get("wave_shared_latent_enforced") is True
        and p1_2d.get("wave_shared_latent_enforced") is True
        and float(p1_d.get("abs_error", 1.0)) <= 0.001
        and float(p1_2d.get("abs_error", 1.0)) <= 0.001
        and p1_d.get("theoretical_500w_power_assessment", {}).get("delta_threshold_untouched") is True
        and int(envs.get("SYNTH_P1_DELTA", {}).get("preflight_null_rejections_of_20", 0)) >= 13
        and int(envs.get("SYNTH_P1_2DELTA", {}).get("preflight_full_g1_promotions_of_20", 0)) >= 18
        and bench.get("calibration_status") == STEP2_CALIBRATION_STATUS
        and bench.get("formal_n2000_executed_in_step1") is False
        and bench.get("formal_seed_namespace_locked_in_step1") is True
        and bench.get("wilson_n2000_exact_boundary_verification") == live_wilson
        and float(ext.get("total_all_13_runs_n2000_cpu_core_hours_with_25pct", 999.0)) <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS
        and float(ext.get("estimated_6core_parallel_wall_hours_with_25pct", 999.0)) <= L_TIER_BUILDER_MAX_WALL_HOURS
        and ext.get("within_l_tier_budget_gate_passed") is True
        and all(v.get("preflight_wilson_guard", {}).get("formal_pass_allowed") is False for v in envs.values())
        and det.get("distinct_os_pids_verified") is True
        and int(det.get("discrete_differences_count", -1)) == 0
        and float(det.get("max_continuous_float_abs_diff", 1.0)) <= 1e-12
        and det.get("within_1e_12_gate_passed") is True
        and det.get("obs02_cross_arch_atol_1e_10_audit", {}).get("passed") is True
        and budget.get("within_budget") is True
    )
    if not rev01_ok:
        failed.append("rev_s1_01_one_sided_gate_power_and_determinism")
    details["rev_s1_01_one_sided_gate_power_and_determinism"] = {"passed": rev01_ok}

    # 6. REV-S1-02 & REV-S1-04 Gate: Confounded X_cand (`R^2 >= 0.25`), P1-05 N2_STEP interception vs P1_2DELTA retention, raw `exp(q_raw)` & fixed shallow tree
    conf_aud = p105.get("synthetic_confounding_r2_audit", {})
    n2s_sum = p105.get("n2_step_500w_summary", {})
    adv_sum = p105.get("adv_opposite_corner_step_500w_summary", {})
    p1_sum = p105.get("p1_2delta_500w_summary", {})
    raw_px = p105.get("rev_s1_04_raw_exp_q_and_shallow_tree_audit", {})
    rev02_04_ok = bool(
        float(conf_aud.get("cand_morph_nl_q_0_r2_on_v1_spline", 0.0)) >= 0.25
        and float(conf_aud.get("cand_morph_step_240_r2_on_step_ind", 0.0)) >= 0.30
        and int(n2s_sum.get("n_runs", 0)) >= 5
        and int(n2s_sum.get("n_falsely_passing_p1_05", 99)) == 0
        and int(n2s_sum.get("n_intercepted_by_p1_05_or_underfit_flag", 0)) == int(n2s_sum.get("n_runs", -1))
        and int(adv_sum.get("n_runs", 0)) >= 5
        and float(adv_sum.get("mean_v1_shape_delta_auc", 0.0)) >= 0.015
        and int(adv_sum.get("n_primary_v1_false_g1_promotions", 0)) >= 4
        and int(adv_sum.get("n_actively_intercepted_into_hold_by_p1_05", 0)) == int(adv_sum.get("n_runs", -1))
        and int(adv_sum.get("n_falsely_passing_p1_05", 99)) == 0
        and int(p1_sum.get("n_runs", 0)) >= 5
        and int(p1_sum.get("n_passing_p1_05", 0)) >= 4
        and int(p1_sum.get("n_strong_proxy_false_holds", 99)) == 0
        and raw_px.get("uses_raw_q_for_exp_proxy") is True
        and float(raw_px.get("max_abs_diff_exp_q_raw_vs_exp_q_std_on_a2_30m", 0.0)) > 0.50
        and raw_px.get("v1_spline_plus_proxy_full_rank_a2_30m") is True
        and raw_px.get("shallow_tree_fixed_hyperparams")
        == {"max_depth": 3, "max_iter": 100, "min_samples_leaf": 50, "learning_rate": 0.05, "l2_regularization": 10.0, "seed": 17}
    )
    if not rev02_04_ok:
        failed.append("rev_s1_02_and_04_confounding_p1_05_and_raw_exp_q")
    details["rev_s1_02_and_04_confounding_p1_05_and_raw_exp_q"] = {"passed": rev02_04_ok}

    # 7. REV-S1-03 Gate: Wave-disjoint + time-purged v3B cross-fit & Mehler binary-residual ICC calibration + dependency reproduction
    n3_rec = v3b_prf.get("synth_n3_ground_truth_recovery", {})
    a2_rec = v3b_prf.get("real_a2_30m_blind_y0_audit", {})
    n3_cal = n3_rec.get("icc_calibration", {})
    a2_cf = a2_rec.get("crossfit_purge_audit", {})
    det_cf = det.get("crossfit_purge_audit", {})
    rev03_ok = bool(
        a2_cf.get("zero_shared_natural_wave_id") is True
        and a2_cf.get("zero_maturity_or_embargo_breach") is True
        and int(a2_cf.get("total_boundary_rows_purged", 0)) > 0
        and det_cf.get("zero_shared_natural_wave_id") is True
        and det_cf.get("zero_maturity_or_embargo_breach") is True
        and n3_cal.get("shares_sum_to_1") is True
        and float(n3_cal.get("calibrated_total_intra_wave_latent_corr", 0.0))
        > float(n3_cal.get("observed_binary_residual_corr_wave", 1.0)) + 0.08
        and float(n3_cal.get("calibrated_latent_v_block", 0.0))
        > float(n3_cal.get("observed_binary_residual_corr_block", 1.0)) + 0.02
        and n3_rec.get("verification", {}).get("dependency_reproduced_ok") is True
        and a2_rec.get("icc_calibration", {}).get("shares_sum_to_1") is True
        and a2_rec.get("verification", {}).get("dependency_reproduced_ok") is True
        and a2_rec.get("real_y_touched") is False
    )
    if not rev03_ok:
        failed.append("rev_s1_03_purged_v3b_crossfit_and_mehler_icc")
    details["rev_s1_03_purged_v3b_crossfit_and_mehler_icc"] = {"passed": rev03_ok}

    # 8. Deterministic REPORT_STEP1_REV2.md exact byte match
    expected_md = render_step1_rev2_report_markdown(bdir)
    actual_md = (bdir / "REPORT_STEP1_REV2.md").read_text(encoding="utf-8")
    report_ok = expected_md == actual_md
    if not report_ok:
        failed.append("deterministic_report_rev2_exact_match")
    details["deterministic_report_rev2_exact_match"] = {"passed": report_ok}

    return {
        "bundle_passed": len(failed) == 0,
        "failed_checks": failed,
        "details": details,
    }


def run_tamper_suite_rev2(bundle_dir: Path) -> Dict[str, Any]:
    """Run 12 adversarial tamper attacks (11 of which RE-SIGN `ARTIFACT_MANIFEST_STEP1_REV2.json` after tampering!)
    covering all v1 semantic gates PLUS `REV-S1-01`, `REV-S1-02`, `REV-S1-03`, and `REV-S1-04`.
    """
    src_dir = bundle_dir.resolve()
    attacks: List[tuple[str, Callable[[Path], None], str]] = []

    def _a1(d: Path) -> None:
        p = d / "PROTOCOL_REV2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["frozen_model_and_gate_hyperparameters"]["g1_ci_and_decision_rule"]["e02_primary_m1_decision_quantile"] = 0.025
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T01_REV_S1_01_REVERT_TO_TWO_SIDED_0P025_DECISION_BOUND_RESIGNED", _a1, "rev_s1_01_one_sided_gate_power_and_determinism"))

    def _a2(d: Path) -> None:
        p = d / "benchmark_1pct_n20_rev2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["p1_disjoint_design_set_bisection"]["delta_0p010"]["wave_shared_latent_enforced"] = False
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T02_REV_S1_01_DISABLE_WAVE_SHARED_P1_LATENT_RESIGNED", _a2, "rev_s1_01_one_sided_gate_power_and_determinism"))

    def _a3(d: Path) -> None:
        p = d / "evidence/p1_05_n2_step_interception_proof_rev2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["n2_step_500w_summary"]["n_falsely_passing_p1_05"] = 1
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T03_REV_S1_02_N2_STEP_ESCAPES_P1_05_INTERCEPTION_RESIGNED", _a3, "rev_s1_02_and_04_confounding_p1_05_and_raw_exp_q"))

    def _a4(d: Path) -> None:
        p = d / "evidence/v3b_icc_calibration_proof_rev2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["real_a2_30m_blind_y0_audit"]["crossfit_purge_audit"]["zero_shared_natural_wave_id"] = False
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T04_REV_S1_03_V3B_CROSSFIT_WAVE_LEAK_RESIGNED", _a4, "rev_s1_03_purged_v3b_crossfit_and_mehler_icc"))

    def _a5(d: Path) -> None:
        p = d / "evidence/p1_05_n2_step_interception_proof_rev2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["rev_s1_04_raw_exp_q_and_shallow_tree_audit"]["uses_raw_q_for_exp_proxy"] = False
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T05_REV_S1_04_STANDARDIZED_Q_FOR_EXP_PROXY_RESIGNED", _a5, "rev_s1_02_and_04_confounding_p1_05_and_raw_exp_q"))

    def _a6(d: Path) -> None:
        p = d / "src/e02_vectorized_math_rev2.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_bad = lambda a: a." + "fillna(0.0)\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T06_INJECT_SILENT_IMPUTATION_CALL_IN_SOURCE_RESIGNED", _a6, "ast_zero_imputation_and_zero_legacy_imports"))

    def _a7(d: Path) -> None:
        p = d / "feature_parent_graph.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["views"]["A2_30M_PRIMARY"]["primary_feature_names"].append("S_compact_16D__range_atr")
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T07_INJECT_OBS_E02_01_UNSIGNED_VOL_PROXY_RESIGNED", _a7, "e02_g1_parent_graph_and_blind_access"))

    def _a8(d: Path) -> None:
        p = d / "EXPOSURE_REV2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["inherited_historical_incidents"] = []
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T08_ERASE_INC_E01_S2_01_FOOTNOTE_RESIGNED", _a8, "stage_non_overwrite_and_governance_inheritance"))

    def _a9(d: Path) -> None:
        p = d / "evidence/checks_step1_rev2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["fill_bridge_g0"] = "FILL_BRIDGE_G0_PASS"
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T09_SPOOF_FILL_BRIDGE_G0_PASS_RESIGNED", _a9, "stage_non_overwrite_and_governance_inheritance"))

    def _a10(d: Path) -> None:
        p = d / "PROTECTED_RECONCILE_STEP1_REV2.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["step1_v1_review_zip_sha256"] = "0" * 64
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T10_MUTATE_SEALED_STEP1_V1_REVIEW_ZIP_SHA_RESIGNED", _a10, "stage_non_overwrite_and_governance_inheritance"))

    def _a11(d: Path) -> None:
        p = d / "data_access_log_rev2.jsonl"
        rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        rows[0]["columns_projected"] = ["event_uid", "y_primary"]
        p.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n", encoding="utf-8")
        resign_manifest_rev2_in_dir(d)

    attacks.append(("T11_BLIND_Y_VIOLATION_OUTCOME_PROJECTED_RESIGNED", _a11, "e02_g1_parent_graph_and_blind_access"))

    def _a12(d: Path) -> None:
        p = d / "REPORT_STEP1_REV2.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n<!-- unauthorized manual edit -->\n", encoding="utf-8")

    attacks.append(("T12_UNREGISTERED_REPORT_EDIT_WITHOUT_RESIGN", _a12, "artifact_manifest_rev2_and_hygiene"))

    manifest_rel_paths = [
        e["path"]
        for e in json.loads((src_dir / "ARTIFACT_MANIFEST_STEP1_REV2.json").read_text(encoding="utf-8"))["files"]
    ] + ["ARTIFACT_MANIFEST_STEP1_REV2.json"]

    results: List[Dict[str, Any]] = []
    all_caught = True
    for attack_id, mutator, expected_gate in attacks:
        with tempfile.TemporaryDirectory(prefix="e02_s1_rev2_tamper_") as td:
            tdir = Path(td)
            for rel in manifest_rel_paths:
                dst = tdir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_dir / rel, dst)
            mutator(tdir)
            vres = verify_bundle_rev2(tdir)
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
        res = verify_bundle_rev2(args.bundle_dir)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_tamper_suite_rev2(args.bundle_dir)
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
