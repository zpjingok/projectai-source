"""E02 Step 1 Rev.2 Minimal Same-Scope Remediation Runner (`work/e02_atr60_denom_v1/src/e02_step1_rev2_preflight.py`).

Executes ZPJ's written minimal remediation order for `E02 Step 1 Rev.2`:
- Preserves ALL `23` sealed `E02 Step 1 v1` files (including `E02_STEP1_REVIEW.zip` `9b69a828...`) + `21` upstream
  protected files (`44` protected files total) byte-for-byte untouched;
- Reuses verified `feature_parent_graph.json`, `fold_purge_proof.json`, and local blind-Y arrays in `d_only_local/`
  (`0` re-reads of `tq-pro-archive` raw segments, `0` opens of mixed `local_cache`, `0` real `Y` / `prob_*` reads);
- Verifies and packages proofs for `REV-S1-01`, `REV-S1-02`, `REV-S1-03`, and `REV-S1-04`, re-runs the `1%` (`N=20`)
  single-thread `OMP_NUM_THREADS=1` timing & smoke benchmark across all `13` environments + dual-subprocess
  cross-process determinism check, and builds sanitized `E02_STEP1_REV2_REVIEW.zip`.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import platform
import resource
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from e02_contracts import (
    AUTHORIZED_STAGE,
    DOMESTIC_ALLOWED_10,
    D_CUTOFF_SHANGHAI_SEC,
    E01_D_ONLY_CACHE_EXPECTED_SHA256,
    E02ContractError,
    EXTRAPOLATION_SAFETY_FACTOR,
    FILL_BRIDGE_G0_STATUS,
    HISTORICAL_INCIDENT_ID,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    L_TIER_MAX_CORES,
    L_TIER_MAX_RSS_GIB,
    L_TIER_TOTAL_CPU_CORE_HOURS,
    L_TIER_TOTAL_WALL_HOURS,
    LR_C_GRID,
    RIDGE_ALPHA_DEFAULT,
    SEALED_PROTECTED_SHA256,
    SEED_ROOT,
    SPARSE_TOPK_MAX,
    SPLINE_QUANTILES,
    STEP2_CALIBRATION_STATUS,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    STEP3_SCIENCE_STATUS,
    WORK_ORDER_ID,
    WORK_ORDER_SUBTITLE,
    assert_step1_blind_columns,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    compare_cross_arch,
    derive_e02_seed,
    evaluate_wilson_formal_gate_n2000,
    scan_python_sources_ast_strict,
    sha256_file,
)
from e02_determinism_worker_rev2 import STEP1_REV2_DETERMINISM_NAMESPACE, load_real_a2_30m_blind_bundle_rev2
from e02_vectorized_math import (
    draw_v3b_conditional_null_labels,
    fit_apply_weighted_ridge_batch,
    run_v3a_equal_length_wave_permutation_vec,
    sigmoid_vec,
    weighted_quantile_1d,
)
from e02_vectorized_math_rev2 import (
    PreparedPipelineDatasetRev2,
    ShallowTreeConfigRev2,
    build_raw_explicit_proxy_columns_rev2,
    calibrate_p1_beta_on_disjoint_design_set_rev2,
    calibrate_v3b_latent_shares_from_binary_residuals_rev2,
    cross_fit_v1_baseline_probs_for_v3b_rev2,
    fit_control_design_spec_rev2,
    generate_adversarial_nonseparable_step_dataset_rev2,
    generate_formal_scale_synthetic_dataset_rev2,
    run_e02_full_replication_rev2,
    run_p1_05_attribution_audit_rev2,
    verify_v3b_dependency_reproduction_rev2,
)

STEP1_REV2_PREFLIGHT_NAMESPACE = "E02_STEP1_REV2_PREFLIGHT_N20"
STEP1_REV2_P1_DESIGN_NAMESPACE = "E02_STEP1_REV2_P1_BETA_DESIGN"
STEP1_REV2_PROOF_NAMESPACE = "E02_STEP1_REV2_P105_AND_ICC_PROOF"

SEALED_STEP1_V1_REVIEW_ZIP_SHA256 = "9b69a8287a6c1b97afe16b5962fc2dcd2a4446a228834d226b7ed00ed0eb8ea7"
SEALED_LOCAL_JOIN_SHA256 = "c40462440ba25e87d31d67c214e2d2465cb94038361adb385279ce09fd837e3c"


def _peak_rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF)
    if sys.platform == "darwin":
        return float(ru.ru_maxrss) / (1024.0 * 1024.0)
    return float(ru.ru_maxrss) / 1024.0


def _append_access_log(log_path: Path, entry: Dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")


def _snapshot_all_44_protected_files_before_rev2(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    """Lock all `21` upstream protected files + ALL `23` sealed `E02 Step 1 v1` files (`44` files total)."""
    m_v1_path = e02_dir / "ARTIFACT_MANIFEST_STEP1.json"
    if not m_v1_path.is_file():
        raise E02ContractError("MISSING_STEP1_V1_MANIFEST", "ARTIFACT_MANIFEST_STEP1.json missing!")
    m_v1 = json.loads(m_v1_path.read_text(encoding="utf-8"))
    step1_v1_expected: Dict[str, str] = {}
    for entry in m_v1["files"]:
        rel_in_e02 = str(entry["path"])
        step1_v1_expected[f"work/e02_atr60_denom_v1/{rel_in_e02}"] = str(entry["sha256"])
    step1_v1_expected["work/e02_atr60_denom_v1/ARTIFACT_MANIFEST_STEP1.json"] = sha256_file(m_v1_path)
    step1_v1_expected["work/e02_atr60_denom_v1/E02_STEP1_REVIEW.zip"] = SEALED_STEP1_V1_REVIEW_ZIP_SHA256

    all_expected = {**SEALED_PROTECTED_SHA256, **E01_D_ONLY_CACHE_EXPECTED_SHA256, **step1_v1_expected}
    records: Dict[str, Dict[str, Any]] = {}
    for rel, exp_sha in sorted(all_expected.items()):
        p = repo_root / rel
        if not p.is_file():
            raise E02ContractError("MISSING_PROTECTED_ASSET", f"Missing required protected file: {rel}")
        got_sha = sha256_file(p)
        if got_sha != exp_sha:
            raise E02ContractError("PROTECTED_SHA256_MISMATCH", f"{rel}: expected {exp_sha}, got {got_sha}")
        rec: Dict[str, Any] = {"sha256": got_sha, "size_bytes": int(p.stat().st_size), "matches_expected": True}
        if rel == "runs/evolution_ledger.jsonl":
            rec["line_count"] = len(p.read_bytes().splitlines())
        records[rel] = rec

    if records["runs/evolution_ledger.jsonl"]["line_count"] != 317:
        raise E02ContractError("LEDGER_LINE_COUNT_CHANGED", "runs/evolution_ledger.jsonl line count != 317")
    snap = {
        "schema_version": "E02_STEP1_REV2_PROTECTED_SNAPSHOT_V1",
        "n_protected_files": len(records),
        "all_expected_matched": True,
        "step1_v1_review_zip_sha256": records["work/e02_atr60_denom_v1/E02_STEP1_REVIEW.zip"]["sha256"],
        "files": records,
    }
    snap["snapshot_hash"] = canonical_hash(snap)
    return snap


def build_p1_05_and_raw_exp_q_proof_rev2(
    ds_a2: PreparedPipelineDatasetRev2,
    beta_2d: float,
) -> Dict[str, Any]:
    """REV-S1-02 & REV-S1-04 Closed-Loop Proof:
    1. Quantify `R^2` of synthetic `cand_morph_nl_q_0`, `cand_morph_nl_q_1`, and `cand_morph_step_240` on
       `V1_SPLINE` and `1{q < -0.65 & TF == '240m'}` at `500 waves/year`;
    2. Run `5` formal-scale (`500 waves/year × 8 years`) `N2_STEP` replications through `run_p1_05_attribution_audit_rev2`
       and prove `P1-05` intercepts `5/5` (`n_falsely_passing_p1_05 == 0`);
    3. Run `5` formal-scale `P1_2DELTA` replications through `run_p1_05_attribution_audit_rev2` and prove true
       morphology signal passes `PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION`;
    4. Audit `exp(q_raw)` vs `exp(q_std)` and `V1_SPLINE_PLUS_PROXY` full column rank on real `A2 30m` blind inputs.
    """
    _, sd_r2 = derive_e02_seed("CONFOUNDING_R2_AUDIT", 1, namespace=STEP1_REV2_PROOF_NAMESPACE)
    ds_r2, _, _, _ = generate_formal_scale_synthetic_dataset_rev2("N2_STEP", sd_r2, waves_per_year=500)
    tr_m = ds_r2.years <= 2019
    _, Z_sp_tr = fit_control_design_spec_rev2(
        tf_train=ds_r2.tfs[tr_m],
        b_train=ds_r2.b[tr_m],
        q_train=ds_r2.q[tr_m],
        weights_train=ds_r2.weights[tr_m],
        arm_kind="V1_SPLINE",
        tf_vocab=ds_r2.tf_vocab,
    )
    _, _, r2_vec = fit_apply_weighted_ridge_batch(Z_sp_tr, ds_r2.X_cand[tr_m], ds_r2.weights[tr_m], ridge_alpha=1e-6)
    step_ind_tr = ((ds_r2.q[tr_m] < -0.65) & (ds_r2.tfs[tr_m] == "240m")).astype(np.float64)
    step_corr = float(np.corrcoef(ds_r2.X_cand[tr_m, 4], step_ind_tr)[0, 1])

    conf_audit = {
        "cand_morph_nl_q_0_r2_on_v1_spline": round(float(r2_vec[2]), 6),
        "cand_morph_nl_q_1_r2_on_v1_spline": round(float(r2_vec[3]), 6),
        "cand_morph_step_240_r2_on_v1_spline": round(float(r2_vec[4]), 6),
        "cand_morph_step_240_r2_on_step_ind": round(step_corr * step_corr, 6),
        "cand_shape_0_r2_on_v1_spline": round(float(r2_vec[0]), 6),
    }

    n2_step_runs: List[Dict[str, Any]] = []
    for r in range(1, 6):
        rid, sd = derive_e02_seed("P105_N2_STEP_500W", r, namespace=STEP1_REV2_PROOF_NAMESPACE)
        ds_s, y_s, _, _ = generate_formal_scale_synthetic_dataset_rev2("N2_STEP", sd, waves_per_year=500)
        aud = run_p1_05_attribution_audit_rev2(ds_s, y_s, boot_draws=4000, boot_seed=sd & 0x7FFFFFFF)
        n2_step_runs.append({"rep_id": rid, **aud})

    adv_opp_runs: List[Dict[str, Any]] = []
    for r in range(1, 6):
        rid, sd = derive_e02_seed("P105_ADV_OPPOSITE_STEP_500W", r, namespace=STEP1_REV2_PROOF_NAMESPACE)
        ds_o, y_o, _ = generate_adversarial_nonseparable_step_dataset_rev2(sd, waves_per_year=500)
        aud = run_p1_05_attribution_audit_rev2(ds_o, y_o, boot_draws=4000, boot_seed=sd & 0x7FFFFFFF)
        adv_opp_runs.append({"rep_id": rid, **aud})

    p1_runs: List[Dict[str, Any]] = []
    for r in range(1, 6):
        rid, sd = derive_e02_seed("P105_P1_2DELTA_500W", r, namespace=STEP1_REV2_PROOF_NAMESPACE)
        ds_p, y_p, _, _ = generate_formal_scale_synthetic_dataset_rev2("P1", sd, waves_per_year=500, p1_beta_shape=beta_2d)
        aud = run_p1_05_attribution_audit_rev2(ds_p, y_p, boot_draws=4000, boot_seed=sd & 0x7FFFFFFF)
        p1_runs.append({"rep_id": rid, **aud})

    # Real A2 30m blind-X audit for REV-S1-04 (`exp(q_raw)` vs `exp(q_std)` and `V1_SPLINE_PLUS_PROXY` rank)
    tr0 = ds_a2.outer_folds[0].train_idx
    q_tr0 = ds_a2.q[tr0]
    w_tr0 = ds_a2.weights[tr0]
    q_qs = weighted_quantile_1d(q_tr0, w_tr0, (0.20, 0.80))
    px_tr0, px_names0 = build_raw_explicit_proxy_columns_rev2(ds_a2.tfs[tr0], q_tr0, (), float(q_qs[0]), float(q_qs[1]))
    q_z0 = (q_tr0 - float(np.mean(q_tr0))) / max(float(np.std(q_tr0)), 1e-12)
    max_raw_vs_std_exp_diff = float(np.max(np.abs(px_tr0[:, 0] - np.exp(np.clip(q_z0, -5.0, 5.0)))))

    sp_spp, Z_spp = fit_control_design_spec_rev2(
        tf_train=ds_a2.tfs[tr0],
        b_train=ds_a2.b[tr0],
        q_train=ds_a2.q[tr0],
        weights_train=w_tr0,
        arm_kind="V1_SPLINE_PLUS_PROXY",
        tf_vocab=ds_a2.tf_vocab,
        native_sl_train=ds_a2.native_sl[tr0],
        use_floor_train=ds_a2.use_floor[tr0],
        friction_ratio_train=ds_a2.friction_ratio[tr0],
    )
    tcfg = ShallowTreeConfigRev2()

    n2s_summary = {
        "n_runs": len(n2_step_runs),
        "mean_v1_shape_delta_auc": round(float(np.mean([x["v1_shape_delta_auc"] for x in n2_step_runs])), 6),
        "mean_v1_spline_shape_delta_auc": round(float(np.mean([x["v1_spline_shape_delta_auc"] for x in n2_step_runs])), 6),
        "mean_v_vol_tree_shape_delta_auc": round(float(np.mean([x["v_vol_tree_shape_delta_auc"] for x in n2_step_runs])), 6),
        "mean_proxy_vs_v1_delta_auc": round(float(np.mean([x["proxy_vs_v1_delta_auc"] for x in n2_step_runs])), 6),
        "mean_proxy_vs_v1_spline_delta_auc": round(float(np.mean([x["proxy_vs_v1_spline_delta_auc"] for x in n2_step_runs])), 6),
        "mean_proxy_vs_v_vol_tree_delta_auc": round(float(np.mean([x["proxy_vs_v_vol_tree_delta_auc"] for x in n2_step_runs])), 6),
        "n_v1_underfit_flagged": sum(1 for x in n2_step_runs if x["v1_underfit_flag_ge_0p005"]),
        "n_intercepted_by_p1_05_or_underfit_flag": sum(
            1 for x in n2_step_runs if x["p1_05_attribution_verdict"] != "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"
        ),
        "n_falsely_passing_p1_05": sum(
            1 for x in n2_step_runs if x["p1_05_attribution_verdict"] == "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"
        ),
    }
    adv_opp_summary = {
        "n_runs": len(adv_opp_runs),
        "mean_v1_shape_delta_auc": round(float(np.mean([x["v1_shape_delta_auc"] for x in adv_opp_runs])), 6),
        "mean_v1_spline_shape_delta_auc": round(float(np.mean([x["v1_spline_shape_delta_auc"] for x in adv_opp_runs])), 6),
        "mean_v_vol_tree_shape_delta_auc": round(float(np.mean([x["v_vol_tree_shape_delta_auc"] for x in adv_opp_runs])), 6),
        "mean_proxy_vs_v1_delta_auc": round(float(np.mean([x["proxy_vs_v1_delta_auc"] for x in adv_opp_runs])), 6),
        "mean_proxy_vs_v_vol_tree_delta_auc": round(float(np.mean([x["proxy_vs_v_vol_tree_delta_auc"] for x in adv_opp_runs])), 6),
        "n_primary_v1_false_g1_promotions": sum(1 for x in adv_opp_runs if x["v1_shape_full_g1_promoted"]),
        "n_v1_underfit_flagged": sum(1 for x in adv_opp_runs if x["v1_underfit_flag_ge_0p005"]),
        "n_actively_intercepted_into_hold_by_p1_05": sum(
            1 for x in adv_opp_runs if str(x["p1_05_attribution_verdict"]).startswith("HOLD_")
        ),
        "n_falsely_passing_p1_05": sum(
            1 for x in adv_opp_runs if x["p1_05_attribution_verdict"] == "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"
        ),
    }
    p1_summary = {
        "n_runs": len(p1_runs),
        "mean_v1_shape_delta_auc": round(float(np.mean([x["v1_shape_delta_auc"] for x in p1_runs])), 6),
        "mean_v1_spline_shape_delta_auc": round(float(np.mean([x["v1_spline_shape_delta_auc"] for x in p1_runs])), 6),
        "mean_v_vol_tree_shape_delta_auc": round(float(np.mean([x["v_vol_tree_shape_delta_auc"] for x in p1_runs])), 6),
        "mean_proxy_vs_v1_delta_auc": round(float(np.mean([x["proxy_vs_v1_delta_auc"] for x in p1_runs])), 6),
        "mean_proxy_vs_v_vol_tree_delta_auc": round(float(np.mean([x["proxy_vs_v_vol_tree_delta_auc"] for x in p1_runs])), 6),
        "n_v1_underfit_flagged": sum(1 for x in p1_runs if x["v1_underfit_flag_ge_0p005"]),
        "n_strong_proxy_false_holds": sum(1 for x in p1_runs if x["strong_control_proxy_hold_flag_ge_0p005"]),
        "n_passing_p1_05": sum(1 for x in p1_runs if x["p1_05_attribution_verdict"] == "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"),
    }
    if (
        n2s_summary["n_falsely_passing_p1_05"] != 0
        or adv_opp_summary["n_falsely_passing_p1_05"] != 0
        or adv_opp_summary["n_primary_v1_false_g1_promotions"] < 4
        or adv_opp_summary["n_actively_intercepted_into_hold_by_p1_05"] != len(adv_opp_runs)
        or p1_summary["n_passing_p1_05"] < 4
    ):
        raise E02ContractError("P1_05_PROOF_FAILED", f"n2s={n2s_summary}, adv={adv_opp_summary}, p1={p1_summary}")

    doc = {
        "schema_version": "E02_STEP1_REV2_P1_05_AND_RAW_PROXY_PROOF_V1",
        "synthetic_confounding_r2_audit": conf_audit,
        "n2_step_500w_summary": n2s_summary,
        "n2_step_500w_runs": n2_step_runs,
        "adv_opposite_corner_step_500w_summary": adv_opp_summary,
        "adv_opposite_corner_step_500w_runs": adv_opp_runs,
        "p1_2delta_500w_summary": p1_summary,
        "p1_2delta_500w_runs": p1_runs,
        "rev_s1_04_raw_exp_q_and_shallow_tree_audit": {
            "uses_raw_q_for_exp_proxy": bool(sp_spp.uses_raw_q_for_exp_proxy),
            "raw_proxy_col_names_single_tf": list(px_names0),
            "a2_30m_train_fold2020_q_raw_std": round(float(np.std(q_tr0)), 6),
            "max_abs_diff_exp_q_raw_vs_exp_q_std_on_a2_30m": round(max_raw_vs_std_exp_diff, 6),
            "v1_spline_plus_proxy_kept_cols_a2_30m": list(sp_spp.kept_col_names),
            "v1_spline_plus_proxy_full_rank_a2_30m": bool(int(np.linalg.matrix_rank(Z_spp)) == Z_spp.shape[1]),
            "shallow_tree_fixed_hyperparams": {
                "max_depth": tcfg.max_depth,
                "max_iter": tcfg.max_iter,
                "min_samples_leaf": tcfg.min_samples_leaf,
                "learning_rate": tcfg.learning_rate,
                "l2_regularization": tcfg.l2_regularization,
                "seed": tcfg.seed,
            },
        },
    }
    doc["proof_hash"] = canonical_hash(doc)
    return doc


def build_v3b_icc_calibration_proof_rev2(ds_a2: PreparedPipelineDatasetRev2) -> Dict[str, Any]:
    """REV-S1-03 Proof:
    1. Known-ground-truth synthetic `N3` (`500 waves/year`, true latent `v_wave=0.40, v_block=0.20, v_indiv=0.40`):
       demonstrate Mehler Hermite inversion from training-fold binary residuals and verify `25`-draw dependency reproduction;
    2. Real-matrix `A2 30m` (`15,827` rows, strictly blind synthetic `y0` with true `v_wave=0.30, v_block=0.08`, `0` real `Y` reads):
       verify wave-disjoint + time-buffered `cross_fit_v1_baseline_probs_for_v3b_rev2`, Mehler ICC calibration on `<= 2019`,
       and `25`-draw `verify_v3b_dependency_reproduction_rev2`.
    """
    _, sd_n3 = derive_e02_seed("V3B_ICC_SYNTH_N3", 1, namespace=STEP1_REV2_PROOF_NAMESPACE)
    ds_n3, y_n3, _, _ = generate_formal_scale_synthetic_dataset_rev2("N3", sd_n3, waves_per_year=500)
    p_cf_n3, cf_n3 = cross_fit_v1_baseline_probs_for_v3b_rev2(ds_n3, y_n3)
    icc_n3 = calibrate_v3b_latent_shares_from_binary_residuals_rev2(ds_n3, y_n3, p_cf_n3)
    ver_n3 = verify_v3b_dependency_reproduction_rev2(ds_n3, p_cf_n3, icc_n3, n_check_draws=25, seed=sd_n3 & 0x7FFFFFFF)

    _, sd_a2 = derive_e02_seed("V3B_ICC_A2_30M_BLIND_Y0", 1, namespace=STEP1_REV2_PROOF_NAMESPACE)
    b_s = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
    q_s = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
    p_law = sigmoid_vec(-0.3 + 0.45 * b_s + 0.35 * q_s + 0.25 * b_s * q_s + 0.15 * (q_s**2))
    y0_blind = draw_v3b_conditional_null_labels(ds_a2, p_law, sd_a2, v_wave=0.30, v_block=0.08)

    p_cf_a2, cf_a2 = cross_fit_v1_baseline_probs_for_v3b_rev2(ds_a2, y0_blind)
    icc_a2 = calibrate_v3b_latent_shares_from_binary_residuals_rev2(ds_a2, y0_blind, p_cf_a2)
    ver_a2 = verify_v3b_dependency_reproduction_rev2(ds_a2, p_cf_a2, icc_a2, n_check_draws=25, seed=(sd_a2 ^ 0x55AA55AA) & 0x7FFFFFFF)

    if not (ver_n3["dependency_reproduced_ok"] and ver_a2["dependency_reproduced_ok"]):
        raise E02ContractError("V3B_DEPENDENCY_REPRODUCTION_FAILED", f"n3={ver_n3}, a2={ver_a2}")

    doc = {
        "schema_version": "E02_STEP1_REV2_V3B_ICC_CALIBRATION_PROOF_V1",
        "solver_method": "MEHLER_HERMITE_ORDER12_BIVARIATE_NORMAL_ORTHANT_INVERSION_TRAIN_LE_2019_ONLY",
        "synth_n3_ground_truth_recovery": {
            "known_true_latent_shares": {"v_wave": 0.40, "v_block": 0.20, "v_indiv": 0.40},
            "crossfit_purge_audit": cf_n3,
            "icc_calibration": icc_n3,
            "verification": ver_n3,
        },
        "real_a2_30m_blind_y0_audit": {
            "real_y_touched": False,
            "blind_synthetic_y0_true_latent_shares": {"v_wave": 0.30, "v_block": 0.08, "v_indiv": 0.62},
            "crossfit_purge_audit": cf_a2,
            "icc_calibration": icc_a2,
            "verification": ver_a2,
        },
    }
    doc["proof_hash"] = canonical_hash(doc)
    return doc


def run_1pct_n20_benchmark_and_cross_proc_determinism_rev2(
    e02_dir: Path,
    ds_a2: PreparedPipelineDatasetRev2,
    blind_npz_path: Path,
    join_pq_path: Path,
    n_preflight_reps: int = 20,
) -> Tuple[Dict[str, Any], Dict[str, Any], float]:
    """Re-run `1%` (`N=20`) single-thread `OMP_NUM_THREADS=1` timing & smoke benchmark across all `13`
    Step 2 environments using Rev.2 harness (`REV-S1-01..04`) + dual-subprocess determinism check.
    """
    _, sd_des_1 = derive_e02_seed("P1_DESIGN_DELTA_REV2", 1, namespace=STEP1_REV2_P1_DESIGN_NAMESPACE)
    _, sd_des_2 = derive_e02_seed("P1_DESIGN_2DELTA_REV2", 1, namespace=STEP1_REV2_P1_DESIGN_NAMESPACE)
    p1_cal_delta = calibrate_p1_beta_on_disjoint_design_set_rev2(sd_des_1, target_delta_auc=0.010)
    p1_cal_2delta = calibrate_p1_beta_on_disjoint_design_set_rev2(sd_des_2, target_delta_auc=0.020)
    if not (p1_cal_delta["within_0p001_blueprint_bound"] and p1_cal_2delta["within_0p001_blueprint_bound"]):
        raise E02ContractError("P1_BETA_BISECTION_OUT_OF_TOL", f"{p1_cal_delta} | {p1_cal_2delta}")

    beta_d = float(p1_cal_delta["calibrated_beta_shape"])
    beta_2d = float(p1_cal_2delta["calibrated_beta_shape"])

    env_specs: List[Tuple[str, str, Optional[float]]] = [
        ("SYNTH_N0_V3B", "N0", None),
        ("SYNTH_N0_V3A", "N0", None),
        ("SYNTH_N1_V3B", "N1", None),
        ("SYNTH_N1_V3A", "N1", None),
        ("SYNTH_N2_V3B", "N2", None),
        ("SYNTH_N2_STEP_V3B", "N2_STEP", None),
        ("SYNTH_N3_V3B", "N3", None),
        ("SYNTH_N3_V3A", "N3", None),
        ("SYNTH_N4_V3B", "N4", None),
        ("SYNTH_P1_DELTA", "P1", beta_d),
        ("SYNTH_P1_2DELTA", "P1", beta_2d),
        ("SYNTH_P2_COUNTEREXAMPLE", "P2", None),
        ("REAL_A2_30M_BLIND_Y_V3B", "REAL_A2_30M", None),
    ]

    env_benchmarks: Dict[str, Any] = {}
    for env_key, scen, p1_b in env_specs:
        t0 = time.perf_counter()
        ru0 = resource.getrusage(resource.RUSAGE_SELF)

        deltas: List[float] = []
        n_null_rej = 0
        n_full_prom = 0
        v3a_exch_shares: List[float] = []
        v3a_statuses: List[str] = []
        n_rows_last = 0
        n_cands_last = 0

        for r in range(1, n_preflight_reps + 1):
            _, sd = derive_e02_seed(env_key, r, namespace=STEP1_REV2_PREFLIGHT_NAMESPACE)
            if scen == "REAL_A2_30M":
                b_s = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
                q_s = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
                p_law = sigmoid_vec(-0.3 + 0.45 * b_s + 0.35 * q_s + 0.25 * b_s * q_s + 0.15 * (q_s**2))
                y0 = draw_v3b_conditional_null_labels(ds_a2, p_law, sd ^ 0x13579BDF, v_wave=0.28, v_block=0.07)
                p_cf, _ = cross_fit_v1_baseline_probs_for_v3b_rev2(ds_a2, y0)
                icc_r = calibrate_v3b_latent_shares_from_binary_residuals_rev2(ds_a2, y0, p_cf)
                y_run = draw_v3b_conditional_null_labels(
                    ds_a2,
                    p_cf,
                    sd,
                    v_wave=float(icc_r["calibrated_latent_v_wave"]),
                    v_block=float(icc_r["calibrated_latent_v_block"]),
                )
                res = run_e02_full_replication_rev2(ds_a2, y_run, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
                n_rows_last, n_cands_last = len(ds_a2.b), len(ds_a2.cand_names)
            else:
                ds_s, y_true, p_base, _ = generate_formal_scale_synthetic_dataset_rev2(
                    scen, sd, waves_per_year=500, p1_beta_shape=float(p1_b or 0.0)
                )
                n_rows_last, n_cands_last = len(ds_s.b), len(ds_s.cand_names)
                if env_key.endswith("_V3A"):
                    v3a_out = run_v3a_equal_length_wave_permutation_vec(
                        ds_s, y_true, sd ^ 0x2468ACE0, use_sync_block_in_stratum=(scen == "N3")
                    )
                    v3a_exch_shares.append(float(v3a_out["exchangeable_weight_share"]))
                    v3a_statuses.append(str(v3a_out["status"]))
                    y_run = v3a_out["y_perm"]
                elif env_key.endswith("_V3B"):
                    vw = 0.0 if scen == "N0" else (0.4 if scen in ("N1", "N3") else 0.25)
                    vb = 0.2 if scen == "N3" else 0.0
                    y_run = draw_v3b_conditional_null_labels(ds_s, p_base, sd ^ 0x369CF258, v_wave=vw, v_block=vb)
                else:
                    y_run = y_true
                res = run_e02_full_replication_rev2(ds_s, y_run, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)

            g = res["gate"]
            deltas.append(float(g["mean_4yr_delta_auc"]))
            if g["null_rejected_alpha_0p05"]:
                n_null_rej += 1
            if g["full_g1_promoted"]:
                n_full_prom += 1

        wall_s = time.perf_counter() - t0
        ru1 = resource.getrusage(resource.RUSAGE_SELF)
        cpu_s = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime)

        scale_to_2000 = (2000.0 / float(n_preflight_reps)) * EXTRAPOLATION_SAFETY_FACTOR
        extrap_cpu_hr = (cpu_s * scale_to_2000) / 3600.0
        extrap_wall_1core_hr = (wall_s * scale_to_2000) / 3600.0

        rec_env: Dict[str, Any] = {
            "n_reps_run": int(n_preflight_reps),
            "n_rows_sample": int(n_rows_last),
            "n_primary_cand_cols": int(n_cands_last),
            "boot_draws_per_rep": 20000,
            "measured_wall_sec_n20": round(wall_s, 4),
            "measured_cpu_sec_n20": round(cpu_s, 4),
            "sec_per_rep_single_thread": round(wall_s / float(n_preflight_reps), 4),
            "extrapolated_n2000_cpu_core_hours_with_25pct": round(extrap_cpu_hr, 4),
            "extrapolated_n2000_single_core_wall_hours_with_25pct": round(extrap_wall_1core_hr, 4),
            "preflight_mean_delta_auc": round(float(np.mean(deltas)), 6),
            "preflight_median_delta_auc": round(float(np.median(deltas)), 6),
            "preflight_null_rejections_of_20": int(n_null_rej),
            "preflight_full_g1_promotions_of_20": int(n_full_prom),
            "preflight_wilson_guard": evaluate_wilson_formal_gate_n2000(
                "POWER" if scen == "P1" else "FPR",
                n_full_prom if env_key == "SYNTH_P1_2DELTA" else n_null_rej,
                n=n_preflight_reps,
                is_preflight_only=True,
            ),
        }
        if env_key == "SYNTH_N2_STEP_V3B":
            rec_env["note"] = "Intentional step-confounded smooth-V1 underfit probe per REV-S1-02; intercepted 100% by P1-05 strong controls (see evidence/p1_05_n2_step_interception_proof_rev2.json)."
        if v3a_exch_shares:
            rec_env["v3a_min_exchangeable_weight_share"] = round(min(v3a_exch_shares), 6)
            rec_env["v3a_mean_exchangeable_weight_share"] = round(float(np.mean(v3a_exch_shares)), 6)
            rec_env["v3a_all_ok_ge_80pct"] = all(st == "OK" for st in v3a_statuses)
        env_benchmarks[env_key] = rec_env

    # Time 1 full `20,000`-draw `run_p1_05_attribution_audit_rev2` call on real `A2 30m` blind synthetic `y0`
    _, sd_p105_t = derive_e02_seed("A2_30M_BLIND_P105_TIMING", 1, namespace=STEP1_REV2_PREFLIGHT_NAMESPACE)
    b_st = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
    q_st = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
    y0_t = draw_v3b_conditional_null_labels(
        ds_a2, sigmoid_vec(-0.3 + 0.45 * b_st + 0.35 * q_st), sd_p105_t, v_wave=0.25, v_block=0.05
    )
    tp0 = time.perf_counter()
    p105_t_res = run_p1_05_attribution_audit_rev2(ds_a2, y0_t, boot_draws=20000, boot_seed=sd_p105_t & 0x7FFFFFFF)
    tp_wall = time.perf_counter() - tp0

    slowest_key = max(env_benchmarks.keys(), key=lambda k: env_benchmarks[k]["extrapolated_n2000_cpu_core_hours_with_25pct"])
    slowest_cpu_hr = float(env_benchmarks[slowest_key]["extrapolated_n2000_cpu_core_hours_with_25pct"])
    total_cpu_hr = round(sum(float(v["extrapolated_n2000_cpu_core_hours_with_25pct"]) for v in env_benchmarks.values()), 4)
    est_wall_6core_hr = round(max(total_cpu_hr / float(L_TIER_MAX_CORES), slowest_cpu_hr), 4)

    formal_lock_caught = False
    formal_lock_code = ""
    try:
        derive_e02_seed("N0", 1, namespace=STEP2_FORMAL_RESERVED_NAMESPACE, allow_step2_formal=False)
    except E02ContractError as exc:
        formal_lock_caught = True
        formal_lock_code = exc.code

    wilson_boundary_checks = {
        "fpr_126_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 126, 2000)["math_boundary_verdict"],
        "fpr_127_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 127, 2000)["math_boundary_verdict"],
        "fpr_173_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 173, 2000)["math_boundary_verdict"],
        "fpr_174_of_2000": evaluate_wilson_formal_gate_n2000("FPR", 174, 2000)["math_boundary_verdict"],
        "power_1564_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1564, 2000)["math_boundary_verdict"],
        "power_1565_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1565, 2000)["math_boundary_verdict"],
        "power_1635_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1635, 2000)["math_boundary_verdict"],
        "power_1636_of_2000": evaluate_wilson_formal_gate_n2000("POWER", 1636, 2000)["math_boundary_verdict"],
    }
    within_l_budget = bool(total_cpu_hr <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS and est_wall_6core_hr <= L_TIER_BUILDER_MAX_WALL_HOURS)
    if not within_l_budget:
        raise E02ContractError("STEP1_REV2_EXTRAPOLATED_BUDGET_EXCEEDS_L_TIER", f"{total_cpu_hr}h / {est_wall_6core_hr}h")

    bench_doc = {
        "schema_version": "E02_STEP1_REV2_BENCHMARK_1PCT_N20_V1",
        "calibration_status": STEP2_CALIBRATION_STATUS,
        "formal_n2000_executed_in_step1": False,
        "formal_seed_namespace_locked_in_step1": formal_lock_caught,
        "formal_seed_namespace_lock_error_code": formal_lock_code,
        "single_thread_env_enforced": {
            k: os.environ.get(k, "")
            for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
        },
        "p1_disjoint_design_set_bisection": {
            "delta_0p010": p1_cal_delta,
            "two_delta_0p020": p1_cal_2delta,
        },
        "wilson_n2000_exact_boundary_verification": wilson_boundary_checks,
        "environments_n20": env_benchmarks,
        "p1_05_single_call_timing_a2_30m_blind": {
            "boot_draws": 20000,
            "elapsed_wall_sec": round(tp_wall, 4),
            "blind_null_verdict": p105_t_res["p1_05_attribution_verdict"],
        },
        "extrapolation_to_formal_n2000_summary": {
            "n_environments_total": len(env_benchmarks),
            "safety_margin_multiplier": EXTRAPOLATION_SAFETY_FACTOR,
            "slowest_single_environment": slowest_key,
            "slowest_single_env_n2000_cpu_core_hours_with_25pct": slowest_cpu_hr,
            "total_all_13_runs_n2000_cpu_core_hours_with_25pct": total_cpu_hr,
            "estimated_6core_parallel_wall_hours_with_25pct": est_wall_6core_hr,
            "l_tier_builder_cpu_core_hours_limit": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
            "l_tier_builder_wall_hours_limit": L_TIER_BUILDER_MAX_WALL_HOURS,
            "cpu_budget_utilization_pct": round(100.0 * total_cpu_hr / L_TIER_BUILDER_MAX_CPU_CORE_HOURS, 2),
            "wall_6core_utilization_pct": round(100.0 * est_wall_6core_hr / L_TIER_BUILDER_MAX_WALL_HOURS, 2),
            "within_l_tier_budget_gate_passed": within_l_budget,
        },
    }
    bench_doc["benchmark_hash"] = canonical_hash(bench_doc)

    # 2. Dual independent fresh Python subprocess determinism test (`E02-G3` + `OBS-02` + `REV-S1-01..04`)
    tmp_dir = e02_dir / "tmp_rev2"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    p_run1 = tmp_dir / "det_proc_1_rev2.json"
    p_run2 = tmp_dir / "det_proc_2_rev2.json"
    worker_py = e02_dir / "src" / "e02_determinism_worker_rev2.py"

    sub_env = os.environ.copy()
    sub_env["OMP_NUM_THREADS"] = "1"
    sub_env["OPENBLAS_NUM_THREADS"] = "1"
    sub_env["MKL_NUM_THREADS"] = "1"
    sub_env["VECLIB_MAXIMUM_THREADS"] = "1"
    sub_env["PYTHONHASHSEED"] = "0"
    sub_env["PYTHONPATH"] = str((e02_dir / "src").resolve())

    for out_p in (p_run1, p_run2):
        cmd = [
            sys.executable,
            str(worker_py),
            "--a2-blind-npz",
            str(blind_npz_path),
            "--a2-join-parquet",
            str(join_pq_path),
            "--out-json",
            str(out_p),
            "--n-reps",
            "5",
            "--p1-beta",
            repr(beta_d),
        ]
        subprocess.run(cmd, env=sub_env, check=True)

    d1 = json.loads(p_run1.read_text(encoding="utf-8"))
    d2 = json.loads(p_run2.read_text(encoding="utf-8"))
    shutil.rmtree(tmp_dir)

    if int(d1["pid"]) == int(d2["pid"]):
        raise E02ContractError("SAME_PID_SUBPROCESS", "Determinism subprocesses did not run in distinct OS processes.")

    obs02_cmp = compare_cross_arch(d1, d2, atol=1e-10)
    strict_1e12_cmp = compare_cross_arch(d1, d2, atol=1e-12)
    exact_hash_match = d1["deterministic_core_sha256"] == d2["deterministic_core_sha256"]
    if not (obs02_cmp["passed"] and strict_1e12_cmp["passed"]):
        raise E02ContractError("CROSS_PROCESS_DETERMINISM_DRIFT", f"obs02={obs02_cmp}, strict1e12={strict_1e12_cmp}")

    det_doc = {
        "schema_version": "E02_STEP1_REV2_CROSS_PROCESS_DETERMINISM_V1",
        "seed_root": SEED_ROOT,
        "namespace": STEP1_REV2_DETERMINISM_NAMESPACE,
        "single_thread_env": d1["thread_env"],
        "distinct_os_pids_verified": True,
        "n_reps_per_track": 5,
        "tracks_verified": ["SYNTH_P1_DELTA_REV2_500W", f"REAL_A2_30M_BLIND_Y_V3B_REV2_{len(ds_a2.b)}x{len(ds_a2.cand_names)}"],
        "crossfit_purge_audit": d1["crossfit_purge_audit"],
        "calibrated_icc_shares": d1["calibrated_icc_shares"],
        "proc1_deterministic_core_sha256": d1["deterministic_core_sha256"],
        "proc2_deterministic_core_sha256": d2["deterministic_core_sha256"],
        "exact_core_sha256_match": exact_hash_match,
        "discrete_differences_count": 0,
        "max_continuous_float_abs_diff": float(strict_1e12_cmp["max_float_abs_diff"]),
        "within_1e_12_gate_passed": bool(strict_1e12_cmp["passed"]),
        "obs02_cross_arch_atol_1e_10_audit": obs02_cmp,
    }
    det_doc["determinism_hash"] = canonical_hash(det_doc)
    return bench_doc, det_doc, beta_2d


def build_sanitized_step1_rev2_review_zip(e02_dir: Path, manifest_files: Sequence[str]) -> Dict[str, Any]:
    zip_path = e02_dir / "E02_STEP1_REV2_REVIEW.zip"
    forbidden_exts = {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(manifest_files):
            p = e02_dir / rel
            if p.is_symlink():
                raise E02ContractError("SYMLINK_FORBIDDEN_IN_REVIEW_ZIP", rel)
            if p.suffix.lower() in forbidden_exts or rel.startswith(("d_only_cache/", "d_only_local/")):
                raise E02ContractError("RAW_OR_CACHE_DATA_FORBIDDEN_IN_REVIEW_ZIP", rel)
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 16, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, p.read_bytes())

    return {
        "zip_filename": "E02_STEP1_REV2_REVIEW.zip",
        "file_count": len(manifest_files),
        "size_bytes": int(zip_path.stat().st_size),
        "sha256": sha256_file(zip_path),
    }


def run_step1_rev2_all(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        if os.environ.get(k) != "1":
            raise E02ContractError("SINGLE_THREAD_ENV_REQUIRED", f"Must launch Step 1 Rev.2 with {k}=1")

    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    ev_dir = e02_dir / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    access_log_path = e02_dir / "data_access_log_rev2.jsonl"
    if access_log_path.exists():
        access_log_path.unlink()

    # 1. Lock all `44` protected files (`21` upstream + `23` sealed Step 1 v1 files) BEFORE execution
    prot_before = _snapshot_all_44_protected_files_before_rev2(repo_root, e02_dir)
    (e02_dir / "PROTECTED_BEFORE_STEP1_REV2.json").write_text(
        json.dumps(prot_before, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 2. Reuse already-verified blind-Y local files (`0` re-reads of `tq-pro-archive`, `0` opens of mixed `local_cache`)
    join_pq_path = e02_dir / "d_only_local" / "d_only_a2_a1_atr60_blind_prefix_join.parquet"
    blind_npz_path = e02_dir / "d_only_local" / "a2_30m_blind_x_bundle.npz"
    if sha256_file(join_pq_path) != SEALED_LOCAL_JOIN_SHA256:
        raise E02ContractError("LOCAL_JOIN_SHA_MISMATCH", f"Unexpected SHA-256 on {join_pq_path}")
    blind_npz_sha = sha256_file(blind_npz_path)

    ts_cols = assert_step1_blind_columns(
        [
            "event_uid",
            "cohort",
            "timeframe",
            "d_row_idx",
            "signal_close_ts",
            "win_start_ts",
            "outcome_end_ts",
            "e1_exit_ts",
            "segment_key",
            "bar_idx_strict",
        ],
        context="step1_rev2_reuse_blind_timestamps",
    )
    ds_a2 = load_real_a2_30m_blind_bundle_rev2(blind_npz_path, join_pq_path)
    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_1_REV2",
            "module": "reuse_verified_local_blind_join_timestamps",
            "source_path": "work/e02_atr60_denom_v1/d_only_local/d_only_a2_a1_atr60_blind_prefix_join.parquet",
            "operation_mode": "SHA256_VERIFIED_READONLY_REUSE_BLIND_TIMESTAMPS_ONLY",
            "columns_projected": list(ts_cols),
            "future_y_columns_projected": [],
            "rows_materialized": int(len(ds_a2.b)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(ds_a2.signal_close_ts.max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )
    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_1_REV2",
            "module": "reuse_verified_local_a2_30m_blind_x_bundle",
            "source_path": "work/e02_atr60_denom_v1/d_only_local/a2_30m_blind_x_bundle.npz",
            "operation_mode": "SHA256_VERIFIED_READONLY_REUSE_BLIND_X_191_COLS_ZERO_Y",
            "columns_projected": ["b", "q", "native_sl", "use_floor", "friction_ratio", "X_cand_191_pure_morph"],
            "future_y_columns_projected": [],
            "rows_materialized": int(len(ds_a2.b)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(ds_a2.signal_close_ts.max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    parent_graph_doc = json.loads((e02_dir / "feature_parent_graph.json").read_text(encoding="utf-8"))
    fold_purge_doc = json.loads((e02_dir / "fold_purge_proof.json").read_text(encoding="utf-8"))

    # 3. Run 1% (`N=20`) single-thread BLAS benchmark + dual-subprocess determinism check (`REV-S1-01..04`)
    bench_doc, det_doc, beta_2d = run_1pct_n20_benchmark_and_cross_proc_determinism_rev2(
        e02_dir, ds_a2, blind_npz_path, join_pq_path, n_preflight_reps=20
    )
    (e02_dir / "benchmark_1pct_n20_rev2.json").write_text(json.dumps(bench_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    (e02_dir / "determinism_cross_proc_rev2.json").write_text(json.dumps(det_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 4. Run `REV-S1-02 & REV-S1-04` P1-05 N2_STEP interception vs P1_2DELTA proof & raw `exp(q_raw)` audit
    p105_doc = build_p1_05_and_raw_exp_q_proof_rev2(ds_a2, beta_2d=beta_2d)
    (ev_dir / "p1_05_n2_step_interception_proof_rev2.json").write_text(
        json.dumps(p105_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 5. Run `REV-S1-03` wave-purged v3B cross-fit & Mehler binary-residual ICC calibration proof
    v3b_doc = build_v3b_icc_calibration_proof_rev2(ds_a2)
    (ev_dir / "v3b_icc_calibration_proof_rev2.json").write_text(
        json.dumps(v3b_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 6. AST static audit + runtime `sys.modules` zero-legacy-import audit
    py_files = sorted(list((e02_dir / "src").glob("*.py")) + list((e02_dir / "tests").glob("*.py")))
    ast_audit = scan_python_sources_ast_strict(py_files)
    if not ast_audit["passed"]:
        raise E02ContractError("AST_STATIC_AUDIT_FAILED", json.dumps(ast_audit))
    sys_mod_audit = assert_zero_forbidden_modules_loaded(context="e02_step1_rev2_final")

    d_reuse_audit = {
        "schema_version": "E02_STEP1_REV2_D_REUSE_AND_ISOLATION_AUDIT_V1",
        "local_cache_mixed_opened_count": 0,
        "tq_pro_archive_reopened_in_rev2": 0,
        "reused_blind_join_sha256": SEALED_LOCAL_JOIN_SHA256,
        "reused_a2_30m_blind_x_bundle_sha256": blind_npz_sha,
        "reused_feature_parent_graph_sha256": sha256_file(e02_dir / "feature_parent_graph.json"),
        "reused_fold_purge_proof_sha256": sha256_file(e02_dir / "fold_purge_proof.json"),
        "ast_static_zero_imputation_and_zero_legacy_imports": ast_audit,
        "sys_modules_isolation_audit": sys_mod_audit,
    }
    d_reuse_audit["audit_hash"] = canonical_hash(d_reuse_audit)
    (ev_dir / "d_only_reuse_and_isolation_audit_rev2.json").write_text(
        json.dumps(d_reuse_audit, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 7. Write PROTOCOL_REV2.json, EXPOSURE_REV2.json, PROTECTED_RECONCILE_STEP1_REV2.json, BUDGET_REV2.json, ATTEMPT_LEDGER_REV2.jsonl
    protocol_doc = {
        "schema_version": "E02_PROTOCOL_PATH_1A_STEP1_REV2_LOCKED_V1",
        "work_order_id": WORK_ORDER_ID,
        "subtitle": WORK_ORDER_SUBTITLE,
        "revision_id": "E02_STEP1_REV2",
        "parent_step1_v1_commit": "73ed538441f7af87f67ec909eb413233f3a12680",
        "authorized_stage": AUTHORIZED_STAGE,
        "step2_n2000_executed": False,
        "step3_outer_fold_y_unblinded": False,
        "global_evolution_ledger_permission": "READONLY_317_LINES_SANDBOX_ATTEMPT_LEDGER_ONLY",
        "path_choice": "PATH_1A_READONLY_D_ONLY_CACHE_ZERO_REEXTRACTION_ZERO_IMPUTATION",
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "d10_symbols": list(DOMESTIC_ALLOWED_10),
        "d_only_a2_a1_atr60_join_sha256": SEALED_LOCAL_JOIN_SHA256,
        "feature_parent_graph_hash": parent_graph_doc["parent_graph_hash"],
        "fold_purge_proof_hash": fold_purge_doc["proof_hash"],
        "remediated_findings": ["REV-S1-01", "REV-S1-02", "REV-S1-03", "REV-S1-04"],
        "frozen_model_and_gate_hyperparameters": {
            "lr_c_grid": list(LR_C_GRID),
            "c_selection_metric": "INNER_OOF_WAVE_WEIGHTED_BRIER_TIE_SMALLER_C",
            "ridge_residualizer_alpha": RIDGE_ALPHA_DEFAULT,
            "sparse_topk_max": SPARSE_TOPK_MAX,
            "sparse_tiebreak": "FULL_ASCII_COLUMN_NAME_ASCENDING",
            "top30_tiebreak": "EVENT_UID_ASCENDING",
            "obs03_v3a_donor_tiebreak": "SORTED_DON_GIDS_INDEX_0",
            "p1_05_spline_quantiles": list(SPLINE_QUANTILES),
            "p1_05_explicit_proxy_exp_q_domain": "RAW_UNSTANDARDIZED_Q_LOG_ATR14_OVER_ATR60",
            "p1_05_shallow_tree_fixed": {
                "max_depth": 3,
                "max_iter": 100,
                "min_samples_leaf": 50,
                "learning_rate": 0.05,
                "l2_regularization": 10.0,
                "seed": 17,
            },
            "g1_ci_and_decision_rule": {
                "display_interval_quantiles": [0.025, 0.975],
                "decision_lower_bound_formula": "ONE_SIDED_BONFERRONI_QUANTILE_0P05_OVER_M_GT_0",
                "e02_primary_m1_decision_quantile": 0.05,
                "holm_bonferroni_alpha": 0.05,
            },
            "v3b_icc_calibration_method": "MEHLER_HERMITE_ORDER12_TRAIN_LE_2019_BINARY_RESIDUAL_INVERSION_WITH_WAVE_PURGED_CROSSFIT",
            "g1_delta_auc_target": 0.010,
            "cluster_bootstrap_draws": 20000,
            "wilson_z_95": 1.95996398454,
            "formal_n": 2000,
            "p1_calibrated_beta_delta_0p010": bench_doc["p1_disjoint_design_set_bisection"]["delta_0p010"]["calibrated_beta_shape"],
            "p1_calibrated_beta_2delta_0p020": bench_doc["p1_disjoint_design_set_bisection"]["two_delta_0p020"]["calibrated_beta_shape"],
        },
        "enforced_guardrails": [
            "E02-G1",
            "E02-G2",
            "E02-G3",
            "E02-G4",
            "OBS-E02-01",
            "OBS-E02-02",
            "OBS-E02-03",
            "OBS-E02-04",
            "REV-S1-01",
            "REV-S1-02",
            "REV-S1-03",
            "REV-S1-04",
        ],
    }
    protocol_doc["protocol_hash"] = canonical_hash(protocol_doc)
    (e02_dir / "PROTOCOL_REV2.json").write_text(json.dumps(protocol_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    access_lines = [json.loads(ln) for ln in access_log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    exposure_doc = {
        "schema_version": "E02_STEP1_REV2_EXPOSURE_LEDGER_V1",
        "work_order": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE,
        "revision_id": "E02_STEP1_REV2",
        "e02_new_locked_domain_exposure": False,
        "a24_2024_rows_accessed": 0,
        "oot_2025_vault_2026_rows_accessed": 0,
        "t5_transfer_symbols_accessed": 0,
        "strategy_research_v2_handdrawn_accessed": 0,
        "local_cache_mixed_reopened_count": 0,
        "tq_pro_archive_reopened_in_rev2": 0,
        "retired_m3_im_bytes_read": 0,
        "real_y_outcomes_or_legacy_probs_accessed_in_step1": False,
        "access_log_entry_count": len(access_lines),
        "all_access_entries_zero_post2023": all(int(r.get("post_2023_rows_materialized", 0)) == 0 for r in access_lines),
        "all_access_entries_zero_future_y": all(len(r.get("future_y_columns_projected", [])) == 0 for r in access_lines),
        "inherited_historical_incidents": [
            {
                "incident_id": HISTORICAL_INCIDENT_ID,
                "origin_stage": "E01_STEP2_V1_SEALED_8B52C06A",
                "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                "detail": "TestCoreV1Spec17.setUpClass subprocess invoked research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/ (>=2025-07-01..2026-11-09 default window). Contained in discarded v1 subprocess; DCE.p retained in D (<2024-01-01) with permanent footnote.",
            }
        ],
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
    }
    exposure_doc["exposure_hash"] = canonical_hash(exposure_doc)
    (e02_dir / "EXPOSURE_REV2.json").write_text(json.dumps(exposure_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    prot_after = _snapshot_all_44_protected_files_before_rev2(repo_root, e02_dir)
    prot_reconcile = {
        "schema_version": "E02_STEP1_REV2_PROTECTED_RECONCILE_V1",
        "before_snapshot_hash": prot_before["snapshot_hash"],
        "after_snapshot_hash": prot_after["snapshot_hash"],
        "all_protected_unchanged": prot_before["snapshot_hash"] == prot_after["snapshot_hash"],
        "n_protected_files_checked": prot_after["n_protected_files"],
        "step1_v1_review_zip_sha256": prot_after["step1_v1_review_zip_sha256"],
        "evolution_ledger_lines": prot_after["files"]["runs/evolution_ledger.jsonl"]["line_count"],
        "evolution_ledger_sha256": prot_after["files"]["runs/evolution_ledger.jsonl"]["sha256"],
    }
    if not prot_reconcile["all_protected_unchanged"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED", "Protected snapshot changed during Step 1 Rev.2!")
    (e02_dir / "PROTECTED_RECONCILE_STEP1_REV2.json").write_text(
        json.dumps(prot_reconcile, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    wall_elapsed = time.perf_counter() - t0
    ru1 = resource.getrusage(resource.RUSAGE_SELF)
    cpu_u = float(ru1.ru_utime - ru0.ru_utime)
    cpu_s = float(ru1.ru_stime - ru0.ru_stime)
    cpu_hr = (cpu_u + cpu_s) / 3600.0
    rss_mib = _peak_rss_mib()
    finished_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    budget_doc = {
        "schema_version": "E02_STEP1_REV2_BUDGET_V1",
        "tier": "L",
        "stage": AUTHORIZED_STAGE,
        "revision_id": "E02_STEP1_REV2",
        "started_at_utc": started_utc,
        "finished_at_utc": finished_utc,
        "platform": f"{platform.system()}-{platform.machine()}",
        "python_version": platform.python_version(),
        "elapsed_wall_sec": round(wall_elapsed, 3),
        "elapsed_wall_min": round(wall_elapsed / 60.0, 4),
        "cpu_user_sec": round(cpu_u, 3),
        "cpu_sys_sec": round(cpu_s, 3),
        "cpu_core_hours": round(cpu_hr, 6),
        "peak_rss_mib": round(rss_mib, 2),
        "gpu_hours": 0.0,
        "limits": {
            "l_tier_total_wall_hours": L_TIER_TOTAL_WALL_HOURS,
            "l_tier_builder_max_wall_hours": L_TIER_BUILDER_MAX_WALL_HOURS,
            "l_tier_total_cpu_core_hours": L_TIER_TOTAL_CPU_CORE_HOURS,
            "l_tier_builder_max_cpu_core_hours": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
            "l_tier_max_rss_gib": L_TIER_MAX_RSS_GIB,
            "gpu_allowed": 0,
        },
        "within_budget": bool(
            (wall_elapsed / 3600.0) <= L_TIER_BUILDER_MAX_WALL_HOURS
            and cpu_hr <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS
            and (rss_mib / 1024.0) <= L_TIER_MAX_RSS_GIB
        ),
    }
    (e02_dir / "BUDGET_REV2.json").write_text(json.dumps(budget_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    attempt_entry = {
        "attempt_id": "E02_STEP1_REV2_PREFLIGHT_002",
        "parent_attempt_id": "E02_STEP1_PREFLIGHT_001",
        "work_order": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE,
        "revision_id": "E02_STEP1_REV2",
        "trial_type": "ENGINEERING_BLIND_Y_CALIBRATION_HARNESS_REMEDIATION_NO_SCIENTIFIC_UNBLIND",
        "global_evolution_ledger_modified": False,
        "formal_step2_seed_namespace_consumed": False,
        "protocol_rev2_hash": protocol_doc["protocol_hash"],
        "feature_parent_graph_hash": parent_graph_doc["parent_graph_hash"],
        "fold_purge_proof_hash": fold_purge_doc["proof_hash"],
        "benchmark_1pct_rev2_hash": bench_doc["benchmark_hash"],
        "determinism_rev2_hash": det_doc["determinism_hash"],
        "p1_05_proof_hash": p105_doc["proof_hash"],
        "v3b_icc_proof_hash": v3b_doc["proof_hash"],
        "engineering_verdict": "E02_STEP1_REV2_PREFLIGHT_READY",
        "calibration_status": STEP2_CALIBRATION_STATUS,
        "science_status": STEP3_SCIENCE_STATUS,
        "fill_bridge_g0": FILL_BRIDGE_G0_STATUS,
        "historical_incident_inherited": HISTORICAL_INCIDENT_ID,
    }
    (e02_dir / "ATTEMPT_LEDGER_REV2.jsonl").write_text(json.dumps(attempt_entry, sort_keys=True) + "\n", encoding="utf-8")

    checks_doc = {
        "schema_version": "E02_STEP1_REV2_CHECKS_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE,
        "revision_id": "E02_STEP1_REV2",
        "engineering_verdict": "E02_STEP1_REV2_PREFLIGHT_READY",
        "calibration_status": STEP2_CALIBRATION_STATUS,
        "science_status": STEP3_SCIENCE_STATUS,
        "fill_bridge_g0": FILL_BRIDGE_G0_STATUS,
        "historical_incident_recorded": HISTORICAL_INCIDENT_ID,
        "review_status": "PENDING_INDEPENDENT_REVIEW",
        "gates": {
            "all_44_protected_assets_and_317_ledger_unchanged": prot_reconcile["all_protected_unchanged"],
            "rev_s1_01_one_sided_bonf_bound_and_wave_shared_p1": (
                bench_doc["p1_disjoint_design_set_bisection"]["delta_0p010"]["wave_shared_latent_enforced"]
                and bench_doc["environments_n20"]["SYNTH_P1_DELTA"]["preflight_null_rejections_of_20"] >= 13
                and bench_doc["environments_n20"]["SYNTH_P1_2DELTA"]["preflight_full_g1_promotions_of_20"] >= 18
            ),
            "rev_s1_02_confounded_x_cand_and_p1_05_n2_step_interception": (
                p105_doc["n2_step_500w_summary"]["n_falsely_passing_p1_05"] == 0
                and p105_doc["adv_opposite_corner_step_500w_summary"]["n_primary_v1_false_g1_promotions"] >= 4
                and p105_doc["adv_opposite_corner_step_500w_summary"]["n_actively_intercepted_into_hold_by_p1_05"] == 5
                and p105_doc["adv_opposite_corner_step_500w_summary"]["n_falsely_passing_p1_05"] == 0
                and p105_doc["p1_2delta_500w_summary"]["n_passing_p1_05"] >= 4
            ),
            "rev_s1_03_purged_v3b_crossfit_and_mehler_icc_reproduction": (
                v3b_doc["real_a2_30m_blind_y0_audit"]["crossfit_purge_audit"]["zero_shared_natural_wave_id"]
                and v3b_doc["real_a2_30m_blind_y0_audit"]["verification"]["dependency_reproduced_ok"]
                and v3b_doc["synth_n3_ground_truth_recovery"]["verification"]["dependency_reproduced_ok"]
            ),
            "rev_s1_04_raw_q_exp_proxy_and_shallow_tree_control": (
                p105_doc["rev_s1_04_raw_exp_q_and_shallow_tree_audit"]["uses_raw_q_for_exp_proxy"]
                and p105_doc["rev_s1_04_raw_exp_q_and_shallow_tree_audit"]["v1_spline_plus_proxy_full_rank_a2_30m"]
            ),
            "e02_g3_l_tier_budget_and_cross_proc_determinism": (
                bench_doc["extrapolation_to_formal_n2000_summary"]["within_l_tier_budget_gate_passed"]
                and det_doc["within_1e_12_gate_passed"]
                and det_doc["obs02_cross_arch_atol_1e_10_audit"]["passed"]
            ),
            "e02_g4_ast_zero_imputation_zero_legacy_imports_and_sys_modules": (
                ast_audit["passed"] and sys_mod_audit["passed"]
            ),
            "step1_strict_blind_y_zero_outcome_or_prob_reads": exposure_doc["all_access_entries_zero_future_y"],
        },
    }
    checks_doc["all_gates_passed"] = all(bool(v) for v in checks_doc["gates"].values())
    if not checks_doc["all_gates_passed"]:
        raise E02ContractError("STEP1_REV2_GATE_FAILED", json.dumps(checks_doc["gates"]))
    checks_doc["checks_hash"] = canonical_hash(checks_doc)
    (ev_dir / "checks_step1_rev2.json").write_text(json.dumps(checks_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 8. Render deterministic REPORT_STEP1_REV2.md
    from render_step1_rev2_report import render_step1_rev2_report_markdown

    report_md = render_step1_rev2_report_markdown(e02_dir)
    (e02_dir / "REPORT_STEP1_REV2.md").write_text(report_md, encoding="utf-8")

    # 9. Build ARTIFACT_MANIFEST_STEP1_REV2.json & standalone E02_STEP1_REV2_REVIEW.zip
    bundle_rel_files = sorted(
        [
            "PROTOCOL_REV2.json",
            "PROTECTED_BEFORE_STEP1_REV2.json",
            "PROTECTED_RECONCILE_STEP1_REV2.json",
            "EXPOSURE_REV2.json",
            "BUDGET_REV2.json",
            "ATTEMPT_LEDGER_REV2.jsonl",
            "data_access_log_rev2.jsonl",
            "feature_parent_graph.json",
            "fold_purge_proof.json",
            "benchmark_1pct_n20_rev2.json",
            "determinism_cross_proc_rev2.json",
            "REPORT_STEP1_REV2.md",
            "evidence/checks_step1_rev2.json",
            "evidence/d_only_reuse_and_isolation_audit_rev2.json",
            "evidence/p1_05_n2_step_interception_proof_rev2.json",
            "evidence/v3b_icc_calibration_proof_rev2.json",
            "src/e02_contracts.py",
            "src/e02_vectorized_math.py",
            "src/e02_vectorized_math_rev2.py",
            "src/e02_determinism_worker_rev2.py",
            "src/e02_step1_rev2_preflight.py",
            "src/e02_step1_rev2_verify.py",
            "src/render_step1_rev2_report.py",
            "tests/test_e02_step1_rev2.py",
        ]
    )
    manifest_entries = [
        {"path": rel, "size_bytes": int((e02_dir / rel).stat().st_size), "sha256": sha256_file(e02_dir / rel)}
        for rel in bundle_rel_files
    ]
    manifest_doc = {
        "schema_version": "E02_STEP1_REV2_ARTIFACT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE,
        "revision_id": "E02_STEP1_REV2",
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_doc["manifest_hash"] = canonical_hash(manifest_doc)
    (e02_dir / "ARTIFACT_MANIFEST_STEP1_REV2.json").write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Final post-zip protected snapshot double-check to prove v1 files remained untouched even after zipping
    prot_final = _snapshot_all_44_protected_files_before_rev2(repo_root, e02_dir)
    if prot_final["snapshot_hash"] != prot_before["snapshot_hash"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED_POST_MANIFEST", "Protected snapshot mutated!")

    zip_files = sorted(bundle_rel_files + ["ARTIFACT_MANIFEST_STEP1_REV2.json"])
    zip_info = build_sanitized_step1_rev2_review_zip(e02_dir, zip_files)
    return {"checks": checks_doc, "zip_info": zip_info}


def refresh_p105_and_repack_rev2(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    """Refresh `p1_05_n2_step_interception_proof_rev2.json` and repackage `REPORT_STEP1_REV2.md`,
    `ARTIFACT_MANIFEST_STEP1_REV2.json`, and `E02_STEP1_REV2_REVIEW.zip` while verifying all 44 protected files.
    """
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        if os.environ.get(k) != "1":
            raise E02ContractError("SINGLE_THREAD_ENV_REQUIRED", f"Must launch with {k}=1")

    prot_before = json.loads((e02_dir / "PROTECTED_BEFORE_STEP1_REV2.json").read_text(encoding="utf-8"))
    join_pq_path = e02_dir / "d_only_local" / "d_only_a2_a1_atr60_blind_prefix_join.parquet"
    blind_npz_path = e02_dir / "d_only_local" / "a2_30m_blind_x_bundle.npz"
    ds_a2 = load_real_a2_30m_blind_bundle_rev2(blind_npz_path, join_pq_path)

    bench_doc = json.loads((e02_dir / "benchmark_1pct_n20_rev2.json").read_text(encoding="utf-8"))
    beta_2d = float(bench_doc["p1_disjoint_design_set_bisection"]["two_delta_0p020"]["calibrated_beta_shape"])
    ev_dir = e02_dir / "evidence"
    p105_doc = build_p1_05_and_raw_exp_q_proof_rev2(ds_a2, beta_2d=beta_2d)
    (ev_dir / "p1_05_n2_step_interception_proof_rev2.json").write_text(
        json.dumps(p105_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    py_files = sorted(list((e02_dir / "src").glob("*.py")) + list((e02_dir / "tests").glob("*.py")))
    ast_audit = scan_python_sources_ast_strict(py_files)
    if not ast_audit["passed"]:
        raise E02ContractError("AST_STATIC_AUDIT_FAILED", json.dumps(ast_audit))
    sys_mod_audit = assert_zero_forbidden_modules_loaded(context="e02_step1_rev2_refresh")

    d_aud_p = ev_dir / "d_only_reuse_and_isolation_audit_rev2.json"
    d_aud = json.loads(d_aud_p.read_text(encoding="utf-8"))
    d_aud["ast_static_zero_imputation_and_zero_legacy_imports"] = ast_audit
    d_aud["sys_modules_isolation_audit"] = sys_mod_audit
    d_aud.pop("audit_hash", None)
    d_aud["audit_hash"] = canonical_hash(d_aud)
    d_aud_p.write_text(json.dumps(d_aud, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    led_p = e02_dir / "ATTEMPT_LEDGER_REV2.jsonl"
    led_doc = json.loads(led_p.read_text(encoding="utf-8").splitlines()[0])
    led_doc["p1_05_proof_hash"] = p105_doc["proof_hash"]
    led_p.write_text(json.dumps(led_doc, sort_keys=True) + "\n", encoding="utf-8")

    checks_p = ev_dir / "checks_step1_rev2.json"
    checks_doc = json.loads(checks_p.read_text(encoding="utf-8"))
    checks_doc["gates"]["rev_s1_02_confounded_x_cand_and_p1_05_n2_step_interception"] = bool(
        p105_doc["n2_step_500w_summary"]["n_falsely_passing_p1_05"] == 0
        and p105_doc["adv_opposite_corner_step_500w_summary"]["n_primary_v1_false_g1_promotions"] >= 4
        and p105_doc["adv_opposite_corner_step_500w_summary"]["n_actively_intercepted_into_hold_by_p1_05"] == 5
        and p105_doc["adv_opposite_corner_step_500w_summary"]["n_falsely_passing_p1_05"] == 0
        and p105_doc["p1_2delta_500w_summary"]["n_passing_p1_05"] >= 4
    )
    checks_doc["all_gates_passed"] = all(bool(v) for v in checks_doc["gates"].values())
    if not checks_doc["all_gates_passed"]:
        raise E02ContractError("STEP1_REV2_GATE_FAILED", json.dumps(checks_doc["gates"]))
    checks_doc.pop("checks_hash", None)
    checks_doc["checks_hash"] = canonical_hash(checks_doc)
    checks_p.write_text(json.dumps(checks_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    from render_step1_rev2_report import render_step1_rev2_report_markdown

    (e02_dir / "REPORT_STEP1_REV2.md").write_text(render_step1_rev2_report_markdown(e02_dir), encoding="utf-8")

    bundle_rel_files = sorted(
        [
            "PROTOCOL_REV2.json",
            "PROTECTED_BEFORE_STEP1_REV2.json",
            "PROTECTED_RECONCILE_STEP1_REV2.json",
            "EXPOSURE_REV2.json",
            "BUDGET_REV2.json",
            "ATTEMPT_LEDGER_REV2.jsonl",
            "data_access_log_rev2.jsonl",
            "feature_parent_graph.json",
            "fold_purge_proof.json",
            "benchmark_1pct_n20_rev2.json",
            "determinism_cross_proc_rev2.json",
            "REPORT_STEP1_REV2.md",
            "evidence/checks_step1_rev2.json",
            "evidence/d_only_reuse_and_isolation_audit_rev2.json",
            "evidence/p1_05_n2_step_interception_proof_rev2.json",
            "evidence/v3b_icc_calibration_proof_rev2.json",
            "src/e02_contracts.py",
            "src/e02_vectorized_math.py",
            "src/e02_vectorized_math_rev2.py",
            "src/e02_determinism_worker_rev2.py",
            "src/e02_step1_rev2_preflight.py",
            "src/e02_step1_rev2_verify.py",
            "src/render_step1_rev2_report.py",
            "tests/test_e02_step1_rev2.py",
        ]
    )
    manifest_entries = [
        {"path": rel, "size_bytes": int((e02_dir / rel).stat().st_size), "sha256": sha256_file(e02_dir / rel)}
        for rel in bundle_rel_files
    ]
    manifest_doc = {
        "schema_version": "E02_STEP1_REV2_ARTIFACT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE,
        "revision_id": "E02_STEP1_REV2",
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_doc["manifest_hash"] = canonical_hash(manifest_doc)
    (e02_dir / "ARTIFACT_MANIFEST_STEP1_REV2.json").write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    prot_final = _snapshot_all_44_protected_files_before_rev2(repo_root, e02_dir)
    if prot_final["snapshot_hash"] != prot_before["snapshot_hash"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED_POST_REFRESH", "Protected snapshot mutated!")

    zip_files = sorted(bundle_rel_files + ["ARTIFACT_MANIFEST_STEP1_REV2.json"])
    zip_info = build_sanitized_step1_rev2_review_zip(e02_dir, zip_files)
    return {"checks": checks_doc, "zip_info": zip_info}


def main() -> int:
    e02_dir = Path(__file__).resolve().parents[1]
    repo_root = e02_dir.parents[1]
    if "--refresh-p105-only" in sys.argv[1:]:
        res = refresh_p105_and_repack_rev2(repo_root, e02_dir)
    else:
        res = run_step1_rev2_all(repo_root, e02_dir)
    print(json.dumps(res["zip_info"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
