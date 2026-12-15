"""Zero-Local-Dependency Clean Git-Export Arithmetic Recomputer & Anti-Tamper Verifier for WO-INC-01.

Runs cleanly inside `mktemp -d` + `git archive HEAD | tar -x` with ZERO .gitignored local assets.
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

from .protocol_inc01 import (
    ALL_COHORTS,
    BOOT_DRAWS_INC01,
    PRIMARY_COHORTS,
    PROTOCOL_ID,
    ROOT,
    SEEDS_M3,
    audit_freeze_integrity_inc01,
    enforce_cpu_only_inc01,
    sha256_file,
    verify_dual_ledger_integrity_inc01,
)
from .readout_and_controls import apply_holm_across_cohorts
from .run_inc01_evaluation import (
    compute_cohort_metrics_from_oof_df,
    compute_event_selection_diff_from_oof_df,
    compute_robustness_from_oof_df,
    evaluate_inc01_decision_tree,
)
from .wave_and_leak_guard import assert_triple_purge_invariants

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


def verify_all_inc01(repo_root: Path = ROOT, *, clean_export_mode: bool | None = None, fail_fast: bool = False) -> dict[str, Any]:
    enforce_cpu_only_inc01(2)
    repo_root = Path(repo_root).resolve()
    if clean_export_mode is None:
        clean_export_mode = not (repo_root / "runs" / "kaggle_foundation_r3" / "PROTOCOL.json").exists()

    out_dir = repo_root / "runs" / PROTOCOL_ID
    handoff_dir = repo_root / "handoff" / PROTOCOL_ID
    recomp_dir = out_dir / "recompute_evidence_inc01"

    all_fails: list[str] = []
    tiers: dict[str, list[str]] = {"RECOMPUTED_PASS": [], "ARTIFACT_ONLY": [], "LOCAL_REQUIRED": [], "FAIL": []}

    # Load required formal JSONs & proof parquets
    oof_p = recomp_dir / "inc01_oof_event_decisions.parquet"
    purge_p = recomp_dir / "inc01_fold_purge_and_wave_proof.parquet"
    if not oof_p.exists() or not purge_p.exists():
        return {"module": "CLOUD_RECOMPUTE_VERIFY_INC01", "overall_status": "FAIL", "fail_items": ["MISSING_PROOF_PARQUET"]}

    nested_saved = json.loads((out_dir / "INC01_NESTED_AND_STANDALONE_RESULTS.json").read_text(encoding="utf-8"))
    cal_saved = json.loads((out_dir / "INC01_CALIBRATION_CONTROLS.json").read_text(encoding="utf-8"))
    rob_saved = json.loads((out_dir / "INC01_ROBUSTNESS_WAVE_SYMBOL_YEAR.json").read_text(encoding="utf-8"))
    diff_saved = json.loads((out_dir / "INC01_EVENT_SELECTION_DIFF.json").read_text(encoding="utf-8"))
    dec_saved = json.loads((out_dir / "DECISION_WO_INC01.json").read_text(encoding="utf-8"))
    asset_saved = json.loads((out_dir / "INC01_ASSET_AND_COHORT_AUDIT.json").read_text(encoding="utf-8"))

    # Fast Cryptographic Checks FIRST (Dual Ledger + Freeze Integrity -> catches 1-byte tamper in <0.2s!)
    frz_p = handoff_dir / "FREEZE_INC01.json"
    proto_p = handoff_dir / "PROTOCOL_INC01.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))
    act_proto_sha = sha256_file(proto_p)
    if act_proto_sha != frz["protocol_inc01_sha256"]:
        all_fails.append("PROTOCOL_INC01_SHA256_MISMATCH")
    r_led = verify_dual_ledger_integrity_inc01(repo_root, expected_protocol_sha256=act_proto_sha)
    if r_led["status"] != "PASS":
        all_fails.append("DUAL_LEDGER_INTEGRITY_FAIL")
        tiers["FAIL"].append("dual_ledger_integrity_and_baseline_prefix_305_lines")
    else:
        tiers["RECOMPUTED_PASS"].append("dual_ledger_integrity_and_baseline_prefix_305_lines")

    r_frz = audit_freeze_integrity_inc01(repo_root, freeze_inc01_path=frz_p, clean_export_mode=clean_export_mode)
    if r_frz["status"] != "PASS":
        all_fails.append("FREEZE_INTEGRITY_CRYPTO_FAIL")
        tiers["FAIL"].append("freeze_integrity_r3_and_all_readonly_dirs_incl_b15r2")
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
        return {"module": "CLOUD_RECOMPUTE_VERIFY_INC01", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k: len(v) for k, v in tiers.items()}}

    oof_df = pd.read_parquet(oof_p)
    purge_df = pd.read_parquet(purge_p)

    # 1. Anti-deletion / anti-duplication & Triple Purge invariant verification
    purge_fails: list[str] = []
    exp_oof_rows = int(nested_saved["recompute_evidence_files"]["inc01_oof_event_decisions"]["rows"])
    exp_purge_rows = int(nested_saved["recompute_evidence_files"]["inc01_fold_purge_and_wave_proof"]["rows"])
    if len(oof_df) != exp_oof_rows:
        purge_fails.append(f"OOF_ROW_COUNT_MISMATCH:{len(oof_df)}!={exp_oof_rows}")
    if len(purge_df) != exp_purge_rows:
        purge_fails.append(f"PURGE_ROW_COUNT_MISMATCH:{len(purge_df)}!={exp_purge_rows}")
    if oof_df.duplicated(subset=["cohort", "fold", "event_uid_hash"]).any():
        purge_fails.append("OOF_DUPLICATE_EVENT_UID")
    purge_fails.extend(assert_triple_purge_invariants(purge_df))

    # Val rows in purge_df MUST match oof_df 1-to-1 on (cohort, fold, event_uid_hash, natural_wave_id_hash, y_primary)!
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
            return {"module": "CLOUD_RECOMPUTE_VERIFY_INC01", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k: len(v) for k, v in tiers.items()}}
    else:
        tiers["RECOMPUTED_PASS"].append("triple_purge_and_oof_row_integrity")

    # 2. Recompute 3-seed averaging, ALL Nested & Standalone AUCs, Top-30% rates, Conservative BS CIs, Holm, & Control-N1
    metric_fails: list[str] = []
    max_seed_avg_err = 0.0
    max_nested_err = 0.0
    max_holm_err = 0.0
    max_n1_err = 0.0
    recomp_lr_primary: dict[str, Any] = {}
    recomp_lr_boots_auc: dict[str, Any] = {}
    recomp_lr_boots_top: dict[str, Any] = {}

    for coh in ALL_COHORTS:
        # In fail_fast negative-test mode, after completing the 3 primary cohorts, check metric & decision errors BEFORE spending ~8 min on appendix A1!
        if fail_fast and coh not in PRIMARY_COHORTS:
            if max_seed_avg_err > TOL or max_nested_err > TOL or max_n1_err > TOL:
                all_fails.append(f"NESTED_OR_HOLM_RECOMPUTE_ERR: seed={max_seed_avg_err}, nested={max_nested_err}, n1={max_n1_err}")
                return {"module": "CLOUD_RECOMPUTE_VERIFY_INC01", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k: len(v) for k, v in tiers.items()}}
            recomp_holm_lr_ff = {
                "TM_minus_T_auc": apply_holm_across_cohorts(recomp_lr_boots_auc),
                "TM_minus_T_top30": apply_holm_across_cohorts(recomp_lr_boots_top),
            }
            recomp_rob_ff = {
                c_p: compute_robustness_from_oof_df(oof_df[(oof_df["cohort"] == c_p) & (~oof_df["is_2024_already_viewed"])].reset_index(drop=True), cohort=c_p)
                for c_p in PRIMARY_COHORTS
            }
            dec_ff = evaluate_inc01_decision_tree(
                hard_gates={
                    "freeze_integrity_pass": r_frz["status"] == "PASS",
                    "ledger_integrity_pass": r_led["status"] == "PASS",
                    "w2b_v2_parity_100pct": all(v["exact_parity_pass"] for v in asset_saved["w2b_v2_exact_parity_vs_work_order_a"].values()),
                    "w2_m3_200sample_cpu_parity_lt_1e5": bool(asset_saved["w2_m3_pretrained_200sample_cpu_parity"]["all_lt_1e5"]),
                    "triple_purge_zero_violations": len(purge_fails) == 0,
                    "recompute_evidence_le_25mb": ((oof_p.stat().st_size + purge_p.stat().st_size) / (1024 * 1024)) <= 25.0,
                },
                calibration_controls=cal_saved,
                nested_primary_lr=recomp_lr_primary,
                holm_primary_lr=recomp_holm_lr_ff,
                robustness_primary=recomp_rob_ff,
            )
            if dec_ff["recommended_verdict"] != dec_saved.get("recommended_verdict"):
                all_fails.append(f"DECISION_TREE_MISMATCH: recomputed={dec_ff['recommended_verdict']} vs saved={dec_saved.get('recommended_verdict')}")
                return {"module": "CLOUD_RECOMPUTE_VERIFY_INC01", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k: len(v) for k, v in tiers.items()}}

        is_d1 = coh == "Cohort_D1_MA10_20"
        df_c_all = oof_df[oof_df["cohort"] == coh]
        df_c = df_c_all[~df_c_all["is_2024_already_viewed"]].reset_index(drop=True)

        # Verify 3-seed arithmetic mean for T+I and T+M (exact float32 storage parity)
        for pref in ("TI", "TM"):
            s_mean = np.mean([df_c[f"prob_LR_{pref}_s{sd}"].to_numpy(dtype=np.float64) for sd in SEEDS_M3], axis=0).astype(np.float32)
            max_seed_avg_err = max(max_seed_avg_err, float(np.max(np.abs(s_mean.astype(np.float64) - df_c[f"prob_LR_{pref}"].to_numpy(dtype=np.float64)))))

        lr_cols = {
            "R": "prob_LR_R", "S": "prob_LR_S", "W": "prob_LR_W", "T": "prob_LR_T",
            "T+I": "prob_LR_TI", "T+M": "prob_LR_TM", "T+P_paraphrase": "prob_LR_TP",
            "R_only": "prob_LR_R_only", "S_only": "prob_LR_S_only", "W_only": "prob_LR_W_only",
            "T_only": "prob_LR_T_only", "I_only": "prob_LR_I_only", "M_only": "prob_LR_M_only",
            "P_only": "prob_LR_P_only",
            **({"R+B0": "prob_LR_R_B0", "B0_only": "prob_LR_B0_only"} if is_d1 else {}),
        }
        gb_cols = {
            "R": "prob_GBDT_R", "S": "prob_GBDT_S", "W": "prob_GBDT_W", "T": "prob_GBDT_T",
            "T+I": "prob_GBDT_TI", "T+M": "prob_GBDT_TM", "T+P_paraphrase": "prob_GBDT_TP",
            "R_only": "prob_GBDT_R_only", "S_only": "prob_GBDT_S_only", "W_only": "prob_GBDT_W_only",
            "T_only": "prob_GBDT_T_only", "I_only": "prob_GBDT_I_only", "M_only": "prob_GBDT_M_only",
            "P_only": "prob_GBDT_P_only",
            **({"R+B0": "prob_GBDT_R_B0", "B0_only": "prob_GBDT_B0_only"} if is_d1 else {}),
        }

        for rname, cols_map in (("BlockRidgeLR", lr_cols), ("RegHistGBDT", gb_cols)):
            got, braw = compute_cohort_metrics_from_oof_df(df_c, cohort=coh, readout=rname, arm_cols=cols_map, draws=BOOT_DRAWS_INC01)
            exp = nested_saved[rname][coh]
            for arm_k, a_exp in exp["arms"].items():
                a_got = got["arms"][arm_k]
                for mkey in ("auc_wave_weighted", "auc_event_weighted", "top30_rate_wave_weighted", "top30_rate_event_weighted"):
                    max_nested_err = max(max_nested_err, _diff_num(a_got[mkey], a_exp[mkey]))
                if not is_d1:
                    max_nested_err = max(max_nested_err, _diff_num(a_got["top30_stall_l1l2_wave_weighted"], a_exp["top30_stall_l1l2_wave_weighted"]))
            for ck, c_exp in exp["comparisons"].items():
                c_got = got["comparisons"][ck]
                for mkey in ("auc_wave_weighted", "auc_event_weighted", "top30_primary_rate_wave_weighted"):
                    for subk in ("delta", "conservative_ci_low", "conservative_ci_high", "conservative_p_one_sided"):
                        max_nested_err = max(max_nested_err, _diff_num(c_got[mkey][subk], c_exp[mkey][subk]))
                if not is_d1 and "top30_stall_l1l2_wave_weighted" in c_exp:
                    for subk in ("delta", "conservative_ci_low", "conservative_ci_high"):
                        max_nested_err = max(max_nested_err, _diff_num(c_got["top30_stall_l1l2_wave_weighted"][subk], c_exp["top30_stall_l1l2_wave_weighted"][subk]))
            if rname == "BlockRidgeLR" and coh in PRIMARY_COHORTS:
                recomp_lr_primary[coh] = got
                recomp_lr_boots_auc[coh] = braw["TM_minus_T_auc"]
                recomp_lr_boots_top[coh] = braw["TM_minus_T_top30"]

        # Verify Control-N1 numbers vs INC01_CALIBRATION_CONTROLS.json
        exp_n1 = cal_saved["Control_N1_paraphrase"][coh]
        got_lr_n1 = nested_saved["BlockRidgeLR"][coh]
        max_n1_err = max(
            max_n1_err,
            _diff_num(exp_n1["P_only_LR_wave_auc"], got_lr_n1["arms"]["P_only"]["auc_wave_weighted"]),
            _diff_num(exp_n1["LR_TP_minus_T_delta_auc"], got_lr_n1["comparisons"]["TP_minus_T"]["auc_wave_weighted"]["delta"]),
        )
        if fail_fast and (max_seed_avg_err > TOL or max_nested_err > TOL or max_n1_err > TOL):
            all_fails.append(f"NESTED_OR_HOLM_RECOMPUTE_ERR: seed={max_seed_avg_err}, nested={max_nested_err}, n1={max_n1_err}")
            return {"module": "CLOUD_RECOMPUTE_VERIFY_INC01", "overall_status": "FAIL", "fail_items": all_fails, "tier_counts": {k: len(v) for k, v in tiers.items()}}

    # Recompute Holm-Bonferroni across the 3 primary cohorts
    recomp_holm_auc = apply_holm_across_cohorts(recomp_lr_boots_auc)
    recomp_holm_top = apply_holm_across_cohorts(recomp_lr_boots_top)
    recomp_holm_lr = {"TM_minus_T_auc": recomp_holm_auc, "TM_minus_T_top30": recomp_holm_top}
    for hkey, hgot_map in (("TM_minus_T_auc", recomp_holm_auc), ("TM_minus_T_top30", recomp_holm_top)):
        for coh in PRIMARY_COHORTS:
            for fld in ("p_raw_conservative", "p_holm_conservative", "holm_conservative_ci_low", "holm_conservative_ci_high"):
                max_holm_err = max(max_holm_err, _diff_num(hgot_map[coh][fld], nested_saved["holm_primary_3cohorts_LR"][hkey][coh][fld]))

    if max_seed_avg_err > TOL or max_nested_err > TOL or max_holm_err > TOL or max_n1_err > TOL:
        metric_fails.append(
            f"NESTED_OR_HOLM_RECOMPUTE_ERR: seed={max_seed_avg_err}, nested={max_nested_err}, holm={max_holm_err}, n1={max_n1_err}"
        )
        all_fails.extend(metric_fails)
        tiers["FAIL"].append("nested_standalone_cluster_bs_holm_and_control_n1")
    else:
        tiers["RECOMPUTED_PASS"].append("nested_standalone_cluster_bs_holm_and_control_n1")

    # 3. Recompute Robustness & 1-for-1 Event Selection Diff + Non-MA Candlestick Physics
    rob_diff_fails: list[str] = []
    max_rob_err = 0.0
    max_diff_err = 0.0
    recomp_rob_primary: dict[str, Any] = {}
    for coh in ALL_COHORTS:
        df_c_all = oof_df[oof_df["cohort"] == coh]
        df_c = df_c_all[~df_c_all["is_2024_already_viewed"]].reset_index(drop=True)

        g_rob = compute_robustness_from_oof_df(df_c, cohort=coh)
        e_rob = rob_saved["cohorts"][coh]
        max_rob_err = max(
            max_rob_err,
            _diff_num(g_rob["within_symbol_year_stratified_top30"]["delta_TM_minus_T"], e_rob["within_symbol_year_stratified_top30"]["delta_TM_minus_T"]),
            _diff_num(g_rob["effective_symbol_diversity_top30"]["ratio_TM_over_T"], e_rob["effective_symbol_diversity_top30"]["ratio_TM_over_T"]),
            _diff_num(g_rob["leave_top1_symbol_out"]["remaining_delta_auc_TM_minus_T"], e_rob["leave_top1_symbol_out"]["remaining_delta_auc_TM_minus_T"]),
        )
        if g_rob["robustness_gate_pass"] != e_rob["robustness_gate_pass"]:
            rob_diff_fails.append(f"ROBUSTNESS_BOOL_MISMATCH:{coh}")
        if coh in PRIMARY_COHORTS:
            recomp_rob_primary[coh] = g_rob

        e_diff = diff_saved["cohorts"][coh]
        g_diff = compute_event_selection_diff_from_oof_df(df_c, cohort=coh, m_orth_r2_mean=float(e_diff["m_orth_ridge_r2_explained_by_T_mean"]))
        if g_diff["n_swap_pairs_equal_verified"] != e_diff["n_swap_pairs_equal_verified"]:
            rob_diff_fails.append(f"SWAP_COUNT_MISMATCH:{coh}")
        max_diff_err = max(
            max_diff_err,
            _diff_num(g_diff["swap_net_hit_or_high_adv_delta_wave_weighted"], e_diff["swap_net_hit_or_high_adv_delta_wave_weighted"]),
        )
        for pcol, p_exp in e_diff["non_ma_candlestick_physics_accounting"].items():
            p_got = g_diff["non_ma_candlestick_physics_accounting"][pcol]
            max_diff_err = max(
                max_diff_err,
                _diff_num(p_got["cohen_d_upgrade_minus_veto"], p_exp["cohen_d_upgrade_minus_veto"]),
                _diff_num(p_got["spearman_with_delta_prob"], p_exp["spearman_with_delta_prob"]),
            )

    if max_rob_err > TOL or max_diff_err > TOL or rob_diff_fails:
        rob_diff_fails.append(f"ROB_OR_DIFF_ERR: rob={max_rob_err}, diff={max_diff_err}")
        all_fails.extend(rob_diff_fails)
        tiers["FAIL"].append("robustness_and_1for1_swap_physics_accounting")
    else:
        tiers["RECOMPUTED_PASS"].append("robustness_and_1for1_swap_physics_accounting")

    # 6. End-to-End Decision Tree Recomputation from In-Memory Recomputed Metrics
    recomp_bytes_mb = (oof_p.stat().st_size + purge_p.stat().st_size) / (1024 * 1024)
    inmem_hard = {
        "freeze_integrity_pass": r_frz["status"] == "PASS",
        "ledger_integrity_pass": r_led["status"] == "PASS",
        "w2b_v2_parity_100pct": all(v["exact_parity_pass"] for v in asset_saved["w2b_v2_exact_parity_vs_work_order_a"].values()),
        "w2_m3_200sample_cpu_parity_lt_1e5": bool(asset_saved["w2_m3_pretrained_200sample_cpu_parity"]["all_lt_1e5"]),
        "triple_purge_zero_violations": len(purge_fails) == 0,
        "recompute_evidence_le_25mb": recomp_bytes_mb <= 25.0,
    }
    dec_recomp = evaluate_inc01_decision_tree(
        hard_gates=inmem_hard,
        calibration_controls=cal_saved,
        nested_primary_lr=recomp_lr_primary,
        holm_primary_lr=recomp_holm_lr,
        robustness_primary=recomp_rob_primary,
    )
    dec_ok = (
        dec_recomp["recommended_verdict"] == dec_saved.get("recommended_verdict")
        and all(
            dec_recomp["per_primary_cohort_gates"][c]["all_3_gates_pass"] == dec_saved["per_primary_cohort_gates"][c]["all_3_gates_pass"]
            and dec_recomp["per_primary_cohort_gates"][c]["gate1_main_incremental_pass"] == dec_saved["per_primary_cohort_gates"][c]["gate1_main_incremental_pass"]
            and dec_recomp["per_primary_cohort_gates"][c]["gate2_pretrain_attribution_pass"] == dec_saved["per_primary_cohort_gates"][c]["gate2_pretrain_attribution_pass"]
            and dec_recomp["per_primary_cohort_gates"][c]["gate3_robustness_pass"] == dec_saved["per_primary_cohort_gates"][c]["gate3_robustness_pass"]
            for c in PRIMARY_COHORTS
        )
    )
    if not dec_ok:
        all_fails.append(f"DECISION_TREE_MISMATCH: recomputed={dec_recomp['recommended_verdict']} vs saved={dec_saved.get('recommended_verdict')}")
        tiers["FAIL"].append("stop_inc01_decision_tree_end_to_end")
    else:
        tiers["RECOMPUTED_PASS"].append("stop_inc01_decision_tree_end_to_end")

    # 7. Honest classification of artifact-only & local-required items
    tiers["ARTIFACT_ONLY"].extend([
        "Control_N3_200perm_refit_json (requires local feature matrices)",
        "INC01_ASSET_AND_COHORT_AUDIT_json (W2-B v2 100% parity & 200-sample M3 CPU parity require local archive/weights)",
        "M_orth_ridge_R2_explained_by_T_json (requires local raw T & M matrices)",
    ])
    tiers["LOCAL_REQUIRED"].extend([
        "raw_market_data_and_batch0_packages (re-extraction of R/S/W/T/K_phys & w2b_v2_strict_outcomes.parquet)",
        "batch1_m3_init_and_pretrained_pt_weights (CPU encoding of I and 200-sample M parity check)",
    ])

    summary_counts = {k: len(v) for k, v in tiers.items()}
    overall_ok = len(all_fails) == 0 and summary_counts["FAIL"] == 0
    return {
        "module": "CLOUD_RECOMPUTE_VERIFY_INC01",
        "overall_status": "PASS" if overall_ok else "FAIL",
        "repo_root": str(repo_root),
        "clean_export_mode": bool(clean_export_mode),
        "tier_counts": summary_counts,
        "tiers": tiers,
        "fail_items": all_fails,
        "recompute_errors": {
            "max_3seed_avg_err": max_seed_avg_err,
            "max_nested_and_bs_err": max_nested_err,
            "max_holm_err": max_holm_err,
            "max_control_n1_err": max_n1_err,
            "max_robustness_err": max_rob_err,
            "max_swap_diff_and_physics_err": max_diff_err,
        },
        "triple_purge_proof_rows": int(len(purge_df)),
        "oof_rows_verified": int(len(oof_df)),
        "recompute_evidence_mb": round(recomp_bytes_mb, 3),
        "dual_ledger_integrity": r_led,
        "freeze_integrity_crypto": {
            "status": r_frz["status"],
            "r3_git_tracked_regular": f"{r_frz['r3_git_tracked_verified']}/{r_frz.get('r3_git_tracked_regular_verifiable_in_clean_export', r_frz['r3_git_tracked_total'])}",
            "r3_git_tracked_symlinks_to_local": r_frz.get("r3_git_tracked_symlinks_to_local_required_count", 0),
            "r3_local_unpresent_in_clean_export": r_frz.get("r3_gitignored_local_required_unpresent_in_clean_export", 0),
            "readonly_tracked_incl_b15r2": f"{r_frz['readonly_tracked_files_verified']}/{r_frz['readonly_tracked_files_total']}",
            "r3_non_pyc_extra_files": r_frz.get("r3_non_pyc_extra_files", []),
        },
        "decision_wo_inc01_verified": dec_saved.get("recommended_verdict") if dec_ok else "MISMATCH",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean git-archive arithmetic verifier for WO-INC-01")
    parser.add_argument("--repo-root", type=Path, default=ROOT, help="Path to repo root or clean git-archive directory")
    args = parser.parse_args()
    out = verify_all_inc01(args.repo_root)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if out["overall_status"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
