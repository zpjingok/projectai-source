"""Isolated Single-Threaded Cross-Process Determinism Worker for E03 Step 1 (`OMP_NUM_THREADS=1`).

Self-contained inside `work/e03_world_first_passage_v1/src/`:
- Hard-asserts `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`, `MKL_NUM_THREADS=1`, `VECLIB_MAXIMUM_THREADS=1`;
- Hard-asserts `sys.modules` contains ZERO forbidden legacy packages;
- Loads ONLY blind `<= t` `A2 30m` feature matrix (`a2_30m_blind_x_bundle_e03.npz`, `0` real `E03` labels!)
  and executes `N=2` coupled `40%`-base-rate `REAL_A2_30M_BLIND_WC_V3B` replications + `N=3` synthetic
  replications (`SYNTH_N3_V3A`, `SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE`, `SYNTH_P1_2DELTA`) to verify
  bit-exact (`0.0` float difference) cross-process reproducibility across fresh OS processes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from e03_contracts import (
    E03ContractError,
    STEP1_DETERMINISM_NAMESPACE,
    assert_zero_forbidden_modules_loaded,
    derive_e03_seed,
)
from e03_vectorized_math import (
    FoldIndexSplit,
    PreparedPipelineDatasetE03,
    draw_v3b_coupled_4state_path_null,
    generate_e03_coupled_path_synthetic_dataset,
    run_e03_full_replication,
    run_v3a_equal_length_wave_permutation_path_e03,
    sigmoid_vec,
)


def load_real_a2_30m_blind_bundle_e03(bundle_npz_path: Path) -> PreparedPipelineDatasetE03:
    """Load strictly blind `<= t` `A2 30m` dataset (`15,827` rows × `191` pure morphology cols, `0` real outcomes!)."""
    with np.load(bundle_npz_path, allow_pickle=False) as z:
        outer_folds: List[FoldIndexSplit] = []
        for vy in (2020, 2021, 2022, 2023):
            tr_idx = z[f"fold_{vy}_tr"].astype(np.int64)
            va_idx = z[f"fold_{vy}_va"].astype(np.int64)
            in_splits = []
            for ivy in range(2018, vy):
                in_tr = z[f"fold_{vy}_in_{ivy}_tr"].astype(np.int64)
                in_va = z[f"fold_{vy}_in_{ivy}_va"].astype(np.int64)
                in_splits.append((ivy, in_tr, in_va))
            outer_folds.append(FoldIndexSplit(val_year=vy, train_idx=tr_idx, val_idx=va_idx, inner_splits=tuple(in_splits)))

        cand_names = tuple(str(x) for x in z["cand_names"].tolist())
        return PreparedPipelineDatasetE03(
            dataset_id="REAL_A2_30M_BLIND_WC_STEP1",
            tf_vocab=("30m",),
            has_strategy_controls=True,
            event_ids=z["event_ids"].astype(str),
            years=z["years"].astype(np.int64),
            symbols=z["symbols"].astype(str),
            tfs=z["tfs"].astype(str),
            wave_ids=z["wave_ids"].astype(str),
            sym30d_clusters=z["sym30d_clusters"].astype(str),
            cal30d_clusters=z["cal30d_clusters"].astype(str),
            weights=z["weights"].astype(np.float64),
            b=z["b"].astype(np.float64),
            q=z["q"].astype(np.float64),
            native_sl=z["native_sl"].astype(np.float64),
            use_floor=z["use_floor"].astype(np.float64),
            friction_ratio=z["friction_ratio"].astype(np.float64),
            X_cand=z["X_cand"].astype(np.float64),
            cand_names=cand_names,
            outer_folds=tuple(outer_folds),
            signal_close_ts=z["signal_close_ts"].astype(np.int64),
            win_start_ts=z["win_start_ts"].astype(np.int64),
            effective_end_ts=z["effective_end_ts"].astype(np.int64),
            segment_keys=z["segment_keys"].astype(str),
            bar_idx_strict=z["bar_idx_strict"].astype(np.int64),
        )


def run_determinism_suite(bundle_npz_path: Path, beta_2d: float) -> Dict[str, Any]:
    env_threads = {
        k: os.environ.get(k, "")
        for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
    }
    if any(v != "1" for v in env_threads.values()):
        raise E03ContractError("BLAS_THREADS_NOT_PINNED_TO_1", f"Expected single-thread BLAS env, got {env_threads}")

    sys_mod_audit = assert_zero_forbidden_modules_loaded(context="e03_determinism_worker")
    ds_a2 = load_real_a2_30m_blind_bundle_e03(bundle_npz_path)

    # Purely synthetic ~40% CLEAN_ADVANCE / ~59% EARLY_BREAKDOWN blind baseline law from (b, q) ONLY (`REM-E03-S1-04`: ZERO real Y!)
    b_s = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
    q_s = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
    p_clean_blind = sigmoid_vec(-0.42 + 0.35 * b_s + 0.28 * q_s + 0.18 * b_s * q_s + 0.12 * (q_s**2))
    p_eb_blind = np.clip(0.985 - p_clean_blind, 0.01, 0.95)

    runs: List[Dict[str, Any]] = []
    for rep_i in (1, 2):
        rid, sd = derive_e03_seed("REAL_A2_30M_BLIND_WC_V3B", rep_i, namespace=STEP1_DETERMINISM_NAMESPACE)
        out_null = draw_v3b_coupled_4state_path_null(ds_a2, p_clean_blind, p_eb_blind, sd, v_wave=0.28, v_block=0.06)
        res = run_e03_full_replication(ds_a2, out_null, boot_draws=4000, boot_seed=sd & 0x7FFFFFFF)
        g = res["gate"]
        runs.append(
            {
                "run_id": rid,
                "mean_4yr_delta_auc": g["mean_4yr_delta_auc"],
                "decision_one_sided_95_bonf_low": g["decision_one_sided_95_bonf_low"],
                "conservative_p_one_sided": g["conservative_p_one_sided"],
                "marginal_g1_null_rejected_0p05": g["marginal_g1_null_rejected_0p05"],
                "eb_diff_top30": g["early_breakdown_gate4"]["by_mode"]["fold_equal_top30"]["mean_4yr_eb_rate_diff"],
                "r_clip_diff_top30": g["r_clip_endpoint_gate5"]["by_mode"]["fold_equal_top30"]["mean_4yr_r_clip_diff"],
                "joint_noninferiority_promoted": g["joint_noninferiority_promoted"],
                "joint_verdict": g["joint_verdict"],
                "oof_p_cand_head8": res["oof_p_cand_head8"],
                "selected_top5_fold2020": res["folds"][0]["selected_top5_cols"],
            }
        )

    for scen_tag, scen_code, use_v3a, beta_v in (
        ("SYNTH_N3_V3A", "N3", True, 0.0),
        ("SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE", "FP_EARLY_BREAK_COUNTEREXAMPLE", False, 0.0),
        ("SYNTH_P1_2DELTA", "P1", False, float(beta_2d)),
    ):
        rid, sd = derive_e03_seed(scen_tag, 1, namespace=STEP1_DETERMINISM_NAMESPACE)
        ds_s, out_s, _ = generate_e03_coupled_path_synthetic_dataset(scen_code, sd, waves_per_year=500, p1_beta_drift=beta_v)
        if use_v3a:
            v3a_r = run_v3a_equal_length_wave_permutation_path_e03(ds_s, out_s, sd ^ 0x13579BDF, use_sync_block_in_stratum=True)
            out_run = v3a_r["outcomes_perm"]
        else:
            out_run = out_s
        res_s = run_e03_full_replication(ds_s, out_run, boot_draws=4000, boot_seed=sd & 0x7FFFFFFF)
        g = res_s["gate"]
        runs.append(
            {
                "run_id": rid,
                "mean_4yr_delta_auc": g["mean_4yr_delta_auc"],
                "decision_one_sided_95_bonf_low": g["decision_one_sided_95_bonf_low"],
                "conservative_p_one_sided": g["conservative_p_one_sided"],
                "marginal_g1_null_rejected_0p05": g["marginal_g1_null_rejected_0p05"],
                "eb_diff_top30": g["early_breakdown_gate4"]["by_mode"]["fold_equal_top30"]["mean_4yr_eb_rate_diff"],
                "r_clip_diff_top30": g["r_clip_endpoint_gate5"]["by_mode"]["fold_equal_top30"]["mean_4yr_r_clip_diff"],
                "joint_noninferiority_promoted": g["joint_noninferiority_promoted"],
                "joint_verdict": g["joint_verdict"],
                "oof_p_cand_head8": res_s["oof_p_cand_head8"],
                "selected_top5_fold2020": res_s["folds"][0]["selected_top5_cols"],
            }
        )

    return {
        "env_threads": env_threads,
        "sys_modules_audit": sys_mod_audit,
        "runs": runs,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bundle-npz", required=True)
    ap.add_argument("--beta-2d", type=float, required=True)
    ap.add_argument("--out-json", required=True)
    args = ap.parse_args()

    res = run_determinism_suite(Path(args.bundle_npz), float(args.beta_2d))
    Path(args.out_json).write_text(json.dumps(res, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
