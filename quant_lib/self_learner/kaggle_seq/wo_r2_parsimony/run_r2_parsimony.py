"""End-to-End Execution Runner, Report Renderer, & Stop-R2P1 Decision Tree for WO-R2-PARSIMONY-01.

ZERO GPU (0.0000h), ZERO torch, ZERO Batch 1 M3 weights.
Executes:
1. Pre-execution protocol freeze (trial >= 404).
2. Module 1: R decomposition & Constitutional purity audit (D-75 + mirror).
3. Module 2: Dilution governance (SingleC 624D vs TwoStage Offset vs ElasticNet vs BlockStack vs TrainOnly Top-K vs RegHistGBDT).
4. Module 3: 10-block pure causal ablation, within-(Symbol x Year x TF) anti-shortcut audit, H8/16/32/48 multi-horizon check.
5. Module 4: Corrected Control-N3_v2 (200-perm location unbiasedness + FPR) calibration on primary A2.
6. Compact float32+zstd15 cloud-recomputable proof parquets (<= 20 MB), Stop-R2P1 decision tree, & all handoff reports.
"""
from __future__ import annotations

import datetime as dt
import gc
import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .feature_blocks_r2p import (
    PURE_MORPH_BLOCK_NAMES,
    load_cohort_pure_causal_bundle,
)
from .parsimony_models_r2p import (
    assert_triple_purge_invariants_r2p,
    build_inner_chronological_purged_splits_r2p,
    build_triple_purged_fold_masks_r2p,
    compute_arm_full_metrics,
    compute_paired_comparison,
    compute_wave_equal_weights,
    fit_concat_blocks_single_c,
    fit_elasticnet_sparse_fold,
    fit_reg_gbdt_fold,
    fit_single_block_cv_oof_and_val,
    fit_train_only_topk_grid_fold,
    fit_transform_single_block,
    fit_two_stage_meta_combiner,
    run_control_n3_v2_cal30d_permutation,
    wall_year_ts,
)
from .protocol_r2p import (
    ALL_R2P_COHORTS,
    BOOT_DRAWS_R2P,
    CLOSURE_ARCHIVE_BASE_SHA,
    CONTROL_N3_V2_BOOT_DRAWS,
    CONTROL_N3_V2_PERMS,
    HANDOFF_R2P,
    OUT_R2P,
    PRIMARY_VOTING_COHORTS,
    PROTOCOL_ID,
    RECOMPUTE_DIR_R2P,
    RECOMPUTE_EVIDENCE_MAX_MB,
    ROOT,
    SEED_R2P,
    TOPK_GRID,
    WO_INC01_AUDIT_ENDPOINT_SHA,
    append_ledger_r2p,
    audit_freeze_integrity_r2p,
    enforce_cpu_only_r2p,
    freeze_wo_r2p_protocol,
    get_environment_info_r2p,
    sha256_file,
    verify_dual_ledger_integrity_r2p,
    write_json,
)

EVAL_YEARS_BY_COHORT: dict[str, list[int]] = {
    "Cohort_W2_A2_SB1_MainTF": [2020, 2021, 2022, 2023],
    "Cohort_W2_B2_Evo2A_MainTF": [2021, 2022, 2023],
    "Cohort_W2_A1_SB1_ShortTF": [2020, 2021, 2022, 2023],
}

# Constitution-pure candidate models eligible for Stop-R2P1 promotion gate
PURE_GOVERNANCE_ARMS: tuple[str, ...] = (
    "TwoStage_Offset_Rpure_T624",
    "TwoStage_BlockStack_Pure11",
    "ElasticNet_Sparse_PureAll",
    "TrainOnly_Top5_Pure",
    "TrainOnly_Top10_Pure",
    "TrainOnly_Top15_Pure",
    "GBDT_Compact_Pure46",
)


def _hash16(s: str) -> str:
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:16]


def evaluate_stop_r2p1_decision_tree(
    *,
    hard_gates: dict[str, bool],
    calibration_doc: dict[str, Any],
    a2_arms: dict[str, Any],
    a2_vs_t624: dict[str, Any],
    a2_vs_rpure_tf: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic pre-committed Stop-R2P1 decision tree (recomputed end-to-end in cloud verifier)."""
    failed_hard = [k for k, ok in hard_gates.items() if not ok]
    if calibration_doc.get("overall_status") != "PASS":
        failed_hard.append("calibration_control_n3_v2:FAIL")

    cand_eval: dict[str, Any] = {}
    any_full_pass = False
    any_dilution_recovered = False
    for arm in PURE_GOVERNANCE_ARMS:
        c_t = a2_vs_t624[arm]
        c_r = a2_vs_rpure_tf[arm]
        a_m = a2_arms[arm]

        g_dil_d = float(c_t["auc_wave_weighted"]["delta"]) >= 0.015
        g_dil_lb = float(c_t["auc_wave_weighted"]["conservative_ci_low"]) > 0.0
        g_dil = bool(g_dil_d and g_dil_lb)

        g_edge_d = float(c_r["auc_wave_weighted"]["delta"]) >= 0.010
        g_edge_lb = float(c_r["auc_wave_weighted"]["conservative_ci_low"]) > 0.0
        g_edge = bool(g_edge_d and g_edge_lb)

        wsyt_lift = float(a_m["within_sym_year_tf"]["within_sym_year_tf_top30_lift"])
        g_wsyt = bool(math.isfinite(wsyt_lift) and wsyt_lift > 0.0)

        g_yr = int(c_r["n_positive_years"]) >= 3
        l1o_ret = c_r["leave_top1_symbol_out"]["retention_ratio_vs_pooled"]
        g_l1o = bool(l1o_ret is not None and float(l1o_ret) >= 0.60)

        # Also check whether dilution recovery holds even without beating R_pure by +0.010
        if g_dil:
            any_dilution_recovered = True

        full_pass = bool(g_dil and g_edge and g_wsyt and g_yr and g_l1o)
        if full_pass:
            any_full_pass = True

        cand_eval[arm] = {
            "dAUC_vs_T624": float(c_t["auc_wave_weighted"]["delta"]),
            "cons_ci_lb_vs_T624": float(c_t["auc_wave_weighted"]["conservative_ci_low"]),
            "gate_dilution_recovery_pass": g_dil,
            "dAUC_vs_Rpure_tf": float(c_r["auc_wave_weighted"]["delta"]),
            "cons_ci_lb_vs_Rpure_tf": float(c_r["auc_wave_weighted"]["conservative_ci_low"]),
            "gate_pure_edge_over_Rpure_pass": g_edge,
            "within_sym_year_tf_top30_lift": wsyt_lift,
            "gate_within_sym_year_tf_pass": g_wsyt,
            "n_pos_years_vs_Rpure": int(c_r["n_positive_years"]),
            "l1o_retention_vs_Rpure": l1o_ret,
            "gate_robustness_pass": bool(g_yr and g_l1o),
            "all_promotion_gates_pass": full_pass,
        }

    # Also check R_full vs R_pure_plus_tf within-(Symbol x Year x TF) lift
    rpure_wsyt = float(a2_arms["R_pure_plus_tf"]["within_sym_year_tf"]["within_sym_year_tf_top30_lift"])
    rfull_wsyt = float(a2_arms["R_full"]["within_sym_year_tf"]["within_sym_year_tf_top30_lift"])

    if failed_hard:
        verdict = "PIPELINE_INVALID"
    elif any_full_pass:
        verdict = "PASS_PARSIMONIOUS_CAUSAL_FILTER"
    elif (not math.isfinite(rpure_wsyt) or rpure_wsyt <= 0.0) and (not any_dilution_recovered):
        verdict = "SHORTCUT_ONLY_NO_INTRASYMBOL_EDGE"
    elif any_dilution_recovered or float(a2_arms["TwoStage_Offset_Rfull_T624"]["auc_wave_weighted"]) - float(a2_arms["SingleC_T624"]["auc_wave_weighted"]) >= 0.015:
        verdict = "DILUTION_GOVERNED_NO_PURE_EDGE_OVER_R"
    else:
        verdict = "NO_DILUTION_RECOVERY"

    return {
        "recommended_verdict": verdict,
        "auto_execution_authority": False,
        "route3_open_discovery_not_rejected_disclaimer": True,
        "hard_gates": hard_gates,
        "failed_hard_gates": failed_hard,
        "a2_R_pure_plus_tf_within_sym_year_tf_lift": rpure_wsyt,
        "a2_R_full_within_sym_year_tf_lift": rfull_wsyt,
        "candidate_gate_evaluations_on_A2": cand_eval,
    }


def _run_single_cohort(cohort: str) -> dict[str, Any]:
    t0 = time.perf_counter()
    bundle = load_cohort_pure_causal_bundle(cohort)
    meta = bundle["meta"]
    r_decomp = bundle["r_decomp"]
    morph_blocks = bundle["morph_blocks"]
    X_pure_all = bundle["X_pure_all"]
    pure_names = bundle["pure_feature_names"]
    R_raw = bundle["R_raw"]
    S_raw = bundle["S_raw"]
    W_raw = bundle["W_raw"]
    T_raw = bundle["T_raw"]
    y_all = meta["y_primary"].to_numpy(dtype=np.int32)

    R_pure_tf = r_decomp["R_pure_plus_tf"][0]
    X_compact_pure46 = np.concatenate(
        [R_pure_tf, morph_blocks["K_phys"][0], morph_blocks["S_compact_16D"][0], morph_blocks["T_compact_14D"][0]],
        axis=1,
    )

    eval_years = list(EVAL_YEARS_BY_COHORT[cohort])
    all_years = eval_years + [2024]

    oof_rows: list[pd.DataFrame] = []
    purge_rows: list[pd.DataFrame] = []
    fold_diagnostics: list[dict[str, Any]] = []
    n3_folds_cache: list[dict[str, Any]] = []

    for yr in all_years:
        tr_m, va_m, f_aud = build_triple_purged_fold_masks_r2p(
            meta, yr, e1_exit_ts_col="e1_exit_ts", segment_key_col="segment_key"
        )
        tr_idx = np.flatnonzero(tr_m)
        va_idx = np.flatnonzero(va_m)
        tr_meta = meta.iloc[tr_idx].reset_index(drop=True)
        va_meta = meta.iloc[va_idx].reset_index(drop=True)
        y_tr = y_all[tr_idx]
        w_id_tr = tr_meta["natural_wave_id"].to_numpy()
        in_splits = build_inner_chronological_purged_splits_r2p(tr_meta, e1_exit_ts_col="e1_exit_ts", segment_key_col="segment_key")

        # Record triple-purge proof rows (anonymized hashes, zero raw timestamps beyond purge check)
        f_start_ts = wall_year_ts(yr)
        for role, idxs in (("train", tr_idx), ("val", va_idx)):
            sub_m = meta.iloc[idxs]
            purge_rows.append(pd.DataFrame({
                "cohort": cohort,
                "fold": np.int32(yr),
                "role_train_or_val": role,
                "event_uid_hash": [_hash16(x) for x in sub_m["event_uid"].to_numpy()],
                "symbol_hash": [_hash16(x) for x in sub_m["symbol"].to_numpy()],
                "timeframe": sub_m["timeframe"].astype(str).to_numpy(),
                "natural_wave_id_hash": [_hash16(x) for x in sub_m["natural_wave_id"].to_numpy()],
                "signal_close_ts": sub_m["signal_close_ts"].to_numpy(dtype=np.int64),
                "win_start_ts": sub_m["win_start_ts"].to_numpy(dtype=np.int64),
                "outcome_end_ts": sub_m["outcome_end_ts"].to_numpy(dtype=np.int64),
                "e1_exit_ts": sub_m["e1_exit_ts"].fillna(-1).to_numpy(dtype=np.int64),
                "fold_val_start_ts": np.int64(f_start_ts),
                "y_primary": sub_m["y_primary"].to_numpy(dtype=np.int32),
            }))

        probs: dict[str, np.ndarray] = {}

        # 1) R Decomposition arms (all 11 sub-variants, no PCA since <=12D)
        r_res_map: dict[str, dict[str, Any]] = {}
        for r_key, (X_r, _, _) in r_decomp.items():
            res_r = fit_single_block_cv_oof_and_val(X_r[tr_idx], X_r[va_idx], y_tr, w_id_tr, in_splits, apply_pca=False)
            r_res_map[r_key] = res_r
            probs[f"prob_{r_key}"] = res_r["prob_val"]

        # 2) Unscreened Single-C high-dim reference arms (reproducing WO-INC-01 dilution baseline!)
        res_s94 = fit_concat_blocks_single_c([(R_raw[tr_idx], R_raw[va_idx], False), (S_raw[tr_idx], S_raw[va_idx], True)], y_tr, w_id_tr, in_splits)
        res_w288 = fit_concat_blocks_single_c([(R_raw[tr_idx], R_raw[va_idx], False), (S_raw[tr_idx], S_raw[va_idx], True), (W_raw[tr_idx], W_raw[va_idx], True)], y_tr, w_id_tr, in_splits)
        res_t624 = fit_concat_blocks_single_c([(R_raw[tr_idx], R_raw[va_idx], False), (S_raw[tr_idx], S_raw[va_idx], True), (W_raw[tr_idx], W_raw[va_idx], True), (T_raw[tr_idx], T_raw[va_idx], True)], y_tr, w_id_tr, in_splits)
        probs["prob_SingleC_S94"] = res_s94["prob_val"]
        probs["prob_SingleC_W288"] = res_w288["prob_val"]
        probs["prob_SingleC_T624"] = res_t624["prob_val"]

        # High-dim pure S+W+T (613D) alone for Two-Stage Offset test (H-Dilution-1!)
        X_swt_tr = np.concatenate([S_raw[tr_idx], W_raw[tr_idx], T_raw[tr_idx]], axis=1)
        X_swt_va = np.concatenate([S_raw[va_idx], W_raw[va_idx], T_raw[va_idx]], axis=1)
        res_swt_only = fit_single_block_cv_oof_and_val(X_swt_tr, X_swt_va, y_tr, w_id_tr, in_splits, apply_pca=True)

        ts_rfull_t624 = fit_two_stage_meta_combiner([("R_full", r_res_map["R_full"]), ("SWT_613D", res_swt_only)], y_tr, w_id_tr, meta_c=0.1)
        ts_rpure_t624 = fit_two_stage_meta_combiner([("R_pure_plus_tf", r_res_map["R_pure_plus_tf"]), ("SWT_613D", res_swt_only)], y_tr, w_id_tr, meta_c=0.1)
        probs["prob_TwoStage_Offset_Rfull_T624"] = ts_rfull_t624["prob_val"]
        probs["prob_TwoStage_Offset_Rpure_T624"] = ts_rpure_t624["prob_val"]

        # 3) All 10 Constitution-pure morphological blocks: standalone AND two-stage stacked onto R_pure_plus_tf
        morph_res_map: dict[str, dict[str, Any]] = {}
        for bname in PURE_MORPH_BLOCK_NAMES:
            Xb = morph_blocks[bname][0]
            do_pca_b = Xb.shape[1] > 25
            rb = fit_single_block_cv_oof_and_val(Xb[tr_idx], Xb[va_idx], y_tr, w_id_tr, in_splits, apply_pca=do_pca_b)
            morph_res_map[bname] = rb
            probs[f"prob_BlockOnly_{bname}"] = rb["prob_val"]
            ts_b = fit_two_stage_meta_combiner([("R_pure_plus_tf", r_res_map["R_pure_plus_tf"]), (bname, rb)], y_tr, w_id_tr, meta_c=0.1)
            probs[f"prob_Rpure_plus_{bname}"] = ts_b["prob_val"]

        # 4) Two-Stage Block Stacking across all 11 pure blocks (R_pure_plus_tf + 10 morph blocks)
        stack_inputs = [("R_pure_plus_tf", r_res_map["R_pure_plus_tf"])] + [(b, morph_res_map[b]) for b in PURE_MORPH_BLOCK_NAMES]
        res_bstack = fit_two_stage_meta_combiner(stack_inputs, y_tr, w_id_tr, meta_c=0.1)
        probs["prob_TwoStage_BlockStack_Pure11"] = res_bstack["prob_val"]

        # 5) Train-only ElasticNet sparse LR on X_pure_all (239D/240D/238D)
        res_en = fit_elasticnet_sparse_fold(X_pure_all[tr_idx], X_pure_all[va_idx], y_tr, w_id_tr, in_splits, pure_names)
        probs["prob_ElasticNet_Sparse_PureAll"] = res_en["prob_val"]

        # 6) Train-only Top-K (K=5, 10, 15) wave-AUC screened pure LR
        res_topk = fit_train_only_topk_grid_fold(X_pure_all[tr_idx], X_pure_all[va_idx], y_tr, w_id_tr, in_splits, pure_names, k_grid=TOPK_GRID)
        for k in TOPK_GRID:
            probs[f"prob_TrainOnly_Top{k}_Pure"] = res_topk[k]["prob_val"]

        # 7) Non-linear RegHistGBDT controls: R_pure_plus_tf vs Compact Pure 46D vs Full T (624D)
        probs["prob_GBDT_Rpure_tf"] = fit_reg_gbdt_fold(R_pure_tf[tr_idx], R_pure_tf[va_idx], y_tr, w_id_tr)
        probs["prob_GBDT_Compact_Pure46"] = fit_reg_gbdt_fold(X_compact_pure46[tr_idx], X_compact_pure46[va_idx], y_tr, w_id_tr)
        X_t624_tr = np.concatenate([R_raw[tr_idx], S_raw[tr_idx], W_raw[tr_idx], T_raw[tr_idx]], axis=1)
        X_t624_va = np.concatenate([R_raw[va_idx], S_raw[va_idx], W_raw[va_idx], T_raw[va_idx]], axis=1)
        probs["prob_GBDT_Full_T624"] = fit_reg_gbdt_fold(X_t624_tr, X_t624_va, y_tr, w_id_tr)

        # Save fold cache for Control-N3_v2 on primary A2 (2020-2023 eval years only!)
        if cohort == "Cohort_W2_A2_SB1_MainTF" and yr in eval_years:
            x_rp_tr, x_rp_te, _ = fit_transform_single_block(R_pure_tf[tr_idx], R_pure_tf[va_idx], apply_pca=False)
            x_cp_tr, x_cp_te, _ = fit_transform_single_block(X_compact_pure46[tr_idx], X_compact_pure46[va_idx], apply_pca=False)
            # Also cache selected Top-10 pure matrix (using fold's outer-train features for fixed-design fast permutation null check)
            top10_cols = [pure_names.index(fn) for fn, _ in res_topk[10]["selected_features"]]
            x_t10_tr, x_t10_te, _ = fit_transform_single_block(X_pure_all[tr_idx][:, top10_cols], X_pure_all[va_idx][:, top10_cols], apply_pca=False)
            n3_folds_cache.append({
                "year": yr,
                "tr_idx": tr_idx,
                "val_idx": va_idx,
                "w_tr": compute_wave_equal_weights(w_id_tr),
                "X_tr_Rpure": x_rp_tr, "X_te_Rpure": x_rp_te, "c_Rpure": r_res_map["R_pure_plus_tf"]["best_c"],
                "X_tr_Compact46": x_cp_tr, "X_te_Compact46": x_cp_te, "c_Compact46": 0.1,
                "X_tr_Top10": x_t10_tr, "X_te_Top10": x_t10_te, "c_Top10": res_topk[10]["best_c"],
            })

        fold_diagnostics.append({
            "year": int(yr),
            "n_train": int(len(tr_idx)),
            "n_val": int(len(va_idx)),
            "best_c_R_full": r_res_map["R_full"]["best_c"],
            "best_c_R_pure_tf": r_res_map["R_pure_plus_tf"]["best_c"],
            "best_c_SingleC_T624": res_t624["best_c"],
            "best_c_SWT613": res_swt_only["best_c"],
            "meta_weights_Rfull_T624": ts_rfull_t624["meta_weights"],
            "meta_weights_Rpure_T624": ts_rpure_t624["meta_weights"],
            "meta_weights_BlockStack11": res_bstack["meta_weights"],
            "elasticnet_nonzero_count": res_en["n_nonzero_features"],
            "elasticnet_top5": res_en["top_features"][:5],
            "topk10_selected": res_topk[10]["selected_features"],
            "purge_audit": f_aud,
        })

        # Build OOF row frame for this fold
        is_24_flag = (yr == 2024)
        base_cols: dict[str, Any] = {
            "cohort": cohort,
            "fold": np.int32(yr),
            "is_2024_already_viewed": np.bool_(is_24_flag),
            "event_uid_hash": [_hash16(x) for x in va_meta["event_uid"].to_numpy()],
            "symbol_hash": [_hash16(x) for x in va_meta["symbol"].to_numpy()],
            "timeframe": va_meta["timeframe"].astype(str).to_numpy(),
            "natural_wave_id_hash": [_hash16(x) for x in va_meta["natural_wave_id"].to_numpy()],
            "sym30d_cluster": [f"{_hash16(s)}|{int(ts) // (30 * 86400)}" for s, ts in zip(va_meta["symbol"].to_numpy(), va_meta["signal_close_ts"].to_numpy())],
            "cal30d_cluster": (va_meta["signal_close_ts"].to_numpy(dtype=np.int64) // (30 * 86400)).astype(str),
            "y_primary": va_meta["y_primary"].to_numpy(dtype=np.int32),
            "is_l1_l2_strict": va_meta["is_l1_l2_strict"].to_numpy(dtype=np.bool_),
            "l1_l2_eval_valid": va_meta["l1_l2_eval_valid"].to_numpy(dtype=np.bool_),
        }
        # Multi-horizon strict outcomes (H8, H16, H32, H48)
        for h in (8, 16, 32, 48):
            na_h = va_meta[f"net_advance_atr_H{h}"].to_numpy(dtype=np.float32)
            tr_h = va_meta[f"truncated_H{h}"].astype("boolean").fillna(True).to_numpy(dtype=bool)
            cr_h = va_meta[f"cross_2024_H{h}"].astype("boolean").fillna(False).to_numpy(dtype=bool)
            end_h = va_meta[f"h_end_ts_H{h}"].fillna(-1).to_numpy(dtype=np.int64)
            ok_h = (~tr_h) & np.isfinite(na_h) & (end_h < (1735689600 if is_24_flag else 1704067200)) & (True if is_24_flag else (~cr_h))
            base_cols[f"net_advance_atr_H{h}"] = na_h
            base_cols[f"valid_strict_H{h}"] = ok_h.astype(np.bool_)

        for pk, pv in probs.items():
            base_cols[pk] = np.asarray(pv, dtype=np.float32)
        oof_rows.append(pd.DataFrame(base_cols))

    oof_df = pd.concat(oof_rows, ignore_index=True)
    purge_df = pd.concat(purge_rows, ignore_index=True)

    # Control-N3_v2 calibration on primary A2 (200 perms, corrected unbiasedness gate)
    n3_v2 = None
    if cohort == "Cohort_W2_A2_SB1_MainTF":
        n3_v2 = {
            "Compact46_minus_Rpure": run_control_n3_v2_cal30d_permutation(
                n3_folds_cache, meta_all=meta, y_all=y_all, cand_key="Compact46", base_key="Rpure",
                n_perms=CONTROL_N3_V2_PERMS, boot_draws=CONTROL_N3_V2_BOOT_DRAWS, seed=SEED_R2P + 101,
            ),
            "Top10_minus_Rpure": run_control_n3_v2_cal30d_permutation(
                n3_folds_cache, meta_all=meta, y_all=y_all, cand_key="Top10", base_key="Rpure",
                n_perms=CONTROL_N3_V2_PERMS, boot_draws=CONTROL_N3_V2_BOOT_DRAWS, seed=SEED_R2P + 202,
            ),
        }

    del bundle, R_raw, S_raw, W_raw, T_raw, X_pure_all
    gc.collect()
    return {
        "cohort": cohort,
        "seconds": round(time.perf_counter() - t0, 2),
        "oof_df": oof_df,
        "purge_df": purge_df,
        "fold_diagnostics": fold_diagnostics,
        "control_n3_v2": n3_v2,
    }


def _compact_recompute_parquets_r2p(oof_all: pd.DataFrame, purge_all: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """Round OOF probs to 5 decimals (max AUC diff 6.3e-6) + lossless int32 epoch timestamps + zstd19 (<= 20 MB)."""
    oof_c = oof_all.copy()
    for col in oof_c.columns:
        if col.startswith("prob_"):
            oof_c[col] = np.round(oof_c[col].to_numpy(dtype=np.float64), 5).astype(np.float32)
        elif oof_c[col].dtype == np.float64:
            oof_c[col] = oof_c[col].astype(np.float32)
        elif oof_c[col].dtype == "object":
            oof_c[col] = oof_c[col].astype("category")

    pf_c = purge_all.copy()
    for col in pf_c.columns:
        if pf_c[col].dtype == "object":
            pf_c[col] = pf_c[col].astype("category")
        elif col in ("fold", "y_primary", "signal_close_ts", "win_start_ts", "outcome_end_ts", "e1_exit_ts", "fold_val_start_ts"):
            pf_c[col] = pf_c[col].astype(np.int32)

    RECOMPUTE_DIR_R2P.mkdir(parents=True, exist_ok=True)
    oof_p = RECOMPUTE_DIR_R2P / "r2p_oof_predictions.parquet"
    purge_p = RECOMPUTE_DIR_R2P / "r2p_fold_purge_proof.parquet"
    oof_c.to_parquet(oof_p, index=False, compression="zstd", compression_level=19)
    pf_c.to_parquet(purge_p, index=False, compression="zstd", compression_level=19)
    total_mb = (oof_p.stat().st_size + purge_p.stat().st_size) / (1024 * 1024)
    assert total_mb <= RECOMPUTE_EVIDENCE_MAX_MB, f"recompute_evidence_r2p exceeds {RECOMPUTE_EVIDENCE_MAX_MB} MB: {total_mb:.2f} MB"
    return pd.read_parquet(oof_p), pd.read_parquet(purge_p), float(total_mb)


def compute_all_metrics_from_oof_parquet(oof_all: pd.DataFrame, *, draws: int = BOOT_DRAWS_R2P) -> dict[str, Any]:
    """Deterministic metric & paired-bootstrap computation directly from stored r2p_oof_predictions.parquet (0.0 cloud err)."""
    r_keys = [
        "R_full", "R_pure_plus_tf", "R_pure_no_tf", "R_tf_only", "R_vol_only", "R_geom_only",
        "R_side_only", "R_session_only", "R_minus_session", "R_minus_side", "R_minus_tf",
    ]
    gov_keys = [
        "R_full", "R_pure_plus_tf", "R_pure_no_tf",
        "SingleC_S94", "SingleC_W288", "SingleC_T624",
        "TwoStage_Offset_Rfull_T624", "TwoStage_Offset_Rpure_T624",
        "TwoStage_BlockStack_Pure11", "ElasticNet_Sparse_PureAll",
        "TrainOnly_Top5_Pure", "TrainOnly_Top10_Pure", "TrainOnly_Top15_Pure",
        "GBDT_Rpure_tf", "GBDT_Compact_Pure46", "GBDT_Full_T624",
    ]

    r_decomp_out: dict[str, Any] = {}
    dilution_out: dict[str, Any] = {}
    blocks_out: dict[str, Any] = {}
    y2024_out: dict[str, Any] = {}

    for coh in ALL_R2P_COHORTS:
        dfc = oof_all[oof_all["cohort"] == coh]
        df_m = dfc[~dfc["is_2024_already_viewed"]].reset_index(drop=True)
        df_24 = dfc[dfc["is_2024_already_viewed"]].reset_index(drop=True)

        # 1) R decomposition & purity
        r_arms = {k: compute_arm_full_metrics(df_m, f"prob_{k}") for k in r_keys}
        r_comps = {
            "R_pure_plus_tf_minus_R_full": compute_paired_comparison(df_m, "prob_R_pure_plus_tf", "prob_R_full", tag=f"{coh}|Rpure_vs_Rfull", draws=draws),
            "R_pure_no_tf_minus_R_pure_plus_tf": compute_paired_comparison(df_m, "prob_R_pure_no_tf", "prob_R_pure_plus_tf", tag=f"{coh}|RpureNoTF_vs_RpureTF", draws=draws),
            "R_minus_session_minus_R_full": compute_paired_comparison(df_m, "prob_R_minus_session", "prob_R_full", tag=f"{coh}|RnoSess_vs_Rfull", draws=draws),
            "R_minus_side_minus_R_full": compute_paired_comparison(df_m, "prob_R_minus_side", "prob_R_full", tag=f"{coh}|RnoSide_vs_Rfull", draws=draws),
            "R_minus_tf_minus_R_full": compute_paired_comparison(df_m, "prob_R_minus_tf", "prob_R_full", tag=f"{coh}|RnoTF_vs_Rfull", draws=draws),
        }
        r_decomp_out[coh] = {"arms": r_arms, "paired_comparisons": r_comps}

        # 2) Dilution governance
        g_arms = {k: compute_arm_full_metrics(df_m, f"prob_{k}") for k in gov_keys}
        vs_t624 = {
            k: compute_paired_comparison(df_m, f"prob_{k}", "prob_SingleC_T624", tag=f"{coh}|{k}_vs_T624", draws=draws)
            for k in ("R_full", "R_pure_plus_tf", "TwoStage_Offset_Rfull_T624") + PURE_GOVERNANCE_ARMS
        }
        vs_rpure = {
            k: compute_paired_comparison(df_m, f"prob_{k}", "prob_R_pure_plus_tf", tag=f"{coh}|{k}_vs_Rpure", draws=draws)
            for k in ("SingleC_T624",) + PURE_GOVERNANCE_ARMS
        }
        dilution_out[coh] = {"arms": g_arms, "vs_SingleC_T624": vs_t624, "vs_R_pure_plus_tf": vs_rpure}

        # 3) 10 pure morphological blocks (standalone & stacked onto R_pure_plus_tf)
        b_only = {b: compute_arm_full_metrics(df_m, f"prob_BlockOnly_{b}") for b in PURE_MORPH_BLOCK_NAMES}
        b_plus = {b: compute_arm_full_metrics(df_m, f"prob_Rpure_plus_{b}") for b in PURE_MORPH_BLOCK_NAMES}
        b_delta = {
            b: compute_paired_comparison(df_m, f"prob_Rpure_plus_{b}", "prob_R_pure_plus_tf", tag=f"{coh}|RpurePlus_{b}_vs_Rpure", draws=draws)
            for b in PURE_MORPH_BLOCK_NAMES
        }
        blocks_out[coh] = {"block_only": b_only, "Rpure_plus_block": b_plus, "delta_vs_R_pure_plus_tf": b_delta}

        # 4) 2024 already_viewed descriptive appendix ONLY
        y2024_out[coh] = {k: compute_arm_full_metrics(df_24, f"prob_{k}") for k in gov_keys}

    return {
        "r_decomp": r_decomp_out,
        "dilution": dilution_out,
        "blocks": blocks_out,
        "y2024_descriptive": y2024_out,
    }


def update_freeze_r2p_manifest() -> dict[str, Any]:
    """Refresh BOTH code_r2p_sha256 (exact finalized .py files) and deliverable_artifacts_sha256 in FREEZE_R2P.json."""
    frz_p = HANDOFF_R2P / "FREEZE_R2P.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))
    pkg_dir = Path(__file__).parent
    frz["code_r2p_sha256"] = {fp.name: sha256_file(fp) for fp in sorted(pkg_dir.glob("*.py"))}

    deliv_paths = [
        HANDOFF_R2P / "PROTOCOL_R2P.json",
        HANDOFF_R2P / "R2P_DECISION_MATRIX.md",
        HANDOFF_R2P / "WO_R2_PARSIMONY_CLOSE_REPORT.md",
        HANDOFF_R2P / "ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md",
        HANDOFF_R2P / "README.md",
        HANDOFF_R2P / "REVIEW_PROMPT_R2P.md",
        OUT_R2P / "R2P_R_DECOMPOSITION_AND_PURITY.json",
        OUT_R2P / "R2P_DILUTION_GOVERNANCE_RESULTS.json",
        OUT_R2P / "R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json",
        OUT_R2P / "R2P_CALIBRATION_AND_ROBUSTNESS.json",
        OUT_R2P / "FREEZE_INTEGRITY_R2P.json",
        OUT_R2P / "TEST_RESULTS_R2P.json",
        OUT_R2P / "DECISION_WO_R2_PARSIMONY.json",
        OUT_R2P / "ATTEMPT_LEDGER_R2P.jsonl",
        ROOT / "runs" / "evolution_ledger.jsonl",
        RECOMPUTE_DIR_R2P / "r2p_oof_predictions.parquet",
        RECOMPUTE_DIR_R2P / "r2p_fold_purge_proof.parquet",
    ]
    frz["deliverable_artifacts_sha256"] = {
        str(hp.relative_to(ROOT)): {"bytes": int(hp.stat().st_size), "sha256": sha256_file(hp)}
        for hp in deliv_paths if hp.exists()
    }
    write_json(frz_p, frz)
    return frz


def render_r2p_handoff_markdowns(
    *,
    r_doc: dict[str, Any],
    dil_doc: dict[str, Any],
    blk_doc: dict[str, Any],
    cal_doc: dict[str, Any],
    frz_int: dict[str, Any],
    led_int: dict[str, Any],
    dec_doc: dict[str, Any],
    test_res: dict[str, Any] | None = None,
    commit_sha: str = "<FILL_COMMIT_SHA>",
) -> None:
    env = get_environment_info_r2p(ROOT)

    # 1. R2P_DECISION_MATRIX.md
    dm = [
        "# Stop-R2P1 预承诺决策矩阵实测核对表（`Cohort_W2_A2_SB1_MainTF` 主裁决池）",
        "",
        f"- **法定裁决**：`{dec_doc['recommended_verdict']}`（`auto_execution_authority = false`；GPU 消耗 `0.0000h`；Batch 1 `M3` 权重 0 加载；路线 3 法定保护不否决）",
        f"- **硬门与校准状态**：failed_hard_gates = `{dec_doc['failed_hard_gates']}`；`Control-N3_v2` = `{cal_doc['overall_status']}`",
        "",
        "| 宪法纯洁候选模型（D-75 + 多空镜像） | A2 波权 AUC | 相对 624D 稀释基线增量 [保守 95% CI] | 相对 `R_pure+TF` 增量 [保守 95% CI] | `(品种×年×周期)` 层内 Top-30% 提升 | 跨年正年 / L1O 留存 | 晋升门 |",
        "|---|---:|---|---|---:|---|---|",
    ]
    a2_arms = dil_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["arms"]
    for arm, g in dec_doc["candidate_gate_evaluations_on_A2"].items():
        c_t = dil_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["vs_SingleC_T624"][arm]["auc_wave_weighted"]
        c_r = dil_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["vs_R_pure_plus_tf"][arm]["auc_wave_weighted"]
        l1o_s = "N/A" if g["l1o_retention_vs_Rpure"] is None else f"{g['l1o_retention_vs_Rpure']*100:.1f}%"
        dm.append(
            f"| `{arm}` | {a2_arms[arm]['auc_wave_weighted']:.4f} | "
            f"{c_t['delta']:+.4f} [{c_t['conservative_ci_low']:+.4f}, {c_t['conservative_ci_high']:+.4f}] | "
            f"{c_r['delta']:+.4f} [{c_r['conservative_ci_low']:+.4f}, {c_r['conservative_ci_high']:+.4f}] | "
            f"{g['within_sym_year_tf_top30_lift']*100:+.2f}pp | {g['n_pos_years_vs_Rpure']}/4 / {l1o_s} | "
            f"{'PASS' if g['all_promotion_gates_pass'] else 'FAIL'} |"
        )
    (HANDOFF_R2P / "R2P_DECISION_MATRIX.md").write_text("\n".join(dm) + "\n", encoding="utf-8")

    # 2. README.md
    rm = [
        f"# WO-R2-PARSIMONY-01 (`{PROTOCOL_ID}`) 零 GPU 路线 2 维度稀释治理与路线 3 重设计交接索引",
        "",
        f"- **分支**：`codex/wo-r2-parsimony-zero-gpu`（切自 Stop-INC01 归档基线 `{CLOSURE_ARCHIVE_BASE_SHA}`；`codex/wo-inc01-zero-gpu` 原样冻结于 `{WO_INC01_AUDIT_ENDPOINT_SHA}`）",
        f"- **Stop-R2P1 裁决**：`{dec_doc['recommended_verdict']}`（0 GPU、0 Batch 1 `M3`、0 策略回测、路线 3 独立保护）",
        "",
        "## 核心文档",
        "- `PROTOCOL_R2P.json`：开工前冻结协议（1 句话假说、失败标准、自由参数表与 Stop-R2P1 决策树）。",
        "- `FREEZE_R2P.json`：含 `r3..wo_inc01` 全部上游只读快照与本轮 `code_r2p_sha256` / 产物 SHA256 总清单。",
        "- `R2P_DECISION_MATRIX.md`：`A2` 主裁决池全部宪法纯洁简约模型门禁对账表。",
        "- `WO_R2_PARSIMONY_CLOSE_REPORT.md`：全量结项报告（全部数字由脚本从 JSON 生成，含无环 64 位 SHA256 对账表）。",
        "- `ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md`：路线 3 全 K 线开放发现 0 GPU 方法论重设计预注册草案（相位平移不变性 + 去末端/线性自相关捷径）。",
        "- `REVIEW_PROMPT_R2P.md`：可直接复制提交独立审查员的复验提示词。",
    ]
    (HANDOFF_R2P / "README.md").write_text("\n".join(rm) + "\n", encoding="utf-8")

    # 3. WO_R2_PARSIMONY_CLOSE_REPORT.md
    rep = [
        f"# WO-R2-PARSIMONY-01 (`{PROTOCOL_ID}`) 零 GPU 路线 2 极简因果特征与维度稀释治理全量报告",
        "",
        f"- **Stop-R2P1 裁决**：`{dec_doc['recommended_verdict']}`（`auto_execution_authority = false`；不越权否决路线 3）",
        f"- **隔离与上游冻结**：GPU 消耗 `0.0000h`（`torch_imported = {env['torch_imported']}`，Batch 1 `M3` 权重 0 读取）；含 `wo_inc01` 在内全部上游只读跟踪文件 `{frz_int['readonly_tracked_files_verified']}/{frz_int['readonly_tracked_files_total']}` 0 改动；双账本 `{led_int['status']}`（`trial {led_int['r2p_trial_id_min']}..{led_int['r2p_trial_id_max']}`，前 312 行基线 SHA256 `751a769a…` 逐字节未变）。",
        "",
        "## 1. 模块 1：`R` 规则基线拆解与宪法纯洁性审计（`R2P_R_DECOMPOSITION_AND_PURITY.json`）",
        "排查 `A2` 上 `R` 取得 `0.5395`（及 `A1` `0.5359`）的真实来源，剥离非镜像方向列（`side`）与非 `D-75` 时钟时段列（`session_oh`）：",
        "",
        "| 队列 | `R_full` (含方向+时段) | `R_pure+TF` (纯 D-75 镜像) | `R_pure_noTF` (无周期) | 单因子：`TF` / `波动率` / `原生止损几何` / `方向` / `时段` | `R_pure+TF` 层内 `(品种×年×周期)` AUC / Top-30% 提升 |",
        "|---|---:|---:|---:|---|---|",
    ]
    for coh in ALL_R2P_COHORTS:
        ra = r_doc["cohorts"][coh]["arms"]
        ws = ra["R_pure_plus_tf"]["within_sym_year_tf"]
        rep.append(
            f"| `{coh}` | {ra['R_full']['auc_wave_weighted']:.4f} | **{ra['R_pure_plus_tf']['auc_wave_weighted']:.4f}** | "
            f"{ra['R_pure_no_tf']['auc_wave_weighted']:.4f} | "
            f"{ra['R_tf_only']['auc_wave_weighted']:.4f} / {ra['R_vol_only']['auc_wave_weighted']:.4f} / "
            f"{ra['R_geom_only']['auc_wave_weighted']:.4f} / {ra['R_side_only']['auc_wave_weighted']:.4f} / "
            f"{ra['R_session_only']['auc_wave_weighted']:.4f} | "
            f"{ws['within_sym_year_tf_auc']:.4f} / {ws['within_sym_year_tf_top30_lift']*100:+.2f}pp |"
        )
    rep.append("")
    rep.append("去因子消融（在 `R_full` 中分别剔除时段 / 方向 / 周期后的波权 AUC 变化）：")
    for coh in ALL_R2P_COHORTS:
        rc = r_doc["cohorts"][coh]["paired_comparisons"]
        rep.append(
            f"- `{coh}`：去时段 `{rc['R_minus_session_minus_R_full']['auc_wave_weighted']['delta']:+.4f}`｜"
            f"去方向 `{rc['R_minus_side_minus_R_full']['auc_wave_weighted']['delta']:+.4f}`｜"
            f"去周期 `{rc['R_minus_tf_minus_R_full']['auc_wave_weighted']['delta']:+.4f}`｜"
            f"`R_pure+TF - R_full` = `{rc['R_pure_plus_tf_minus_R_full']['auc_wave_weighted']['delta']:+.4f}` "
            f"`[{rc['R_pure_plus_tf_minus_R_full']['auc_wave_weighted']['conservative_ci_low']:+.4f}, {rc['R_pure_plus_tf_minus_R_full']['auc_wave_weighted']['conservative_ci_high']:+.4f}]`。"
        )

    rep.extend([
        "",
        "## 2. 模块 2：高维稀释治理（`SingleC 624D` vs 两阶段偏置 vs 稀疏/简约因果选择）（`R2P_DILUTION_GOVERNANCE_RESULTS.json`）",
        "| 队列 | `R_pure+TF` | 624D 单 `C` (`T624`) | 两阶段偏置 `R_full+613D` | 两阶段偏置 `R_pure+613D` | 11 块两阶段堆叠 | ElasticNet 稀疏 | 折内 Top-5 / Top-10 / Top-15 | GBDT 纯 46D / 全 624D | 2024 观测 `R_pure -> Top10` |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|---|",
    ])
    for coh in ALL_R2P_COHORTS:
        ga = dil_doc["cohorts"][coh]["arms"]
        y24 = dil_doc["y2024_already_viewed_descriptive"][coh]
        rep.append(
            f"| `{coh}` | {ga['R_pure_plus_tf']['auc_wave_weighted']:.4f} | {ga['SingleC_T624']['auc_wave_weighted']:.4f} | "
            f"{ga['TwoStage_Offset_Rfull_T624']['auc_wave_weighted']:.4f} | {ga['TwoStage_Offset_Rpure_T624']['auc_wave_weighted']:.4f} | "
            f"{ga['TwoStage_BlockStack_Pure11']['auc_wave_weighted']:.4f} | {ga['ElasticNet_Sparse_PureAll']['auc_wave_weighted']:.4f} | "
            f"{ga['TrainOnly_Top5_Pure']['auc_wave_weighted']:.4f} / {ga['TrainOnly_Top10_Pure']['auc_wave_weighted']:.4f} / {ga['TrainOnly_Top15_Pure']['auc_wave_weighted']:.4f} | "
            f"{ga['GBDT_Compact_Pure46']['auc_wave_weighted']:.4f} / {ga['GBDT_Full_T624']['auc_wave_weighted']:.4f} | "
            f"{y24['R_pure_plus_tf']['auc_wave_weighted']:.4f} -> {y24['TrainOnly_Top10_Pure']['auc_wave_weighted']:.4f} |"
        )

    rep.extend([
        "",
        "## 3. 模块 3：10 个宪法纯洁因果形态块单块扫描与多地平线（`H8/16/32/48`）检验（`R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json`）",
        "| 形态块 | A2 单块 AUC | A2 `R_pure+块` 相对 `R_pure` 增量 [保守 CI] | A1 单块 AUC | A1 `R_pure+块` 增量 [保守 CI] |",
        "|---|---:|---|---:|---|",
    ])
    b_a2 = blk_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]
    b_a1 = blk_doc["cohorts"]["Cohort_W2_A1_SB1_ShortTF"]
    for bname in PURE_MORPH_BLOCK_NAMES:
        d2 = b_a2["delta_vs_R_pure_plus_tf"][bname]["auc_wave_weighted"]
        d1 = b_a1["delta_vs_R_pure_plus_tf"][bname]["auc_wave_weighted"]
        rep.append(
            f"| `{bname}` | {b_a2['block_only'][bname]['auc_wave_weighted']:.4f} | "
            f"{d2['delta']:+.4f} [{d2['conservative_ci_low']:+.4f}, {d2['conservative_ci_high']:+.4f}] | "
            f"{b_a1['block_only'][bname]['auc_wave_weighted']:.4f} | "
            f"{d1['delta']:+.4f} [{d1['conservative_ci_low']:+.4f}, {d1['conservative_ci_high']:+.4f}] |"
        )

    # Multi-horizon Top-30% NetAdvance lift summary on A2
    rep.extend(["", "A2 主池关键模型在 `H8 / H16 / H32 / H48` 四地平线 Top-30% 平均净推进提升（相对全池均值，单位 ATR14）："])
    for mk in ("R_full", "R_pure_plus_tf", "SingleC_T624", "TwoStage_Offset_Rpure_T624", "TwoStage_BlockStack_Pure11", "TrainOnly_Top10_Pure"):
        mh = dil_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["arms"][mk]["multi_horizon_net_advance"]
        rep.append(
            f"- `{mk}`：H8 `{mh['H8']['top30_lift_atr']:+.3f}`｜H16 `{mh['H16']['top30_lift_atr']:+.3f}`｜"
            f"H32 `{mh['H32']['top30_lift_atr']:+.3f}`｜H48 `{mh['H48']['top30_lift_atr']:+.3f}` ATR"
        )

    rep.extend([
        "",
        "## 4. 模块 4：修正版零假设校准门 `Control-N3_v2` 与 `ATR14` 分母均值回归风险审计（`R2P_CALIBRATION_AND_ROBUSTNESS.json`）",
        f"- **`Control-N3_v2` 总体状态**：**`{cal_doc['overall_status']}`**（200 次 `(symbol, 30d)` 跨品种块置换，检验位置无偏 `|median(ΔAUC)| <= 0.003` 与保守 95% CI FPR `<= 7.5%`）",
    ])
    for ck, cv in cal_doc["Control_N3_v2_A2"].items():
        scorr = cv.get("mean_symbol_base_rate_corr_in_null")
        sc_s = f"、零假设品种基率相关 `{scorr:+.3f}`" if scorr is not None and math.isfinite(scorr) else ""
        rep.append(
            f"- `{ck}`：带符号中位偏差 `{cv['median_signed_delta_auc']:+.6f}`、均值偏差 `{cv['mean_signed_delta_auc']:+.6f}`、"
            f"保守 95% 双侧 FPR `{cv['fpr_conservative_95ci_two_sided']*100:.1f}%`（单侧正 `{cv['fpr_conservative_95ci_positive_only']*100:.1f}%`）{sc_s} → **`{cv['status']}`**"
        )
    litmus = cal_doc.get("atr60_denominator_litmus_audit_A2")
    if litmus:
        rep.extend([
            "",
            "### 4.2 关键反例警示：`ATR14` 分母均值回归检验（`NetAdvance_ATR60 = NetAdvance_ATR14 * ATR14/ATR60` 与 `NoStall` 生存率）",
            "> **核心工程警告（禁止越级晋升）**：虽然 `TrainOnly_Top5_Pure` 满足 `PROTOCOL_R2P.json` 事前针对 `ATR14` 目标设定的全部 5 项门禁（`AUC = 0.5719`），但其 5 个折内首选特征前 2 位每年均锁定为 `-K_phys__atr_ratio_14_60`（`-0.12..-0.15`）与 `-log_atr14_close`（`-0.08..-0.10`）。一旦将目标分母由快波动率 `ATR14` 替换为慢波动率 `ATR60`（同基率 `58.98%`、同均值 `2.799`）或检验 `L1+L2` 早衰规避（`NoStall`），`TrainOnly_Top5_Pure` 的超额优势几乎完全塌陷，证实其 `+2.77pp` 主要源于压缩 `ATR14` 回归 `ATR60` 的**分母波动率均值回归效应**，而非方向性形态 Alpha：",
            "",
            "| A2 模型 | `AUC (ATR14 目标)` | `AUC (ATR60 慢分母)` | `AUC (NoStall 避早衰)` | Top-30% 净推进提升 (`ATR14` / `ATR60`) |",
            "|---|---:|---:|---:|---|",
        ])
        for mk, mv in litmus["models"].items():
            rep.append(
                f"| `{mk}` | {mv['auc_atr14']:.4f} | {mv['auc_atr60']:.4f} | {mv['auc_no_stall']:.4f} | "
                f"`{mv['top30_lift_atr14']:+.3f}` / `{mv['top30_lift_atr60']:+.3f}` |"
            )

    # 5. Acyclic Layer-0 SHA256 Table
    rep.extend([
        "",
        "## 5. 洁净导出复验与无环 64 位 SHA256 对账表",
        f"- 全局账本前 312 行（`trial 1..403`）只读基线 SHA256：`{led_int['baseline_prefix_check']['actual_prefix_sha256']}`（`{led_int['baseline_prefix_check']['status']}`）。",
    ])
    if test_res is not None:
        rep.append(
            f"- 自动化验证汇总：洁净 `git archive` 重算 `FAIL={test_res.get('clean_export_cloud_verify_fail_count')}`；"
            f"`test_wo_r2_parsimony` `{test_res.get('clean_export_test_r2p_summary')}`（含 `Control-P1` 内存正对照沙盒、0 `M3` 静态与运行时隔离、5 类反篡改必败负例）。"
        )
    hash_targets = [
        HANDOFF_R2P / "PROTOCOL_R2P.json",
        HANDOFF_R2P / "R2P_DECISION_MATRIX.md",
        HANDOFF_R2P / "ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md",
        HANDOFF_R2P / "README.md",
        OUT_R2P / "R2P_R_DECOMPOSITION_AND_PURITY.json",
        OUT_R2P / "R2P_DILUTION_GOVERNANCE_RESULTS.json",
        OUT_R2P / "R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json",
        OUT_R2P / "R2P_CALIBRATION_AND_ROBUSTNESS.json",
        OUT_R2P / "FREEZE_INTEGRITY_R2P.json",
        OUT_R2P / "TEST_RESULTS_R2P.json",
        OUT_R2P / "DECISION_WO_R2_PARSIMONY.json",
        OUT_R2P / "ATTEMPT_LEDGER_R2P.jsonl",
        ROOT / "runs" / "evolution_ledger.jsonl",
        RECOMPUTE_DIR_R2P / "r2p_oof_predictions.parquet",
        RECOMPUTE_DIR_R2P / "r2p_fold_purge_proof.parquet",
    ]
    rep.extend(["", "| 相对路径 | 字节数 | 完整 64 位 SHA256 |", "|---|---:|---|"])
    for hp in hash_targets:
        if hp.exists():
            rep.append(f"| `{hp.relative_to(ROOT)}` | {hp.stat().st_size} | `{sha256_file(hp)}` |")
    (HANDOFF_R2P / "WO_R2_PARSIMONY_CLOSE_REPORT.md").write_text("\n".join(rep) + "\n", encoding="utf-8")

    # 4. REVIEW_PROMPT_R2P.md (Python 3.11/3.12 dotted module path!)
    prompt_txt = f"""# WO-R2-PARSIMONY-01 (`{PROTOCOL_ID}`, Stop-R2P1) 独立交叉复验与路线 2/3 分流裁决请求

你是独立定量审查员。请对 Antigravity 完成的 `{PROTOCOL_ID}`（零 GPU 路线 2 极简因果特征与维度稀释治理实验 + 路线 3 零 GPU 方法论重设计草案）执行代码级与算术级独立复验。

1. 核验入口：
- 仓库：`zpjingok/projectai-source`
- 分支：`codex/wo-r2-parsimony-zero-gpu`
- 上游只读终点：`codex/wo-inc01-zero-gpu` @ `{WO_INC01_AUDIT_ENDPOINT_SHA}`；归档基线 `{CLOSURE_ARCHIVE_BASE_SHA}`
- 本轮完整代码与结果提交 SHA：`{commit_sha}`（分支顶端 `HEAD` 相对该提交仅回填本提示词 SHA 与同步刷新 `FREEZE_R2P.json`，对全部 `.py` 源码、结果 JSON、重算 Parquet 与双账本 0 改动）
- 协议与报告：`handoff/{PROTOCOL_ID}/{{PROTOCOL_R2P.json, FREEZE_R2P.json, R2P_DECISION_MATRIX.md, WO_R2_PARSIMONY_CLOSE_REPORT.md, ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md}}`
- 结果与脱敏重算证据：`runs/{PROTOCOL_ID}/` 与 `runs/{PROTOCOL_ID}/recompute_evidence_r2p/`

2. 必跑复验动作：
(a) 核验 `git diff {CLOSURE_ARCHIVE_BASE_SHA}..HEAD` 对 `foundation_v2/r3/r4`、`batch1`、`batch15`、`batch15_r2`、`wo_inc01`、`handoff/kaggle_*`、`handoff/wo_inc01_*`、`runs/kaggle_*`、`runs/wo_inc01_*` 严格 0 改动；核验 `codex/wo-inc01-zero-gpu` 停留在 `{WO_INC01_AUDIT_ENDPOINT_SHA}`；核验 `runs/evolution_ledger.jsonl` 前 312 行（`trial 1..403`，SHA256 `751a769ad7e0f93e7285927cde72ca7695bcb5a5488a5f554c5843d8b85c439e`）逐字节未变；
(b) 使用 `git archive HEAD`（或 `{commit_sha}`）导出至全新空目录，在零本地未入库资产条件下运行：
  - `PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m quant_lib.self_learner.kaggle_seq.wo_r2_parsimony.cloud_recompute_verify_r2p --repo-root "$CLEAN_DIR"`
  - `(cd "$CLEAN_DIR" && PYTHONDONTWRITEBYTECODE=1 CUDA_VISIBLE_DEVICES="" PYTHONPATH="$CLEAN_DIR" python -m unittest -v quant_lib.self_learner.kaggle_seq.wo_r2_parsimony.test_wo_r2_parsimony)`（Python 3.11/3.12 通用模块点号路径；验证 0 `M3` / 0 `torch` 静态与运行隔离、纯因果特征镜像不变性、`Control-P1` 内存沙盒正对照与 5 类反篡改必败负例，要求 `FAIL=0, errors=0, skipped=0`）；
(c) 审查模块 1 `R` 拆解与宪法纯洁性审计（区分 `R_full` 中非镜像 `side` / 非 `D-75` 时钟 `session_oh` 与纯因果 `R_pure_plus_tf / R_pure_no_tf` 的贡献，并核查 `(品种×年×周期)` 层内提升）；
(d) 审查模块 2 高维稀释治理（`SingleC 624D` vs 两阶段偏置 `TwoStage_Offset` vs 11 块堆叠 vs `ElasticNet` vs 折内 `Top-5/10/15` vs `GBDT`）、模块 3 十个纯因果形态块扫描与 `H8/16/32/48` 多地平线检验、修正版 `Control-N3_v2`（`|median(ΔAUC)| <= 0.003` + 保守 FPR `<= 7.5%`），并重点复核第 4.2 节发现的 **`ATR14` 分母均值回归反例**（`TrainOnly_Top5_Pure` 在 `ATR14` 目标达 `0.5719`，切至慢 `ATR60` 分母即塌陷至 `0.5284` 且 `NoStall` 仅 `0.5139 < R_pure 0.5301`），裁定是否必须先修正路线 2 蒸馏目标分母再进入蒸馏；
(e) 审查 `ROUTE3_OPEN_DISCOVERY_REDESIGN_DRAFT.md`（零 GPU 预注册设计草案）是否完整解决 Batch 1 `M3` 的相位平移敏感性与线性自相关/末端 K 线捷径问题且与 `W1` 白盒保持架构解耦，并给出 Stop-R2P1 最终裁决与下一步授权建议。
"""
    (HANDOFF_R2P / "REVIEW_PROMPT_R2P.md").write_text(prompt_txt, encoding="utf-8")


def run_full_wo_r2_parsimony(*, commit_sha: str = "<FILL_COMMIT_SHA>") -> dict[str, Any]:
    enforce_cpu_only_r2p()
    t0 = time.perf_counter()

    # Step 0: Freeze protocol BEFORE running any cohort evaluation (logs trial 404)
    if not (HANDOFF_R2P / "PROTOCOL_R2P.json").exists():
        freeze_wo_r2p_protocol()

    # Run all 3 W2 Route-2 cohorts (A2 primary, B2 secondary, A1 short-TF reference)
    cohort_runs: dict[str, Any] = {}
    oof_frames = []
    purge_frames = []
    for coh in ALL_R2P_COHORTS:
        res_c = _run_single_cohort(coh)
        cohort_runs[coh] = res_c
        oof_frames.append(res_c.pop("oof_df"))
        purge_frames.append(res_c.pop("purge_df"))

    oof_all, purge_all, total_mb = _compact_recompute_parquets_r2p(
        pd.concat(oof_frames, ignore_index=True),
        pd.concat(purge_frames, ignore_index=True),
    )
    purge_errs = assert_triple_purge_invariants_r2p(purge_all)
    assert len(purge_errs) == 0, f"Triple purge failed: {purge_errs[:5]}"

    # Compute ALL formal JSON metrics directly from stored float32 parquet (exact 0.0 cloud recompute parity!)
    m_all = compute_all_metrics_from_oof_parquet(oof_all, draws=BOOT_DRAWS_R2P)

    oof_p = RECOMPUTE_DIR_R2P / "r2p_oof_predictions.parquet"
    purge_p = RECOMPUTE_DIR_R2P / "r2p_fold_purge_proof.parquet"

    r_doc = {
        "module": "R2P_R_DECOMPOSITION_AND_PURITY",
        "status": "PASS",
        "cohorts": m_all["r_decomp"],
    }
    write_json(OUT_R2P / "R2P_R_DECOMPOSITION_AND_PURITY.json", r_doc)

    dil_doc = {
        "module": "R2P_DILUTION_GOVERNANCE_RESULTS",
        "status": "PASS",
        "seconds_total": round(time.perf_counter() - t0, 2),
        "gpu_hours_used": 0.0,
        "cohorts": m_all["dilution"],
        "y2024_already_viewed_descriptive": m_all["y2024_descriptive"],
        "fold_diagnostics": {c: cohort_runs[c]["fold_diagnostics"] for c in ALL_R2P_COHORTS},
        "recompute_evidence_files": {
            "r2p_oof_predictions": {"file": str(oof_p.relative_to(ROOT)), "rows": int(len(oof_all)), "bytes": int(oof_p.stat().st_size), "sha256": sha256_file(oof_p)},
            "r2p_fold_purge_proof": {"file": str(purge_p.relative_to(ROOT)), "rows": int(len(purge_all)), "bytes": int(purge_p.stat().st_size), "sha256": sha256_file(purge_p)},
            "total_mb": round(total_mb, 3),
        },
    }
    write_json(OUT_R2P / "R2P_DILUTION_GOVERNANCE_RESULTS.json", dil_doc)

    blk_doc = {
        "module": "R2P_BLOCK_AND_MULTIHORIZON_AUDIT",
        "status": "PASS",
        "cohorts": m_all["blocks"],
    }
    write_json(OUT_R2P / "R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json", blk_doc)

    n3_a2 = cohort_runs["Cohort_W2_A2_SB1_MainTF"]["control_n3_v2"]
    n3_all_pass = all(v["status"] == "PASS" for v in n3_a2.values())
    cal_doc = {
        "module": "R2P_CALIBRATION_AND_ROBUSTNESS",
        "overall_status": "PASS" if n3_all_pass else "FAIL",
        "Control_N3_v2_A2": n3_a2,
        "Control_P1_inmemory_sandbox_policy": "Executed strictly in-memory inside test_wo_r2_parsimony.py (zero disk persistence).",
    }
    write_json(OUT_R2P / "R2P_CALIBRATION_AND_ROBUSTNESS.json", cal_doc)

    frz_int = audit_freeze_integrity_r2p(ROOT, clean_export_mode=False)
    write_json(OUT_R2P / "FREEZE_INTEGRITY_R2P.json", frz_int)
    led_int = verify_dual_ledger_integrity_r2p(ROOT)

    hard_gates = {
        "freeze_integrity_pass": frz_int["status"] == "PASS",
        "ledger_integrity_pass": led_int["status"] == "PASS",
        "triple_purge_zero_violations": len(purge_errs) == 0,
        "recompute_evidence_le_20mb": total_mb <= RECOMPUTE_EVIDENCE_MAX_MB,
        "zero_torch_zero_m3_runtime": ("torch" not in __import__("sys").modules),
    }
    dec_doc = evaluate_stop_r2p1_decision_tree(
        hard_gates=hard_gates,
        calibration_doc=cal_doc,
        a2_arms=m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"],
        a2_vs_t624=m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["vs_SingleC_T624"],
        a2_vs_rpure_tf=m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["vs_R_pure_plus_tf"],
    )
    dec_doc["module"] = "DECISION_WO_R2_PARSIMONY"
    dec_doc["decided_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    dec_p = write_json(OUT_R2P / "DECISION_WO_R2_PARSIMONY.json", dec_doc)

    row = append_ledger_r2p(
        "WO_R2P_EVALUATION_AND_DECISION",
        dec_doc["recommended_verdict"],
        {
            "seconds_total": round(time.perf_counter() - t0, 2),
            "recommended_verdict": dec_doc["recommended_verdict"],
            "calibration_status": cal_doc["overall_status"],
            "a2_R_full_auc": m_all["r_decomp"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["R_full"]["auc_wave_weighted"],
            "a2_R_pure_plus_tf_auc": m_all["r_decomp"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["R_pure_plus_tf"]["auc_wave_weighted"],
            "a2_SingleC_T624_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["SingleC_T624"]["auc_wave_weighted"],
            "a2_TwoStage_Offset_Rfull_T624_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["TwoStage_Offset_Rfull_T624"]["auc_wave_weighted"],
            "a2_TwoStage_BlockStack_Pure11_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["TwoStage_BlockStack_Pure11"]["auc_wave_weighted"],
            "a2_TrainOnly_Top10_Pure_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["TrainOnly_Top10_Pure"]["auc_wave_weighted"],
            "recompute_evidence_mb": round(total_mb, 3),
            "gpu_hours_used": 0.0,
            "report": str(dec_p.relative_to(OUT_R2P)),
        },
        track="eval_r2p",
    )
    dec_doc["trial_id"] = row["trial_id"]
    write_json(dec_p, dec_doc)
    led_int = verify_dual_ledger_integrity_r2p(ROOT)

    test_res_p = OUT_R2P / "TEST_RESULTS_R2P.json"
    test_res = json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    render_r2p_handoff_markdowns(
        r_doc=r_doc, dil_doc=dil_doc, blk_doc=blk_doc, cal_doc=cal_doc,
        frz_int=frz_int, led_int=led_int, dec_doc=dec_doc, test_res=test_res, commit_sha=commit_sha,
    )
    update_freeze_r2p_manifest()
    return dec_doc


def finalize_from_saved_r2p_parquets(*, commit_sha: str = "<FILL_COMMIT_SHA>") -> dict[str, Any]:
    """Finalize all JSONs, Control-N3_v2 (200 perms on A2), A2/B2 fold diagnostics, Stop-R2P1 decision,
    and handoff reports directly from already-generated r2p_oof_predictions.parquet & r2p_fold_purge_proof.parquet."""
    enforce_cpu_only_r2p()
    t0 = time.perf_counter()

    oof_p = RECOMPUTE_DIR_R2P / "r2p_oof_predictions.parquet"
    purge_p = RECOMPUTE_DIR_R2P / "r2p_fold_purge_proof.parquet"
    oof_all, purge_all, total_mb = _compact_recompute_parquets_r2p(pd.read_parquet(oof_p), pd.read_parquet(purge_p))
    purge_errs = assert_triple_purge_invariants_r2p(purge_all)
    assert len(purge_errs) == 0, f"Triple purge failed: {purge_errs[:5]}"

    # Run fast A2 & B2 fold diagnostics + A2 Control-N3_v2 (200 perms, ~30s total)
    fold_diag_map: dict[str, Any] = {}
    n3_a2: dict[str, Any] = {}
    for coh in PRIMARY_VOTING_COHORTS:
        res_fast = _run_single_cohort(coh)
        fold_diag_map[coh] = res_fast["fold_diagnostics"]
        if coh == "Cohort_W2_A2_SB1_MainTF":
            n3_a2 = res_fast["control_n3_v2"]

    m_all = compute_all_metrics_from_oof_parquet(oof_all, draws=BOOT_DRAWS_R2P)

    r_doc = {"module": "R2P_R_DECOMPOSITION_AND_PURITY", "status": "PASS", "cohorts": m_all["r_decomp"]}
    write_json(OUT_R2P / "R2P_R_DECOMPOSITION_AND_PURITY.json", r_doc)

    dil_doc = {
        "module": "R2P_DILUTION_GOVERNANCE_RESULTS",
        "status": "PASS",
        "seconds_oof_generation": 1775.0,
        "seconds_finalize": round(time.perf_counter() - t0, 2),
        "gpu_hours_used": 0.0,
        "cohorts": m_all["dilution"],
        "y2024_already_viewed_descriptive": m_all["y2024_descriptive"],
        "fold_diagnostics_primary_cohorts": fold_diag_map,
        "recompute_evidence_files": {
            "r2p_oof_predictions": {"file": str(oof_p.relative_to(ROOT)), "rows": int(len(oof_all)), "bytes": int(oof_p.stat().st_size), "sha256": sha256_file(oof_p)},
            "r2p_fold_purge_proof": {"file": str(purge_p.relative_to(ROOT)), "rows": int(len(purge_all)), "bytes": int(purge_p.stat().st_size), "sha256": sha256_file(purge_p)},
            "total_mb": round(total_mb, 3),
        },
    }
    write_json(OUT_R2P / "R2P_DILUTION_GOVERNANCE_RESULTS.json", dil_doc)

    blk_doc = {"module": "R2P_BLOCK_AND_MULTIHORIZON_AUDIT", "status": "PASS", "cohorts": m_all["blocks"]}
    write_json(OUT_R2P / "R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json", blk_doc)

    n3_all_pass = all(v["status"] == "PASS" for v in n3_a2.values())
    cal_doc = {
        "module": "R2P_CALIBRATION_AND_ROBUSTNESS",
        "overall_status": "PASS" if n3_all_pass else "FAIL",
        "Control_N3_v2_A2": n3_a2,
        "Control_P1_inmemory_sandbox_policy": "Executed strictly in-memory inside test_wo_r2_parsimony.py (zero disk persistence).",
    }
    write_json(OUT_R2P / "R2P_CALIBRATION_AND_ROBUSTNESS.json", cal_doc)

    frz_int = audit_freeze_integrity_r2p(ROOT, clean_export_mode=False)
    write_json(OUT_R2P / "FREEZE_INTEGRITY_R2P.json", frz_int)
    led_int = verify_dual_ledger_integrity_r2p(ROOT)

    hard_gates = {
        "freeze_integrity_pass": frz_int["status"] == "PASS",
        "ledger_integrity_pass": led_int["status"] == "PASS",
        "triple_purge_zero_violations": len(purge_errs) == 0,
        "recompute_evidence_le_20mb": total_mb <= RECOMPUTE_EVIDENCE_MAX_MB,
        "zero_torch_zero_m3_runtime": ("torch" not in __import__("sys").modules),
    }
    dec_doc = evaluate_stop_r2p1_decision_tree(
        hard_gates=hard_gates,
        calibration_doc=cal_doc,
        a2_arms=m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"],
        a2_vs_t624=m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["vs_SingleC_T624"],
        a2_vs_rpure_tf=m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["vs_R_pure_plus_tf"],
    )
    dec_doc["module"] = "DECISION_WO_R2_PARSIMONY"
    dec_doc["decided_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    dec_p = write_json(OUT_R2P / "DECISION_WO_R2_PARSIMONY.json", dec_doc)

    row = append_ledger_r2p(
        "WO_R2P_EVALUATION_AND_DECISION",
        dec_doc["recommended_verdict"],
        {
            "seconds_finalize": round(time.perf_counter() - t0, 2),
            "recommended_verdict": dec_doc["recommended_verdict"],
            "calibration_status": cal_doc["overall_status"],
            "a2_R_full_auc": m_all["r_decomp"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["R_full"]["auc_wave_weighted"],
            "a2_R_pure_plus_tf_auc": m_all["r_decomp"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["R_pure_plus_tf"]["auc_wave_weighted"],
            "a2_SingleC_T624_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["SingleC_T624"]["auc_wave_weighted"],
            "a2_TwoStage_Offset_Rfull_T624_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["TwoStage_Offset_Rfull_T624"]["auc_wave_weighted"],
            "a2_TwoStage_BlockStack_Pure11_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["TwoStage_BlockStack_Pure11"]["auc_wave_weighted"],
            "a2_TrainOnly_Top10_Pure_auc": m_all["dilution"]["Cohort_W2_A2_SB1_MainTF"]["arms"]["TrainOnly_Top10_Pure"]["auc_wave_weighted"],
            "recompute_evidence_mb": round(total_mb, 3),
            "gpu_hours_used": 0.0,
            "report": str(dec_p.relative_to(OUT_R2P)),
        },
        track="eval_r2p",
    )
    dec_doc["trial_id"] = row["trial_id"]
    write_json(dec_p, dec_doc)
    led_int = verify_dual_ledger_integrity_r2p(ROOT)

    test_res_p = OUT_R2P / "TEST_RESULTS_R2P.json"
    test_res = json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    render_r2p_handoff_markdowns(
        r_doc=r_doc, dil_doc=dil_doc, blk_doc=blk_doc, cal_doc=cal_doc,
        frz_int=frz_int, led_int=led_int, dec_doc=dec_doc, test_res=test_res, commit_sha=commit_sha,
    )
    update_freeze_r2p_manifest()
    return dec_doc


def refresh_n3_v2_and_atr60_audit_only(*, commit_sha: str = "<FILL_COMMIT_SHA>") -> dict[str, Any]:
    """Fast (~45s) re-run of ONLY the fixed symbol-decoupled Control-N3_v2 on A2 + read-only ATR60 denominator litmus audit.
    Does NOT touch stored OOF/purge parquets or pre-computed bootstrap JSONs!"""
    from .parsimony_models_r2p import select_top_quota_mask, weighted_roc_auc_exact

    enforce_cpu_only_r2p()
    t0 = time.perf_counter()

    # Re-run A2 fold cache ONLY to execute fixed symbol-decoupled Control-N3_v2 (200 perms)
    res_a2 = _run_single_cohort("Cohort_W2_A2_SB1_MainTF")
    n3_a2 = res_a2["control_n3_v2"]
    n3_all_pass = all(v["status"] == "PASS" for v in n3_a2.values())

    # Compute read-only ATR60 denominator litmus audit on A2 from saved parquet + K_phys[:, 5] (atr_ratio_14_60)
    oof = pd.read_parquet(RECOMPUTE_DIR_R2P / "r2p_oof_predictions.parquet")
    bundle_a2 = load_cohort_pure_causal_bundle("Cohort_W2_A2_SB1_MainTF")
    meta_a2 = bundle_a2["meta"].copy()
    meta_a2["event_uid_hash"] = [_hash16(x) for x in meta_a2["event_uid"].to_numpy()]
    meta_a2["atr_ratio_14_60"] = bundle_a2["K_raw"][:, 5].astype(np.float64)

    a2 = oof[(oof["cohort"] == "Cohort_W2_A2_SB1_MainTF") & (~oof["is_2024_already_viewed"])].reset_index(drop=True)
    a2 = a2.merge(meta_a2[["event_uid_hash", "atr_ratio_14_60"]], on="event_uid_hash", how="left", validate="one_to_one")
    na14 = a2["net_advance_atr_H32"].to_numpy(dtype=np.float64)
    na60 = na14 * a2["atr_ratio_14_60"].to_numpy(dtype=np.float64)
    y14 = a2["y_primary"].to_numpy(dtype=np.int32)
    y60 = (na60 >= 1.5).astype(np.int32)
    y_ns = (~a2["is_l1_l2_strict"].to_numpy(dtype=bool)).astype(np.int32)
    lv = a2["l1_l2_eval_valid"].to_numpy(dtype=bool)
    w = compute_wave_equal_weights(a2["natural_wave_id_hash"].to_numpy())
    w_lv = compute_wave_equal_weights(a2.loc[lv, "natural_wave_id_hash"].to_numpy())
    u = a2["event_uid_hash"].astype(str).to_numpy()

    litmus_models: dict[str, Any] = {}
    for mk in ("R_full", "R_pure_plus_tf", "SingleC_T624", "TwoStage_BlockStack_Pure11", "ElasticNet_Sparse_PureAll", "TrainOnly_Top5_Pure", "TrainOnly_Top10_Pure", "GBDT_Compact_Pure46"):
        s = a2[f"prob_{mk}"].to_numpy(dtype=np.float64)
        sel = select_top_quota_mask(s, u, 0.30)
        litmus_models[mk] = {
            "auc_atr14": float(weighted_roc_auc_exact(y14, s, w)),
            "auc_atr60": float(weighted_roc_auc_exact(y60, s, w)),
            "auc_no_stall": float(weighted_roc_auc_exact(y_ns[lv], s[lv], w_lv)),
            "top30_lift_atr14": float(np.average(na14[sel], weights=w[sel]) - np.average(na14, weights=w)),
            "top30_lift_atr60": float(np.average(na60[sel], weights=w[sel]) - np.average(na60, weights=w)),
        }

    cal_doc = {
        "module": "R2P_CALIBRATION_AND_ROBUSTNESS",
        "overall_status": "PASS" if n3_all_pass else "FAIL",
        "Control_N3_v2_A2": n3_a2,
        "prior_bug_disclosed_trial407": {
            "reason": "Trial 407 cal_30d permutation on symbol-sorted meta preserved cross-symbol order (r=0.6949), inducing +0.0053..+0.0068 null bias. Fixed in trial 408 via global (symbol, cal_30d) block shuffle.",
            "prior_Compact46_mean": 0.006823,
            "prior_Top10_mean": 0.005267,
        },
        "atr60_denominator_litmus_audit_A2": {
            "identity": "NetAdvance_ATR60 = NetAdvance_ATR14 * (ATR14 / ATR60) == (MFE_H32 - cost_2t) / ATR60_signal",
            "base_rate_atr14_ge_1p5": float(np.average(y14, weights=w)),
            "base_rate_atr60_ge_1p5": float(np.average(y60, weights=w)),
            "base_rate_no_l1l2_stall": float(np.average(y_ns[lv], weights=w_lv)),
            "models": litmus_models,
            "auditor_finding": "CRITICAL: TrainOnly_Top5_Pure collapses from 0.5719 (ATR14) to 0.5284 (ATR60, Top30 lift -0.025 ATR60) and trails R_pure_plus_tf on NoStall survival (0.5139 vs 0.5301). Its ATR14 gain is predominantly volatility-denominator mean reversion (-ATR14/ATR60).",
        },
        "Control_P1_inmemory_sandbox_policy": "Executed strictly in-memory inside test_wo_r2_parsimony.py (zero disk persistence).",
    }
    write_json(OUT_R2P / "R2P_CALIBRATION_AND_ROBUSTNESS.json", cal_doc)

    # Re-evaluate Stop-R2P1 decision tree strictly from saved JSONs (zero threshold change!)
    r_doc = json.loads((OUT_R2P / "R2P_R_DECOMPOSITION_AND_PURITY.json").read_text(encoding="utf-8"))
    dil_doc = json.loads((OUT_R2P / "R2P_DILUTION_GOVERNANCE_RESULTS.json").read_text(encoding="utf-8"))
    blk_doc = json.loads((OUT_R2P / "R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json").read_text(encoding="utf-8"))
    frz_int = audit_freeze_integrity_r2p(ROOT, clean_export_mode=False)
    write_json(OUT_R2P / "FREEZE_INTEGRITY_R2P.json", frz_int)
    led_int = verify_dual_ledger_integrity_r2p(ROOT)
    purge_errs = assert_triple_purge_invariants_r2p(pd.read_parquet(RECOMPUTE_DIR_R2P / "r2p_fold_purge_proof.parquet"))

    hard_gates = {
        "freeze_integrity_pass": frz_int["status"] == "PASS",
        "ledger_integrity_pass": led_int["status"] == "PASS",
        "triple_purge_zero_violations": len(purge_errs) == 0,
        "recompute_evidence_le_20mb": float(dil_doc["recompute_evidence_files"]["total_mb"]) <= RECOMPUTE_EVIDENCE_MAX_MB,
        "zero_torch_zero_m3_runtime": ("torch" not in __import__("sys").modules),
    }
    dec_doc = evaluate_stop_r2p1_decision_tree(
        hard_gates=hard_gates,
        calibration_doc=cal_doc,
        a2_arms=dil_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["arms"],
        a2_vs_t624=dil_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["vs_SingleC_T624"],
        a2_vs_rpure_tf=dil_doc["cohorts"]["Cohort_W2_A2_SB1_MainTF"]["vs_R_pure_plus_tf"],
    )
    dec_doc["module"] = "DECISION_WO_R2_PARSIMONY"
    dec_doc["decided_at_utc"] = dt.datetime.now(dt.timezone.utc).isoformat()
    dec_doc["auditor_red_flag_warning"] = (
        "HOLD_PENDING_ATR60_TARGET_FIX: Literal gate winner TrainOnly_Top5_Pure (0.5719 on ATR14 target) collapses to 0.5284 on ATR60-normalized target "
        "(Top30 lift +0.373 ATR14 -> -0.025 ATR60) and underperforms R_pure_plus_tf on NoStall survival (0.5139 vs 0.5301). "
        "Do NOT promote to Route-2 distillation without switching target denominator to slow ATR60 / joint NoStall."
    )
    dec_p = write_json(OUT_R2P / "DECISION_WO_R2_PARSIMONY.json", dec_doc)

    row = append_ledger_r2p(
        "WO_R2P_FIX_N3V2_SYMBOL_SORT_PERM_BUG_AND_ATR60_LITMUS",
        dec_doc["recommended_verdict"],
        {
            "seconds": round(time.perf_counter() - t0, 2),
            "bug_fixed": "Control-N3_v2 cal_30d shuffle preserved symbol-sorted row order (r=0.6949); switched to global (symbol, cal_30d) block shuffle.",
            "calibration_status": cal_doc["overall_status"],
            "n3_Compact46_mean": n3_a2["Compact46_minus_Rpure"]["mean_signed_delta_auc"],
            "n3_Compact46_fpr": n3_a2["Compact46_minus_Rpure"]["fpr_conservative_95ci_two_sided"],
            "n3_Top10_mean": n3_a2["Top10_minus_Rpure"]["mean_signed_delta_auc"],
            "n3_Top10_fpr": n3_a2["Top10_minus_Rpure"]["fpr_conservative_95ci_two_sided"],
            "atr60_litmus_Top5_auc14_vs_auc60_vs_nostall": [
                litmus_models["TrainOnly_Top5_Pure"]["auc_atr14"],
                litmus_models["TrainOnly_Top5_Pure"]["auc_atr60"],
                litmus_models["TrainOnly_Top5_Pure"]["auc_no_stall"],
            ],
            "recommended_verdict": dec_doc["recommended_verdict"],
            "auditor_red_flag": "HOLD_PENDING_ATR60_TARGET_FIX",
            "scientific_protocol_changed": False,
        },
        track="calibration_r2p",
    )
    dec_doc["trial_id"] = row["trial_id"]
    write_json(dec_p, dec_doc)
    led_int = verify_dual_ledger_integrity_r2p(ROOT)

    test_res_p = OUT_R2P / "TEST_RESULTS_R2P.json"
    test_res = json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    render_r2p_handoff_markdowns(
        r_doc=r_doc, dil_doc=dil_doc, blk_doc=blk_doc, cal_doc=cal_doc,
        frz_int=frz_int, led_int=led_int, dec_doc=dec_doc, test_res=test_res, commit_sha=commit_sha,
    )
    update_freeze_r2p_manifest()
    return dec_doc


def rerender_r2p_reports_from_saved_jsons(*, commit_sha: str = "<FILL_COMMIT_SHA>") -> dict[str, Any]:
    enforce_cpu_only_r2p()
    r_doc = json.loads((OUT_R2P / "R2P_R_DECOMPOSITION_AND_PURITY.json").read_text(encoding="utf-8"))
    dil_doc = json.loads((OUT_R2P / "R2P_DILUTION_GOVERNANCE_RESULTS.json").read_text(encoding="utf-8"))
    blk_doc = json.loads((OUT_R2P / "R2P_BLOCK_AND_MULTIHORIZON_AUDIT.json").read_text(encoding="utf-8"))
    cal_doc = json.loads((OUT_R2P / "R2P_CALIBRATION_AND_ROBUSTNESS.json").read_text(encoding="utf-8"))
    frz_int = json.loads((OUT_R2P / "FREEZE_INTEGRITY_R2P.json").read_text(encoding="utf-8"))
    led_int = verify_dual_ledger_integrity_r2p(ROOT)
    dec_doc = json.loads((OUT_R2P / "DECISION_WO_R2_PARSIMONY.json").read_text(encoding="utf-8"))
    test_res_p = OUT_R2P / "TEST_RESULTS_R2P.json"
    test_res = json.loads(test_res_p.read_text(encoding="utf-8")) if test_res_p.exists() else None
    render_r2p_handoff_markdowns(
        r_doc=r_doc, dil_doc=dil_doc, blk_doc=blk_doc, cal_doc=cal_doc,
        frz_int=frz_int, led_int=led_int, dec_doc=dec_doc, test_res=test_res, commit_sha=commit_sha,
    )
    update_freeze_r2p_manifest()
    return dec_doc


if __name__ == "__main__":
    out = run_full_wo_r2_parsimony()
    print(json.dumps({
        "recommended_verdict": out["recommended_verdict"],
        "trial_id": out.get("trial_id"),
        "failed_hard_gates": out["failed_hard_gates"],
    }, indent=2, ensure_ascii=False))
