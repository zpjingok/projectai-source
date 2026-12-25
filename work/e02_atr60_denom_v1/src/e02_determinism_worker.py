"""Standalone cross-process determinism worker for E02 Step 1 (`E02-G3`).

Launched in 2 completely independent fresh Python subprocesses under:
`OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1`
to prove discrete selections/counts match 100% and continuous float64 scores match to `<= 1e-12`
(and pass OBS-02 `compare_cross_arch` `atol=1e-10`).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from e02_contracts import (
    STEP1_DETERMINISM_NAMESPACE,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    derive_e02_seed,
)
from e02_vectorized_math import (
    FoldIndexSplit,
    PreparedPipelineDataset,
    cross_fit_v1_baseline_probs_for_v3b,
    draw_v3b_conditional_null_labels,
    generate_formal_scale_synthetic_dataset,
    run_e02_full_replication,
    sigmoid_vec,
)


def _load_real_a2_30m_blind_bundle(npz_path: Path) -> PreparedPipelineDataset:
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
    return PreparedPipelineDataset(
        dataset_id="REAL_A2_30M_BLIND_Y_V3B",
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
    )


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a2-blind-npz", type=Path, required=True)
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
        rid, sd = derive_e02_seed("SYNTH_P1_DELTA", r, namespace=STEP1_DETERMINISM_NAMESPACE)
        ds_s, y_s, _, _ = generate_formal_scale_synthetic_dataset("P1", sd, waves_per_year=500, p1_beta_shape=float(args.p1_beta))
        res_s = run_e02_full_replication(ds_s, y_s, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
        synth_reps.append({"rep_id": rid, "result": res_s})

    ds_a2 = _load_real_a2_30m_blind_bundle(args.a2_blind_npz)
    # Strictly blind-Y synthetic baseline seed draw -> cross-fit V1 on training folds -> v3B null reps
    _, sd_y0 = derive_e02_seed("A2_30M_BLIND_Y0", 1, namespace=STEP1_DETERMINISM_NAMESPACE)
    b_std = (ds_a2.b - float(np.mean(ds_a2.b))) / max(float(np.std(ds_a2.b)), 1e-12)
    q_std = (ds_a2.q - float(np.mean(ds_a2.q))) / max(float(np.std(ds_a2.q)), 1e-12)
    p_blind_law = sigmoid_vec(-0.3 + 0.45 * b_std + 0.35 * q_std + 0.25 * b_std * q_std + 0.15 * (q_std**2))
    y0_blind = draw_v3b_conditional_null_labels(ds_a2, p_blind_law, sd_y0)
    p_v1_cf = cross_fit_v1_baseline_probs_for_v3b(ds_a2, y0_blind)

    a2_reps: List[Dict[str, Any]] = []
    for r in range(1, int(args.n_reps) + 1):
        rid, sd = derive_e02_seed("REAL_A2_30M_V3B_BLIND", r, namespace=STEP1_DETERMINISM_NAMESPACE)
        y_null = draw_v3b_conditional_null_labels(ds_a2, p_v1_cf, sd)
        res_a2 = run_e02_full_replication(ds_a2, y_null, boot_draws=20000, boot_seed=sd & 0x7FFFFFFF)
        a2_reps.append({"rep_id": rid, "result": res_a2})

    mod_audit = assert_zero_forbidden_modules_loaded(context="e02_determinism_worker")
    payload: Dict[str, Any] = {
        "pid": os.getpid(),
        "thread_env": thread_env,
        "n_reps": int(args.n_reps),
        "synth_p1_reps": synth_reps,
        "real_a2_30m_blind_v3b_reps": a2_reps,
        "sys_modules_audit": mod_audit,
    }
    det_core = {
        "n_reps": payload["n_reps"],
        "synth_p1_reps": payload["synth_p1_reps"],
        "real_a2_30m_blind_v3b_reps": payload["real_a2_30m_blind_v3b_reps"],
    }
    payload["deterministic_core_sha256"] = canonical_hash(det_core)
    args.out_json.parent.mkdir(parents=True, exist_ok=True)
    args.out_json.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
