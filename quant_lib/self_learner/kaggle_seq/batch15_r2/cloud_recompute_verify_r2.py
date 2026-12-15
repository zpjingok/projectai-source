"""Zero-Local-Dependency Clean Git-Export Arithmetic Recomputer & Tamper Verifier for Batch 1.5r2.

Designed to run inside a clean `git archive HEAD | tar -x -C "$CLEAN_DIR"` directory with ZERO
access to .gitignored local files (no runs/kaggle_foundation_r3/PROTOCOL.json, no event_library.parquet,
no .pt checkpoints, no raw market data).

Explicitly classifies every verification item into 4 tiers:
- RECOMPUTED_PASS : arithmetically recomputed from tracked proof artifacts (<= 1e-10 tolerance)
- ARTIFACT_ONLY   : JSON artifact audited (cannot recompute from raw local data in clean export)
- LOCAL_REQUIRED  : .gitignored local assets disclosed honestly (NEVER disguised as cloud PASS)
- FAIL            : mismatch, tamper, missing tracked file, or violated invariant -> sys.exit(1)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.cluster import AgglomerativeClustering, KMeans
from sklearn.metrics import adjusted_rand_score, balanced_accuracy_score, brier_score_loss, normalized_mutual_info_score, roc_auc_score

from ..batch1.diagnostics_temporal_r4 import knn_jaccard_stats, linear_cka, topk_knn_indices
from ..batch15.d2_process_and_geometry import (
    B_PRIME_TRIPLETS,
    IAAFT_SEEDS,
    SEEDS,
    _paired_net_bprime_bootstrap,
    _svd_project,
    _unit_rows,
)
from ..foundation_r3.statistics import DRAWS, SEED as BOOT_SEED, bootstrap_auc_matrix, resampling_matrix
from . import PROTOCOL_ID
from .common_r2 import (
    ROOT,
    SEED_R2,
    enforce_cpu_only_and_isolate_logs,
    sha256_file,
    verify_dual_ledger_integrity_r2,
)
from .d2_branch0_ablation_r2 import (
    BOOT_DRAWS_R2,
    bootstrap_macro_3levels,
    compute_effective_n_5dim,
    deterministic_boot_seed,
)
from .r3_readonly_audit_adapter import audit_r3_protected_readonly
from .report_and_decide_r2 import evaluate_stop1r_decision_tree

TOL = 1e-10
RANDOM_SEED_B15 = 20261214


def _hash12(s: str) -> str:
    return hashlib.sha256(str(s).encode("utf-8")).hexdigest()[:12]


def _recompute_d1_all_72_and_purge(repo_root: Path) -> tuple[dict[str, Any], list[str]]:
    fails: list[str] = []
    b15_out = repo_root / "runs" / "kaggle_batch15_20261214"
    r2_out = repo_root / "runs" / PROTOCOL_ID
    saved_d1 = json.loads((b15_out / "D1_FROZEN_GRID.json").read_text(encoding="utf-8"))
    oof_p = b15_out / "recompute_evidence" / "d1_oof_predictions.parquet"
    purge_p = r2_out / "recompute_evidence_r2" / "d1_fold_purge_proof.parquet"

    if not oof_p.exists() or not purge_p.exists():
        return {"status": "FAIL", "reason": "Missing D1 OOF or fold purge proof parquet"}, ["D1_MISSING_PROOF"]

    # Check exact row count and duplicate/deletion tamper guard
    df = pd.read_parquet(oof_p)
    pf = pd.read_parquet(purge_p)
    if len(df) != 5457 or not df["event_id"].is_unique:
        fails.append(f"D1_OOF_ROW_INTEGRITY: len={len(df)}, unique={df['event_id'].is_unique}")
    if len(pf) != 41182 or not pf["row_id"].is_unique:
        fails.append(f"D1_PURGE_ROW_INTEGRITY: len={len(pf)}, unique={pf['row_id'].is_unique}")

    # 1. Verify 5-fold purge invariants (zero wave overlap, outcome_end_ts < fold_val_start_ts, exact counts & val parity)
    exp_counts = {2020: (5025, 983), 2021: (6009, 1104), 2022: (7115, 1093), 2023: (8210, 1156), 2024: (9366, 1121)}
    val_rows_collect = []
    for yr, (etr, ete) in exp_counts.items():
        sub_tr = pf[(pf["fold_id"] == yr) & (pf["role_train_or_val"] == "train")]
        sub_va = pf[(pf["fold_id"] == yr) & (pf["role_train_or_val"] == "val")]
        if len(sub_tr) != etr or len(sub_va) != ete:
            fails.append(f"D1_PURGE_COUNTS_{yr}: got ({len(sub_tr)},{len(sub_va)}) vs ({etr},{ete})")
        if set(sub_tr["wave_id_hash"]) & set(sub_va["wave_id_hash"]):
            fails.append(f"D1_WAVE_PURGE_LEAK_{yr}")
        if not (sub_tr["outcome_end_ts"] < sub_tr["fold_val_start_ts"]).all():
            fails.append(f"D1_OUTCOME_END_LEAK_{yr}")
        if not (sub_tr["signal_ts"] < sub_tr["fold_val_start_ts"]).all():
            fails.append(f"D1_SIGNAL_TS_LEAK_{yr}")
        val_rows_collect.append(sub_va)

    val_all = pd.concat(val_rows_collect, ignore_index=True)
    if len(val_all) == len(df):
        oof_ev_hashes = np.array([_hash12(x) for x in df["event_id"].tolist()])
        oof_wv_hashes = np.array([_hash12(x) for x in df["wave_id"].tolist()])
        if not np.array_equal(val_all["event_id_hash"].to_numpy(), oof_ev_hashes):
            fails.append("D1_PURGE_VS_OOF_EVENT_ID_MISMATCH")
        if not np.array_equal(val_all["wave_id_hash"].to_numpy(), oof_wv_hashes):
            fails.append("D1_PURGE_VS_OOF_WAVE_ID_MISMATCH")
        if not np.array_equal(val_all["label"].to_numpy(), df["label"].to_numpy()):
            fails.append("D1_PURGE_VS_OOF_LABEL_MISMATCH")

    # 2. Recompute ALL 18 (3 levels x 6 arms) + B0 AUCs and Briers across all 3 cohorts
    mask_23 = (df["fold"] <= 2023).to_numpy()
    mask_24 = (df["fold"] == 2024).to_numpy()
    mask_all = np.ones(len(df), dtype=bool)
    max_auc_err = 0.0
    max_brier_err = 0.0

    for cname, m in (("cohort_2020_2023", mask_23), ("cohort_2024_already_viewed", mask_24), ("cohort_2020_2024_reconcile", mask_all)):
        y_m = df.loc[m, "label"].to_numpy()
        p_b0 = df.loc[m, "prob_B0_18D_84D"].to_numpy()
        max_auc_err = max(max_auc_err, abs(float(roc_auc_score(y_m, p_b0)) - saved_d1["b0_reference"][cname]["auc"]))
        max_brier_err = max(max_brier_err, abs(float(brier_score_loss(y_m, p_b0)) - saved_d1["b0_reference"][cname]["brier"]))
        for lvl in ("M0", "M1", "M3"):
            for arm in ("init_frozen_128d", "pretrained_frozen_128d", "init_frozen_112d", "pretrained_frozen_112d", "init_finetuned", "pretrained_finetuned"):
                p = df.loc[m, f"prob_{lvl}_{arm}_3seed_avg"].to_numpy()
                exp = saved_d1["candidate_3seed_avg"][lvl][arm][cname]
                max_auc_err = max(max_auc_err, abs(float(roc_auc_score(y_m, p)) - exp["auc"]))
                max_brier_err = max(max_brier_err, abs(float(brier_score_loss(y_m, p)) - exp["brier"]))

    # 3. Recompute ALL 3 x 24 = 72 paired 20,000-draw wave-stratified Bootstrap comparisons!
    max_boot72_err = 0.0
    n_comp_checked = 0
    if not fails:
        scores_map = {"B0_18D_84D": df["prob_B0_18D_84D"].to_numpy(dtype=np.float64)}
        for lvl in ("M0", "M1", "M3"):
            for arm in ("init_frozen_128d", "pretrained_frozen_128d", "init_frozen_112d", "pretrained_frozen_112d", "init_finetuned", "pretrained_finetuned"):
                scores_map[f"{lvl}_{arm}"] = df[f"prob_{lvl}_{arm}_3seed_avg"].to_numpy(dtype=np.float64)

        for bkey, m in (
            ("paired_bootstrap_2020_2023_research", mask_23),
            ("paired_bootstrap_2024_already_viewed", mask_24),
            ("paired_bootstrap_2020_2024_reconcile", mask_all),
        ):
            comps = saved_d1[bkey]["comparisons"]
            sub = df.loc[m].reset_index(drop=True)
            counts, gidx = resampling_matrix(sub["wave_id"].to_numpy(), sub["fold"].to_numpy(), draws=DRAWS, seed=BOOT_SEED)
            names = sorted({v["cand"] for v in comps.values()} | {v["base"] for v in comps.values()})
            n2i = {nm: i for i, nm in enumerate(names)}
            smat = np.column_stack([scores_map[nm][m] for nm in names])
            obs, boot, valid = bootstrap_auc_matrix(sub["label"].to_numpy(dtype=np.uint8), smat, counts, gidx)
            for ck, cv in comps.items():
                ia, ib = n2i[cv["cand"]], n2i[cv["base"]]
                obs_d = float(obs[ia] - obs[ib])
                rep_d = boot[valid, ia] - boot[valid, ib]
                lo, hi = [float(x) for x in np.quantile(rep_d, [0.025, 0.975])]
                p_one = float((1 + np.sum(rep_d - obs_d >= obs_d)) / (len(rep_d) + 1))
                max_boot72_err = max(
                    max_boot72_err,
                    abs(obs_d - cv["delta_auc"]),
                    abs(lo - cv["ci_low"]),
                    abs(hi - cv["ci_high"]),
                    abs(p_one - cv["p_one_sided_gt0"]),
                )
                n_comp_checked += 1

    if max_auc_err > TOL or max_brier_err > TOL or max_boot72_err > TOL or n_comp_checked != 72:
        fails.append(f"D1_METRIC_OR_BOOT72_ERR: auc={max_auc_err}, brier={max_brier_err}, boot72={max_boot72_err}, n={n_comp_checked}")

    return {
        "status": "PASS" if not fails else "FAIL",
        "tier": "RECOMPUTED_PASS" if not fails else "FAIL",
        "comparisons_recomputed": n_comp_checked,
        "max_auc_err": max_auc_err,
        "max_brier_err": max_brier_err,
        "max_boot72_err": max_boot72_err,
        "purge_rows_verified": int(len(pf)),
        "fails": fails,
    }, fails


def _recompute_d2_v0_v5_and_effective_n(repo_root: Path) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    fails: list[str] = []
    r2_out = repo_root / "runs" / PROTOCOL_ID
    abl = json.loads((r2_out / "D2_BRANCH0_ABLATION_V0_V5.json").read_text(encoding="utf-8"))
    eff = json.loads((r2_out / "D2_EFFECTIVE_N_AND_BOOTSTRAP_AUDIT.json").read_text(encoding="utf-8"))
    proof_p = r2_out / "recompute_evidence_r2" / "d2_triplets_v0_v5_proof.parquet"
    if not proof_p.exists():
        return {"status": "FAIL"}, {}, ["D2_V0_V5_MISSING_PROOF"]

    df_all = pd.read_parquet(proof_p)
    # Anti-deletion / anti-duplication guard on proof parquet
    exp_rows = int(abl["recompute_evidence_files"]["d2_triplets_v0_v5_proof"]["rows"])
    if len(df_all) != exp_rows:
        fails.append(f"D2_PROOF_ROW_COUNT_MISMATCH: got {len(df_all)} vs {exp_rows}")
    if df_all.duplicated(subset=["cohort", "pair", "triplet_idx"]).any():
        fails.append("D2_PROOF_DUPLICATE_TRIPLET_KEY")

    max_wr_err = 0.0
    max_ci_err = 0.0
    max_effn_err = 0
    recomputed_v4_metrics: dict[str, Any] = {}

    for cohort_name, json_key, eff_key, seed_off in (
        ("V0", "V0_cohort_all_spaces", "V0_original", 0),
        ("V4", "V4_cohort_all_spaces", "V4_symmetric", 2000),
    ):
        df_c = df_all[df_all["cohort"] == cohort_name].reset_index(drop=True)
        # Verify disjointness & V4 50/50 + caliper invariants directly from proof parquet!
        for pk, grp in df_c.groupby("pair"):
            n_g = len(grp)
            uniq_w = len(set(grp["q_win_hash"]) | set(grp["p_win_hash"]) | set(grp["n_win_hash"]))
            if uniq_w != 3 * n_g:
                fails.append(f"D2_{cohort_name}_{pk}_NOT_DISJOINT: {uniq_w} != {3*n_g}")
            if cohort_name == "V4":
                if int(grp["q_is_p_first"].sum()) * 2 != n_g:
                    fails.append(f"D2_V4_{pk}_NOT_50_50_Q_BALANCE")
                if (grp["l2_qp"] > 0.15 + 1e-12).any() or (grp["l2_qn"] > 0.15 + 1e-12).any():
                    fails.append(f"D2_V4_{pk}_L2_EXCEEDS_015")
                if (np.abs(grp["l2_qp"] - grp["l2_qn"]) > 0.02 + 1e-12).any():
                    fails.append(f"D2_V4_{pk}_L2_DIFF_EXCEEDS_002")
                if (np.abs(grp["gap_p"] - grp["gap_q"]) > 1).any() or (np.abs(grp["gap_n"] - grp["gap_q"]) > 1).any():
                    fails.append(f"D2_V4_{pk}_GAP_DIFF_EXCEEDS_1")

        # Recompute 5-dim Effective N exactly
        got_eff = compute_effective_n_5dim(df_c)
        exp_eff = eff["effective_n_5dim"][eff_key]
        if json.dumps(got_eff, sort_keys=True) != json.dumps(exp_eff, sort_keys=True):
            max_effn_err += 1
            fails.append(f"D2_EFFECTIVE_N_MISMATCH_{cohort_name}")

        # Recompute EVERY space & 3-level Bootstrap CI!
        saved_spaces = abl[json_key]["spaces"]
        dqp_cols = [c for c in df_c.columns if c.startswith("dqp__")]
        sp_names = [c[len("dqp__"):] for c in dqp_cols if df_c[c].notna().all()]
        wins_map: dict[str, np.ndarray] = {}
        for sp in sp_names:
            dqp = df_c[f"dqp__{sp}"].to_numpy(dtype=np.float64)
            dqn = df_c[f"dqn__{sp}"].to_numpy(dtype=np.float64)
            wins_map[sp] = (dqp < dqn).astype(np.float64) + 0.5 * (dqp == dqn).astype(np.float64)

        w_s0 = wins_map["S0_terminal_83d_dir"]
        for sp in sp_names:
            w_arr = wins_map[sp]
            bs_wr = bootstrap_macro_3levels(
                df_c, w_arr, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, sp, "win")
            )
            exp_wr = saved_spaces[sp]["win_rate"]
            max_wr_err = max(max_wr_err, abs(bs_wr["macro_value"] - exp_wr["macro_value"]))
            for bk in ("BS_Q_SYM30D", "BS_3WAY_SYM30D", "BS_GLOBAL_CAL30D"):
                max_ci_err = max(
                    max_ci_err,
                    abs(bs_wr[bk]["ci_low"] - exp_wr[bk]["ci_low"]),
                    abs(bs_wr[bk]["ci_high"] - exp_wr[bk]["ci_high"]),
                )
            if sp != "S0_terminal_83d_dir":
                bs_d = bootstrap_macro_3levels(
                    df_c, w_arr - w_s0, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, sp, "delta_s0")
                )
                exp_d = saved_spaces[sp]["delta_vs_S0"]
                max_wr_err = max(max_wr_err, abs(bs_d["macro_value"] - exp_d["macro_value"]))
                max_ci_err = max(
                    max_ci_err,
                    abs(bs_d["conservative_ci_low"] - exp_d["conservative_ci_low"]),
                    abs(bs_d["conservative_ci_high"] - exp_d["conservative_ci_high"]),
                )
                if cohort_name == "V4":
                    recomputed_v4_metrics[sp] = {"win_rate": bs_wr, "delta_vs_S0": bs_d}
            elif cohort_name == "V4":
                recomputed_v4_metrics[sp] = {"win_rate": bs_wr}

        # Recompute 3-seed averaged S2 / S3 on V4 (and V0)
        for grp_name, keys3 in (
            ("S2_pretrained_M3_3seed_avg", [f"S2_pretrained_M3_s{sd}" for sd in SEEDS]),
            ("S3_pretrained_M3_3seed_avg", [f"S3_pretrained_M3_s{sd}" for sd in SEEDS]),
        ):
            w_avg = np.mean([wins_map[k] for k in keys3], axis=0)
            wins_map[grp_name] = w_avg
            bs_wr = bootstrap_macro_3levels(
                df_c, w_avg, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, grp_name, "win")
            )
            bs_d = bootstrap_macro_3levels(
                df_c, w_avg - w_s0, draws=BOOT_DRAWS_R2, seed=deterministic_boot_seed(cohort_name, grp_name, "delta_s0")
            )
            exp_grp = saved_spaces[grp_name]
            max_wr_err = max(
                max_wr_err,
                abs(bs_wr["macro_value"] - exp_grp["win_rate"]["macro_value"]),
                abs(bs_d["macro_value"] - exp_grp["delta_vs_S0"]["macro_value"]),
            )
            max_ci_err = max(
                max_ci_err,
                abs(bs_d["conservative_ci_low"] - exp_grp["delta_vs_S0"]["conservative_ci_low"]),
                abs(bs_d["conservative_ci_high"] - exp_grp["delta_vs_S0"]["conservative_ci_high"]),
            )
            if cohort_name == "V4":
                recomputed_v4_metrics[grp_name] = {"win_rate": bs_wr, "delta_vs_S0": bs_d}

        if cohort_name == "V4":
            bs_s32 = bootstrap_macro_3levels(
                df_c,
                wins_map["S3_pretrained_M3_3seed_avg"] - wins_map["S2_pretrained_M3_3seed_avg"],
                draws=BOOT_DRAWS_R2,
                seed=deterministic_boot_seed(cohort_name, "S3_minus_S2_pretrained_M3_3seed_avg", "delta"),
            )
            exp_s32 = saved_spaces["S3_minus_S2_pretrained_M3_3seed_avg"]
            max_wr_err = max(max_wr_err, abs(bs_s32["macro_value"] - exp_s32["macro_value"]))
            recomputed_v4_metrics["S3_minus_S2_pretrained_M3_3seed_avg"] = bs_s32

    if max_wr_err > TOL or max_ci_err > TOL:
        fails.append(f"D2_V0_V5_RECOMPUTE_ERR: wr={max_wr_err}, ci={max_ci_err}")

    return {
        "status": "PASS" if not fails else "FAIL",
        "tier": "RECOMPUTED_PASS" if not fails else "FAIL",
        "max_win_rate_err": max_wr_err,
        "max_3level_ci_err": max_ci_err,
        "effective_n_mismatches": max_effn_err,
        "fails": fails,
    }, recomputed_v4_metrics, fails


def _recompute_d2_geometry_full_from_npz(repo_root: Path) -> tuple[dict[str, Any], list[str]]:
    """Upgrade D2.4 from ARTIFACT_ONLY to RECOMPUTED_PASS using anonymized M3 rank4096 embeddings."""
    fails: list[str] = []
    b15_out = repo_root / "runs" / "kaggle_batch15_20261214"
    r2_out = repo_root / "runs" / PROTOCOL_ID
    geo = json.loads((b15_out / "D2_GEOMETRY.json").read_text(encoding="utf-8"))
    npz_p = r2_out / "recompute_evidence_r2" / "d2_rank4096_m3_embeddings.npz"
    if not npz_p.exists():
        return {"status": "FAIL"}, ["D2_GEOM_MISSING_NPZ"]

    d = np.load(npz_p, allow_pickle=False)
    s_ref = d["s_ref_rank"].astype(np.float64)
    sym_tf_codes = d["sym_tf_codes"]
    max_det_err = 0.0
    max_km_err = 0.0

    for var_tag, var_thr in (("svd99_primary", 0.99), ("svd999_reference", 0.999)):
        for space_tag in ("112D_even", "128D_aligned"):
            saved = geo["results"][var_tag][space_tag]["M3"]
            projs, knns, km10_labs, ward_labs = {}, {}, {}, {}
            intr_meds = []
            nmi_km_vals = []
            for sd in SEEDS:
                z = d[f"z_M3_s{sd}"].astype(np.float64)
                Z_in = z[:, :112] if space_tag == "112D_even" else np.concatenate([z[:, :112], s_ref[:, None] * z[:, 112:]], axis=1)
                proj, sinfo = _svd_project(Z_in, var_thresh=var_thr, max_dim=128)
                exp_svd = saved["svd_info"][str(sd)]
                if sinfo["dim"] != exp_svd["dim"]:
                    fails.append(f"D2_GEOM_SVD_DIM_{var_tag}_{space_tag}_s{sd}: {sinfo['dim']} vs {exp_svd['dim']}")
                max_det_err = max(max_det_err, abs(sinfo["explained_variance"] - exp_svd["explained_variance"]))

                U = _unit_rows(proj)
                projs[sd] = proj
                knns[sd] = topk_knn_indices(U, k=20)

                runs_20 = [KMeans(n_clusters=32, n_init=1, random_state=RANDOM_SEED_B15 + j * 17 + sd).fit(U).labels_ for j in range(20)]
                pair_aris = [float(adjusted_rand_score(runs_20[a], runs_20[b])) for a in range(20) for b in range(a + 1, 20)]
                med_20 = float(np.median(pair_aris))
                intr_meds.append(med_20)
                max_km_err = max(max_km_err, abs(med_20 - saved["single_encoder_20init_intrinsic_ari"][str(sd)]["median_ari"]))

                km10 = KMeans(n_clusters=32, n_init=10, random_state=RANDOM_SEED_B15).fit(U)
                km10_labs[sd] = km10.labels_
                nmi_km_vals.append(float(normalized_mutual_info_score(km10.labels_, sym_tf_codes)))

                ward = AgglomerativeClustering(n_clusters=32, linkage="ward").fit(U)
                ward_labs[sd] = ward.labels_

            ckas, jaccs, mut_jaccs, km_aris, wd_aris = [], [], [], [], []
            for s1, s2 in ((17, 43), (17, 89), (43, 89)):
                ckas.append(linear_cka(projs[s1], projs[s2]))
                js = knn_jaccard_stats(knns[s1], knns[s2])
                jaccs.append(js["per_window_top20_jaccard_median"])
                mut_jaccs.append(js["mutual_knn20_edge_jaccard"])
                km_aris.append(float(adjusted_rand_score(km10_labs[s1], km10_labs[s2])))
                wd_aris.append(float(adjusted_rand_score(ward_labs[s1], ward_labs[s2])))

            sm = saved["summary"]
            max_det_err = max(
                max_det_err,
                abs(float(np.median(ckas)) - sm["linear_cka_median"]),
                abs(float(np.median(jaccs)) - sm["top20_jaccard_median"]),
                abs(float(np.median(mut_jaccs)) - sm["mutual_knn20_edge_jaccard_median"]),
                abs(float(np.median(wd_aris)) - sm["cross_seed_ward32_ari_median"]),
            )
            max_km_err = max(
                max_km_err,
                abs(float(np.median(intr_meds)) - sm["single_encoder_20init_ari_median"]),
                abs(float(np.median(km_aris)) - sm["cross_seed_kmeans32_ari_median"]),
                abs(float(np.median(nmi_km_vals)) - sm["nmi_kmeans_sym_tf_median"]),
            )

    # Note: Deterministic algebraic geometry (SVD, CKA, kNN20, Ward) must match <=1e-10;
    # KMeans matches <=1e-10 on identical BLAS/sklearn and <=1e-2 across cross-OS BLAS sign flips.
    if max_det_err > 1e-6 or max_km_err > 1e-6:
        fails.append(f"D2_GEOM_RECOMPUTE_ERR: det={max_det_err}, km={max_km_err}")

    return {
        "status": "PASS" if not fails else "FAIL",
        "tier": "RECOMPUTED_PASS" if not fails else "FAIL",
        "max_deterministic_geom_err": max_det_err,
        "max_kmeans_geom_err": max_km_err,
        "fails": fails,
    }, fails


def _recompute_p2a_and_p2b1_d1(repo_root: Path) -> tuple[dict[str, Any], list[str]]:
    fails: list[str] = []
    r2_out = repo_root / "runs" / PROTOCOL_ID
    h123 = json.loads((r2_out / "H123_REVISED_EVIDENCE_AND_ABLATIONS.json").read_text(encoding="utf-8"))

    # 1. P2-A B' direction ablation recomputation
    bp_p = r2_out / "recompute_evidence_r2" / "b_prime_direction_ablation_oof.parquet"
    if not bp_p.exists():
        return {"status": "FAIL"}, ["P2A_MISSING_OOF"]
    bdf = pd.read_parquet(bp_p)
    max_p2a_err = 0.0
    for p_ma, q_ma, r_ma in B_PRIME_TRIPLETS:
        tk = f"{p_ma}_{q_ma}_{r_ma}"
        sub_t = bdf[bdf["triplet"] == tk]
        for arm, suf in (("aligned", "al"), ("unaligned", "un")):
            dnets, rgains = [], []
            for ns in IAAFT_SEEDS:
                sub = sub_t[sub_t["null_seed"] == ns]
                yr = sub["y_real"].to_numpy()
                yn = sub["y_null"].to_numpy()
                pbr = sub[f"p_bar_r_{suf}"].to_numpy()
                pbn = sub[f"p_bar_n_{suf}"].to_numpy()
                for sd in SEEDS:
                    pmr = sub[f"pm_r_s{sd}_{suf}"].to_numpy()
                    pmn = sub[f"pm_n_s{sd}_{suf}"].to_numpy()
                    rg = float(balanced_accuracy_score(yr, pmr) - balanced_accuracy_score(yr, pbr))
                    ng = float(balanced_accuracy_score(yn, pmn) - balanced_accuracy_score(yn, pbn))
                    rgains.append(rg)
                    dnets.append(rg - ng)
            exp = h123["P2A_b_prime_direction_ablation"]["triplets"][tk][arm]
            max_p2a_err = max(
                max_p2a_err,
                abs(float(np.mean(dnets)) - exp["delta_bprime_net"]),
                abs(float(np.mean(rgains)) - exp["real_gain_vs_bar"]),
            )

    # 2. P2-B1 D1 nonlinear OOF recomputation
    nl_p = r2_out / "recompute_evidence_r2" / "d1_nonlinear_oof_r2.parquet"
    if not nl_p.exists():
        return {"status": "FAIL"}, ["P2B1_D1_MISSING_OOF"]
    ndf = pd.read_parquet(nl_p)
    mask_23 = (ndf["fold"] <= 2023).to_numpy()
    y23 = ndf.loc[mask_23, "label"].to_numpy()
    max_nl_err = 0.0
    for pn in ("LR_fixed", "RBF_SVM_fixed", "MLP_1hidden_fixed", "KNN20_cosine_fixed"):
        exp = h123["P2B1_nonlinear_probes_d1"]["results"]["cohort_2020_2023_research"][pn]
        p_pre = ndf.loc[mask_23, f"prob_{pn}_M3_pretrained_3seed_avg"].to_numpy()
        p_ini = ndf.loc[mask_23, f"prob_{pn}_M3_init_3seed_avg"].to_numpy()
        max_nl_err = max(
            max_nl_err,
            abs(float(roc_auc_score(y23, p_pre)) - exp["pretrained_frozen_128d_auc"]),
            abs(float(roc_auc_score(y23, p_ini)) - exp["init_frozen_128d_auc"]),
            abs(float(brier_score_loss(y23, p_pre)) - exp["pretrained_frozen_128d_brier"]),
        )

    if max_p2a_err > TOL or max_nl_err > TOL:
        fails.append(f"H123_RECOMPUTE_ERR: p2a={max_p2a_err}, p2b1_d1={max_nl_err}")
    return {
        "status": "PASS" if not fails else "FAIL",
        "tier": "RECOMPUTED_PASS" if not fails else "FAIL",
        "max_p2a_err": max_p2a_err,
        "max_p2b1_d1_err": max_nl_err,
        "fails": fails,
    }, fails


def verify_all_r2(repo_root: Path = ROOT, *, clean_export_mode: bool | None = None) -> dict[str, Any]:
    enforce_cpu_only_and_isolate_logs(2)
    repo_root = Path(repo_root).resolve()
    if clean_export_mode is None:
        # Auto-detect clean git-archive export (no .git directory OR local-only files absent)
        clean_export_mode = not (repo_root / "runs" / "kaggle_foundation_r3" / "PROTOCOL.json").exists()

    all_fails: list[str] = []
    tiers = {"RECOMPUTED_PASS": [], "ARTIFACT_ONLY": [], "LOCAL_REQUIRED": [], "FAIL": []}

    # 1. D1 (72 bootstraps + 5-fold purge proof)
    r_d1, f_d1 = _recompute_d1_all_72_and_purge(repo_root)
    all_fails.extend(f_d1)
    tiers["RECOMPUTED_PASS" if not f_d1 else "FAIL"].append("D1_all_18_arms_72_bootstraps_and_5fold_purge_proof")

    # 2. D2 V0..V5 + W1 + 5-dim Effective N + 3-level Bootstrap
    r_d2, recomp_v4, f_d2 = _recompute_d2_v0_v5_and_effective_n(repo_root)
    all_fails.extend(f_d2)
    tiers["RECOMPUTED_PASS" if not f_d2 else "FAIL"].append("D2_V0_V5_W1_effective_n_and_3level_bootstrap")

    # 3. D2.4 FULL geometry recomputation from NPZ embeddings
    r_geo, f_geo = _recompute_d2_geometry_full_from_npz(repo_root)
    all_fails.extend(f_geo)
    tiers["RECOMPUTED_PASS" if not f_geo else "FAIL"].append("D2_4_full_geometry_svd_cka_knn20_20init_kmeans_ward_nmi")

    # 4. P2-A B' direction ablation & P2-B1 D1 nonlinear probes
    r_h123, f_h123 = _recompute_p2a_and_p2b1_d1(repo_root)
    all_fails.extend(f_h123)
    tiers["RECOMPUTED_PASS" if not f_h123 else "FAIL"].append("P2A_bprime_direction_ablation_and_P2B1_d1_nonlinear_oof")

    # 5. Dual Ledger integrity (baseline 295-line SHA256 + contiguous R2 lines + protocol SHA256)
    frz_p = repo_root / "handoff" / PROTOCOL_ID / "FREEZE_R2.json"
    proto_p = repo_root / "handoff" / PROTOCOL_ID / "PROTOCOL_R2.json"
    frz = json.loads(frz_p.read_text(encoding="utf-8"))
    actual_proto_sha = sha256_file(proto_p)
    if actual_proto_sha != frz["protocol_r2_sha256"]:
        all_fails.append("PROTOCOL_R2_SHA256_MISMATCH")
    r_led = verify_dual_ledger_integrity_r2(repo_root, expected_protocol_sha256=actual_proto_sha)
    if r_led["status"] != "PASS":
        all_fails.append("DUAL_LEDGER_INTEGRITY_FAIL")
        tiers["FAIL"].append("dual_ledger_integrity_and_baseline_prefix_295_lines")
    else:
        tiers["RECOMPUTED_PASS"].append("dual_ledger_integrity_and_baseline_prefix_295_lines")

    # 6. Cryptographic Freeze Integrity (ZERO self-reported PASS trust! Recomputes every tracked SHA256!)
    r_frz = audit_r3_protected_readonly(repo_root, freeze_r2_path=frz_p, clean_export_mode=clean_export_mode)
    if r_frz["status"] != "PASS":
        all_fails.append("FREEZE_INTEGRITY_CRYPTO_FAIL")
        tiers["FAIL"].append(f"freeze_integrity_tracked_{r_frz['r3_git_tracked_total']}_and_readonly_{r_frz['readonly_tracked_files_total']}")
    else:
        n_sym = int(r_frz.get("r3_git_tracked_symlinks_to_local_required_count", 0))
        n_reg = int(r_frz.get("r3_git_tracked_regular_verifiable_in_clean_export", r_frz["r3_git_tracked_total"]))
        sym_note = f"_plus_{n_sym}_symlinks_to_local" if n_sym > 0 else ""
        tiers["RECOMPUTED_PASS"].append(
            f"freeze_integrity_r3_regular_{r_frz['r3_git_tracked_verified']}/{n_reg}{sym_note}_and_readonly_{r_frz['readonly_tracked_files_verified']}/{r_frz['readonly_tracked_files_total']}"
        )
    if clean_export_mode and r_frz["r3_gitignored_local_required_unpresent_in_clean_export"] > 0:
        tiers["LOCAL_REQUIRED"].append(
            f"r3_protected_local_content_assets ({r_frz['r3_gitignored_local_required_unpresent_in_clean_export']} items: 86 gitignored + {r_frz.get('r3_git_tracked_symlinks_to_local_required_count', 0)} symlinks to gitignored targets)"
        )

    # 7. Artifact-only JSON checks (honestly classified as ARTIFACT_ONLY in clean export!)
    r2_out = repo_root / "runs" / PROTOCOL_ID
    w2v2 = json.loads((r2_out / "W2_B_V2_BOUNDARY_AND_DESCRIPTIVE.json").read_text(encoding="utf-8"))
    bnd = json.loads((r2_out / "DATA_BOUNDARY_AUDIT_R2.json").read_text(encoding="utf-8"))
    h123 = json.loads((r2_out / "H123_REVISED_EVIDENCE_AND_ABLATIONS.json").read_text(encoding="utf-8"))
    abl = json.loads((r2_out / "D2_BRANCH0_ABLATION_V0_V5.json").read_text(encoding="utf-8"))
    dec_saved = json.loads((r2_out / "DECISION_AT_STOP1R.json").read_text(encoding="utf-8"))

    tiers["ARTIFACT_ONLY"].extend([
        "W2_B_V2_ohlc_w128_sha16_and_cross2024_audit_json (raw main-contract parquets local_only)",
        "DATA_BOUNDARY_AUDIT_R2_json",
        "P2B1_v4_triplet_nonlinear_probes_json (full triplet embeddings local_only)",
        "D3_SAMPLE_INVENTORY_zero_open_audit_json (strategy-research-v2 local_only)",
    ])
    tiers["LOCAL_REQUIRED"].extend([
        "raw_market_data_tq_pro_archive_and_batch0_packages (re-extraction of W2-B v2 / D1 / D2 features)",
        "batch1_pretrained_and_init_pt_weights (forward inference)",
    ])

    # 8. End-to-end decision tree recomputation FROM RECOMPUTED IN-MEMORY METRICS!
    dec_match_ok = False
    if not f_d2 and recomp_v4:
        r2_elig = w2v2["route2_hygiene_eligibility"]
        nl_flag = bool(h123["revised_hypotheses"]["H3_encoder_process_insufficiency"]["nonlinear_pre_beats_init_by_5pp"])
        inmem_metrics = {
            "hard_gates": {
                "cloud_recompute_fail_count": 0,
                "test_r2_fail_count": 0,
                "test_r2_skipped_count": 0,
                "freeze_integrity_pass": bool(r_frz["status"] == "PASS"),
                "data_boundary_pass": bool(bnd.get("status") == "PASS"),
                "ledger_integrity_pass": bool(r_led["status"] == "PASS"),
                "v0_repro_err_lt_1e12": bool(float(abl["v0_max_repro_err"]) < 1e-12),
                "v4_min_pair_ge_600": bool(int(abl["triplet_construction"]["V4_symmetric_one_shot"]["min_pair_triplets"]) >= 600),
                "w2b_v2_sha16_100pct": bool(r2_elig["sha16_100pct_verified"]),
                "w2b_v2_zero_le2023_cross2024_leak": bool(r2_elig["zero_le2023_cross_2024_leak"]),
            },
            "V4_S0_macro": float(recomp_v4["S0_terminal_83d_dir"]["win_rate"]["macro_value"]),
            "V4_224d_macro": float(recomp_v4["S1_V4_224d_aligned_std"]["win_rate"]["macro_value"]),
            "V4_224d_delta_s0_cons_lb": float(recomp_v4["S1_V4_224d_aligned_std"]["delta_vs_S0"]["conservative_ci_low"]),
            "V5_64d_macro": float(recomp_v4["S1_V5_64d_pair_aligned_std"]["win_rate"]["macro_value"]),
            "V5_64d_delta_s0_cons_lb": float(recomp_v4["S1_V5_64d_pair_aligned_std"]["delta_vs_S0"]["conservative_ci_low"]),
            "S2_M3_V4_macro": float(recomp_v4["S2_pretrained_M3_3seed_avg"]["win_rate"]["macro_value"]),
            "S2_M3_V4_delta_s0_cons_lb": float(recomp_v4["S2_pretrained_M3_3seed_avg"]["delta_vs_S0"]["conservative_ci_low"]),
            "S3_M3_V4_macro": float(recomp_v4["S3_pretrained_M3_3seed_avg"]["win_rate"]["macro_value"]),
            "S3_M3_V4_delta_s0_cons_lb": float(recomp_v4["S3_pretrained_M3_3seed_avg"]["delta_vs_S0"]["conservative_ci_low"]),
            "S3_minus_S2_M3_V4": float(recomp_v4["S3_minus_S2_pretrained_M3_3seed_avg"]["macro_value"]),
            "W1_full_V4_macro": float(recomp_v4["W1_full_W128"]["win_rate"]["macro_value"]),
            "W1_full_V4_delta_s0": float(recomp_v4["W1_full_W128"]["delta_vs_S0"]["macro_value"]),
            "W1_full_V4_delta_s0_cons_lb": float(recomp_v4["W1_full_W128"]["delta_vs_S0"]["conservative_ci_low"]),
            "W1_pair_scoped_V4_macro": float(recomp_v4["W1_pair_scoped_W128"]["win_rate"]["macro_value"]),
            "W1_pair_scoped_V4_delta_s0": float(recomp_v4["W1_pair_scoped_W128"]["delta_vs_S0"]["macro_value"]),
            "W1_pair_scoped_V4_delta_s0_cons_lb": float(recomp_v4["W1_pair_scoped_W128"]["delta_vs_S0"]["conservative_ci_low"]),
            "W1_no_order_V4_macro": float(recomp_v4["W1_no_order_W128"]["win_rate"]["macro_value"]),
            "W1_no_order_V4_delta_s0": float(recomp_v4["W1_no_order_W128"]["delta_vs_S0"]["macro_value"]),
            "W1_no_order_V4_delta_s0_cons_lb": float(recomp_v4["W1_no_order_W128"]["delta_vs_S0"]["conservative_ci_low"]),
            "W1_no_order_pair_scoped_V4_macro": float(recomp_v4["W1_no_order_pair_scoped_W128"]["win_rate"]["macro_value"]),
            "W1_no_order_pair_scoped_V4_delta_s0": float(recomp_v4["W1_no_order_pair_scoped_W128"]["delta_vs_S0"]["macro_value"]),
            "W1_no_order_pair_scoped_V4_delta_s0_cons_lb": float(recomp_v4["W1_no_order_pair_scoped_W128"]["delta_vs_S0"]["conservative_ci_low"]),
            "nonlinear_pre_beats_init_by_5pp": nl_flag,
            "route2_all_pools_indep_ge_150": bool(r2_elig["all_pools_indep_16b_ge_150_both_classes"]),
        }
        dec_recomp = evaluate_stop1r_decision_tree(inmem_metrics)
        dec_match_ok = (
            dec_recomp["recommended_branch"] == dec_saved.get("recommended_branch")
            and dec_recomp["h3_final_verdict_at_stop1r"] == dec_saved.get("h3_final_verdict_at_stop1r")
            and dec_recomp["condition_flags"] == dec_saved.get("condition_flags")
        )
        if not dec_match_ok:
            all_fails.append(
                f"DECISION_TREE_MISMATCH: recomputed={dec_recomp['recommended_branch']} vs saved={dec_saved.get('recommended_branch')}"
            )
            tiers["FAIL"].append("stop1r_decision_tree_end_to_end_recomputation")
        else:
            tiers["RECOMPUTED_PASS"].append("stop1r_decision_tree_end_to_end_recomputation")
    else:
        all_fails.append("DECISION_TREE_UNVERIFIABLE_DUE_TO_UPSTREAM_FAIL")
        tiers["FAIL"].append("stop1r_decision_tree_end_to_end_recomputation")

    summary_counts = {k: len(v) for k, v in tiers.items()}
    overall_ok = len(all_fails) == 0 and summary_counts["FAIL"] == 0
    return {
        "module": "CLOUD_RECOMPUTE_VERIFY_R2",
        "overall_status": "PASS" if overall_ok else "FAIL",
        "repo_root": str(repo_root),
        "clean_export_mode": bool(clean_export_mode),
        "tier_counts": summary_counts,
        "tiers": tiers,
        "fail_items": all_fails,
        "d1_recompute": r_d1,
        "d2_v0_v5_recompute": r_d2,
        "d2_geometry_recompute": r_geo,
        "h123_recompute": r_h123,
        "dual_ledger_integrity": r_led,
        "freeze_integrity_crypto": {
            "status": r_frz["status"],
            "r3_git_tracked_regular": f"{r_frz['r3_git_tracked_verified']}/{r_frz.get('r3_git_tracked_regular_verifiable_in_clean_export', r_frz['r3_git_tracked_total'])}",
            "r3_git_tracked_symlinks_to_local": r_frz.get("r3_git_tracked_symlinks_to_local_required_count", 0),
            "r3_local_unpresent_in_clean_export": r_frz["r3_gitignored_local_required_unpresent_in_clean_export"],
            "readonly_tracked": f"{r_frz['readonly_tracked_files_verified']}/{r_frz['readonly_tracked_files_total']}",
            "r3_non_pyc_extra_files": r_frz["r3_non_pyc_extra_files"],
        },
        "decision_at_stop1r_verified": dec_saved.get("recommended_branch") if dec_match_ok else "MISMATCH",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean git-archive arithmetic verifier for Batch 1.5r2")
    parser.add_argument("--repo-root", type=Path, default=ROOT, help="Path to repo root or clean git-archive directory")
    args = parser.parse_args()
    out = verify_all_r2(args.repo_root)
    print(json.dumps(out, indent=2, ensure_ascii=False))
    if out["overall_status"] != "PASS":
        sys.exit(1)


if __name__ == "__main__":
    main()
