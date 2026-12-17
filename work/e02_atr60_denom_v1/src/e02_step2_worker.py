"""Isolated Single-Threaded Calibration Chunk Worker for E02 Step 2 (`N=2,000` Formal `Control-N3_v3`).

`S2-G2` Physical Isolation Guarantee:
- This worker NEVER opens any outcome table or legacy prediction file, and NEVER receives real labels!
- For `REAL_A2_30M_V3B`, it receives ONLY the blind `<= t` feature bundle (`a2_30m_blind_x_bundle.npz` +
  blind timestamps) and the `V1`-only purged baseline probability vector `(p_hat_v1, v_wave, v_block)` stored in
  `a2_v1_null_params_no_real_y.npz`, generating synthetic null labels `Y*_r` inside each replication `r`!
- Strictly enforces `OMP_NUM_THREADS=1` inside each worker process so `6`-process parallel execution is 100%
  bit-for-bit identical to `1`-process sequential execution.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from e02_contracts import (
    E02ContractError,
    SEED_ROOT,
    STEP2_FORMAL_RESERVED_NAMESPACE,
    assert_zero_forbidden_modules_loaded,
    derive_e02_seed,
)
from e02_determinism_worker_rev2 import load_real_a2_30m_blind_bundle_rev2
from e02_vectorized_math import draw_v3b_conditional_null_labels, run_v3a_equal_length_wave_permutation_vec
from e02_vectorized_math_rev2 import (
    PreparedPipelineDatasetRev2,
    generate_formal_scale_synthetic_dataset_rev2,
    run_e02_full_replication_rev2,
)

_CACHED_A2_BLIND_DS: Optional[PreparedPipelineDatasetRev2] = None
_CACHED_A2_V1_NULL_PARAMS: Optional[Tuple[np.ndarray, float, float]] = None


def _assert_single_thread_blas_worker() -> Dict[str, str]:
    env_map = {
        k: os.environ.get(k, "")
        for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")
    }
    if any(v != "1" for v in env_map.values()):
        raise E02ContractError("WORKER_NOT_SINGLE_THREAD_BLAS", f"Worker requires 1-thread BLAS, got {env_map}")
    return env_map


def _get_real_a2_blind_and_null_params(
    blind_npz_path: Path,
    blind_join_pq_path: Path,
    null_params_npz_path: Path,
) -> Tuple[PreparedPipelineDatasetRev2, np.ndarray, float, float]:
    global _CACHED_A2_BLIND_DS, _CACHED_A2_V1_NULL_PARAMS
    if _CACHED_A2_BLIND_DS is None:
        _CACHED_A2_BLIND_DS = load_real_a2_30m_blind_bundle_rev2(blind_npz_path, blind_join_pq_path)
    if _CACHED_A2_V1_NULL_PARAMS is None:
        with np.load(null_params_npz_path, allow_pickle=False) as z:
            allowed_keys = {"p_hat_v1", "v_wave", "v_block"}
            if set(z.files) != allowed_keys:
                raise E02ContractError("FORBIDDEN_KEYS_IN_NULL_PARAMS_NPZ", f"Unexpected keys {z.files}")
            p_hat = z["p_hat_v1"].astype(np.float64)
            vw = float(z["v_wave"][0])
            vb = float(z["v_block"][0])
        _CACHED_A2_V1_NULL_PARAMS = (p_hat, vw, vb)
    p_h, vw_v, vb_v = _CACHED_A2_V1_NULL_PARAMS
    return _CACHED_A2_BLIND_DS, p_h, vw_v, vb_v


def execute_calibration_chunk(task: Dict[str, Any]) -> Dict[str, Any]:
    """Execute one deterministic chunk `[start_rep .. end_rep]` for a single Step 2 environment."""
    _assert_single_thread_blas_worker()
    assert_zero_forbidden_modules_loaded(context="e02_step2_worker")

    env_key = str(task["env_key"])
    scen = str(task["scenario"])
    waves_per_year = int(task["waves_per_year"])
    p1_beta = float(task.get("p1_beta") or 0.0)
    start_rep = int(task["start_rep"])
    end_rep = int(task["end_rep"])
    namespace = str(task.get("namespace", STEP2_FORMAL_RESERVED_NAMESPACE))
    allow_formal = bool(task.get("allow_step2_formal", True))
    boot_draws = int(task.get("boot_draws", 20000))
    out_chunk_json = Path(task["out_chunk_json"]) if task.get("out_chunk_json") else None

    if out_chunk_json is not None and out_chunk_json.is_file():
        cached = json.loads(out_chunk_json.read_text(encoding="utf-8"))
        if len(cached.get("rep_records", [])) == (end_rep - start_rep + 1):
            return {"env_key": env_key, "start_rep": start_rep, "end_rep": end_rep, "n_done": len(cached["rep_records"]), "resumed": True}

    blind_npz = Path(task["blind_npz_path"]) if task.get("blind_npz_path") else None
    blind_join = Path(task["blind_join_pq_path"]) if task.get("blind_join_pq_path") else None
    null_npz = Path(task["null_params_npz_path"]) if task.get("null_params_npz_path") else None

    rep_records: List[Dict[str, Any]] = []
    for rep_idx in range(start_rep, end_rep + 1):
        run_id, sd = derive_e02_seed(
            env_key,
            rep_idx,
            seed_root=SEED_ROOT,
            namespace=namespace,
            allow_step2_formal=allow_formal,
        )
        v3a_meta: Optional[Dict[str, Any]] = None

        if scen == "REAL_A2_30M":
            if blind_npz is None or blind_join is None or null_npz is None:
                raise E02ContractError("MISSING_A2_BLIND_PATHS", "Missing A2 blind paths for REAL_A2_30M_V3B")
            ds_a2, p_hat_v1, vw_a2, vb_a2 = _get_real_a2_blind_and_null_params(blind_npz, blind_join, null_npz)
            y_star = draw_v3b_conditional_null_labels(ds_a2, p_hat_v1, sd, v_wave=vw_a2, v_block=vb_a2)
            res = run_e02_full_replication_rev2(ds_a2, y_star, boot_draws=boot_draws, boot_seed=sd & 0x7FFFFFFF)
            n_rows_rep, n_cands_rep = len(ds_a2.b), len(ds_a2.cand_names)
        else:
            ds_s, y_true, p_base, _ = generate_formal_scale_synthetic_dataset_rev2(
                scen,
                sd,
                waves_per_year=waves_per_year,
                p1_beta_shape=p1_beta,
            )
            n_rows_rep, n_cands_rep = len(ds_s.b), len(ds_s.cand_names)
            if env_key.endswith("_V3A"):
                v3a_out = run_v3a_equal_length_wave_permutation_vec(
                    ds_s,
                    y_true,
                    sd ^ 0x2468ACE0,
                    use_sync_block_in_stratum=(scen == "N3"),
                )
                y_run = v3a_out["y_perm"]
                v3a_meta = {
                    "status": str(v3a_out["status"]),
                    "exchangeable_weight_share": float(v3a_out["exchangeable_weight_share"]),
                    "singleton_bucket_count": int(v3a_out["singleton_bucket_count"]),
                    "effective_swap_rate": float(v3a_out["effective_swap_rate"]),
                    "obs03_audit_passed": bool(v3a_out["obs03_donor_audit"]["passed"]),
                    "donor_trace_hash": str(v3a_out["donor_trace_hash"]),
                }
            elif env_key.endswith("_V3B"):
                vw = 0.0 if scen == "N0" else (0.4 if scen in ("N1", "N3") else 0.25)
                vb = 0.2 if scen == "N3" else 0.0
                y_run = draw_v3b_conditional_null_labels(ds_s, p_base, sd ^ 0x369CF258, v_wave=vw, v_block=vb)
            else:
                y_run = y_true
            res = run_e02_full_replication_rev2(ds_s, y_run, boot_draws=boot_draws, boot_seed=sd & 0x7FFFFFFF)

        g = res["gate"]
        rec: Dict[str, Any] = {
            "rep_idx": int(rep_idx),
            "run_id": run_id,
            "seed_64": int(sd),
            "n_rows": int(n_rows_rep),
            "n_cand_cols": int(n_cands_rep),
            "mean_4yr_delta_auc": float(g["mean_4yr_delta_auc"]),
            "mean_4yr_brier_cand": float(g["mean_4yr_brier_cand"]),
            "mean_4yr_brier_base": float(g["mean_4yr_brier_base"]),
            "brier_not_worse": bool(g["brier_not_worse"]),
            "n_positive_years": int(g["n_positive_years"]),
            "leave_top1_symbol_retention": float(g["leave_top1_symbol_retention"]),
            "display_two_sided_95_low": float(g["display_two_sided_95_low"]),
            "display_two_sided_95_high": float(g["display_two_sided_95_high"]),
            "decision_one_sided_95_bonf_low": float(g["decision_one_sided_95_bonf_low"]),
            "conservative_boot_se": float(g["conservative_boot_se"]),
            "conservative_p_one_sided": float(g["conservative_p_one_sided"]),
            "boot_valid_95pct_ok": bool(g["boot_valid_95pct_ok"]),
            "null_rejected_alpha_0p05": bool(g["null_rejected_alpha_0p05"]),
            "full_g1_promoted": bool(g["full_g1_promoted"]),
            "c_stars_v1": [float(f["c_star_v1"]) for f in res["folds"]],
            "c_stars_cand": [float(f["c_star_cand"]) for f in res["folds"]],
            "selected_top5_by_fold": [list(f["selected_top5_cols"]) for f in res["folds"]],
        }
        if v3a_meta is not None:
            rec["v3a"] = v3a_meta
        rep_records.append(rec)

    chunk_payload = {
        "env_key": env_key,
        "scenario": scen,
        "waves_per_year": waves_per_year,
        "start_rep": start_rep,
        "end_rep": end_rep,
        "rep_records": rep_records,
    }
    if out_chunk_json is not None:
        out_chunk_json.parent.mkdir(parents=True, exist_ok=True)
        tmp_p = out_chunk_json.with_suffix(".json.tmp")
        tmp_p.write_text(json.dumps(chunk_payload, sort_keys=True) + "\n", encoding="utf-8")
        tmp_p.replace(out_chunk_json)
        return {"env_key": env_key, "start_rep": start_rep, "end_rep": end_rep, "n_done": len(rep_records), "resumed": False}
    return chunk_payload
