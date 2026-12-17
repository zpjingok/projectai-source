"""Pure-Stdlib Standalone Bundle Verifier & 12-Attack Re-Signed Manifest Adversarial Suite for E02 Step 3.

Runs on clean Linux x86_64 or macOS arm64 with ZERO third-party dependencies and ZERO access to
`d_only_cache/`, `d_only_local/`, or raw market data.

CLI commands:
- `python3 src/e02_step3_verify.py verify --bundle-dir .`
- `python3 src/e02_step3_verify.py tamper-test --bundle-dir .`
- `python3 src/e02_step3_verify.py cross-arch-compare --json-a A.json --json-b B.json`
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
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    PURE_MORPH_BLOCK_NAMES_PURE,
    canonical_hash,
    compare_cross_arch,
    scan_python_sources_ast_strict,
    sha256_file,
)
from e02_step2_contracts import G1_DELTA_TARGET_LOCKED
from e02_step3_contracts import (
    AUTHORIZED_STAGE_STEP3,
    HOLM_BLOCK10_M,
    P1_05_PROXY_THRESHOLD,
    SEALED_STEP1_REV2_REVIEW_ZIP_SHA256,
    SEALED_STEP1_V1_REVIEW_ZIP_SHA256,
    SEALED_STEP2_REVIEW_ZIP_SHA256,
    STEP3_BOOTSTRAP_DRAWS,
    STEP3_REVISION_ID,
    build_blueprint_s10_downstream_matrix,
    evaluate_e02_step3_science_verdict,
    holm_bonferroni_adjust,
)
from render_step3_report import render_step3_report_markdown

FORBIDDEN_BUNDLE_EXTS = frozenset(
    {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}
)
HOST_PATH_MARKER = "/Us" + "ers/"

REUSED_FROZEN_CODE_SHA256: Dict[str, str] = {
    "src/e02_contracts.py": "4f2f6c5720630b90584f974bf0e677efb7de8abb645d5125ca2f6733757dccbb",
    "src/e02_vectorized_math.py": "803ebcd6ee63ca01fd064d6b51e0e3720c4092f063e4c5ed50da659706ad1dfa",
    "src/e02_vectorized_math_rev2.py": "f8d4e19d4869091948965f34984ff737fac83a3760728161884bd87d9201fce6",
    "src/e02_determinism_worker_rev2.py": "72835eae5e56dc0abe0dc16f8479ce892d2ba5b04e1b122c43575cc2603f054d",
    "src/e02_step2_contracts.py": "90695f216905636caea110da1736565e3486f5f2bd7dbe27f9e380e63052fbcd",
}


def resign_manifest_step3_in_dir(bdir: Path) -> None:
    """Recompute all file sizes, SHA-256s, and `manifest_hash` in `ARTIFACT_MANIFEST_STEP3.json`
    so adversarial tamper tests prove semantic gates catch attacks AFTER manifest re-signing!
    """
    mp = bdir / "ARTIFACT_MANIFEST_STEP3.json"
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


def verify_bundle_step3(bundle_dir: Path) -> Dict[str, Any]:
    bdir = bundle_dir.resolve()
    failed: List[str] = []
    details: Dict[str, Any] = {}

    # 1. Manifest & hygiene gate (zero raw data, zero symlinks, zero host personal paths)
    mp = bdir / "ARTIFACT_MANIFEST_STEP3.json"
    if not mp.is_file():
        return {"bundle_passed": False, "failed_checks": ["missing_artifact_manifest_step3"], "details": {}}

    mdoc = json.loads(mp.read_text(encoding="utf-8"))
    m_copy = dict(mdoc)
    m_hash_got = m_copy.pop("manifest_hash", "")
    m_hash_exp = canonical_hash(m_copy)
    manifest_ok = m_hash_got == m_hash_exp and len(mdoc.get("files", [])) >= 30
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
        if fp.suffix.lower() in FORBIDDEN_BUNDLE_EXTS or rel.startswith(("d_only_cache/", "d_only_local/", "tmp_")):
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

    details["artifact_manifest_step3_and_hygiene"] = {"passed": manifest_ok, "issues": bad_files}
    if not manifest_ok:
        failed.append("artifact_manifest_step3_and_hygiene")
        return {"bundle_passed": False, "failed_checks": failed, "details": details}

    reused_code_ok = all(sha256_file(bdir / rel) == exp_sha for rel, exp_sha in REUSED_FROZEN_CODE_SHA256.items())

    proto = json.loads((bdir / "PROTOCOL_STEP3.json").read_text(encoding="utf-8"))
    prot_rec = json.loads((bdir / "PROTECTED_RECONCILE_STEP3.json").read_text(encoding="utf-8"))
    exposure = json.loads((bdir / "EXPOSURE_STEP3.json").read_text(encoding="utf-8"))
    budget = json.loads((bdir / "BUDGET_STEP3.json").read_text(encoding="utf-8"))
    fpg = json.loads((bdir / "feature_parent_graph.json").read_text(encoding="utf-8"))
    bridge = json.loads((bdir / "legacy_score_bridge.json").read_text(encoding="utf-8"))
    grid = json.loads((bdir / "grid_2x2_results.json").read_text(encoding="utf-8"))
    p105 = json.loads((bdir / "p1_05_attribution.json").read_text(encoding="utf-8"))
    blk10 = json.loads((bdir / "block10_diagnostics.json").read_text(encoding="utf-8"))
    rt = json.loads((bdir / "right_tail_audit.json").read_text(encoding="utf-8"))
    a260 = json.loads((bdir / "a2_60m_hold_diagnostic.json").read_text(encoding="utf-8"))
    a1 = json.loads((bdir / "a1_short_tf_attachment.json").read_text(encoding="utf-8"))
    res = json.loads((bdir / "results_step3.json").read_text(encoding="utf-8"))
    checks = json.loads((bdir / "evidence/checks_step3.json").read_text(encoding="utf-8"))
    frozen = json.loads((bdir / "evidence/frozen_forecasts_manifest_step3.json").read_text(encoding="utf-8"))
    access_rows = [
        json.loads(ln) for ln in (bdir / "data_access_log_step3.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()
    ]

    # 2. Live AST static scan of all .py files (zero imputation, zero legacy imports, reused frozen code unchanged)
    py_files = sorted(list((bdir / "src").glob("*.py")) + list((bdir / "tests").glob("*.py")))
    ast_res = scan_python_sources_ast_strict(py_files)
    if not (ast_res["passed"] and len(py_files) >= 10 and reused_code_ok):
        failed.append("ast_zero_imputation_zero_legacy_and_frozen_code")
    details["ast_zero_imputation_zero_legacy_and_frozen_code"] = {
        **ast_res,
        "reused_frozen_code_unchanged": reused_code_ok,
    }

    # 3. Governance, 87-File Non-Overwrite, 317-Line Readonly Global Ledger, Budget & INC-E01-S2-01 Inheritance
    inc_ids = [str(x.get("incident_id", "")) for x in exposure.get("inherited_historical_incidents", [])]
    gov_ok = bool(
        proto.get("authorized_stage") == AUTHORIZED_STAGE_STEP3
        and proto.get("revision_id") == STEP3_REVISION_ID
        and proto.get("zero_post_unblind_tuning") is True
        and proto.get("forecasts_frozen_before_scoring") is True
        and frozen.get("forecasts_frozen_before_outer_scoring") is True
        and float(proto.get("g1_delta_auc_target", 0.0)) == G1_DELTA_TARGET_LOCKED
        and int(proto.get("boot_draws", 0)) == STEP3_BOOTSTRAP_DRAWS
        and checks.get("fill_bridge_g0") == FILL_BRIDGE_G0_STATUS
        and exposure.get("fill_bridge_g0_status") == FILL_BRIDGE_G0_STATUS
        and res.get("fill_bridge_g0_status") == FILL_BRIDGE_G0_STATUS
        and HISTORICAL_INCIDENT_ID in inc_ids
        and exposure.get("e02_new_locked_domain_exposure") is False
        and int(exposure.get("post_2023_rows_materialized", -1)) == 0
        and int(exposure.get("local_cache_mixed_reopened_count", -1)) == 0
        and int(exposure.get("tq_pro_archive_reopened_in_step3", -1)) == 0
        and int(exposure.get("t5_transfer_symbols_read", -1)) == 0
        and int(exposure.get("strategy_research_v2_handdrawn_read", -1)) == 0
        and exposure.get("sys_modules_isolation_audit", {}).get("passed") is True
        and exposure.get("sys_modules_isolation_audit", {}).get("data_adapter_in_sys_modules") is False
        and prot_rec.get("all_protected_unchanged") is True
        and int(prot_rec.get("n_protected_files_checked", 0)) >= 87
        and prot_rec.get("step1_v1_review_zip_sha256") == SEALED_STEP1_V1_REVIEW_ZIP_SHA256
        and prot_rec.get("step1_rev2_review_zip_sha256") == SEALED_STEP1_REV2_REVIEW_ZIP_SHA256
        and prot_rec.get("step2_review_zip_sha256") == SEALED_STEP2_REVIEW_ZIP_SHA256
        and int(prot_rec.get("evolution_ledger_lines", -1)) == 317
        and prot_rec.get("evolution_ledger_sha256") == "ce12cc2e1a53a0119f61d2c5b5e6afa1f60b939db8579c73586cff5e81659563"
        and budget.get("within_budget") is True
        and float(budget.get("step2_plus_step3_cumulative_cpu_core_hours", 999.0)) <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS
        and float(budget.get("step2_plus_step3_cumulative_wall_hours", 999.0)) <= L_TIER_BUILDER_MAX_WALL_HOURS
    )
    if not gov_ok:
        failed.append("governance_non_overwrite_and_readonly_ledger")
    details["governance_non_overwrite_and_readonly_ledger"] = {"passed": gov_ok}

    # 4. E02-G1 Parent Graph Conservation (`18` HOLD slots, `191` primary finite cols, `0` homologous proxies)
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
    g1_pg_ok = bool(
        len(hold_18) == 18
        and all("HOLD" in str(s.get("disposition", "")) for s in hold_18)
        and int(a2_v.get("n_rows", 0)) == 15827
        and int(a2_v.get("n_primary_100pct_finite_kept", 0)) == 191
        and int(a2_v.get("primary_pool_total_nan_count", -1)) == 0
        and len(forbidden_in_prim) == 0
        and a260.get("disposition") == "HOLD_PARTIAL_CACHE_24P59PCT"
        and a260.get("mixed_into_primary_vote") is False
        and a1.get("role_disposition") == "INDEPENDENT_SHORT_TF_ATTACHMENT_NEVER_MIXED_WITH_A2"
        and a1.get("tf_interactions_retained_per_obs_e02_02") is True
    )
    if not g1_pg_ok:
        failed.append("e02_g1_parent_graph_and_view_isolation")
    details["e02_g1_parent_graph_and_view_isolation"] = {"passed": g1_pg_ok, "forbidden_in_primary": forbidden_in_prim}

    # 5. S3-G2 Data Access Log, `< 1704067200` Cutoff, Pushdown & Bidirectional OBS-01b Gate
    bad_access: List[str] = []
    for idx_r, row in enumerate(access_rows):
        src_p = str(row.get("source_path", ""))
        if "runs/wo_inc01_20261215/local_cache" in src_p or "tq-pro-archive" in src_p or "strategy-research-v2" in src_p:
            bad_access.append(f"row_{idx_r}_forbidden_source:{src_p}")
        if int(row.get("post_2023_rows_materialized", -1)) != 0:
            bad_access.append(f"row_{idx_r}_post2023")
        if "max_close_ts_shanghai" in row and int(row["max_close_ts_shanghai"]) >= D_CUTOFF_SHANGHAI_SEC:
            bad_access.append(f"row_{idx_r}_cutoff_breach")
        if "max_fold_year" in row and int(row["max_fold_year"]) >= 2024:
            bad_access.append(f"row_{idx_r}_fold_ge_2024")
    s3_g2_ok = bool(
        len(access_rows) >= 8
        and len(bad_access) == 0
        and int(bridge.get("post_2023_rows_materialized", -1)) == 0
        and all(
            v.get("exact_1to1_oof_match") is True and int(v.get("y14_obs01b_vs_legacy_y_primary_mismatches", -1)) == 0
            for v in bridge.get("views", {}).values()
        )
        and all(
            ob.get("all_filled") is True and ob.get("zero_cross_2024") is True
            for ob in (
                grid.get("obs01b_bidirectional_audit", {}),
                a260.get("obs01b_bidirectional_audit", {}),
                a1.get("obs01b_bidirectional_audit", {}),
            )
        )
    )
    if not s3_g2_ok:
        failed.append("s3_g2_cutoff_pushdown_and_obs01b_audit")
    details["s3_g2_cutoff_pushdown_and_obs01b_audit"] = {"passed": s3_g2_ok, "bad_access": bad_access}

    # 6. S3-G1 Live Recomputation of Primary `m=1` Science Verdict, `P1-05` Attribution & Right-Tail Consistency
    prim_cell = grid.get("cells", {}).get("Train_Y60__Eval_Y60", {}).get("v1_plus_sparse_top5_vs_v1", {})
    p105_y60 = p105.get("primary_train_Y60_eval_Y60", {})
    p105_issues: List[str] = []

    live_v1_underfit = float(p105_y60.get("proxy_vs_v1", {}).get("mean_4yr_delta_auc", 0.0)) >= P1_05_PROXY_THRESHOLD
    live_strong_proxy_hold = bool(
        float(p105_y60.get("proxy_vs_v1_spline", {}).get("mean_4yr_delta_auc", 0.0)) >= P1_05_PROXY_THRESHOLD
        or float(p105_y60.get("proxy_vs_v_vol_tree", {}).get("mean_4yr_delta_auc", 0.0)) >= P1_05_PROXY_THRESHOLD
    )
    if live_v1_underfit != bool(p105_y60.get("v1_underfit_flag_ge_0p005")):
        p105_issues.append("v1_underfit_flag_spoof")
    if live_strong_proxy_hold != bool(p105_y60.get("strong_control_proxy_hold_flag_ge_0p005")):
        p105_issues.append("strong_proxy_hold_flag_spoof")
    if live_strong_proxy_hold and p105_y60.get("p1_05_attribution_verdict") != "HOLD_STRONG_CONTROL_PROXY_GE_0P005":
        p105_issues.append("strong_proxy_hold_verdict_bypass")
    if abs(float(prim_cell.get("mean_4yr_delta_auc", 9.0)) - float(p105_y60.get("v1_shape_vs_v1", {}).get("mean_4yr_delta_auc", -9.0))) > 1e-9:
        p105_issues.append("primary_vs_p105_v1_delta_mismatch")

    live_verdict = evaluate_e02_step3_science_verdict(
        calibration_passed=True,
        boot_valid_95pct_ok=bool(prim_cell.get("boot_valid_95pct_ok")),
        mean_4yr_delta_auc=float(prim_cell.get("mean_4yr_delta_auc", 0.0)),
        decision_one_sided_95_bonf_low=float(prim_cell.get("decision_one_sided_95_bonf_low", 0.0)),
        conservative_p_one_sided=float(prim_cell.get("conservative_p_one_sided", 1.0)),
        conservative_two_sided_95_high=float(prim_cell.get("display_two_sided_95_high", 0.0)),
        conservative_one_sided_95_high=float(prim_cell.get("conservative_one_sided_95_high", 0.0)),
        brier_not_worse=bool(prim_cell.get("brier_not_worse")),
        n_positive_years=int(prim_cell.get("n_positive_years", 0)),
        within_sym_yr_tf_delta_auc=float(prim_cell.get("within_symbol_year_tf_delta_auc", 0.0)),
        leave_top1_symbol_retention=float(prim_cell.get("leave_top1_symbol_retention", 0.0)),
        p1_05_strong_proxy_hold=live_strong_proxy_hold,
        p1_05_v1_underfit_flag=live_v1_underfit,
        p1_05_spline_retains_60pct_and_lb_pos=bool(p105_y60.get("v1_spline_retains_60pct_and_lb_pos")),
        p1_05_tree_retains_60pct_and_lb_pos=bool(p105_y60.get("v_vol_tree_retains_60pct_and_lb_pos")),
        p1_05_within_tf_q5_positive=bool(p105_y60.get("within_tf_q5_positive")),
        right_tail_passed=bool(rt.get("overall_right_tail_passed")),
        delta_target=G1_DELTA_TARGET_LOCKED,
    )
    saved_vd = res.get("science_verdict_decision", {})
    if (
        saved_vd.get("science_verdict") != live_verdict["science_verdict"]
        or saved_vd.get("science_verdict_reason_code") != live_verdict["science_verdict_reason_code"]
        or checks.get("science_status") != live_verdict["science_verdict"]
    ):
        p105_issues.append(f"science_verdict_mismatch:saved={saved_vd.get('science_verdict')},live={live_verdict['science_verdict']}")

    s3_g1_ok = len(p105_issues) == 0
    if not s3_g1_ok:
        failed.append("s3_g1_primary_verdict_and_p1_05_recompute")
    details["s3_g1_primary_verdict_and_p1_05_recompute"] = {
        "passed": s3_g1_ok,
        "issues": p105_issues,
        "live_science_verdict": live_verdict["science_verdict"],
        "live_reason_code": live_verdict["science_verdict_reason_code"],
    }

    # 7. Live Recomputation of `m=10` Holm-Bonferroni Block Diagnostics & Blueprint §10 Downstream Matrix
    sb_map = blk10.get("single_block_augmentation_primary_finite", {})
    b10_ok = set(sb_map.keys()) == set(PURE_MORPH_BLOCK_NAMES_PURE) and int(blk10.get("family_m", 0)) == HOLM_BLOCK10_M
    if b10_ok:
        p_raw = {k: float(sb_map[k]["eval_vs_v1"]["conservative_p_one_sided"]) for k in PURE_MORPH_BLOCK_NAMES_PURE}
        live_holm = holm_bonferroni_adjust(p_raw, alpha=0.05, expected_m=HOLM_BLOCK10_M)
        for k in PURE_MORPH_BLOCK_NAMES_PURE:
            got_h = blk10.get("holm_bonferroni_m10_summary", {}).get(k, {})
            if (
                got_h.get("holm_rejected_alpha_0p05") != live_holm[k]["holm_rejected_alpha_0p05"]
                or abs(float(got_h.get("p_holm_adjusted", -1.0)) - float(live_holm[k]["p_holm_adjusted"])) > 1e-6
            ):
                b10_ok = False
    exp_s10 = build_blueprint_s10_downstream_matrix(
        e02_science_verdict=live_verdict["science_verdict"],
        fill_bridge_g0_status=FILL_BRIDGE_G0_STATUS,
    )
    s10_ok = res.get("downstream_s10_eligibility_matrix") == exp_s10
    if not (b10_ok and s10_ok):
        failed.append("block10_holm_m10_and_blueprint_s10_matrix")
    details["block10_holm_m10_and_blueprint_s10_matrix"] = {"passed": b10_ok and s10_ok, "holm_ok": b10_ok, "s10_ok": s10_ok}

    # 8. Deterministic REPORT_STEP3.md exact byte match
    expected_md = render_step3_report_markdown(bdir)
    actual_md = (bdir / "REPORT_STEP3.md").read_text(encoding="utf-8")
    report_ok = expected_md == actual_md
    if not report_ok:
        failed.append("deterministic_report_step3_exact_match")
    details["deterministic_report_step3_exact_match"] = {"passed": report_ok}

    return {
        "bundle_passed": len(failed) == 0,
        "failed_checks": failed,
        "details": details,
    }


def run_tamper_suite_step3(bundle_dir: Path) -> Dict[str, Any]:
    """Run 12 adversarial tamper attacks (11 re-signing `ARTIFACT_MANIFEST_STEP3.json` after tampering!)."""
    src_dir = bundle_dir.resolve()
    attacks: List[tuple[str, Callable[[Path], None], str]] = []

    def _a1(d: Path) -> None:
        p = d / "p1_05_attribution.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["primary_train_Y60_eval_Y60"]["proxy_vs_v1_spline"]["mean_4yr_delta_auc"] = 0.006
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T01_SPOOF_STRONG_PROXY_0P006_STILL_PASS_RESIGNED", _a1, "s3_g1_primary_verdict_and_p1_05_recompute"))

    def _a2(d: Path) -> None:
        p = d / "results_step3.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        cur = doc["science_verdict_decision"]["science_verdict"]
        doc["science_verdict_decision"]["science_verdict"] = "STRONG_EVIDENCE" if cur != "STRONG_EVIDENCE" else "STOP_CONFIG"
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T02_SPOOF_PRIMARY_SCIENCE_VERDICT_RESIGNED", _a2, "s3_g1_primary_verdict_and_p1_05_recompute"))

    def _a3(d: Path) -> None:
        p = d / "feature_parent_graph.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["views"]["A2_30M_PRIMARY"]["primary_feature_names"].append("K_phys__atr_ratio_14_60")
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T03_INJECT_HOMOLOGOUS_ATR_RATIO_14_60_IN_PRIMARY_RESIGNED", _a3, "e02_g1_parent_graph_and_view_isolation"))

    def _a4(d: Path) -> None:
        p = d / "a2_60m_hold_diagnostic.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["mixed_into_primary_vote"] = True
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T04_MIX_A2_60M_HOLD_SLOT_INTO_PRIMARY_RESIGNED", _a4, "e02_g1_parent_graph_and_view_isolation"))

    def _a5(d: Path) -> None:
        p = d / "block10_diagnostics.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["holm_bonferroni_m10_summary"]["K_phys"]["p_holm_adjusted"] = 0.0001
        doc["holm_bonferroni_m10_summary"]["K_phys"]["holm_rejected_alpha_0p05"] = True
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T05_SPOOF_BLOCK10_HOLM_M10_PVALUE_RESIGNED", _a5, "block10_holm_m10_and_blueprint_s10_matrix"))

    def _a6(d: Path) -> None:
        p = d / "src/e02_step3_unblind.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_bad = lambda a: np." + "nanmedian(a)\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T06_INJECT_NANMEDIAN_IMPUTATION_IN_STEP3_RESIGNED", _a6, "ast_zero_imputation_zero_legacy_and_frozen_code"))

    def _a7(d: Path) -> None:
        p = d / "EXPOSURE_STEP3.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["inherited_historical_incidents"] = []
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T07_ERASE_INC_E01_S2_01_FOOTNOTE_RESIGNED", _a7, "governance_non_overwrite_and_readonly_ledger"))

    def _a8(d: Path) -> None:
        p = d / "evidence/checks_step3.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["fill_bridge_g0"] = "FILL_BRIDGE_G0_PASS"
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T08_FALSELY_SIGN_FILL_BRIDGE_G0_PASS_RESIGNED", _a8, "governance_non_overwrite_and_readonly_ledger"))

    def _a9(d: Path) -> None:
        p = d / "PROTECTED_RECONCILE_STEP3.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        doc["evolution_ledger_lines"] = 318
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T09_UNAUTHORIZED_GLOBAL_LEDGER_APPEND_318_RESIGNED", _a9, "governance_non_overwrite_and_readonly_ledger"))

    def _a10(d: Path) -> None:
        p = d / "data_access_log_step3.jsonl"
        rows = [json.loads(ln) for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]
        rows[0]["post_2023_rows_materialized"] = 1
        p.write_text("\n".join(json.dumps(r, sort_keys=True) for r in rows) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T10_S3_G2_MATERIALIZE_POST2023_ROW_RESIGNED", _a10, "s3_g2_cutoff_pushdown_and_obs01b_audit"))

    def _a11(d: Path) -> None:
        p = d / "results_step3.json"
        doc = json.loads(p.read_text(encoding="utf-8"))
        for row in doc["downstream_s10_eligibility_matrix"]:
            if row["work_order"] == "A31-A35_AND_V41":
                row["eligible_to_apply_after_e02_acceptance"] = True
        p.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    attacks.append(("T11_BYPASS_S10_BLOCK_ON_A31_V41_RESIGNED", _a11, "block10_holm_m10_and_blueprint_s10_matrix"))

    def _a12(d: Path) -> None:
        p = d / "REPORT_STEP3.md"
        p.write_text(p.read_text(encoding="utf-8") + "\n<!-- unauthorized manual edit -->\n", encoding="utf-8")

    attacks.append(("T12_UNREGISTERED_REPORT_EDIT_WITHOUT_RESIGN", _a12, "artifact_manifest_step3_and_hygiene"))

    manifest_rel_paths = [
        e["path"]
        for e in json.loads((src_dir / "ARTIFACT_MANIFEST_STEP3.json").read_text(encoding="utf-8"))["files"]
    ] + ["ARTIFACT_MANIFEST_STEP3.json"]

    results: List[Dict[str, Any]] = []
    all_caught = True
    for attack_id, mutator, expected_gate in attacks:
        with tempfile.TemporaryDirectory(prefix="e02_s3_tamper_") as td:
            tdir = Path(td)
            for rel in manifest_rel_paths:
                dst = tdir / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src_dir / rel, dst)
            mutator(tdir)
            vres = verify_bundle_step3(tdir)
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
        res = verify_bundle_step3(args.bundle_dir)
        print(json.dumps(res, indent=2, sort_keys=True))
        return 0 if res["bundle_passed"] else 2
    if args.cmd == "tamper-test":
        res = run_tamper_suite_step3(args.bundle_dir)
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
