"""Standalone cross-process determinism worker for E02 Step 1 Rev.2 (`E02-G3` + `REV-S1-01..04`).

Launched in 2 completely independent fresh Python subprocesses under:
`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`
to verify discrete selections/counts match 100% and continuous float64 scores match to `<= 1e-12`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

from e02_contracts import (
    assert_step1_blind_columns,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    derive_e02_seed,
)
from e02_vectorized_math import FoldIndexSplit, draw_v3b_conditional_null_labels, sigmoid_vec
from e02_vectorized_math_rev2 import (
    PreparedPipelineDatasetRev2,
    calibrate_v3b_latent_shares_from_binary_residuals_rev2,
    cross_fit_v1_baseline_probs_for_v3b_rev2,
    generate_formal_scale_synthetic_dataset_rev2,
    run_e02_full_replication_rev2,
)

STEP1_REV2_DETERMINISM_NAMESPACE = "E02_STEP1_REV2_CROSS_PROC_N5"


def load_real_a2_30m_blind_bundle_rev2(npz_path: Path, join_pq_path: Path) -> PreparedPipelineDatasetRev2:
    with np.load(npz_path, allow_pickle=False) as z:
        event_ids = z["event_ids"].astype(str)
        years = z["years"].astype(np.int64)
        symbols = z["symbols"].astype(str)
        tfs = z["tfs"].astype(str)
        wave_ids = z["wave_ids"].astype(str)
        sym30d = z["sym30d_clusters"].astype(str)
        cal30d = z["cal30d_clusters"].astype(str)
        weights = z["weights"].astype(np.float64)
        b = z["b"].astype(np.float64)
        q = z["q"].astype(np.float64)
        native_sl = z["native_sl"].astype(np.float64)
        use_floor = z["use_floor"].astype(np.float64)
        friction_ratio = z["friction_ratio"].astype(np.float64)
        X_cand = z["X_cand"].astype(np.float64)
        cand_names = tuple(str(x) for x in z["cand_names"].tolist())
        folds_meta = json.loads(bytes(z["folds_json_u8"].tobytes()).decode("utf-8"))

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
        context="rev2_worker_blind_timestamps",
    )
    df_j = pd.read_parquet(join_pq_path, columns=list(ts_cols))
    sub = (
        df_j[(df_j["cohort"] == "Cohort_W2_A2_SB1_MainTF") & (df_j["timeframe"] == "30m")]
        .sort_values("d_row_idx")
        .reset_index(drop=True)
    )
    if not np.array_equal(sub["event_uid"].astype(str).to_numpy(), event_ids):
        raise RuntimeError("A2 30m event_uid alignment mismatch in load_real_a2_30m_blind_bundle_rev2")

    o_end = sub["outcome_end_ts"].to_numpy(dtype=np.int64)
    e1_raw = sub["e1_exit_ts"]
    e1_isna = pd.isna(e1_raw).to_numpy()
    e1_vals = np.where(e1_isna, -1, e1_raw.to_numpy(dtype=np.float64)).astype(np.int64)
    eff_end = np.where(e1_vals > 0, np.maximum(o_end, e1_vals), o_end)

    outer_folds: List[FoldIndexSplit] = []
    for fm in folds_meta:
        in_sp = tuple((int(iv), np.asarray(itr, dtype=np.int64), np.asarray(iva, dtype=np.int64)) for iv, itr, iva in fm["inner_splits"])
        outer_folds.append(
            FoldIndexSplit(
                val_year=int(fm["val_year"]),
                train_idx=np.asarray(fm["train_idx"], dtype=np.int64),
                val_idx=np.asarray(fm["val_idx"], dtype=np.int64),
                inner_splits=in_sp,
            )
        )

    return PreparedPipelineDatasetRev2(
        dataset_id="REAL_A2_30M_BLIND_Y_V3B_REV2",
        tf_vocab=("30m",),
        has_strategy_controls=True,
        event_ids=event_ids,
        years=years,
        symbols=symbols,
        tfs=tfs,
        wave_ids=wave_ids,
        sym30d_clusters=sym30d,
        cal30d_clusters=cal30d,
        weights=weights,
        b=b,
        q=q,
        native_sl=native_sl,
        use_floor=use_floor,
        friction_ratio=friction_ratio,
        X_cand=X_cand,
        cand_names=cand_names,
        outer_folds=tuple(outer_folds),
        signal_close_ts=sub["signal_close_ts"].to_numpy(dtype=np.int64),
        win_start_ts=sub["win_start_ts"].to_numpy(dtype=np.int64),
        effective_end_ts=eff_end,
        segment_keys=np.asarray(sub["segment_key"].tolist(), dtype="U96"),
        bar_idx_strict=sub["bar_idx_strict"].to_numpy(dtype=np.int64),
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a2-blind-npz", type=Path, required=True)
    ap.add_argument("--a2-join-parquet", type=Path, required=True)
    ap.add_argument("--out-json", type=Path, required=True)
    ap.add_argument("--n-reps", type=int, default=5)
    ap.add_argument("--p1-beta", type=float, required=True)
    args = ap.parse_args()

    thread_env = {
        k: os.environ.get(k, "")
        for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
    }
    if any(v != "1" for v in thread_env.values()):
        raise RuntimeError(f"Single-thread BLAS env required, got {thread_env}")

    synth_reps: List[Dict[str, Any]] = []
    for r in range(1, int(args.n_reps) + 1):
        rid, sd = derive_e02_seed("SYNTH_P1_DELTA_REV2", r, namespace=STEP1_REV2_DETERMINISM_NAMESPACE)
        ds_s, y_s, _, _ = generate_formal_scale_synthetic_dataset_rev2(
            "P1", sd, waves_per_year=500, p1_beta_shape=float(args.p1_beta)
        )
        res_s = run_e02_full_replication_rev2(ds_s, y_s, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
        synth_reps.append({"rep_id": rid, "result": res_s})

    ds_a2 = load_real_a2_30m_blind_bundle_rev2(args.a2_blind_npz, args.a2_join_parquet)
    _, sd_y0 = derive_e02_seed("A2_30M_BLIND_Y0_REV2", 1, namespace=STEP1_REV2_DETERMINISM_NAMESPACE)
    b_std = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
    q_std = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
    p_blind_law = sigmoid_vec(-0.3 + 0.45 * b_std + 0.35 * q_std + 0.25 * b_std * q_std + 0.15 * (q_std**2))
    y0_blind = draw_v3b_conditional_null_labels(ds_a2, p_blind_law, sd_y0, v_wave=0.28, v_block=0.07)

    p_v1_cf, cf_audit = cross_fit_v1_baseline_probs_for_v3b_rev2(ds_a2, y0_blind)
    icc_cal = calibrate_v3b_latent_shares_from_binary_residuals_rev2(ds_a2, y0_blind, p_v1_cf)
    vw_cal = float(icc_cal["calibrated_latent_v_wave"])
    vb_cal = float(icc_cal["calibrated_latent_v_block"])

    a2_reps: List[Dict[str, Any]] = []
    for r in range(1, int(args.n_reps) + 1):
        rid, sd = derive_e02_seed("REAL_A2_30M_V3B_BLIND_REV2", r, namespace=STEP1_REV2_DETERMINISM_NAMESPACE)
        y_null = draw_v3b_conditional_null_labels(ds_a2, p_v1_cf, sd, v_wave=vw_cal, v_block=vb_cal)
        res_a2 = run_e02_full_replication_rev2(ds_a2, y_null, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
        a2_reps.append({"rep_id": rid, "result": res_a2})

    mod_audit = assert_zero_forbidden_modules_loaded(context="e02_determinism_worker_rev2")
    payload: Dict[str, Any] = {
        "pid": os.getpid(),
        "thread_env": thread_env,
        "n_reps": int(args.n_reps),
        "crossfit_purge_audit": cf_audit,
        "calibrated_icc_shares": icc_cal,
        "synth_p1_reps": synth_reps,
        "real_a2_30m_blind_v3b_reps": a2_reps,
        "sys_modules_audit": mod_audit,
    }
    det_core = {
        "n_reps": payload["n_reps"],
        "crossfit_purge_audit": cf_audit,
        "calibrated_icc_shares": icc_cal,
        "synth_p1_reps": synth_reps,
        "real_a2_30m_blind_v3b_reps": a2_reps,
    }
    payload["deterministic_core_sha256"] = canonical_hash(det_core)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
