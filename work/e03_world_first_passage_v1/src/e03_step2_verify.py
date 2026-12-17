"""Pure-Stdlib Sanitized Bundle Verifier & 17-Attack Re-Signed Manifest Tamper Suite for E03 Step 2.

ZERO third-party dependencies (runs under bare `/usr/bin/python3` on clean Linux `x86_64` or macOS):
- `verify --bundle-dir <dir>`: executes 10 deep semantic + cryptographic gate groups; exits 0 if all pass, 2 otherwise.
- `tamper-test --bundle-dir <dir>`: executes 17 adversarial tamper attacks (16 with full `ARTIFACT_MANIFEST_STEP2.json`
  re-signing including `manifest_hash`), asserting every single attack is caught and blocked (`S2-G3`).
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from e03_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    EARLY_BREAKDOWN_DIFF_UB_MAX,
    E03ContractError,
    EXPECTED_LEDGER_318_SHA256,
    EXPECTED_LEDGER_HEAD317_SHA256,
    EXPECTED_LEDGER_LINE_COUNT,
    FILL_BRIDGE_G0_STATUS,
    FORMAL_CALIBRATION_N,
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    R_CLIP_MEAN_DIFF_LB_MIN,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    WILSON_Z_95,
    canonical_hash,
    scan_e03_step1_sources_ast_strict,
    sha256_file,
)
from e03_step2_contracts import (
    ALLOWED_NULL_PARAMS_NPZ_KEYS,
    AUTHORIZED_STAGE_STEP2,
    EXPECTED_CALIBRATION_PASS_STATUS,
    EXPECTED_PROTECTED_COUNT_STEP2,
    G1_DELTA_TARGET_LOCKED,
    SEALED_STEP1_REVIEW_ZIP_SHA256,
    STEP1_APPROVED_COMMIT,
    STEP2_ALL_15_ENVS,
    STEP2_ASYMP_1DELTA_1500W_ENV,
    STEP2_COUNTEREXAMPLE_NI_ENV,
    STEP2_FINITE_1DELTA_500W_ENV,
    STEP2_MANDATORY_FPR_11_ENVS,
    STEP2_POWER_2DELTA_500W_ENV,
    STEP2_REVISION_ID,
    STEP2_V3A_3_ENVS,
    STEP3_BLIND_SCIENCE_LOCK,
    V3A_MEAN_MEDIAN_ABS_TOL,
    V3A_MIN_EXCHANGEABLE_SHARE,
    evaluate_wilson_step2_gate_e03,
    scan_e03_step2_s2_g2_ast_isolation,
)
from render_step2_report import render_step2_report_markdown

FORBIDDEN_BUNDLE_EXTENSIONS = frozenset(
    {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}
)
FORBIDDEN_DIR_SEGMENTS = frozenset({"d_only_local", "d_only_cache", "tmp", "tmp_step2_chunks", "__pycache__"})
HOST_PATH_MARKER = "/Us" + "ers/"
FORBIDDEN_OOF_MARKER = "r2p_oof_" + "predictions"

STEP2_BUNDLE_NON_MANIFEST_FILES: Tuple[str, ...] = (
    "PROTOCOL_STEP2.json",
    "PROTECTED_BEFORE_STEP2.json",
    "PROTECTED_RECONCILE_STEP2.json",
    "EXPOSURE_STEP2.json",
    "BUDGET_STEP2.json",
    "ATTEMPT_LEDGER_STEP2.jsonl",
    "data_access_log_step2.jsonl",
    "calibration_n3_v3_n2000_step2.json",
    "donor_exchangeability_audit_step2.json",
    "real_wc_v3b_isolation_audit_step2.json",
    "evidence/symmetry_reselection_audit_step2.json",
    "evidence/checks_step2.json",
    "REPORT_STEP2.md",
    "feature_parent_graph_step1.json",
    "fold_purge_proof_step1.json",
    "path_bridge_and_e1_lowerbound_census_step1.json",
    "src/e03_contracts.py",
    "src/e03_vectorized_math.py",
    "src/e03_determinism_worker.py",
    "src/e03_step2_contracts.py",
    "src/e03_step2_worker.py",
    "src/e03_step2_calibration.py",
    "src/e03_step2_verify.py",
    "src/render_step2_report.py",
    "tests/test_e03_step2.py",
)

STEP2_BUNDLE_PY_FILES: Tuple[str, ...] = (
    "src/e03_contracts.py",
    "src/e03_vectorized_math.py",
    "src/e03_determinism_worker.py",
    "src/e03_step2_contracts.py",
    "src/e03_step2_worker.py",
    "src/e03_step2_calibration.py",
    "src/e03_step2_verify.py",
    "src/render_step2_report.py",
    "tests/test_e03_step2.py",
)

LOCKED_STEP3_DECISION_RULE_STR: str = (
    "IF_EB_OR_RCLIP_WORSENED_THEN_STOP_CONFIG_ELSE_IF_ALL_5_GATES_AND_NO_AMBIG_FLIP_THEN_REVIEW_"
    "ELSE_IF_NOT_REJECTED_AND_1S95_UB_LT_0P010_AND_NI_OK_THEN_STOP_CONFIG_ELSE_HOLD"
)


def build_manifest_step2_dict(bundle_dir: Path) -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    for rel in sorted(STEP2_BUNDLE_NON_MANIFEST_FILES):
        p = bundle_dir / rel
        if not p.is_file():
            raise E03ContractError("MISSING_STEP2_BUNDLE_FILE", f"Missing required Step 2 file: {rel}")
        entries.append(
            {
                "path": rel,
                "size_bytes": int(p.stat().st_size),
                "sha256": sha256_file(p),
            }
        )
    doc: Dict[str, Any] = {
        "schema_version": "E03_STEP2_ARTIFACT_MANIFEST_V1",
        "work_order_id": "E03",
        "stage": AUTHORIZED_STAGE_STEP2,
        "n_files": len(entries),
        "files": entries,
    }
    doc["manifest_hash"] = canonical_hash(doc)
    return doc


def resign_manifest_step2_in_dir(bundle_dir: Path) -> Dict[str, Any]:
    doc = build_manifest_step2_dict(bundle_dir)
    (bundle_dir / "ARTIFACT_MANIFEST_STEP2.json").write_text(
        json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return doc


def verify_bundle_step2(bundle_dir: Path) -> Dict[str, Any]:
    failed: List[str] = []
    details: Dict[str, Any] = {}

    def _fail(gate: str, msg: str) -> None:
        failed.append(f"{gate}: {msg}")

    # Gate 1: Manifest integrity, zero binary data leak, zero symlinks, zero host paths, deterministic REPORT_STEP2.md
    g1_errs: List[str] = []
    man_path = bundle_dir / "ARTIFACT_MANIFEST_STEP2.json"
    if not man_path.is_file():
        g1_errs.append("Missing ARTIFACT_MANIFEST_STEP2.json")
    else:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        man_copy = dict(man)
        got_mhash = man_copy.pop("manifest_hash", "")
        if canonical_hash(man_copy) != got_mhash:
            g1_errs.append("manifest_hash mismatch")
        listed_map = {str(e["path"]): e for e in man.get("files", [])}
        if set(listed_map.keys()) != set(STEP2_BUNDLE_NON_MANIFEST_FILES):
            g1_errs.append(f"Manifest file set mismatch: {sorted(set(listed_map.keys()) ^ set(STEP2_BUNDLE_NON_MANIFEST_FILES))}")

        for rel, e in sorted(listed_map.items()):
            p = bundle_dir / rel
            if (not p.is_file()) or p.is_symlink():
                g1_errs.append(f"Missing or symlink: {rel}")
                continue
            if p.suffix.lower() in FORBIDDEN_BUNDLE_EXTENSIONS:
                g1_errs.append(f"Forbidden binary extension: {rel}")
            if int(p.stat().st_size) != int(e["size_bytes"]) or sha256_file(p) != str(e["sha256"]):
                g1_errs.append(f"SHA256/size mismatch on {rel}")
            txt = p.read_text(encoding="utf-8", errors="replace")
            if HOST_PATH_MARKER in txt:
                g1_errs.append(f"Personal host path leaked in {rel}")

        for p in sorted(bundle_dir.rglob("*")):
            rel_parts = p.relative_to(bundle_dir).parts
            if any(seg in FORBIDDEN_DIR_SEGMENTS or seg.startswith(".") for seg in rel_parts):
                continue
            if p.is_symlink():
                g1_errs.append(f"Unmanifested symlink: {p.relative_to(bundle_dir)}")
            elif p.is_file() and p.suffix.lower() in FORBIDDEN_BUNDLE_EXTENSIONS:
                g1_errs.append(f"Unmanifested forbidden binary file: {p.relative_to(bundle_dir)}")

        if (bundle_dir / "REPORT_STEP2.md").is_file():
            try:
                exp_md = render_step2_report_markdown(bundle_dir)
                act_md = (bundle_dir / "REPORT_STEP2.md").read_text(encoding="utf-8")
                if exp_md != act_md:
                    g1_errs.append("REPORT_STEP2.md differs from deterministic render_step2_report_markdown()")
            except Exception as exc:  # noqa: BLE001
                g1_errs.append(f"Failed rendering REPORT_STEP2.md: {exc}")

    if g1_errs:
        _fail("artifact_manifest_step2_and_hygiene", "; ".join(g1_errs))
    details["artifact_manifest_step2_and_hygiene"] = {"passed": len(g1_errs) == 0, "errors": g1_errs}
    if g1_errs and not (bundle_dir / "PROTOCOL_STEP2.json").is_file():
        return {"bundle_passed": False, "n_gate_groups": len(details), "failed_checks": failed, "details": details}

    # Gate 2: AST static scan (zero imputation, zero legacy imports, zero legacy OOF tokens, S2-G2 worker/coord isolation)
    py_paths = [bundle_dir / rel for rel in STEP2_BUNDLE_PY_FILES if (bundle_dir / rel).is_file()]
    ast_base = scan_e03_step1_sources_ast_strict(py_paths)
    ast_s2g2 = scan_e03_step2_s2_g2_ast_isolation(
        [bundle_dir / "src/e03_step2_calibration.py", bundle_dir / "src/e03_step2_worker.py"]
    )
    if (not ast_base["passed"]) or (not ast_s2g2["passed"]) or len(py_paths) != len(STEP2_BUNDLE_PY_FILES):
        _fail("ast_zero_imputation_zero_legacy_and_s2_g2_code_isolation", json.dumps({"base": ast_base, "s2_g2": ast_s2g2}))
    details["ast_zero_imputation_zero_legacy_and_s2_g2_code_isolation"] = {"base": ast_base, "s2_g2": ast_s2g2}

    proto = json.loads((bundle_dir / "PROTOCOL_STEP2.json").read_text(encoding="utf-8"))
    pbef = json.loads((bundle_dir / "PROTECTED_BEFORE_STEP2.json").read_text(encoding="utf-8"))
    prec = json.loads((bundle_dir / "PROTECTED_RECONCILE_STEP2.json").read_text(encoding="utf-8"))
    exp = json.loads((bundle_dir / "EXPOSURE_STEP2.json").read_text(encoding="utf-8"))
    bud = json.loads((bundle_dir / "BUDGET_STEP2.json").read_text(encoding="utf-8"))
    cal = json.loads((bundle_dir / "calibration_n3_v3_n2000_step2.json").read_text(encoding="utf-8"))
    don = json.loads((bundle_dir / "donor_exchangeability_audit_step2.json").read_text(encoding="utf-8"))
    iso = json.loads((bundle_dir / "real_wc_v3b_isolation_audit_step2.json").read_text(encoding="utf-8"))
    sym = json.loads((bundle_dir / "evidence/symmetry_reselection_audit_step2.json").read_text(encoding="utf-8"))
    chk = json.loads((bundle_dir / "evidence/checks_step2.json").read_text(encoding="utf-8"))
    fpg = json.loads((bundle_dir / "feature_parent_graph_step1.json").read_text(encoding="utf-8"))

    # Gate 3: Stage lock, 144 protected assets conservation (including Step 1 zip & reused Step 1 files), 318-line ledger, governance
    g3_errs: List[str] = []
    if (
        proto.get("authorized_stage") != AUTHORIZED_STAGE_STEP2
        or proto.get("revision_id") != STEP2_REVISION_ID
        or proto.get("step1_approved_commit") != STEP1_APPROVED_COMMIT
        or proto.get("step2_n2000_executed") is not True
        or proto.get("step3_outer_fold_y_unblinded") is not False
        or proto.get("step3_science_status") != STEP3_BLIND_SCIENCE_LOCK
        or chk.get("step3_science_status") != STEP3_BLIND_SCIENCE_LOCK
    ):
        g3_errs.append("Stage or Step 3 blind lock violated")
    if proto.get("fill_bridge_g0_status") != FILL_BRIDGE_G0_STATUS or proto.get("a31_a35_v41_unblocked") is not False:
        g3_errs.append("FILL_BRIDGE_G0 hard block violated")
    inc = exp.get("historical_incident_inherited", {})
    if inc.get("incident_id") != HISTORICAL_INCIDENT_ID or "DCE_p" not in str(inc.get("underlying_archive_route", "")):
        g3_errs.append("Missing INC-E01-S2-01 inheritance")
    if (
        not prec.get("all_protected_unchanged")
        or prec.get("before_snapshot_hash") != pbef.get("snapshot_hash")
        or int(prec.get("n_protected_files", 0)) != EXPECTED_PROTECTED_COUNT_STEP2
        or prec.get("step1_review_zip_sha256") != SEALED_STEP1_REVIEW_ZIP_SHA256
        or pbef.get("files", {}).get("work/e03_world_first_passage_v1/E03_STEP1_REVIEW.zip", {}).get("sha256") != SEALED_STEP1_REVIEW_ZIP_SHA256
        or int(prec.get("ledger_line_count", -1)) != EXPECTED_LEDGER_LINE_COUNT
        or prec.get("ledger_full_318_sha256") != EXPECTED_LEDGER_318_SHA256
        or prec.get("ledger_head_317_sha256") != EXPECTED_LEDGER_HEAD317_SHA256
    ):
        g3_errs.append("144 protected assets or Step 1 zip or 318-line ledger conservation failed")

    # Also verify the 6 reused Step 1 files inside bundle match `PROTECTED_BEFORE_STEP2.json` byte-for-byte!
    for reused_rel in (
        "feature_parent_graph_step1.json",
        "fold_purge_proof_step1.json",
        "path_bridge_and_e1_lowerbound_census_step1.json",
        "src/e03_contracts.py",
        "src/e03_vectorized_math.py",
        "src/e03_determinism_worker.py",
    ):
        exp_sha_s1 = pbef.get("files", {}).get(f"work/e03_world_first_passage_v1/{reused_rel}", {}).get("sha256", "")
        if not exp_sha_s1 or sha256_file(bundle_dir / reused_rel) != exp_sha_s1:
            g3_errs.append(f"Reused Step 1 asset mutated vs PROTECTED_BEFORE_STEP2: {reused_rel}")

    if not proto.get("sys_modules_clean_audit", {}).get("passed", False):
        g3_errs.append("sys.modules clean audit failed")

    if g3_errs:
        _fail("stage_non_overwrite_144_protected_and_governance", "; ".join(g3_errs))
    details["stage_non_overwrite_144_protected_and_governance"] = {"passed": len(g3_errs) == 0, "errors": g3_errs}

    # Gate 4: E03-G1 191-Col Parent Graph & Zero Threshold Relaxation (`S2-G1`)
    g4_errs: List[str] = []
    jn = proto.get("joint_noninferiority_thresholds", {})
    if (
        float(proto.get("g1_delta_auc_target", 0.0)) != G1_DELTA_TARGET_LOCKED
        or float(cal.get("g1_delta_auc_target", 0.0)) != G1_DELTA_TARGET_LOCKED
        or float(jn.get("early_breakdown_diff_one_sided_95_ub_max", 0.0)) != EARLY_BREAKDOWN_DIFF_UB_MAX
        or float(jn.get("r_clip_mean_diff_one_sided_95_lb_min", 0.0)) != R_CLIP_MEAN_DIFF_LB_MIN
    ):
        g4_errs.append("S2-G1 threshold relaxation detected!")

    a2_fpg = fpg.get("views", {}).get("A2_30M_PRIMARY", {})
    pnames = a2_fpg.get("primary_feature_names", [])
    if (
        len(fpg.get("layer2_18_hold_slots", [])) != 18
        or int(a2_fpg.get("n_primary_100pct_finite_kept", 0)) != 191
        or len(pnames) != 191
        or any(c in OBS_E02_01_PROXY_EXCLUSIONS or c.startswith("R__") for c in pnames)
    ):
        g4_errs.append("Parent graph 191-col / 18-HOLD conservation broken")

    if g4_errs:
        _fail("s2_g1_zero_threshold_relaxation_and_parent_graph", "; ".join(g4_errs))
    details["s2_g1_zero_threshold_relaxation_and_parent_graph"] = {"passed": len(g4_errs) == 0, "errors": g4_errs}

    # Gate 5: S2-G1 & S2-G3 Live Exact Two-Sided Wilson (`z = 1.95996398454`) Dual-Column Verification across all 15 Envs
    g5_errs: List[str] = []
    envs = cal.get("environments", {})
    z_cal = float(cal.get("wilson_z_95", 0.0))
    if (
        cal.get("formal_seed_namespace") != STEP2_FORMAL_RESERVED_NAMESPACE
        or int(cal.get("formal_n_per_environment", 0)) != FORMAL_CALIBRATION_N
        or abs(z_cal - WILSON_Z_95) > 1e-11
        or set(envs.keys()) != set(STEP2_ALL_15_ENVS)
    ):
        g5_errs.append("Calibration header, z constant, or 15-environment set mismatch")
    else:
        for ek in STEP2_ALL_15_ENVS:
            ev = envs[ek]
            n_c = int(ev.get("n_completed", 0))
            f_c = int(ev.get("failed_reps", -1))
            b_ok = int(ev.get("boot_valid_95pct_ok_count", 0))
            k_m_rej = int(ev.get("k_marginal_g1_null_rejected_0p05", -1))
            k_m_prm = int(ev.get("k_marginal_full_g1_promoted", -1))
            k_j_prm = int(ev.get("k_joint_noninferiority_promoted", -1))

            if n_c != FORMAL_CALIBRATION_N or f_c != 0 or b_ok != FORMAL_CALIBRATION_N:
                g5_errs.append(f"{ek}: incomplete or invalid bootstrap share")
                continue
            if not (0 <= k_j_prm <= k_m_prm <= k_m_rej <= FORMAL_CALIBRATION_N):
                g5_errs.append(f"{ek}: monotonic gate nesting broken: joint={k_j_prm}, full_g1={k_m_prm}, marg_rej={k_m_rej}")
                continue

            if ek in STEP2_MANDATORY_FPR_11_ENVS:
                # S2-G3 CRITICAL RULE: Marginal G1 rejection MUST ITSELF pass 0..126 Wilson FPR gate (joint NI cannot mask marginal G1!)
                live_m_rej = evaluate_wilson_step2_gate_e03("FPR", k_m_rej, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                live_m_prm = evaluate_wilson_step2_gate_e03("FPR", k_m_prm, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                live_j_prm = evaluate_wilson_step2_gate_e03("FPR", k_j_prm, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                rec_mg = ev.get("marginal_g1_null_rejection_wilson_gate", {})
                rec_jg = ev.get("joint_noninferiority_promotion_wilson_gate", {})
                if (
                    abs(float(rec_mg.get("wilson_95_high", -1.0)) - live_m_rej["wilson_95_high"]) > 1e-7
                    or abs(float(rec_jg.get("wilson_95_high", -1.0)) - live_j_prm["wilson_95_high"]) > 1e-7
                    or rec_mg.get("blueprint_wilson_verdict") != live_m_rej["blueprint_wilson_verdict"]
                ):
                    g5_errs.append(f"{ek}: Wilson bound or verdict spoof")
                if not (
                    live_m_rej["mandatory_gate_passed"]
                    and live_m_prm["mandatory_gate_passed"]
                    and live_j_prm["mandatory_gate_passed"]
                    and ev.get("environment_verdict") == "PASS"
                ):
                    g5_errs.append(f"{ek}: FPR gate failed (marg_rej={k_m_rej}, full_g1={k_m_prm}, joint_ni={k_j_prm})")

            elif ek == STEP2_COUNTEREXAMPLE_NI_ENV:
                # S2-G3 Counterexample: Marginal G1 must strongly reject (>= 1636), while Joint NI promotions MUST pass 0..126!
                live_m_pow = evaluate_wilson_step2_gate_e03("POWER", k_m_rej, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                live_j_fpr = evaluate_wilson_step2_gate_e03("FPR", k_j_prm, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                k_eb_blk = int(ev.get("k_intercepted_by_eb_gate4", 0))
                k_rc_blk = int(ev.get("k_intercepted_by_rclip_gate5", 0))
                if (
                    (not live_m_pow["mandatory_gate_passed"])
                    or (not live_j_fpr["mandatory_gate_passed"])
                    or k_eb_blk < 1800
                    or k_rc_blk < 1800
                    or ev.get("environment_verdict") != "PASS_COUNTEREXAMPLE_INTERCEPTED_0_TO_126"
                ):
                    g5_errs.append(
                        f"Counterexample NI gate failed: marg_rej={k_m_rej}, joint_ni={k_j_prm}, eb_blk={k_eb_blk}, rc_blk={k_rc_blk}"
                    )

            elif ek == STEP2_POWER_2DELTA_500W_ENV:
                live_pow_m = evaluate_wilson_step2_gate_e03("POWER", k_m_rej, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                live_pow_fg = evaluate_wilson_step2_gate_e03("POWER", k_m_prm, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                if (
                    (not live_pow_m["mandatory_gate_passed"])
                    or (not live_pow_fg["mandatory_gate_passed"])
                    or ev.get("environment_verdict") != "PASS"
                ):
                    g5_errs.append(f"SYNTH_P1_2DELTA power failed: marg_rej={k_m_rej}, full_g1={k_m_prm}")

            elif ek == STEP2_ASYMP_1DELTA_1500W_ENV:
                live_pow_1500 = evaluate_wilson_step2_gate_e03("POWER", k_m_rej, FORMAL_CALIBRATION_N, failed_reps=0, z_val=z_cal)
                if (not live_pow_1500["mandatory_gate_passed"]) or ev.get("environment_verdict") != "PASS":
                    g5_errs.append(f"SYNTH_P1_DELTA_1500W asymptotic 1delta power failed: marg_rej={k_m_rej}")

            elif ek == STEP2_FINITE_1DELTA_500W_ENV:
                if ev.get("environment_verdict") != "DISCLOSED_FINITE_500W_PAIRED_WITH_1500W_PASS":
                    g5_errs.append(f"SYNTH_P1_DELTA verdict mismatch: {ev.get('environment_verdict')}")

    if (
        cal.get("overall_calibration_summary", {}).get("calibration_status") != EXPECTED_CALIBRATION_PASS_STATUS
        or chk.get("calibration_status") != EXPECTED_CALIBRATION_PASS_STATUS
    ):
        g5_errs.append("Overall calibration_status string mismatch")

    if g5_errs:
        _fail("s2_g1_s2_g3_dual_column_wilson_calibration_gates", "; ".join(g5_errs))
    details["s2_g1_s2_g3_dual_column_wilson_calibration_gates"] = {"passed": len(g5_errs) == 0, "errors": g5_errs}

    # Gate 6: S2-G1 500w & 294.0w Empirical-vs-Oracle Power Attenuation & Locked Step 3 `HOLD` Contract
    g6_errs: List[str] = []
    r294 = cal.get("s2_g1_step3_294w_underpowered_1delta_contract", {})
    if (
        r294.get("delta_target_untouched") is not True
        or float(r294.get("locked_delta_auc_target", 0.0)) != G1_DELTA_TARGET_LOCKED
        or float(r294.get("locked_eb_ub_max", 0.0)) != EARLY_BREAKDOWN_DIFF_UB_MAX
        or float(r294.get("locked_rclip_lb_min", 0.0)) != R_CLIP_MEAN_DIFF_LB_MIN
        or not (0.50 < float(r294.get("oracle_1delta_power_294w", 0.0)) < 0.80)
        or not (0.20 < float(r294.get("measured_pipeline_1delta_power_294w", 0.0)) < float(r294.get("oracle_1delta_power_294w", 0.0)))
        or not (0.30 < float(r294.get("pipeline_vs_oracle_power_ratio_500w", 0.0)) <= 1.05)
        or not (0.30 < float(r294.get("pipeline_vs_oracle_power_ratio_294w", 0.0)) <= 1.05)
        or int(r294.get("measured_probe_n_294w", 0)) < 200
        or r294.get("step3_mandatory_joint_decision_rule") != LOCKED_STEP3_DECISION_RULE_STR
    ):
        g6_errs.append(f"S2-G1 500w/294w attenuation or Step 3 HOLD contract invalid: {r294}")

    if g6_errs:
        _fail("s2_g1_294w_attenuation_and_step3_hold_contract", "; ".join(g6_errs))
    details["s2_g1_294w_attenuation_and_step3_hold_contract"] = {"passed": len(g6_errs) == 0, "errors": g6_errs}

    # Gate 7: S2-G2 Real `Y_wc_clean` Hard Isolation (`real_wc_v3b_isolation_audit_step2.json` & `data_access_log_step2.jsonl`)
    g7_errs: List[str] = []
    if (
        int(exp.get("tq_pro_archive_reopened_in_step2", -1)) != 0
        or int(exp.get("local_cache_mixed_2024_opened_count", -1)) != 0
        or int(exp.get("legacy_oof_prediction_tables_opened_count", -1)) != 0
        or int(exp.get("post_2023_rows_materialized", -1)) != 0
    ):
        g7_errs.append("EXPOSURE_STEP2 archive/cache/post-2023 count non-zero")

    dep_aud = iso.get("real_a2_30m_wc_v3b_dependency_audit", {})
    if (
        int(iso.get("x_cand_cols_visible_during_real_y_wc_stage", -1)) != 0
        or iso.get("y_wc_clean_deleted_before_worker_spawn") is not True
        or int(iso.get("right_censored_rows_in_15827_a2_30m", -1)) != 0
        or int(iso.get("outer_morphology_fitted_on_real_y_wc_count", -1)) != 0
        or iso.get("real_outer_delta_auc_or_top5_or_ni_computed_or_saved") is not False
        or iso.get("real_y_passed_to_workers") is not False
        or sorted(iso.get("null_params_npz_keys_passed_to_workers", [])) != sorted(ALLOWED_NULL_PARAMS_NPZ_KEYS)
        or not iso.get("ast_s2_g2_worker_coordinator_isolation", {}).get("passed", False)
        or not dep_aud.get("crossfit_purge_audit", {}).get("zero_shared_natural_wave_id", False)
        or not dep_aud.get("dependency_verification_50_draws", {}).get("dependency_reproduced_ok", False)
    ):
        g7_errs.append("real_wc_v3b_isolation_audit_step2 failed")

    alog_lines = (bundle_dir / "data_access_log_step2.jsonl").read_text(encoding="utf-8").splitlines()
    if len(alog_lines) < 2:
        g7_errs.append("Too few access log rows")
    for idx_l, raw_l in enumerate(alog_lines):
        if not raw_l.strip():
            continue
        rl = json.loads(raw_l)
        sp = str(rl.get("source_path", ""))
        if "tq-pro-archive" in sp or "local_cache" in sp or FORBIDDEN_OOF_MARKER in sp or "strategy-research-v2" in sp:
            g7_errs.append(f"Access log row {idx_l+1} forbidden source: {sp}")
        if int(rl.get("post_2023_rows_materialized", -1)) != 0:
            g7_errs.append(f"Access log row {idx_l+1} post_2023 != 0")
        if int(rl.get("max_close_ts_shanghai", -1)) >= D_CUTOFF_SHANGHAI_SEC:
            g7_errs.append(f"Access log row {idx_l+1} cutoff breach")
        if rl.get("module") == "prepare_s2_g2_real_wc_null_params_isolated" and int(rl.get("x_cand_cols_in_memory", -1)) != 0:
            g7_errs.append("x_cand_cols_in_memory != 0 during real Y_wc_clean stage")
        if rl.get("module") == "worker_blind_x_input_manifest" and rl.get("real_y_passed_to_workers") is not False:
            g7_errs.append("real_y_passed_to_workers != False in worker access log")

    if g7_errs:
        _fail("s2_g2_real_y_wc_clean_hard_isolation", "; ".join(g7_errs))
    details["s2_g2_real_y_wc_clean_hard_isolation"] = {"passed": len(g7_errs) == 0, "errors": g7_errs}

    # Gate 8: v3A Equal-Length Coupled Wave Bijection Exchangeability & OBS-03 Audit
    g8_errs: List[str] = []
    v3a_envs = don.get("v3a_environments", {})
    if set(v3a_envs.keys()) != set(STEP2_V3A_3_ENVS):
        g8_errs.append(f"Missing v3A envs: {set(v3a_envs.keys())}")
    else:
        for vk in STEP2_V3A_3_ENVS:
            vd = v3a_envs[vk]
            if (
                int(vd.get("n_draws", 0)) != FORMAL_CALIBRATION_N
                or not vd.get("obs03_all_2000_passed", False)
                or float(vd.get("min_exchangeable_weight_share", 0.0)) < V3A_MIN_EXCHANGEABLE_SHARE
                or abs(float(vd.get("mean_delta_auc", 1.0))) > V3A_MEAN_MEDIAN_ABS_TOL
                or abs(float(vd.get("median_delta_auc", 1.0))) > V3A_MEAN_MEDIAN_ABS_TOL
            ):
                g8_errs.append(f"v3A exchangeability/centering failed on {vk}: {vd}")

    if g8_errs:
        _fail("v3a_coupled_path_exchangeability_and_obs03", "; ".join(g8_errs))
    details["v3a_coupled_path_exchangeability_and_obs03"] = {"passed": len(g8_errs) == 0, "errors": g8_errs}

    # Gate 9: Symmetry & From-Scratch Reselection Diversity Audit across all 15 x 2,000 = 30,000 draws
    g9_errs: List[str] = []
    sym_envs = sym.get("per_environment", {})
    if set(sym_envs.keys()) != set(STEP2_ALL_15_ENVS) or sym.get("zero_frozen_topk_cheat_all_envs") is not True:
        g9_errs.append("Symmetry reselection env set or flag invalid")
    else:
        for ek in STEP2_ALL_15_ENVS:
            se = sym_envs[ek]
            c_min_req = 2 if ek in ("REAL_A2_30M_WC_V3B", "SYNTH_N2_V3B", "SYNTH_P1_2DELTA") else 1
            if (
                int(se.get("n_replications_audited", 0)) != FORMAL_CALIBRATION_N
                or int(se.get("n_outer_folds_audited", 0)) != FORMAL_CALIBRATION_N * 4
                or int(se.get("distinct_outer_top5_tuples_across_2000", 0)) <= 1
                or int(se.get("distinct_c_star_cand_vectors_across_2000", 0)) < c_min_req
            ):
                g9_errs.append(f"Frozen Top-K or C* cheat detected in {ek}: {se}")

    if g9_errs:
        _fail("from_scratch_symmetry_reselection_diversity", "; ".join(g9_errs))
    details["from_scratch_symmetry_reselection_diversity"] = {"passed": len(g9_errs) == 0, "errors": g9_errs}

    # Gate 10: Cumulative L-Tier Budget (`Step 1 + Step 2 <= 9.6h wall, <= 57.6 CPU core-h, <= 16 GiB RSS`)
    g10_errs: List[str] = []
    if (
        bud.get("within_l_tier_builder_budget") is not True
        or float(bud.get("cumulative_step1_plus_step2_wall_hours", 999.0)) > L_TIER_BUILDER_MAX_WALL_HOURS
        or float(bud.get("cumulative_step1_plus_step2_cpu_core_hours", 999.0)) > L_TIER_BUILDER_MAX_CPU_CORE_HOURS
        or float(bud.get("peak_rss_gib", 999.0)) > 16.0
    ):
        g10_errs.append(f"L-tier cumulative budget exceeded: {bud}")

    if g10_errs:
        _fail("l_tier_cumulative_budget_gate", "; ".join(g10_errs))
    details["l_tier_cumulative_budget_gate"] = {"passed": len(g10_errs) == 0, "errors": g10_errs}

    return {
        "bundle_passed": len(failed) == 0,
        "n_gate_groups": len(details),
        "failed_checks": failed,
        "details": details,
    }


def _mutate_json(path: Path, fn: Callable[[Dict[str, Any]], None]) -> None:
    doc = json.loads(path.read_text(encoding="utf-8"))
    fn(doc)
    path.write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _copy_step2_bundle_to_temp(src_dir: Path, dst_dir: Path) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for rel in (*STEP2_BUNDLE_NON_MANIFEST_FILES, "ARTIFACT_MANIFEST_STEP2.json"):
        s = src_dir / rel
        d = dst_dir / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)


def run_tamper_suite_step2(bundle_dir: Path) -> Dict[str, Any]:
    """Execute 17 adversarial tamper attacks (16 with full `ARTIFACT_MANIFEST_STEP2.json` re-signing! `S2-G3`)."""

    def t01_unresigned_byte_tamper(d: Path) -> None:
        p = d / "PROTOCOL_STEP2.json"
        p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    def t02_tamper_wilson_z_constant_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["wilson_z_95"] = 1.64485362695

        _mutate_json(d / "calibration_n3_v3_n2000_step2.json", _m)
        resign_manifest_step2_in_dir(d)

    def t03_mask_marginal_g1_breach_with_low_joint_ni_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            ev = doc["environments"]["SYNTH_N2_STEP_V3B"]
            ev["k_marginal_g1_null_rejected_0p05"] = 132
            ev["k_joint_noninferiority_promoted"] = 14
            ev["environment_verdict"] = "PASS"

        _mutate_json(d / "calibration_n3_v3_n2000_step2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t04_allow_counterexample_joint_ni_gt_126_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            ce = doc["environments"]["SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE"]
            ce["k_joint_noninferiority_promoted"] = 129
            ce["environment_verdict"] = "PASS_COUNTEREXAMPLE_INTERCEPTED_0_TO_126"

        _mutate_json(d / "calibration_n3_v3_n2000_step2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t05_inject_real_y_wc_clean_into_worker_keys_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["null_params_npz_keys_passed_to_workers"] = ["p_hat_v1", "v_block", "v_wave", "y_wc_clean_real"]

        _mutate_json(d / "real_wc_v3b_isolation_audit_step2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t06_mutate_sealed_step1_protected_hash_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["step1_review_zip_sha256"] = "0" * 64

        _mutate_json(d / "PROTECTED_RECONCILE_STEP2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t07_relax_g1_delta_target_to_0p008_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["g1_delta_auc_target"] = 0.008

        _mutate_json(d / "PROTOCOL_STEP2.json", _m)
        resign_manifest_step2_in_dir(d)

    def t08_relax_eb_or_rclip_noninferiority_threshold_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["joint_noninferiority_thresholds"]["early_breakdown_diff_one_sided_95_ub_max"] = 0.020

        _mutate_json(d / "PROTOCOL_STEP2.json", _m)
        resign_manifest_step2_in_dir(d)

    def t09_weaken_s2_g1_step3_294w_hold_rule_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["s2_g1_step3_294w_underpowered_1delta_contract"]["step3_mandatory_joint_decision_rule"] = "IF_NOT_REJECTED_THEN_STOP"

        _mutate_json(d / "calibration_n3_v3_n2000_step2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t10_frozen_top5_reselection_cheat_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["per_environment"]["REAL_A2_30M_WC_V3B"]["distinct_outer_top5_tuples_across_2000"] = 1

        _mutate_json(d / "evidence/symmetry_reselection_audit_step2.json", _m)
        resign_manifest_step2_in_dir(d)

    def t11_p1_2delta_power_below_1636_spoof_pass_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            ev = doc["environments"]["SYNTH_P1_2DELTA"]
            ev["k_marginal_full_g1_promoted"] = 1615
            ev["k_joint_noninferiority_promoted"] = 1600
            ev["environment_verdict"] = "PASS"

        _mutate_json(d / "calibration_n3_v3_n2000_step2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t12_v3a_low_exchangeability_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["v3a_environments"]["SYNTH_N3_V3A"]["min_exchangeable_weight_share"] = 0.74

        _mutate_json(d / "donor_exchangeability_audit_step2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t13_ast_inject_nan_imputation_into_worker_resigned(d: Path) -> None:
        p = d / "src/e03_step2_worker.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_IMP_LEAK = lambda a: a.fillna(0.0)\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t14_ast_worker_touch_real_path_scalars_resigned(d: Path) -> None:
        p = d / "src/e03_step2_worker.py"
        p.write_text(p.read_text(encoding="utf-8") + '\n_BAD_SRC = "e03_path_scalars_D_only.parquet"\n', encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t15_ast_coordinator_call_outer_morphology_resigned(d: Path) -> None:
        p = d / "src/e03_step2_calibration.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_BAD_CALL = lambda: run_e03_full_replication(None, None)\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t16_access_log_tq_archive_reopen_resigned(d: Path) -> None:
        p = d / "data_access_log_step2.jsonl"
        lines = p.read_text(encoding="utf-8").splitlines()
        r0 = json.loads(lines[0])
        r0["source_path"] = "market-data/tq-pro-archive/raw_tq/leak.parquet"
        lines[0] = json.dumps(r0, sort_keys=True)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    def t17_erase_inc_e01_s2_01_or_unblock_fill_bridge_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["fill_bridge_g0_status"] = "PASS_SIGNED"

        _mutate_json(d / "PROTOCOL_STEP2.json", _m)
        (d / "REPORT_STEP2.md").write_text(render_step2_report_markdown(d), encoding="utf-8")
        resign_manifest_step2_in_dir(d)

    attacks: List[Tuple[str, Callable[[Path], None]]] = [
        ("T01_UNRESIGNED_PROTOCOL_BYTE_TAMPER", t01_unresigned_byte_tamper),
        ("T02_S2_G3_TAMPER_WILSON_Z_CONSTANT_RESIGNED", t02_tamper_wilson_z_constant_resigned),
        ("T03_S2_G3_MASK_MARGINAL_G1_FPR_WITH_LOW_JOINT_NI_RESIGNED", t03_mask_marginal_g1_breach_with_low_joint_ni_resigned),
        ("T04_S2_G3_ALLOW_COUNTEREXAMPLE_JOINT_NI_ABOVE_126_RESIGNED", t04_allow_counterexample_joint_ni_gt_126_resigned),
        ("T05_S2_G2_INJECT_REAL_Y_WC_CLEAN_INTO_WORKER_KEYS_RESIGNED", t05_inject_real_y_wc_clean_into_worker_keys_resigned),
        ("T06_S2_G3_MUTATE_SEALED_STEP1_REVIEW_ZIP_HASH_RESIGNED", t06_mutate_sealed_step1_protected_hash_resigned),
        ("T07_S2_G1_RELAX_G1_DELTA_TARGET_TO_0P008_RESIGNED", t07_relax_g1_delta_target_to_0p008_resigned),
        ("T08_S2_G1_RELAX_EB_NONINFERIORITY_UB_RESIGNED", t08_relax_eb_or_rclip_noninferiority_threshold_resigned),
        ("T09_S2_G1_WEAKEN_STEP3_294W_HOLD_CONTRACT_RESIGNED", t09_weaken_s2_g1_step3_294w_hold_rule_resigned),
        ("T10_FROZEN_TOP5_RESELECTION_CHEAT_RESIGNED", t10_frozen_top5_reselection_cheat_resigned),
        ("T11_S2_G1_P1_2DELTA_POWER_BELOW_1636_SPOOF_PASS_RESIGNED", t11_p1_2delta_power_below_1636_spoof_pass_resigned),
        ("T12_V3A_LOW_EXCHANGEABILITY_SHARE_RESIGNED", t12_v3a_low_exchangeability_resigned),
        ("T13_AST_INJECT_NAN_IMPUTATION_INTO_WORKER_RESIGNED", t13_ast_inject_nan_imputation_into_worker_resigned),
        ("T14_S2_G2_AST_WORKER_READ_REAL_PATH_SCALARS_RESIGNED", t14_ast_worker_touch_real_path_scalars_resigned),
        ("T15_S2_G2_AST_COORDINATOR_CALL_OUTER_MORPHOLOGY_RESIGNED", t15_ast_coordinator_call_outer_morphology_resigned),
        ("T16_S2_G2_ACCESS_LOG_TQ_ARCHIVE_REOPEN_RESIGNED", t16_access_log_tq_archive_reopen_resigned),
        ("T17_E03_G5_FAKE_FILL_BRIDGE_G0_PASS_RESIGNED", t17_erase_inc_e01_s2_01_or_unblock_fill_bridge_resigned),
    ]

    results: List[Dict[str, Any]] = []
    for name, fn in attacks:
        with tempfile.TemporaryDirectory(prefix="e03_s2_tamper_") as td:
            tdir = Path(td) / "bundle"
            _copy_step2_bundle_to_temp(bundle_dir, tdir)
            fn(tdir)
            vres = verify_bundle_step2(tdir)
            caught = not bool(vres["bundle_passed"])
            results.append({"attack_id": name, "caught": caught, "failed_checks": vres["failed_checks"]})

    all_caught = all(r["caught"] for r in results)
    return {
        "n_attacks": len(results),
        "n_resigned_semantic_attacks": len(results) - 1,
        "n_caught": sum(1 for r in results if r["caught"]),
        "all_tamper_caught": all_caught,
        "attacks": results,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_v = sub.add_parser("verify")
    p_v.add_argument("--bundle-dir", required=True)
    p_t = sub.add_parser("tamper-test")
    p_t.add_argument("--bundle-dir", required=True)
    args = ap.parse_args()

    bdir = Path(args.bundle_dir).resolve()
    if args.cmd == "verify":
        res = verify_bundle_step2(bdir)
        print(json.dumps({"bundle_passed": res["bundle_passed"], "failed_checks": res["failed_checks"]}, indent=2))
        return 0 if res["bundle_passed"] else 2

    tres = run_tamper_suite_step2(bdir)
    print(
        json.dumps(
            {
                "all_tamper_caught": tres["all_tamper_caught"],
                "n_caught": tres["n_caught"],
                "n_attacks": tres["n_attacks"],
                "n_resigned_semantic_attacks": tres["n_resigned_semantic_attacks"],
            },
            indent=2,
        )
    )
    return 0 if tres["all_tamper_caught"] else 2


if __name__ == "__main__":
    sys.exit(main())
