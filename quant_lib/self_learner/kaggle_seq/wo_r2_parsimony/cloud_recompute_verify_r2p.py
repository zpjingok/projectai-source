"""Zero-Local-Dependency Clean Git-Export Arithmetic Recomputer & Anti-Tamper Verifier for WO-R2-PARSIMONY-01.

Runs cleanly inside `mktemp -d` + `git archive HEAD | tar -x` with ZERO .gitignored local assets, ZERO torch, ZERO GPU.
Honest 4-tier classification: RECOMPUTED_PASS / ARTIFACT_ONLY / LOCAL_REQUIRED / FAIL.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .parsimony_models_r2p import assert_triple_purge_invariants_r2p
from .protocol_r2p import (
    ALL_R2P_COHORTS,
    BOOT_DRAWS_R2P,
    PROTOCOL_ID,
    RECOMPUTE_EVIDENCE_MAX_MB,
    ROOT,
    audit_freeze_integrity_r2p,
    enforce_cpu_only_r2p,
    sha256_file,
    verify_dual_ledger_integrity_r2p,
)
from .run_r2_parsimony import (
    PURE_GOVERNANCE_ARMS,
    compute_all_metrics_from_oof_parquet,
    evaluate_stop_r2p1_decision_tree,
)

TOL = 1e-10


def _diff_num(a: Any, b: Any) -> float:
    if a is None and b is None:
        return 0.0
    if a is None or b is None:
        return 1.0
    fa, fb = float(a), float(b)
    if math.isnan(fa) and math.isnan(fb):
        return 0.0
    if not (math.isfinite(fa) and math.isfinite(fb)):
        return 1.0
    return abs(fa - fb)


def verify_all_r2p(repo_root: Path = ROOT, *, clean_export_mode: bool | None = None, fail_fast: bool = False) -> dict[str, Any]:
    enforce_cpu_only_r2p()
    repo_root = Path(repo_root).resolve()
    if clean_export_mode is None:
        clean_export_mode = not (repo_root / "runs" / "kaggle_foundation_r3" / "PROTOCOL.json").exists()

    out_dir = repo_root / "runs" / PROTOCOL_ID
    handoff_dir = repo_root / "handoff" / PROTOCOL_ID
    recomp_dir = out_dir / "recompute_evidence_r2p"

    all_fails: list[str] = []
    tiers: dict[str, list[str]] = {"RECOMPUTED_PASS": [], "ARTIFACT_ONLY": [], "LOCAL_REQUIRED": [], "FAIL": []}

    oof_p = recomp_dir / "r2p_oof_predictions.parquet"
    purge_p = recomp_dir / "r2p_fold_purge_proof.parquet"
    if not oof_p.exists() or not purge_p.exists():
        return {"module": "CLOUD_RECOMPUTE_VERIFY_R2P", "overall_status": "FAIL", "fail_items": ["MISSING_PROOF_PARQUET"]}

    r_saved = json.loads((out_dir / "R2P_R_DECOMPOSITION_AND_PURITY.json").read_text(encoding="utf-8"))
    dil_saved = json.loads((out_dir / "R2P_DILUTION_GOVERNANCE_RESULTS.json").read_text(encoding="utf-8"))
    blk_saved = json.loads((out_dir / "R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json").read_text(encoding="utf-8"))
    cal_saved = json.loads((out_dir / "R2P_CALIBRATION_AND_ROBUSTNESS.json").read_text(encoding="utf-8"))
    dec_saved = json.loads((out_dir / "DECISION_WO_R2_PARSIMONY.json").read_text(encoding="utf-8"))

    # 1. Fast cryptographic checks FIRST (Dual Ledger + Freeze Integrity + code_r2p_sha256)
    frz_p = handoff_dir / "FREEZE_R2P.json"
    proto_p = handoff_dir / "PROTOCOL_R2P.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))
    act_proto_sha = sha256_file(proto_p)
    if act_proto_sha != frz["protocol_r2p_sha256"]:
        all_fails.append("PROTOCOL_R2P_SHA256_MISMATCH")

    # Verify code_r2p_sha256 matches disk 100%
    pkg_dir = repo_root / "quant_lib" / "self_learner" / "kaggle_seq" / "wo_r2_parsimony"
    for fn, exp_h in sorted(frz.get("code_r2p_sha256", {}).items()):
        fp = pkg_dir / fn
        if not fp.exists() or sha256_file(fp) != exp_h:
            all_fails.append(f"CODE_R2P_SHA256_MISMATCH:{fn}")

    r_led = verify_dual_ledger_integrity_r2p(repo_root, expected_protocol_sha256=act_proto_sha)
    if r_led["status"] != "PASS":
        all_fails.append("DUAL_LEDGER_INTEGRITY_FAIL")
        tiers["FAIL"].append("dual_ledger_integrity_and_baseline_prefix_312_lines")
    else:
        tiers["RECOMPUTED_PASS"].append("dual_ledger_integrity_and_baseline_prefix_312_lines")

    r_frz = audit_freeze_integrity_r2p(repo_root, freeze_r2p_path=frz_p, clean_export_mode=clean_export_mode)
    if r_frz["status"] != "PASS":
        all_fails.append("FREEZE_INTEGRITY_CRYPTO_FAIL")
        tiers["FAIL"].append("freeze_integrity_r3_and_all_readonly_dirs_incl_wo_inc01")
    else:
        n_sym = int(r_frz.get("r3_git_tracked_symlinks_to_local_required_count", 0))
        n_reg = int(r_frz.get("r3_git_tracked_regular_verifiable_in_clean_export", r_frz["r3_git_tracked_total"]))
        sym_note = f"_plus_{n_sym}_symlinks_to_local" if n_sym > 0 else ""
        tiers["RECOMPUTED_PASS"].append(
            f"freeze_integrity_r3_regular_{r_frz['r3_git_tracked_verified']}/{n_reg}{sym_note}_and_readonly_{r_frz['readonly_tracked_files_verified']}/{r_frz['readonly_tracked_files_total']}"
        )
    if clean_export_mode and r_frz.get("r3_gitignored_local_required_unpresent_in_clean_export", 0) > 0:
        tiers["LOCAL_REQUIRED"].append(
            f"r3_protected_local_content_assets ({r_frz['r3_gitignored_local_required_unpresent_in_clean_export']} items)"
        )
    if fail_fast and all_fails:
        return {"module": "CLOUD_RECOMPUTE_VERIFY_R2P", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k: len(v) for k, v in tiers.items()}}

    oof_df = pd.read_parquet(oof_p)
    purge_df = pd.read_parquet(purge_p)

    # 2. Anti-deletion / anti-duplication & Triple Purge invariant check (pandas 2.x/3.x observed=True)
    purge_fails: list[str] = []
    exp_oof_rows = int(dil_saved["recompute_evidence_files"]["r2p_oof_predictions"]["rows"])
    exp_purge_rows = int(dil_saved["recompute_evidence_files"]["r2p_fold_purge_proof"]["rows"])
    if len(oof_df) != exp_oof_rows:
        purge_fails.append(f"OOF_ROW_COUNT_MISMATCH:{len(oof_df)}!={exp_oof_rows}")
    if len(purge_df) != exp_purge_rows:
        purge_fails.append(f"PURGE_ROW_COUNT_MISMATCH:{len(purge_df)}!={exp_purge_rows}")
    if oof_df.duplicated(subset=["cohort", "fold", "event_uid_hash"]).any():
        purge_fails.append("OOF_DUPLICATE_EVENT_UID")
    purge_fails.extend(assert_triple_purge_invariants_r2p(purge_df))

    va_purge = purge_df[purge_df["role_train_or_val"] == "val"].reset_index(drop=True)
    if len(va_purge) != len(oof_df):
        purge_fails.append(f"PURGE_VAL_VS_OOF_LEN:{len(va_purge)}!={len(oof_df)}")
    else:
        for col in ("cohort", "fold", "event_uid_hash", "natural_wave_id_hash", "y_primary"):
            if not np.array_equal(va_purge[col].to_numpy(), oof_df[col].to_numpy()):
                purge_fails.append(f"PURGE_VAL_VS_OOF_MISMATCH:{col}")

    if purge_fails:
        all_fails.extend(purge_fails)
        tiers["FAIL"].append("triple_purge_and_oof_row_integrity")
        if fail_fast:
            return {"module": "CLOUD_RECOMPUTE_VERIFY_R2P", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k: len(v) for k, v in tiers.items()}}
    else:
        tiers["RECOMPUTED_PASS"].append("triple_purge_and_oof_row_integrity")

    # 3. Full arithmetic recomputation of R decomposition, Dilution Governance, 10-Block Audit, Within-(Sym x Year x TF), Multi-Horizon & Cluster BS
    # If fail_fast, recompute primary A2 only so tampered metrics OR tampered decision fail in seconds!
    if fail_fast:
        df_a2_all = oof_df[oof_df["cohort"] == "Cohort_W2_A2_SB1_MainTF"].reset_index(drop=True)
        df_a2 = df_a2_all[~df_a2_all["is_2024_already_viewed"]].reset_index(drop=True)
        from .parsimony_models_r2p import compute_arm_full_metrics, compute_paired_comparison
        a2_gov_keys = (
            "R_full", "R_pure_plus_tf", "SingleC_T624", "TwoStage_Offset_Rfull_T624",
        ) + PURE_GOVERNANCE_ARMS
        a2_arms_ff = {k: compute_arm_full_metrics(df_a2, f"prob_{k}") for k in a2_gov_keys}
        a2_vs_t_ff = {k: compute_paired_comparison(df_a2, f"prob_{k}", "prob_SingleC_T624", tag=f"Cohort_W2_A2_SB1_MainTF|{k}_vs_T624", draws=BOOT_DRAWS_R2P) for k in PURE_GOVERNANCE_ARMS}
        a2_vs_r_ff = {k: compute_paired_comparison(df_a2, f"prob_{k}", "prob_R_pure_plus_tf", tag=f"Cohort_W2_A2_SB1_MainTF|{k}_vs_Rpure", draws=BOOT_DRAWS_R2P) for k in PURE_GOVERNANCE_ARMS}
        for k in PURE_GOVERNANCE_ARMS:
            exp_t = dil_saved["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["vs_SingleC_T624"][k]
            if _diff_num(a2_vs_t_ff[k]["auc_wave_weighted"]["delta"], exp_t["auc_wave_weighted"]["delta"]) > TOL:
                all_fails.append("DILUTION_METRIC_RECOMPUTE_ERR")
                return {"module": "CLOUD_RECOMPUTE_VERIFY_R2P", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k2: len(v2) for k2, v2 in tiers.items()}}
        recomp_mb_ff = (oof_p.stat().st_size + purge_p.stat().st_size) / (1024 * 1024)
        dec_ff = evaluate_stop_r2p1_decision_tree(
            hard_gates={
                "freeze_integrity_pass": r_frz["status"] == "PASS",
                "ledger_integrity_pass": r_led["status"] == "PASS",
                "triple_purge_zero_violations": len(purge_fails) == 0,
                "recompute_evidence_le_20mb": recomp_mb_ff <= RECOMPUTE_EVIDENCE_MAX_MB,
                "zero_torch_zero_m3_runtime": ("torch" not in sys.modules),
            },
            calibration_doc=cal_saved,
            a2_arms=a2_arms_ff,
            a2_vs_t624=a2_vs_t_ff,
            a2_vs_rpure_tf=a2_vs_r_ff,
        )
        if dec_ff["recommended_verdict"] != dec_saved.get("recommended_verdict"):
            all_fails.append(f"DECISION_TREE_MISMATCH: recomputed={dec_ff['recommended_verdict']} vs saved={dec_saved.get('recommended_verdict')}")
            return {"module": "CLOUD_RECOMPUTE_VERIFY_R2P", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k2: len(v2) for k2, v2 in tiers.items()}}

    recomp = compute_all_metrics_from_oof_parquet(oof_df, draws=BOOT_DRAWS_R2P)
    max_r_err = 0.0
    max_dil_err = 0.0
    max_blk_err = 0.0
    max_wsyt_err = 0.0

    for coh in ALL_R2P_COHORTS:
        for k, exp_a in r_saved["cohorts"][coh]["arms"].items():
            got_a = recomp["r_decomp"][coh]["arms"][k]
            for mk in ("auc_wave_weighted", "top30_rate_wave_weighted"):
                max_r_err = max(max_r_err, _diff_num(got_a[mk], exp_a[mk]))
            max_wsyt_err = max(max_wsyt_err, _diff_num(got_a["within_sym_year_tf"]["within_sym_year_tf_top30_lift"], exp_a["within_sym_year_tf"]["within_sym_year_tf_top30_lift"]))
        for ck, exp_c in r_saved["cohorts"][coh]["paired_comparisons"].items():
            got_c = recomp["r_decomp"][coh]["paired_comparisons"][ck]
            for subk in ("delta", "conservative_ci_low", "conservative_ci_high"):
                max_r_err = max(max_r_err, _diff_num(got_c["auc_wave_weighted"][subk], exp_c["auc_wave_weighted"][subk]))

        for k, exp_a in dil_saved["cohorts"][coh]["arms"].items():
            got_a = recomp["dilution"][coh]["arms"][k]
            for mk in ("auc_wave_weighted", "top30_rate_wave_weighted", "top30_stall_l1l2_wave_weighted"):
                max_dil_err = max(max_dil_err, _diff_num(got_a[mk], exp_a[mk]))
            for hk in ("H8", "H16", "H32", "H48"):
                max_dil_err = max(max_dil_err, _diff_num(got_a["multi_horizon_net_advance"][hk]["top30_lift_atr"], exp_a["multi_horizon_net_advance"][hk]["top30_lift_atr"]))
        for comp_grp in ("vs_SingleC_T624", "vs_R_pure_plus_tf"):
            for k, exp_c in dil_saved["cohorts"][coh][comp_grp].items():
                got_c = recomp["dilution"][coh][comp_grp][k]
                for subk in ("delta", "conservative_ci_low", "conservative_ci_high"):
                    max_dil_err = max(max_dil_err, _diff_num(got_c["auc_wave_weighted"][subk], exp_c["auc_wave_weighted"][subk]))

        for bname, exp_c in blk_saved["cohorts"][coh]["delta_vs_R_pure_plus_tf"].items():
            got_c = recomp["blocks"][coh]["delta_vs_R_pure_plus_tf"][bname]
            for subk in ("delta", "conservative_ci_low", "conservative_ci_high"):
                max_blk_err = max(max_blk_err, _diff_num(got_c["auc_wave_weighted"][subk], exp_c["auc_wave_weighted"][subk]))

    if max(max_r_err, max_dil_err, max_blk_err, max_wsyt_err) > TOL:
        all_fails.append(f"METRIC_RECOMPUTE_ERR: r={max_r_err}, dil={max_dil_err}, blk={max_blk_err}, wsyt={max_wsyt_err}")
        tiers["FAIL"].append("r_decomp_dilution_blocks_multihorizon_and_cluster_bs")
    else:
        tiers["RECOMPUTED_PASS"].append("r_decomp_dilution_blocks_multihorizon_and_cluster_bs")

    # 4. End-to-End Decision Tree Verification from In-Memory Recomputed Metrics
    recomp_mb = (oof_p.stat().st_size + purge_p.stat().st_size) / (1024 * 1024)
    inmem_hard = {
        "freeze_integrity_pass": r_frz["status"] == "PASS",
        "ledger_integrity_pass": r_led["status"] == "PASS",
        "triple_purge_zero_violations": len(purge_fails) == 0,
        "recompute_evidence_le_20mb": recomp_mb <= RECOMPUTE_EVIDENCE_MAX_MB,
        "zero_torch_zero_m3_runtime": ("torch" not in sys.modules),
    }
    dec_recomp = evaluate_stop_r2p1_decision_tree(
        hard_gates=inmem_hard,
        calibration_doc=cal_saved,
        a2_arms=recomp["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"],
        a2_vs_t624=recomp["dilution"]["Cohort_W2_A2_SB1_MainTF"]["vs_SingleC_T624"],
        a2_vs_rpure_tf=recomp["dilution"]["Cohort_W2_A2_SB1_MainTF"]["vs_R_pure_plus_tf"],
    )
    dec_ok = (
        dec_recomp["recommended_verdict"] == dec_saved.get("recommended_verdict")
        and all(
            dec_recomp["candidate_gate_evaluations_on_A2"][a]["all_promotion_gates_pass"]
            == dec_saved["candidate_gate_evaluations_on_A2"][a]["all_promotion_gates_pass"]
            for a in PURE_GOVERNANCE_ARMS
        )
    )
    if not dec_ok:
        all_fails.append(f"DECISION_TREE_MISMATCH: recomputed={dec_recomp['recommended_verdict']} vs saved={dec_saved.get('recommended_verdict')}")
        tiers["FAIL"].append("stop_r2p1_decision_tree_end_to_end")
    else:
        tiers["RECOMPUTED_PASS"].append("stop_r2p1_decision_tree_end_to_end")

    tiers["ARTIFACT_ONLY"].append("Control_N3_v2_200perm_refit_json (requires local feature matrices)")
    tiers["LOCAL_REQUIRED"].append("local_wo_inc01_pure_causal_feature_cache (R/S/W/T/K_phys & w2b_v2_strict_outcomes.parquet)")

    counts = {k: len(v) for k, v in tiers.items()}
    return {
        "module": "CLOUD_RECOMPUTE_VERIFY_R2P",
        "overall_status": "PASS" if (len(all_fails) == 0 and counts["FAIL"] == 0) else "FAIL",
        "repo_root": str(repo_root),
        "clean_export_mode": bool(clean_export_mode),
        "torch_imported": "torch" in sys.modules,
        "tier_counts": counts,
        "tiers": tiers,
        "fail_items": all_fails,
        "recompute_errors": {
            "max_r_decomp_err": max_r_err,
            "max_dilution_and_multihorizon_err": max_dil_err,
            "max_10block_audit_err": max_blk_err,
            "max_within_sym_year_tf_err": max_wsyt_err,
        },
        "triple_purge_proof_rows": int(len(purge_df)),
        "oof_rows_verified": int(len(oof_df)),
        "recompute_evidence_mb": round(recomp_mb, 3),
        "dual_ledger_integrity": r_led,
        "freeze_integrity_crypto": {
            "status": r_frz["status"],
            "r3_git_tracked_regular": f"{r_frz['r3_git_tracked_verified']}/{r_frz.get('r3_git_tracked_regular_verifiable_in_clean_export', r_frz['r3_git_tracked_total'])}",
            "r3_git_tracked_symlinks_to_local": r_frz.get("r3_git_tracked_symlinks_to_local_required_count", 0),
            "r3_local_unpresent_in_clean_export": r_frz.get("r3_gitignored_local_required_unpresent_in_clean_export", 0),
            "readonly_tracked_incl_wo_inc01": f"{r_frz['readonly_tracked_files_verified']}/{r_frz['readonly_tracked_files_total']}",
            "r3_non_pyc_extra_files": r_frz.get("r3_non_pyc_extra_files", []),
        },
        "decision_wo_r2p_verified": dec_saved.get("recommended_verdict") if dec_ok else "MISMATCH",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean git-archive arithmetic verifier for WO-R2-PARSIMONY-01")
    parser.add_argument("--repo-root", type=Path, default=ROOT)
    args = parser.parse_args()
    out = verify_all_r2p(args.repo_root)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if out["overall_status"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
