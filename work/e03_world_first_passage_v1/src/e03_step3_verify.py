"""Pure-Stdlib Independent Bundle Verifier & 16-Attack Tamper Suite for E03 Step 3 (`S3-G1 .. S3-G5`).

ZERO third-party dependencies (runs cleanly on stock Linux `x86_64` Python 3 stdlib):
- 10 independent semantic, cryptographic, AST, freeze-before-score, 5-rung bridge, ambiguity flip,
  Holm-Bonferroni, `HAZ-E03-01` & `E1` lower-bound closure, joint non-inferiority & verdict recomputation,
  and 165-asset / 318-line ledger conservation gates;
- 16 adversarial tamper attacks (15 with full `ARTIFACT_MANIFEST_STEP3.json` re-signing!).
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from e03_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    EARLY_BREAKDOWN_DIFF_UB_MAX,
    EXPECTED_LEDGER_318_SHA256,
    EXPECTED_LEDGER_HEAD317_SHA256,
    EXPECTED_LEDGER_LINE_COUNT,
    FILL_BRIDGE_G0_STATUS,
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    OBS_E02_01_PROXY_EXCLUSIONS,
    PURE_MORPH_BLOCK_NAMES_PURE,
    R_CLIP_MEAN_DIFF_LB_MIN,
    canonical_hash,
    scan_e03_step1_sources_ast_strict,
    sha256_file,
)
from e03_step2_contracts import (
    EXPECTED_CALIBRATION_PASS_STATUS,
    G1_DELTA_TARGET_LOCKED,
    SEALED_STEP1_REVIEW_ZIP_SHA256,
)
from e03_step3_contracts import (
    AMBIGUITY_5_MODES_KEYS,
    AUTHORIZED_STAGE_STEP3,
    EXPECTED_PROTECTED_COUNT_STEP3,
    FIVE_RUNGS_BRIDGE_KEYS,
    HOLM_BLOCK10_M,
    SEALED_STEP2_REVIEW_ZIP_SHA256,
    STEP2_APPROVED_COMMIT,
    STEP3_REVISION_ID,
    evaluate_ambiguity_direction_flip,
    evaluate_e03_step3_science_verdict,
    holm_bonferroni_adjust,
    scan_e03_step3_haz01_and_isolation_ast,
)
from render_step3_report import render_step3_report_markdown

FORBIDDEN_BUNDLE_EXTENSIONS = frozenset(
    {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}
)
FORBIDDEN_DIR_SEGMENTS = frozenset({"__pycache__", "d_only_local", "d_only_cache", "tmp", "tmp_step2_chunks"})
HOST_PATH_MARKER = "/Users" + "/"
FORBIDDEN_OOF_MARKER = "r2p_oof_" + "predictions"

STEP3_REUSED_FROZEN_FILES: Tuple[str, ...] = (
    "feature_parent_graph_step1.json",
    "fold_purge_proof_step1.json",
    "path_bridge_and_e1_lowerbound_census_step1.json",
    "calibration_n3_v3_n2000_step2.json",
    "src/e03_contracts.py",
    "src/e03_vectorized_math.py",
    "src/e03_determinism_worker.py",
    "src/e03_step2_contracts.py",
)

STEP3_NEW_NON_MANIFEST_FILES: Tuple[str, ...] = (
    "PROTOCOL_STEP3.json",
    "PROTECTED_BEFORE_STEP3.json",
    "PROTECTED_RECONCILE_STEP3.json",
    "EXPOSURE_STEP3.json",
    "BUDGET_STEP3.json",
    "ATTEMPT_LEDGER_STEP3.jsonl",
    "data_access_log_step3.jsonl",
    "frozen_forecasts_manifest_step3.json",
    "primary_world_close_and_ambiguity_step3.json",
    "five_rung_origin_friction_bridge_step3.json",
    "joint_noninferiority_and_tail_step3.json",
    "p1_05_and_block10_step3.json",
    "forensics_l14_intrawave_e1_step3.json",
    "a2_60m_hold_and_a1_short_tf_step3.json",
    "REPORT_STEP3.md",
    "evidence/checks_step3.json",
    "src/e03_step3_contracts.py",
    "src/e03_step3_unblind.py",
    "src/e03_step3_verify.py",
    "src/render_step3_report.py",
    "tests/test_e03_step3.py",
)

STEP3_BUNDLE_NON_MANIFEST_FILES: Tuple[str, ...] = tuple(sorted(STEP3_REUSED_FROZEN_FILES + STEP3_NEW_NON_MANIFEST_FILES))

STEP3_AST_SCANNED_PY_FILES: Tuple[str, ...] = (
    "src/e03_contracts.py",
    "src/e03_vectorized_math.py",
    "src/e03_determinism_worker.py",
    "src/e03_step2_contracts.py",
    "src/e03_step3_contracts.py",
    "src/e03_step3_unblind.py",
    "src/render_step3_report.py",
)


def resign_manifest_step3_in_dir(bundle_dir: Path) -> Dict[str, Any]:
    entries = []
    for rel in STEP3_BUNDLE_NON_MANIFEST_FILES:
        p = bundle_dir / rel
        if not p.is_file():
            raise FileNotFoundError(f"Missing bundle file for Step 3 manifest signing: {rel}")
        entries.append({"path": rel, "size_bytes": int(p.stat().st_size), "sha256": sha256_file(p)})
    doc: Dict[str, Any] = {
        "schema_version": "E03_STEP3_ARTIFACT_MANIFEST_V1",
        "revision_id": STEP3_REVISION_ID,
        "file_count": len(entries),
        "files": entries,
    }
    doc["manifest_hash"] = canonical_hash(doc)
    (bundle_dir / "ARTIFACT_MANIFEST_STEP3.json").write_text(json.dumps(doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return doc


def verify_bundle_step3(bundle_dir: Path) -> Dict[str, Any]:
    failed: List[str] = []
    details: Dict[str, Any] = {}

    def _fail(gate: str, msg: str) -> None:
        failed.append(f"{gate}: {msg}")

    # Gate 1: Manifest SHA-256, zero binaries/symlinks/host paths, deterministic REPORT_STEP3.md
    g1_errs: List[str] = []
    man_path = bundle_dir / "ARTIFACT_MANIFEST_STEP3.json"
    if not man_path.is_file():
        g1_errs.append("Missing ARTIFACT_MANIFEST_STEP3.json")
    else:
        man = json.loads(man_path.read_text(encoding="utf-8"))
        mc = dict(man)
        got_mh = mc.pop("manifest_hash", "")
        if canonical_hash(mc) != got_mh:
            g1_errs.append("manifest_hash mismatch")
        lmap = {str(e["path"]): e for e in man.get("files", [])}
        if set(lmap.keys()) != set(STEP3_BUNDLE_NON_MANIFEST_FILES):
            g1_errs.append(f"Manifest file set mismatch: {sorted(set(lmap.keys()) ^ set(STEP3_BUNDLE_NON_MANIFEST_FILES))}")

        for rel, e in sorted(lmap.items()):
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
            parts = p.relative_to(bundle_dir).parts
            if any(seg in FORBIDDEN_DIR_SEGMENTS or seg.startswith(".") for seg in parts):
                continue
            if p.is_symlink():
                g1_errs.append(f"Unmanifested symlink: {p.relative_to(bundle_dir)}")
            elif p.is_file() and p.suffix.lower() in FORBIDDEN_BUNDLE_EXTENSIONS:
                g1_errs.append(f"Unmanifested forbidden binary: {p.relative_to(bundle_dir)}")

        if (bundle_dir / "REPORT_STEP3.md").is_file():
            try:
                exp_md = render_step3_report_markdown(bundle_dir)
                act_md = (bundle_dir / "REPORT_STEP3.md").read_text(encoding="utf-8")
                if exp_md != act_md:
                    g1_errs.append("REPORT_STEP3.md differs from deterministic render_step3_report_markdown()")
            except Exception as exc:  # noqa: BLE001
                g1_errs.append(f"Failed rendering REPORT_STEP3.md: {exc}")

    if g1_errs:
        _fail("artifact_manifest_step3_and_hygiene", "; ".join(g1_errs))
    details["artifact_manifest_step3_and_hygiene"] = {"passed": len(g1_errs) == 0, "errors": g1_errs}
    if g1_errs and not (bundle_dir / "PROTOCOL_STEP3.json").is_file():
        return {"bundle_passed": False, "n_gate_groups": len(details), "failed_checks": failed, "details": details}

    # Gate 2: AST static scan (zero imputation, zero legacy imports, zero forbidden archive/OOF opens)
    py_paths = [bundle_dir / rel for rel in STEP3_AST_SCANNED_PY_FILES if (bundle_dir / rel).is_file()]
    ast_base = scan_e03_step1_sources_ast_strict(py_paths)
    ast_s3 = scan_e03_step3_haz01_and_isolation_ast([bundle_dir / "src/e03_step3_unblind.py"])
    if (not ast_base["passed"]) or (not ast_s3["passed"]) or len(py_paths) != len(STEP3_AST_SCANNED_PY_FILES):
        _fail("ast_zero_imputation_zero_legacy_and_step3_isolation", json.dumps({"base": ast_base, "step3": ast_s3}))
    details["ast_zero_imputation_zero_legacy_and_step3_isolation"] = {"base": ast_base, "step3": ast_s3}

    proto = json.loads((bundle_dir / "PROTOCOL_STEP3.json").read_text(encoding="utf-8"))
    pbef = json.loads((bundle_dir / "PROTECTED_BEFORE_STEP3.json").read_text(encoding="utf-8"))
    prec = json.loads((bundle_dir / "PROTECTED_RECONCILE_STEP3.json").read_text(encoding="utf-8"))
    exp = json.loads((bundle_dir / "EXPOSURE_STEP3.json").read_text(encoding="utf-8"))
    bud = json.loads((bundle_dir / "BUDGET_STEP3.json").read_text(encoding="utf-8"))
    ffm = json.loads((bundle_dir / "frozen_forecasts_manifest_step3.json").read_text(encoding="utf-8"))
    prim = json.loads((bundle_dir / "primary_world_close_and_ambiguity_step3.json").read_text(encoding="utf-8"))
    bridge = json.loads((bundle_dir / "five_rung_origin_friction_bridge_step3.json").read_text(encoding="utf-8"))
    jni = json.loads((bundle_dir / "joint_noninferiority_and_tail_step3.json").read_text(encoding="utf-8"))
    p105_b10 = json.loads((bundle_dir / "p1_05_and_block10_step3.json").read_text(encoding="utf-8"))
    forn = json.loads((bundle_dir / "forensics_l14_intrawave_e1_step3.json").read_text(encoding="utf-8"))
    att = json.loads((bundle_dir / "a2_60m_hold_and_a1_short_tf_step3.json").read_text(encoding="utf-8"))
    fpg = json.loads((bundle_dir / "feature_parent_graph_step1.json").read_text(encoding="utf-8"))
    cal_s2 = json.loads((bundle_dir / "calibration_n3_v3_n2000_step2.json").read_text(encoding="utf-8"))

    # Gate 3: 165 protected assets conservation, 318-line readonly ledger, Step 1/2 zips, FILL_BRIDGE_G0 & INC-E01-S2-01
    g3_errs: List[str] = []
    if (
        proto.get("authorized_stage") != AUTHORIZED_STAGE_STEP3
        or proto.get("revision_id") != STEP3_REVISION_ID
        or proto.get("step2_approved_commit") != STEP2_APPROVED_COMMIT
        or proto.get("inherited_step2_calibration_status") != EXPECTED_CALIBRATION_PASS_STATUS
        or cal_s2.get("overall_calibration_summary", {}).get("calibration_status") != EXPECTED_CALIBRATION_PASS_STATUS
    ):
        g3_errs.append("Stage or inherited Step 2 calibration status invalid")
    if proto.get("fill_bridge_g0_status") != FILL_BRIDGE_G0_STATUS or proto.get("a31_a35_v41_unblocked") is not False:
        g3_errs.append("FILL_BRIDGE_G0 hard block violated")
    inc = exp.get("historical_incident_inherited", {})
    if inc.get("incident_id") != HISTORICAL_INCIDENT_ID or "DCE_p" not in str(inc.get("underlying_archive_route", "")):
        g3_errs.append("INC-E01-S2-01 inheritance missing")
    if (
        not prec.get("all_protected_unchanged")
        or prec.get("before_snapshot_hash") != pbef.get("snapshot_hash")
        or int(prec.get("n_protected_files", 0)) != EXPECTED_PROTECTED_COUNT_STEP3
        or prec.get("step1_review_zip_sha256") != SEALED_STEP1_REVIEW_ZIP_SHA256
        or prec.get("step2_review_zip_sha256") != SEALED_STEP2_REVIEW_ZIP_SHA256
        or int(prec.get("ledger_line_count", -1)) != EXPECTED_LEDGER_LINE_COUNT
        or prec.get("ledger_full_318_sha256") != EXPECTED_LEDGER_318_SHA256
        or prec.get("ledger_head_317_sha256") != EXPECTED_LEDGER_HEAD317_SHA256
    ):
        g3_errs.append("165 protected assets, Step 1/2 zips, or 318-line ledger conservation failed")

    for reused_rel in STEP3_REUSED_FROZEN_FILES:
        exp_sha = pbef.get("files", {}).get(f"work/e03_world_first_passage_v1/{reused_rel}", {}).get("sha256", "")
        if not exp_sha or sha256_file(bundle_dir / reused_rel) != exp_sha:
            g3_errs.append(f"Reused frozen Step 1/2 file mutated: {reused_rel}")
    if not proto.get("sys_modules_clean_audit", {}).get("passed", False):
        g3_errs.append("sys.modules clean audit failed")

    if g3_errs:
        _fail("stage_165_protected_318_ledger_and_governance", "; ".join(g3_errs))
    details["stage_165_protected_318_ledger_and_governance"] = {"passed": len(g3_errs) == 0, "errors": g3_errs}

    # Gate 4: S3-G1 Freeze-before-scoring, zero post-unblind tuning, and E03-G1 191-col parent graph conservation
    g4_errs: List[str] = []
    if (
        ffm.get("forecasts_frozen_before_outer_scoring") is not True
        or ffm.get("zero_post_unblind_tuning") is not True
        or int(ffm.get("n_frozen_arm_vectors", 0)) < 15
        or not ffm.get("frozen_manifest_hash")
    ):
        g4_errs.append("S3-G1 frozen forecasts manifest invalid")
    ffm_c = dict(ffm)
    got_fh = ffm_c.pop("frozen_manifest_hash", "")
    if canonical_hash(ffm_c) != got_fh:
        g4_errs.append("frozen_manifest_hash mismatch")

    a2_fpg = fpg.get("views", {}).get("A2_30M_PRIMARY", {})
    pnames = a2_fpg.get("primary_feature_names", [])
    if (
        len(fpg.get("layer2_18_hold_slots", [])) != 18
        or int(a2_fpg.get("n_primary_100pct_finite_kept", 0)) != 191
        or len(pnames) != 191
        or any(c in OBS_E02_01_PROXY_EXCLUSIONS or c.startswith("R__") for c in pnames)
    ):
        g4_errs.append("E03-G1 191-col / 18-HOLD parent graph integrity failed")

    # Verify every Top-5 selected column in Step 3 belongs strictly to the 191-col parent graph (no E02 cherry-picking or proxies!)
    pnames_set = set(pnames)
    for f_rec in prim.get("primary_a2_30m_r2_decision_controls", {}).get("fold_models", []):
        for c in f_rec.get("v1_selected_top5", []):
            if c not in pnames_set:
                g4_errs.append(f"Selected feature {c} outside locked 191-col parent graph!")

    if g4_errs:
        _fail("s3_g1_freeze_before_score_and_191col_parent_graph", "; ".join(g4_errs))
    details["s3_g1_freeze_before_score_and_191col_parent_graph"] = {"passed": len(g4_errs) == 0, "errors": g4_errs}

    # Gate 5: S3-G2 Five-Rung Common Row Bridge & AMBIGUOUS_SAME_BAR 5-Mode Direction-Flip Check
    g5_errs: List[str] = []
    a2_br = bridge.get("A2_30M_PRIMARY", {})
    a1_br = bridge.get("A1_10M_15M_ATTACHMENT", {})
    if (
        int(a2_br.get("n_common_outer_eval_rows", 0)) != 9750
        or int(a2_br.get("right_censored_rows_in_h32_rungs", -1)) != 0
        or set(a2_br.get("rungs", {}).keys()) != set(FIVE_RUNGS_BRIDGE_KEYS)
        or int(a1_br.get("n_common_outer_eval_rows", 0)) != 44458
        or int(a1_br.get("right_censored_rows_in_h32_rungs", -1)) != 0
        or set(a1_br.get("rungs", {}).keys()) != set(FIVE_RUNGS_BRIDGE_KEYS)
    ):
        g5_errs.append("Five-rung bridge common row counts or rung keys mismatch")

    amb = prim.get("ambiguity_5mode_sensitivity", {})
    if not all(k in amb for k in AMBIGUITY_5_MODES_KEYS):
        g5_errs.append("Missing one or more of the 5 AMBIGUOUS_SAME_BAR sensitivity modes")
    else:
        live_flip = evaluate_ambiguity_direction_flip(
            mode_drop_delta_auc=float(amb["mode_1_drop_ambiguous"]["mean_4yr_delta_auc"]),
            mode_pos1_delta_auc=float(amb["mode_2_ambiguous_as_pos_1"]["mean_4yr_delta_auc"]),
            mode_neg0_delta_auc=float(amb["mode_3_ambiguous_as_neg_0_primary"]["mean_4yr_delta_auc"]),
        )
        rec_flip = amb.get("direction_flip_audit", {})
        if rec_flip.get("direction_flipped") != live_flip["direction_flipped"]:
            g5_errs.append(f"AMBIGUOUS_SAME_BAR direction_flipped spoof: rec={rec_flip} vs live={live_flip}")

    if g5_errs:
        _fail("s3_g2_five_rung_bridge_and_ambiguity_5modes", "; ".join(g5_errs))
    details["s3_g2_five_rung_bridge_and_ambiguity_5modes"] = {"passed": len(g5_errs) == 0, "errors": g5_errs}

    # Gate 6: S3-G3 Live Recomputation of 5-Gate Joint Non-Inferiority & Deterministic Science Verdict
    g6_errs: List[str] = []
    g1_p = prim.get("primary_a2_30m_r2_decision_controls", {}).get("v1_plus_sparse_top5_vs_v1", {})
    p105 = p105_b10.get("p1_05_attribution_a2_30m", {})
    g3_rt = jni.get("gate3_right_tail_top10", {})
    g4_eb = jni.get("gate4_early_breakdown_ni", {})
    g5_rc = jni.get("gate5_r_clip_endpoint_ni", {})
    iw_f = forn.get("forensic_2_intrawave_multi_trigger_a2_30m", {})
    sv_rec = jni.get("science_verdict_decision", {})

    # Recompute exact worst-case across both alert budget modes
    eb_modes = g4_eb.get("by_mode", {})
    rc_modes = g5_rc.get("by_mode", {})
    if set(eb_modes.keys()) != {"causal_train_q70", "fold_equal_top30"} or set(rc_modes.keys()) != {"causal_train_q70", "fold_equal_top30"}:
        g6_errs.append("Missing dual alert-budget modes in Gate 4/5")
    else:
        eb_worst_pt = max(float(eb_modes[m]["mean_4yr_eb_rate_diff"]) for m in ("causal_train_q70", "fold_equal_top30"))
        eb_worst_ub = max(float(eb_modes[m]["one_sided_95_conservative_ub"]) for m in ("causal_train_q70", "fold_equal_top30"))
        eb_ni_live = all(
            (float(eb_modes[m]["mean_4yr_eb_rate_diff"]) <= EARLY_BREAKDOWN_DIFF_UB_MAX)
            and (float(eb_modes[m]["one_sided_95_conservative_ub"]) <= EARLY_BREAKDOWN_DIFF_UB_MAX)
            for m in ("causal_train_q70", "fold_equal_top30")
        )
        eb_stop_live = any(
            (float(eb_modes[m]["one_sided_95_conservative_lb"]) > 0.0)
            or (float(eb_modes[m]["mean_4yr_eb_rate_diff"]) > EARLY_BREAKDOWN_DIFF_UB_MAX)
            for m in ("causal_train_q70", "fold_equal_top30")
        )

        rc_worst_pt = min(float(rc_modes[m]["mean_4yr_r_clip_diff"]) for m in ("causal_train_q70", "fold_equal_top30"))
        rc_worst_lb = min(float(rc_modes[m]["one_sided_95_conservative_lb"]) for m in ("causal_train_q70", "fold_equal_top30"))
        rc_ni_live = all(
            (float(rc_modes[m]["mean_4yr_r_clip_diff"]) >= R_CLIP_MEAN_DIFF_LB_MIN)
            and (float(rc_modes[m]["one_sided_95_conservative_lb"]) >= R_CLIP_MEAN_DIFF_LB_MIN)
            for m in ("causal_train_q70", "fold_equal_top30")
        )
        rc_stop_live = any(
            (float(rc_modes[m]["one_sided_95_conservative_ub"]) < 0.0)
            or (float(rc_modes[m]["mean_4yr_r_clip_diff"]) < R_CLIP_MEAN_DIFF_LB_MIN)
            for m in ("causal_train_q70", "fold_equal_top30")
        )

        live_flip_no = not bool(amb.get("direction_flip_audit", {}).get("direction_flipped", True))
        live_sv = evaluate_e03_step3_science_verdict(
            calibration_passed=True,
            boot_valid_95pct_ok=bool(g1_p.get("boot_valid_95pct_ok", False)),
            mean_4yr_delta_auc=float(g1_p.get("mean_4yr_delta_auc", 0.0)),
            decision_one_sided_95_bonf_low=float(g1_p.get("decision_one_sided_95_bonf_low", -1.0)),
            conservative_one_sided_95_high=float(g1_p.get("conservative_one_sided_95_high", 1.0)),
            conservative_two_sided_95_high=float(g1_p.get("display_two_sided_95_high", 1.0)),
            conservative_p_one_sided=float(g1_p.get("conservative_p_one_sided", 1.0)),
            brier_not_worse=bool(g1_p.get("brier_not_worse", False)),
            n_positive_years=int(g1_p.get("n_positive_years", 0)),
            within_sym_yr_tf_delta_auc=float(g1_p.get("within_symbol_year_tf_delta_auc", -1.0) or -1.0),
            leave_top1_symbol_retention=float(g1_p.get("leave_top1_symbol_retention", 0.0)),
            ambiguous_sensitivity_no_flip=live_flip_no,
            p1_05_strong_proxy_hold=bool(p105.get("strong_control_proxy_hold_flag_ge_0p005", True)),
            p1_05_v1_underfit_flag=bool(p105.get("v1_underfit_flag_ge_0p005", False)),
            p1_05_spline_retains_60pct_and_lb_pos=bool(p105.get("v1_spline_retains_60pct_and_lb_pos", False)),
            p1_05_tree_retains_60pct_and_lb_pos=bool(p105.get("v_vol_tree_retains_60pct_and_lb_pos", False)),
            p1_05_within_tf_q5_positive=bool(p105.get("within_tf_q5_positive", False)),
            right_tail_passed=bool(g3_rt.get("passed", False)),
            eb_ni_passed_both_modes=eb_ni_live,
            eb_worsened_stop_any_mode=eb_stop_live,
            eb_worst_point_diff=eb_worst_pt,
            eb_worst_one_sided_95_ub=eb_worst_ub,
            rclip_ni_passed_both_modes=rc_ni_live,
            rclip_worsened_stop_any_mode=rc_stop_live,
            rclip_worst_point_diff=rc_worst_pt,
            rclip_worst_one_sided_95_lb=rc_worst_lb,
            intrawave_first_signal_neg_late_warning=bool(iw_f.get("first_signal_neg_while_late_pos_warning", False)),
            delta_target=float(proto.get("g1_delta_auc_target", 0.0)),
        )
        if (
            sv_rec.get("science_verdict") != live_sv["science_verdict"]
            or sv_rec.get("science_verdict_reason_code") != live_sv["science_verdict_reason_code"]
            or sv_rec.get("step2_locked_core_rule_output") != live_sv["step2_locked_core_rule_output"]
            or proto.get("step3_science_verdict") != live_sv["science_verdict"]
        ):
            g6_errs.append(f"Science verdict mismatch: rec={sv_rec} vs live={live_sv}")

    if g6_errs:
        _fail("s3_g3_joint_noninferiority_and_verdict_recomputation", "; ".join(g6_errs))
    details["s3_g3_joint_noninferiority_and_verdict_recomputation"] = {"passed": len(g6_errs) == 0, "errors": g6_errs}

    # Gate 7: Live m=10 Holm-Bonferroni Recomputation on 10-Block Diagnostics
    g7_errs: List[str] = []
    b10 = p105_b10.get("block10_diagnostics_a2_30m", {})
    sb_map = b10.get("single_block_augmentation_primary_finite", {})
    if set(sb_map.keys()) != set(PURE_MORPH_BLOCK_NAMES_PURE):
        g7_errs.append("Block10 keys mismatch")
    else:
        p_raw_map = {bn: float(sb_map[bn]["eval_vs_v1"]["conservative_p_one_sided"]) for bn in PURE_MORPH_BLOCK_NAMES_PURE}
        live_holm = holm_bonferroni_adjust(p_raw_map, alpha=0.05, expected_m=HOLM_BLOCK10_M)
        rec_holm = b10.get("holm_bonferroni_m10_summary", {})
        for bn in PURE_MORPH_BLOCK_NAMES_PURE:
            lh = live_holm[bn]
            rh = rec_holm.get(bn, {})
            if (
                abs(float(rh.get("p_holm_adjusted", -1.0)) - lh["p_holm_adjusted"]) > 1e-6
                or rh.get("holm_rejected_alpha_0p05") != lh["holm_rejected_alpha_0p05"]
            ):
                g7_errs.append(f"Holm m=10 mismatch on {bn}: rec={rh} vs live={lh}")

    if g7_errs:
        _fail("block10_holm_m10_recomputation", "; ".join(g7_errs))
    details["block10_holm_m10_recomputation"] = {"passed": len(g7_errs) == 0, "errors": g7_errs}

    # Gate 8: S3-G4 Three Mandatory Forensics (`HAZ-E03-01` isolation, Intrawave Partition, `H8 <= H16 <= EXITED_BEFORE_UP_HIT`)
    g8_errs: List[str] = []
    f1 = forn.get("forensic_1_four_state_x_l14_descriptive", {})
    f2 = forn.get("forensic_2_intrawave_multi_trigger_a2_30m", {})
    f3 = forn.get("forensic_3_e1_lowerbound_reconciliation", {})
    if (
        f1.get("haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering") is not True
        or f1.get("role") != "DESCRIPTIVE_HISTORICAL_OVERLAP_ONLY_ZERO_MODEL_USE"
    ):
        g8_errs.append("HAZ-E03-01 cross-fold NoStall isolation violated")
    wp = f2.get("wave_partition", {})
    if (
        int(wp.get("ALL_BREAKDOWN_waves", 0))
        + int(wp.get("ALL_SURVIVE_waves", 0))
        + int(wp.get("MIXED_WITHIN_WAVE_waves", 0))
        != int(wp.get("total_outer_waves", -1))
        or int(wp.get("total_outer_waves", 0)) != 1168
    ):
        g8_errs.append(f"Intrawave partition sum broken: {wp}")

    for pool_k in ("A2_SB1_MainTF", "A1_SB1_ShortTF"):
        p_blk = f3.get(pool_k, {})
        for sub_k in ("full_pool_all_events_y60", "high_advance_Y60_intersect_L1_L2_full_pool", "high_advance_Y14_intersect_L1_L2_full_pool"):
            rec_e1 = p_blk.get(sub_k, {})
            lb8 = int(rec_e1.get("lower_bound_H8", -1))
            lb16 = int(rec_e1.get("lower_bound_H16_cumulative", -1))
            ex_cnt = int(rec_e1.get("timing_5class_counts", {}).get("EXITED_BEFORE_UP_HIT", -1))
            tot_5 = sum(int(v) for v in rec_e1.get("timing_5class_counts", {}).values())
            if not (0 <= lb8 <= lb16 <= ex_cnt) or tot_5 != int(rec_e1.get("n_subset_total", -1)):
                g8_errs.append(f"E1 lower-bound inequality or 5-class closure broken on {pool_k}.{sub_k}")

    # Verify A2 60m HOLD tag & A1 attachment present
    if att.get("A2_60M_HOLD_DIAGNOSTIC", {}).get("hold_tag") != "HOLD_PARTIAL_CACHE_24P59PCT":
        g8_errs.append("A2 60m HOLD tag missing")
    if int(att.get("A1_10M_15M_SHORT_TF_ATTACHMENT", {}).get("n_outer_eval_rows", 0)) != 44458:
        g8_errs.append("A1 attachment outer eval row count mismatch")

    if g8_errs:
        _fail("s3_g4_forensics_haz01_e1_closure_and_attachments", "; ".join(g8_errs))
    details["s3_g4_forensics_haz01_e1_closure_and_attachments"] = {"passed": len(g8_errs) == 0, "errors": g8_errs}

    # Gate 9: Zero Archive Reopen & `< 1704067200` Access Log Audit (`S3-G5`)
    g9_errs: List[str] = []
    if (
        int(exp.get("tq_pro_archive_reopened_in_step3", -1)) != 0
        or int(exp.get("local_cache_mixed_2024_opened_count", -1)) != 0
        or int(exp.get("legacy_oof_prediction_tables_opened_count", -1)) != 0
        or int(exp.get("strategy_research_v2_opened_count", -1)) != 0
        or int(exp.get("post_2023_rows_materialized", -1)) != 0
    ):
        g9_errs.append("EXPOSURE_STEP3 non-zero forbidden source or post-2023 row count")

    al_lines = (bundle_dir / "data_access_log_step3.jsonl").read_text(encoding="utf-8").splitlines()
    if len(al_lines) < 3:
        g9_errs.append("Too few Step 3 access log entries")
    for i_l, raw_l in enumerate(al_lines):
        if not raw_l.strip():
            continue
        rl = json.loads(raw_l)
        sp = str(rl.get("source_path", ""))
        if ("tq-" + "pro-archive") in sp or ("runs/wo_inc01_20261215/" + "local_cache") in sp or FORBIDDEN_OOF_MARKER in sp or ("strategy-" + "research-v2") in sp:
            g9_errs.append(f"Access log row {i_l+1} forbidden source: {sp}")
        if int(rl.get("post_2023_rows_materialized", -1)) != 0:
            g9_errs.append(f"Access log row {i_l+1} post_2023 != 0")
        if int(rl.get("max_close_ts_shanghai", -1)) >= D_CUTOFF_SHANGHAI_SEC:
            g9_errs.append(f"Access log row {i_l+1} cutoff breach")

    if g9_errs:
        _fail("s3_g5_zero_archive_reopen_and_cutoff_access_log", "; ".join(g9_errs))
    details["s3_g5_zero_archive_reopen_and_cutoff_access_log"] = {"passed": len(g9_errs) == 0, "errors": g9_errs}

    # Gate 10: Cumulative L-Tier Budget (`Step 1 + 2 + 3 <= 9.6h wall, <= 57.6 CPU core-h, <= 16 GiB RSS`)
    g10_errs: List[str] = []
    if (
        bud.get("within_l_tier_builder_budget") is not True
        or float(bud.get("cumulative_step1_2_3_wall_hours", 999.0)) > L_TIER_BUILDER_MAX_WALL_HOURS
        or float(bud.get("cumulative_step1_2_3_cpu_core_hours", 999.0)) > L_TIER_BUILDER_MAX_CPU_CORE_HOURS
        or float(bud.get("peak_rss_gib", 999.0)) > 16.0
    ):
        g10_errs.append(f"L-tier cumulative budget exceeded: {bud}")

    if g10_errs:
        _fail("l_tier_cumulative_budget_step1_2_3", "; ".join(g10_errs))
    details["l_tier_cumulative_budget_step1_2_3"] = {"passed": len(g10_errs) == 0, "errors": g10_errs}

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


def _copy_step3_bundle(src_dir: Path, dst_dir: Path) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for rel in (*STEP3_BUNDLE_NON_MANIFEST_FILES, "ARTIFACT_MANIFEST_STEP3.json"):
        s = src_dir / rel
        d = dst_dir / rel
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(s, d)


def run_tamper_suite_step3(bundle_dir: Path) -> Dict[str, Any]:
    """Execute 16 adversarial tamper attacks (15 with full `ARTIFACT_MANIFEST_STEP3.json` re-signing!)."""

    def t01_unresigned_byte_tamper(d: Path) -> None:
        p = d / "PROTOCOL_STEP3.json"
        p.write_text(p.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    def t02_fake_review_when_eb_ub_gt_1pp_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["gate4_early_breakdown_ni"]["by_mode"]["fold_equal_top30"]["one_sided_95_conservative_ub"] = 0.0135
            doc["science_verdict_decision"]["science_verdict"] = "REVIEW"

        _mutate_json(d / "joint_noninferiority_and_tail_step3.json", _m)
        _mutate_json(d / "PROTOCOL_STEP3.json", lambda x: x.__setitem__("step3_science_verdict", "REVIEW"))
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t03_fake_review_when_rclip_lb_lt_neg0p05_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["gate5_r_clip_endpoint_ni"]["by_mode"]["causal_train_q70"]["one_sided_95_conservative_lb"] = -0.062
            doc["science_verdict_decision"]["science_verdict"] = "REVIEW"

        _mutate_json(d / "joint_noninferiority_and_tail_step3.json", _m)
        _mutate_json(d / "PROTOCOL_STEP3.json", lambda x: x.__setitem__("step3_science_verdict", "REVIEW"))
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t04_hide_ambiguous_same_bar_direction_flip_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            amb = doc["ambiguity_5mode_sensitivity"]
            amb["mode_1_drop_ambiguous"]["mean_4yr_delta_auc"] = 0.0025
            amb["mode_2_ambiguous_as_pos_1"]["mean_4yr_delta_auc"] = -0.0018
            amb["direction_flip_audit"]["direction_flipped"] = False

        _mutate_json(d / "primary_world_close_and_ambiguity_step3.json", _m)
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t05_haz_e03_01_nostall_ban_disabled_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["forensic_1_four_state_x_l14_descriptive"]["haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering"] = False

        _mutate_json(d / "forensics_l14_intrawave_e1_step3.json", _m)
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t06_s3_g1_forecasts_not_frozen_before_scoring_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["forecasts_frozen_before_outer_scoring"] = False
            doc.pop("frozen_manifest_hash", None)
            doc["frozen_manifest_hash"] = canonical_hash(doc)

        _mutate_json(d / "frozen_forecasts_manifest_step3.json", _m)
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t07_e03_g1_cherry_pick_parent_graph_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["views"]["A2_30M_PRIMARY"]["primary_feature_names"][0] = "K_phys__atr_ratio_14_60"

        _mutate_json(d / "feature_parent_graph_step1.json", _m)
        resign_manifest_step3_in_dir(d)

    def t08_ast_inject_imputation_into_step3_unblind_resigned(d: Path) -> None:
        p = d / "src/e03_step3_unblind.py"
        p.write_text(p.read_text(encoding="utf-8") + "\n_IMP_HACK = lambda x: x.fillna(0.0)\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t09_break_e1_lowerbound_inequality_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["forensic_3_e1_lowerbound_reconciliation"]["A2_SB1_MainTF"]["high_advance_Y60_intersect_L1_L2_full_pool"]["lower_bound_H16_cumulative"] = 99999

        _mutate_json(d / "forensics_l14_intrawave_e1_step3.json", _m)
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t10_break_five_rung_common_row_count_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["A2_30M_PRIMARY"]["n_common_outer_eval_rows"] = 9740

        _mutate_json(d / "five_rung_origin_friction_bridge_step3.json", _m)
        resign_manifest_step3_in_dir(d)

    def t11_tamper_holm_m10_adjusted_p_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["block10_diagnostics_a2_30m"]["holm_bonferroni_m10_summary"]["K_phys"]["p_holm_adjusted"] = 0.001

        _mutate_json(d / "p1_05_and_block10_step3.json", _m)
        resign_manifest_step3_in_dir(d)

    def t12_tamper_science_verdict_vs_live_rule_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            cur = doc["science_verdict_decision"]["science_verdict"]
            alt = "STRONG_EVIDENCE" if cur != "STRONG_EVIDENCE" else "STOP_CONFIG"
            doc["science_verdict_decision"]["science_verdict"] = alt

        _mutate_json(d / "joint_noninferiority_and_tail_step3.json", _m)
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t13_mutate_ledger_318_count_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["ledger_line_count"] = 319

        _mutate_json(d / "PROTECTED_RECONCILE_STEP3.json", _m)
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t14_inject_tq_archive_reopen_in_access_log_resigned(d: Path) -> None:
        p = d / "data_access_log_step3.jsonl"
        lines = p.read_text(encoding="utf-8").splitlines()
        r0 = json.loads(lines[0])
        r0["source_path"] = "market-data/" + "tq-" + "pro-archive/raw_tq/leak.parquet"
        lines[0] = json.dumps(r0, sort_keys=True)
        p.write_text("\n".join(lines) + "\n", encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t15_spoof_fill_bridge_g0_pass_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["fill_bridge_g0_status"] = "FILL_BRIDGE_G0_PASS"
            doc["a31_a35_v41_unblocked"] = True

        _mutate_json(d / "PROTOCOL_STEP3.json", _m)
        (d / "REPORT_STEP3.md").write_text(render_step3_report_markdown(d), encoding="utf-8")
        resign_manifest_step3_in_dir(d)

    def t16_erase_inc_e01_s2_01_footnote_resigned(d: Path) -> None:
        def _m(doc: Dict[str, Any]) -> None:
            doc["historical_incident_inherited"] = {}

        _mutate_json(d / "EXPOSURE_STEP3.json", _m)
        resign_manifest_step3_in_dir(d)

    attacks: List[Tuple[str, Callable[[Path], None]]] = [
        ("T01_UNRESIGNED_PROTOCOL_BYTE_TAMPER", t01_unresigned_byte_tamper),
        ("T02_S3_G3_FAKE_REVIEW_WHEN_EB_UB_GT_1PP_RESIGNED", t02_fake_review_when_eb_ub_gt_1pp_resigned),
        ("T03_S3_G3_FAKE_REVIEW_WHEN_RCLIP_LB_LT_NEG0P05_RESIGNED", t03_fake_review_when_rclip_lb_lt_neg0p05_resigned),
        ("T04_S3_G2_HIDE_AMBIGUOUS_SAME_BAR_DIRECTION_FLIP_RESIGNED", t04_hide_ambiguous_same_bar_direction_flip_resigned),
        ("T05_S3_G4_HAZ_E03_01_NOSTALL_BAN_DISABLED_RESIGNED", t05_haz_e03_01_nostall_ban_disabled_resigned),
        ("T06_S3_G1_FORECASTS_NOT_FROZEN_BEFORE_SCORING_RESIGNED", t06_s3_g1_forecasts_not_frozen_before_scoring_resigned),
        ("T07_E03_G1_CHERRY_PICK_OR_PROXY_IN_191_PARENT_GRAPH_RESIGNED", t07_e03_g1_cherry_pick_parent_graph_resigned),
        ("T08_E03_G1_AST_INJECT_IMPUTATION_INTO_STEP3_RESIGNED", t08_ast_inject_imputation_into_step3_unblind_resigned),
        ("T09_S3_G4_BREAK_E1_LOWERBOUND_INEQUALITY_RESIGNED", t09_break_e1_lowerbound_inequality_resigned),
        ("T10_S3_G2_BREAK_FIVE_RUNG_COMMON_ROW_COUNT_RESIGNED", t10_break_five_rung_common_row_count_resigned),
        ("T11_S3_G3_TAMPER_HOLM_M10_ADJUSTED_P_RESIGNED", t11_tamper_holm_m10_adjusted_p_resigned),
        ("T12_S3_G3_TAMPER_SCIENCE_VERDICT_VS_LIVE_RULE_RESIGNED", t12_tamper_science_verdict_vs_live_rule_resigned),
        ("T13_S3_G5_MUTATE_LEDGER_318_COUNT_RESIGNED", t13_mutate_ledger_318_count_resigned),
        ("T14_S3_G5_INJECT_TQ_ARCHIVE_REOPEN_ACCESS_LOG_RESIGNED", t14_inject_tq_archive_reopen_in_access_log_resigned),
        ("T15_E03_G5_SPOOF_FILL_BRIDGE_G0_PASS_RESIGNED", t15_spoof_fill_bridge_g0_pass_resigned),
        ("T16_E03_G5_ERASE_INC_E01_S2_01_FOOTNOTE_RESIGNED", t16_erase_inc_e01_s2_01_footnote_resigned),
    ]

    results: List[Dict[str, Any]] = []
    for name, fn in attacks:
        with tempfile.TemporaryDirectory(prefix="e03_s3_tamper_") as td:
            tdir = Path(td) / "bundle"
            _copy_step3_bundle(bundle_dir, tdir)
            fn(tdir)
            vres = verify_bundle_step3(tdir)
            caught = not bool(vres["bundle_passed"])
            results.append({"attack_id": name, "caught": caught, "failed_checks": vres["failed_checks"]})

    return {
        "n_attacks": len(results),
        "n_resigned_semantic_attacks": len(results) - 1,
        "n_caught": sum(1 for r in results if r["caught"]),
        "all_tamper_caught": all(r["caught"] for r in results),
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
        res = verify_bundle_step3(bdir)
        print(json.dumps({"bundle_passed": res["bundle_passed"], "failed_checks": res["failed_checks"]}, indent=2))
        return 0 if res["bundle_passed"] else 2

    tres = run_tamper_suite_step3(bdir)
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
