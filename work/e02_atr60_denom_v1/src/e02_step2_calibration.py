"""E02 Step 2 Formal `Control-N3_v3` (`N=2,000`) Statistical Calibration Coordinator.

Strictly obeys ZPJ's written Step 2 execution order (`[x] Step 1 Rev.2 / [x] Step 2 / [ ] Step 3`):
- Preserves all `66` sealed protected files (`21` upstream + `23` Step 1 v1 + `22` Step 1 Rev.2) and `317`-line
  `runs/evolution_ledger.jsonl` byte-for-byte untouched;
- Enforces `S2-G1`: `g1_delta_auc_target = +0.010` untouched; executes all `13` locked `500 waves/year` environments
  (`N=2,000` each) PLUS the pre-registered `14th` companion asymptotic power environment `SYNTH_P1_DELTA_1500W`
  (`1,500 waves/year`, `δ = +0.010`, `N=2,000`), and locks the `Step 3` `294 waves/year` finite-sample power rule;
- Enforces `S2-G2`: Real `A2 30m` `Y60` (with `OBS-01b` integer-tick rational boundary check) is computed ONLY inside
  `prepare_s2_g2_v1_null_params_isolated` against a `V1`-only stripped dataset (`X_cand.shape == (15827, 0)`), used
  ONLY for wave-purged `V1` cross-fitting and `<= 2019` Mehler Hermite ICC calibration, and explicitly `del`-eted
  before spawning the `6` single-threaded calibration worker processes! Zero outer morphology candidate model is ever
  fitted on real `Y60` or `Y14` (`Step 3 = NOT_RUN_BLIND_Y_LOCKED`).
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import json
import multiprocessing as mp
import os
import platform
import resource
import shutil
import sys
import time
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from e02_contracts import (
    DOMESTIC_ALLOWED_10,
    D_CUTOFF_SHANGHAI_SEC,
    E01_D_ONLY_CACHE_EXPECTED_SHA256,
    E02ContractError,
    FILL_BRIDGE_G0_STATUS,
    FORMAL_CALIBRATION_N,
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
    STEP2_FORMAL_RESERVED_NAMESPACE,
    WILSON_Z_95,
    WORK_ORDER_ID,
    WORK_ORDER_SUBTITLE,
    assert_d_cutoff_shanghai,
    assert_step1_blind_columns,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    scan_python_sources_ast_strict,
    sha256_file,
)
from e02_determinism_worker_rev2 import load_real_a2_30m_blind_bundle_rev2
from e02_step2_contracts import (
    AUTHORIZED_STAGE_STEP2,
    G1_DELTA_TARGET_LOCKED,
    G1_TWO_DELTA_TARGET_LOCKED,
    OBS01B_NARROW_BAND_TOL,
    STEP2_ALL_14_ENVS,
    STEP2_ASYMP_1DELTA_1500W_ENV,
    STEP2_FINITE_1DELTA_500W_ENV,
    STEP2_MANDATORY_FPR_11_ENVS,
    STEP2_POWER_2DELTA_500W_ENV,
    STEP2_REVISION_ID,
    STEP2_V3A_3_ENVS,
    STEP3_BLIND_SCIENCE_LOCK,
    V3A_MEAN_MEDIAN_ABS_TOL,
    V3A_MIN_EXCHANGEABLE_SHARE,
    arbitrate_y60_obs01b_single,
    evaluate_wilson_step2_gate,
    scan_step2_s2_g2_ast_isolation,
)
from e02_step2_worker import execute_calibration_chunk
from e02_vectorized_math_rev2 import (
    PreparedPipelineDatasetRev2,
    calibrate_v3b_latent_shares_from_binary_residuals_rev2,
    cross_fit_v1_baseline_probs_for_v3b_rev2,
    verify_v3b_dependency_reproduction_rev2,
)

SEALED_STEP1_V1_REVIEW_ZIP_SHA256 = "9b69a8287a6c1b97afe16b5962fc2dcd2a4446a228834d226b7ed00ed0eb8ea7"
SEALED_STEP1_REV2_REVIEW_ZIP_SHA256 = "1ecbc69551daec9cd80cf31bf4610755106463f09fac7e91a197f4616f80966c"
SEALED_LOCAL_JOIN_SHA256 = "c40462440ba25e87d31d67c214e2d2465cb94038361adb385279ce09fd837e3c"


def _peak_rss_mib_self_and_children() -> Tuple[float, float]:
    ru_s = resource.getrusage(resource.RUSAGE_SELF)
    ru_c = resource.getrusage(resource.RUSAGE_CHILDREN)
    div = (1024.0 * 1024.0) if sys.platform == "darwin" else 1024.0
    return float(ru_s.ru_maxrss) / div, float(ru_c.ru_maxrss) / div


def _total_cpu_sec_self_and_children() -> float:
    ru_s = resource.getrusage(resource.RUSAGE_SELF)
    ru_c = resource.getrusage(resource.RUSAGE_CHILDREN)
    return float(ru_s.ru_utime + ru_s.ru_stime + ru_c.ru_utime + ru_c.ru_stime)


def _append_access_log(log_path: Path, entry: Dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")


def _snapshot_all_66_protected_files_before_step2(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    """Lock all `21` upstream protected files + `23` sealed Step 1 v1 files + `22` sealed Step 1 Rev.2 files (`66` total)."""
    m_v1_path = e02_dir / "ARTIFACT_MANIFEST_STEP1.json"
    m_r2_path = e02_dir / "ARTIFACT_MANIFEST_STEP1_REV2.json"
    if (not m_v1_path.is_file()) or (not m_r2_path.is_file()):
        raise E02ContractError("MISSING_STEP1_SEALED_MANIFEST", "Step 1 v1 or Rev.2 manifest missing!")

    m_v1 = json.loads(m_v1_path.read_text(encoding="utf-8"))
    m_r2 = json.loads(m_r2_path.read_text(encoding="utf-8"))

    expected: Dict[str, str] = {**SEALED_PROTECTED_SHA256, **E01_D_ONLY_CACHE_EXPECTED_SHA256}
    for entry in m_v1["files"]:
        expected[f"work/e02_atr60_denom_v1/{entry['path']}"] = str(entry["sha256"])
    expected["work/e02_atr60_denom_v1/ARTIFACT_MANIFEST_STEP1.json"] = sha256_file(m_v1_path)
    expected["work/e02_atr60_denom_v1/E02_STEP1_REVIEW.zip"] = SEALED_STEP1_V1_REVIEW_ZIP_SHA256

    for entry in m_r2["files"]:
        expected[f"work/e02_atr60_denom_v1/{entry['path']}"] = str(entry["sha256"])
    expected["work/e02_atr60_denom_v1/ARTIFACT_MANIFEST_STEP1_REV2.json"] = sha256_file(m_r2_path)
    expected["work/e02_atr60_denom_v1/E02_STEP1_REV2_REVIEW.zip"] = SEALED_STEP1_REV2_REVIEW_ZIP_SHA256

    records: Dict[str, Dict[str, Any]] = {}
    for rel, exp_sha in sorted(expected.items()):
        p = repo_root / rel
        if not p.is_file():
            raise E02ContractError("MISSING_PROTECTED_ASSET", f"Missing protected file: {rel}")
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
        "schema_version": "E02_STEP2_PROTECTED_SNAPSHOT_V1",
        "n_protected_files": len(records),
        "all_expected_matched": True,
        "step1_v1_review_zip_sha256": records["work/e02_atr60_denom_v1/E02_STEP1_REVIEW.zip"]["sha256"],
        "step1_rev2_review_zip_sha256": records["work/e02_atr60_denom_v1/E02_STEP1_REV2_REVIEW.zip"]["sha256"],
        "files": records,
    }
    snap["snapshot_hash"] = canonical_hash(snap)
    return snap


def prepare_s2_g2_v1_null_params_isolated(
    repo_root: Path,
    e02_dir: Path,
    null_params_npz_path: Path,
    access_log_path: Path,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """S2-G2 Hard-Isolated `V1`-Only Real `Y60` Null Parameter Preparation:
    1. Loads `ds_full` from verified blind `X` bundle, immediately strips `X_cand` to `(15827, 0)` (`0` morphology cols!)
       and `del`s `ds_full` BEFORE touching `w2b_v2_strict_outcomes_A2_D_only.parquet`!
    2. Computes `Y60` with `OBS-01b` exact integer-tick rational boundary arbitration (`|ratio - 1.5| <= 1e-11`);
    3. Executes `cross_fit_v1_baseline_probs_for_v3b_rev2(ds_v1_only, y60_real)` + `<= 2019` Mehler Hermite ICC
       calibration + `50`-draw dependency reproduction audit;
    4. Explicitly `del`s `y60_real` and saves ONLY `(p_hat_v1, v_wave, v_block)` to `null_params_npz_path`!
    """
    join_pq = e02_dir / "d_only_local" / "d_only_a2_a1_atr60_blind_prefix_join.parquet"
    blind_npz = e02_dir / "d_only_local" / "a2_30m_blind_x_bundle.npz"
    out_a2_pq = repo_root / "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet"

    if sha256_file(join_pq) != SEALED_LOCAL_JOIN_SHA256:
        raise E02ContractError("LOCAL_JOIN_SHA_MISMATCH", str(join_pq))
    if sha256_file(out_a2_pq) != E01_D_ONLY_CACHE_EXPECTED_SHA256["work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet"]:
        raise E02ContractError("OUTCOMES_A2_SHA_MISMATCH", str(out_a2_pq))

    ds_loaded = load_real_a2_30m_blind_bundle_rev2(blind_npz, join_pq)
    n_a2 = len(ds_loaded.b)
    ds_v1_only = PreparedPipelineDatasetRev2(
        **{
            **ds_loaded.__dict__,
            "dataset_id": "REAL_A2_30M_S2_G2_V1_ONLY_NO_MORPHOLOGY",
            "X_cand": np.empty((n_a2, 0), dtype=np.float64),
            "cand_names": (),
        }
    )
    # Destroy `ds_loaded` (`X_cand`) BEFORE reading `w2b_v2_strict_outcomes_A2_D_only.parquet`!
    del ds_loaded
    if int(ds_v1_only.X_cand.shape[1]) != 0:
        raise E02ContractError("S2_G2_MORPHOLOGY_LEAK", "ds_v1_only must have 0 candidate columns!")

    blind_scale_cols = assert_step1_blind_columns(
        [
            "event_uid",
            "cohort",
            "timeframe",
            "d_row_idx",
            "signal_close_ts",
            "outcome_end_ts",
            "fill_status",
            "cost_2t_price",
            "cross_2024_H32",
            "atr14_strict",
            "atr60_strict",
            "sum_tr_60_ticks_int",
            "tick_size",
        ],
        context="step2_s2_g2_blind_scales",
    )
    df_j = pd.read_parquet(join_pq, columns=list(blind_scale_cols))
    sub = (
        df_j[(df_j["cohort"] == "Cohort_W2_A2_SB1_MainTF") & (df_j["timeframe"] == "30m")]
        .sort_values("d_row_idx")
        .reset_index(drop=True)
    )
    if not np.array_equal(sub["event_uid"].astype(str).to_numpy(), ds_v1_only.event_ids):
        raise E02ContractError("S2_G2_EVENT_UID_MISMATCH", "A2 30m event_uid mismatch in S2-G2 prep")

    assert_d_cutoff_shanghai(int(sub["signal_close_ts"].max()), "max_signal_close_ts", "s2_g2")
    assert_d_cutoff_shanghai(int(sub["outcome_end_ts"].max()), "max_outcome_end_ts", "s2_g2")

    out_proj_cols = ["signal_key", "net_advance_atr_H32", "fill_status", "cross_2024_H32", "h_end_ts_H32"]
    df_o = pd.read_parquet(out_a2_pq, columns=out_proj_cols)
    merged = sub.merge(df_o, left_on="event_uid", right_on="signal_key", how="left", validate="one_to_one")
    assert_d_cutoff_shanghai(int(merged["h_end_ts_H32"].max()), "max_h_end_ts_H32", "s2_g2")

    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_2",
            "module": "prepare_s2_g2_v1_null_params_isolated",
            "source_path": "work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_A2_D_only.parquet",
            "operation_mode": "S2_G2_PURGED_V1_CROSSFIT_AND_TRAIN_LE2019_MEHLER_ICC_ONLY_ZERO_OUTER_MORPHOLOGY",
            "columns_projected": out_proj_cols,
            "x_cand_cols_in_memory": 0,
            "y14_computed_or_fitted": False,
            "legacy_oof_probs_read": False,
            "rows_materialized": int(len(merged)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(merged["h_end_ts_H32"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )
    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_2",
            "module": "worker_blind_x_input_manifest",
            "source_path": "work/e02_atr60_denom_v1/d_only_local/a2_30m_blind_x_bundle.npz",
            "operation_mode": "S2_G2_WORKER_BLIND_X_ONLY_WITH_SYNTHETIC_Y_STAR_ZERO_REAL_Y",
            "columns_projected": ["b", "q", "native_sl", "use_floor", "friction_ratio", "X_cand_191_pure_morph"],
            "real_y_passed_to_workers": False,
            "rows_materialized": int(n_a2),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(sub["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    na14 = merged["net_advance_atr_H32"].to_numpy(dtype=np.float64)
    a14 = merged["atr14_strict"].to_numpy(dtype=np.float64)
    a60 = merged["atr60_strict"].to_numpy(dtype=np.float64)
    c2 = merged["cost_2t_price"].to_numpy(dtype=np.float64)
    tk = merged["tick_size"].to_numpy(dtype=np.float64)
    str60 = merged["sum_tr_60_ticks_int"].to_numpy(dtype=np.int64)

    all_filled = bool((merged["fill_status_x"] == "FILLED").all() and (merged["fill_status_y"] == "FILLED").all())
    zero_cross24 = bool((~merged["cross_2024_H32_x"].astype(bool)).all() and (~merged["cross_2024_H32_y"].astype(bool)).all())
    if (not all_filled) or (not zero_cross24) or (not bool(np.all(np.isfinite(na14)))):
        raise E02ContractError("S2_G2_ELIGIBILITY_VIOLATION", f"all_filled={all_filled}, zero_cross24={zero_cross24}")

    mfe_px = na14 * a14 + c2
    mfe_ticks = np.rint(mfe_px / tk).astype(np.int64)
    max_tick_err = float(np.max(np.abs(mfe_ticks.astype(np.float64) * tk - mfe_px)))
    if max_tick_err > 1e-7:
        raise E02ContractError("S2_G2_MFE_TICK_GRID_DRIFT", f"max_tick_err={max_tick_err}")

    ratio60_f64 = (mfe_ticks.astype(np.float64) * tk - c2) / a60
    margins_1p5 = np.abs(ratio60_f64 - 1.5)
    min_margin_1p5 = float(np.min(margins_1p5))
    y60_real = (ratio60_f64 >= 1.5).astype(np.float64)

    narrow_idxs = np.flatnonzero(margins_1p5 <= OBS01B_NARROW_BAND_TOL)
    n_flips = 0
    for idx_i in narrow_idxs.tolist():
        arb = arbitrate_y60_obs01b_single(
            mfe_ticks_int=int(mfe_ticks[idx_i]),
            sum_tr_60_ticks_int=int(str60[idx_i]),
            tick_size=float(tk[idx_i]),
            cost_2t_price=float(c2[idx_i]),
            atr60_f64=float(a60[idx_i]),
        )
        y60_real[idx_i] = float(arb["y60"])
        if arb["f64_boundary_flipped"]:
            n_flips += 1

    # S2-G2 Allowed Sub-step 1: Wave-disjoint + time-purged V1-only cross-fitting (`0` morphology cols!)
    p_hat_v1, cf_audit = cross_fit_v1_baseline_probs_for_v3b_rev2(ds_v1_only, y60_real)
    # S2-G2 Allowed Sub-step 2: `<= 2019` training-only Mehler Hermite binary-residual ICC calibration
    icc_cal = calibrate_v3b_latent_shares_from_binary_residuals_rev2(ds_v1_only, y60_real, p_hat_v1, max_train_year=2019)

    # Immediately destroy real Y60 array and outcome dataframe BEFORE dependency verification draws & worker spawn!
    del y60_real
    del merged
    del df_o
    del na14

    ver_50 = verify_v3b_dependency_reproduction_rev2(ds_v1_only, p_hat_v1, icc_cal, n_check_draws=50, seed=SEED_ROOT)
    if not ver_50["dependency_reproduced_ok"]:
        raise E02ContractError("REAL_A2_30M_V3B_DEPENDENCY_NOT_REPRODUCED", json.dumps(ver_50))

    null_params_npz_path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(
        null_params_npz_path,
        p_hat_v1=p_hat_v1.astype(np.float64),
        v_wave=np.array([float(icc_cal["calibrated_latent_v_wave"])], dtype=np.float64),
        v_block=np.array([float(icc_cal["calibrated_latent_v_block"])], dtype=np.float64),
    )
    with np.load(null_params_npz_path, allow_pickle=False) as zchk:
        npz_keys = sorted(list(zchk.files))

    ast_s2_g2 = scan_step2_s2_g2_ast_isolation(
        [
            e02_dir / "src" / "e02_step2_calibration.py",
            e02_dir / "src" / "e02_step2_worker.py",
        ]
    )
    if not ast_s2_g2["passed"]:
        raise E02ContractError("S2_G2_AST_ISOLATION_FAILED", json.dumps(ast_s2_g2))

    s2_g2_proof = {
        "schema_version": "E02_STEP2_S2_G2_REAL_Y60_ISOLATION_PROOF_V1",
        "obs01b_tick_and_narrow_band_audit": {
            "rows_checked": int(n_a2),
            "all_filled": all_filled,
            "zero_cross_2024": zero_cross24,
            "max_tick_grid_price_err": max_tick_err,
            "narrow_band_tol": OBS01B_NARROW_BAND_TOL,
            "narrow_band_1e11_hits": int(len(narrow_idxs)),
            "f64_boundary_flips_corrected": int(n_flips),
            "min_abs_margin_from_1p5": min_margin_1p5,
        },
        "x_cand_cols_visible_during_real_y60_stage": 0,
        "y60_deleted_before_worker_spawn": True,
        "y14_accessed_or_computed_in_step2": False,
        "legacy_oof_probs_accessed_in_step2": False,
        "outer_morphology_fitted_on_real_y60_count": 0,
        "real_outer_delta_auc_or_top5_computed_or_saved": False,
        "null_params_npz_keys_passed_to_workers": npz_keys,
        "ast_s2_g2_worker_coordinator_isolation": ast_s2_g2,
    }
    s2_g2_proof["proof_hash"] = canonical_hash(s2_g2_proof)

    real_dep_audit = {
        "crossfit_purge_audit": cf_audit,
        "icc_calibration": icc_cal,
        "dependency_verification_50_draws": ver_50,
    }
    return s2_g2_proof, real_dep_audit


def _summarize_delta_distribution(deltas: Sequence[float]) -> Dict[str, float]:
    arr = np.asarray(deltas, dtype=np.float64)
    qs = np.quantile(arr, [0.01, 0.025, 0.05, 0.10, 0.25, 0.50, 0.75, 0.90, 0.95, 0.975, 0.99])
    return {
        "mean": round(float(np.mean(arr)), 6),
        "sd": round(float(np.std(arr, ddof=1)), 6) if arr.size > 1 else 0.0,
        "min": round(float(np.min(arr)), 6),
        "q01": round(float(qs[0]), 6),
        "q025": round(float(qs[1]), 6),
        "q05": round(float(qs[2]), 6),
        "q10": round(float(qs[3]), 6),
        "q25": round(float(qs[4]), 6),
        "median": round(float(qs[5]), 6),
        "q75": round(float(qs[6]), 6),
        "q90": round(float(qs[7]), 6),
        "q95": round(float(qs[8]), 6),
        "q975": round(float(qs[9]), 6),
        "q99": round(float(qs[10]), 6),
        "max": round(float(np.max(arr)), 6),
    }


def build_sanitized_step2_review_zip(e02_dir: Path, manifest_files: Sequence[str]) -> Dict[str, Any]:
    zip_path = e02_dir / "E02_STEP2_REVIEW.zip"
    forbidden_exts = {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(manifest_files):
            p = e02_dir / rel
            if p.is_symlink():
                raise E02ContractError("SYMLINK_FORBIDDEN_IN_REVIEW_ZIP", rel)
            if p.suffix.lower() in forbidden_exts or rel.startswith(("d_only_cache/", "d_only_local/", "tmp_step2_chunks/")):
                raise E02ContractError("RAW_OR_CACHE_DATA_FORBIDDEN_IN_REVIEW_ZIP", rel)
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 16, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, p.read_bytes())

    return {
        "zip_filename": "E02_STEP2_REVIEW.zip",
        "file_count": len(manifest_files),
        "size_bytes": int(zip_path.stat().st_size),
        "sha256": sha256_file(zip_path),
    }


def run_step2_formal_calibration(
    repo_root: Path,
    e02_dir: Path,
    *,
    max_workers: int = L_TIER_MAX_CORES,
    chunk_size: int = 200,
) -> Dict[str, Any]:
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[k] = "1"
    os.environ["PYTHONHASHSEED"] = "0"

    if int(max_workers) < 1 or int(max_workers) > L_TIER_MAX_CORES:
        raise E02ContractError("INVALID_WORKER_COUNT", f"max_workers={max_workers} outside 1..{L_TIER_MAX_CORES}")

    t0 = time.perf_counter()
    cpu0 = _total_cpu_sec_self_and_children()
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    ev_dir = e02_dir / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    chunk_dir = e02_dir / "tmp_step2_chunks"
    chunk_dir.mkdir(parents=True, exist_ok=True)

    access_log_path = e02_dir / "data_access_log_step2.jsonl"
    if access_log_path.exists():
        access_log_path.unlink()

    # 1. Snapshot and verify all `66` sealed protected files BEFORE Step 2 starts
    prot_before = _snapshot_all_66_protected_files_before_step2(repo_root, e02_dir)
    (e02_dir / "PROTECTED_BEFORE_STEP2.json").write_text(
        json.dumps(prot_before, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    proto_r2 = json.loads((e02_dir / "PROTOCOL_REV2.json").read_text(encoding="utf-8"))
    bench_r2 = json.loads((e02_dir / "benchmark_1pct_n20_rev2.json").read_text(encoding="utf-8"))
    fpp_doc = json.loads((e02_dir / "fold_purge_proof.json").read_text(encoding="utf-8"))
    fpg_doc = json.loads((e02_dir / "feature_parent_graph.json").read_text(encoding="utf-8"))

    beta_d = float(proto_r2["frozen_model_and_gate_hyperparameters"]["p1_calibrated_beta_delta_0p010"])
    beta_2d = float(proto_r2["frozen_model_and_gate_hyperparameters"]["p1_calibrated_beta_2delta_0p020"])
    oracle_500w_ceiling = float(
        bench_r2["p1_disjoint_design_set_bisection"]["delta_0p010"]["theoretical_500w_power_assessment"][
            "asymptotic_one_sided_0p05_oracle_power"
        ]
    )

    # 2. Prepare S2-G2 hard-isolated V1-only real A2 30m null generator parameters (deletes real Y60 before worker spawn!)
    null_params_npz = chunk_dir / "a2_v1_null_params_no_real_y.npz"
    s2_g2_proof, real_dep_audit = prepare_s2_g2_v1_null_params_isolated(repo_root, e02_dir, null_params_npz, access_log_path)
    (ev_dir / "s2_g2_real_y60_isolation_proof.json").write_text(
        json.dumps(s2_g2_proof, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    blind_npz_str = str((e02_dir / "d_only_local" / "a2_30m_blind_x_bundle.npz").resolve())
    blind_join_str = str((e02_dir / "d_only_local" / "d_only_a2_a1_atr60_blind_prefix_join.parquet").resolve())
    null_npz_str = str(null_params_npz.resolve())

    # 3. Build the 14 environments x N=2,000 formal chunk schedule (`S2-G1`)
    # Schedule slower environments (`SYNTH_P1_DELTA_1500W` & `REAL_A2_30M_V3B`) first to eliminate tail worker straggling!
    env_defs: List[Tuple[str, str, int, Optional[float], Optional[float]]] = [
        ("SYNTH_P1_DELTA_1500W", "P1", 1500, G1_DELTA_TARGET_LOCKED, beta_d),
        ("REAL_A2_30M_V3B", "REAL_A2_30M", 294, None, None),
        ("SYNTH_N0_V3A", "N0", 500, None, None),
        ("SYNTH_N0_V3B", "N0", 500, None, None),
        ("SYNTH_N1_V3A", "N1", 500, None, None),
        ("SYNTH_N1_V3B", "N1", 500, None, None),
        ("SYNTH_N2_V3B", "N2", 500, None, None),
        ("SYNTH_N2_STEP_V3B", "N2_STEP", 500, None, None),
        ("SYNTH_N3_V3A", "N3", 500, None, None),
        ("SYNTH_N3_V3B", "N3", 500, None, None),
        ("SYNTH_N4_V3B", "N4", 500, None, None),
        ("SYNTH_P2_COUNTEREXAMPLE", "P2", 500, None, None),
        ("SYNTH_P1_2DELTA", "P1", 500, G1_TWO_DELTA_TARGET_LOCKED, beta_2d),
        ("SYNTH_P1_DELTA", "P1", 500, G1_DELTA_TARGET_LOCKED, beta_d),
    ]
    if set(e[0] for e in env_defs) != set(STEP2_ALL_14_ENVS):
        raise E02ContractError("ENV_SCHEDULE_MISMATCH", "14-environment schedule mismatch!")

    tasks: List[Dict[str, Any]] = []
    chunk_paths_by_env: Dict[str, List[Path]] = {e[0]: [] for e in env_defs}
    for env_key, scen, wpy, _, p1_b in env_defs:
        for s_rep in range(1, FORMAL_CALIBRATION_N + 1, chunk_size):
            e_rep = min(s_rep + chunk_size - 1, FORMAL_CALIBRATION_N)
            cp = chunk_dir / f"{env_key}__R{s_rep:04d}_{e_rep:04d}.json"
            chunk_paths_by_env[env_key].append(cp)
            tasks.append(
                {
                    "env_key": env_key,
                    "scenario": scen,
                    "waves_per_year": wpy,
                    "p1_beta": float(p1_b or 0.0),
                    "start_rep": s_rep,
                    "end_rep": e_rep,
                    "namespace": STEP2_FORMAL_RESERVED_NAMESPACE,
                    "allow_step2_formal": True,
                    "boot_draws": 20000,
                    "out_chunk_json": str(cp),
                    "blind_npz_path": blind_npz_str if scen == "REAL_A2_30M" else None,
                    "blind_join_pq_path": blind_join_str if scen == "REAL_A2_30M" else None,
                    "null_params_npz_path": null_npz_str if scen == "REAL_A2_30M" else None,
                }
            )

    print(
        f"[E02 Step 2] Launching {len(tasks)} formal chunks ({len(env_defs)} envs x N={FORMAL_CALIBRATION_N} = "
        f"{len(env_defs)*FORMAL_CALIBRATION_N} reps) across {max_workers} single-threaded spawn workers...",
        flush=True,
    )

    ctx = mp.get_context("spawn")
    done_chunks = 0
    with concurrent.futures.ProcessPoolExecutor(max_workers=int(max_workers), mp_context=ctx) as pool:
        futs = [pool.submit(execute_calibration_chunk, t) for t in tasks]
        for fut in concurrent.futures.as_completed(futs):
            info = fut.result()
            done_chunks += 1
            if done_chunks == 1 or done_chunks % 10 == 0 or done_chunks == len(tasks):
                el_min = (time.perf_counter() - t0) / 60.0
                print(
                    f"[{done_chunks:03d}/{len(tasks):03d}] {info['env_key']} R{info['start_rep']:04d}..R{info['end_rep']:04d} "
                    f"done (resumed={info['resumed']}) | elapsed={el_min:.2f}m",
                    flush=True,
                )

    # 4. Aggregate all 14 x 2,000 = 28,000 replications deterministically in canonical environment & rep_idx order
    env_meta_map = {e[0]: e for e in env_defs}
    environments_out: Dict[str, Any] = {}
    v3a_donor_envs: Dict[str, Any] = {}
    sym_per_env: Dict[str, Any] = {}
    total_reps_completed = 0
    total_outer_folds_audited = 0

    for env_key in STEP2_ALL_14_ENVS:
        _, scen, wpy, t_delta, p1_b = env_meta_map[env_key]
        all_reps: List[Dict[str, Any]] = []
        for cp in chunk_paths_by_env[env_key]:
            cdoc = json.loads(cp.read_text(encoding="utf-8"))
            all_reps.extend(cdoc["rep_records"])
        all_reps.sort(key=lambda r: int(r["rep_idx"]))

        rep_idxs = [int(r["rep_idx"]) for r in all_reps]
        if len(all_reps) != FORMAL_CALIBRATION_N or rep_idxs != list(range(1, FORMAL_CALIBRATION_N + 1)):
            raise E02ContractError("MISSING_OR_DUPLICATE_REPS", f"{env_key}: got {len(all_reps)} reps")

        total_reps_completed += FORMAL_CALIBRATION_N
        total_outer_folds_audited += FORMAL_CALIBRATION_N * 4

        deltas = [float(r["mean_4yr_delta_auc"]) for r in all_reps]
        d_dist = _summarize_delta_distribution(deltas)
        k_rej = sum(1 for r in all_reps if r["null_rejected_alpha_0p05"])
        k_prm = sum(1 for r in all_reps if r["full_g1_promoted"])
        n_boot_ok = sum(1 for r in all_reps if r["boot_valid_95pct_ok"])
        if n_boot_ok != FORMAL_CALIBRATION_N:
            raise E02ContractError("BOOTSTRAP_VALID_SHARE_BELOW_95PCT", f"{env_key}: only {n_boot_ok}/2000 valid boot")

        # Symmetry & from-scratch reselection audit across all 2,000 draws
        distinct_top5 = len({tuple(tuple(cols) for cols in r["selected_top5_by_fold"]) for r in all_reps})
        distinct_c_cd = len({tuple(r["c_stars_cand"]) for r in all_reps})
        distinct_c_v1 = len({tuple(r["c_stars_v1"]) for r in all_reps})
        if distinct_top5 <= 1:
            raise E02ContractError("FROZEN_TOPK_DETECTED_IN_STEP2", f"{env_key}: distinct_top5={distinct_top5}")
        sym_per_env[env_key] = {
            "n_replications_audited": FORMAL_CALIBRATION_N,
            "n_outer_folds_audited": FORMAL_CALIBRATION_N * 4,
            "distinct_outer_top5_tuples_across_2000": distinct_top5,
            "distinct_c_star_cand_vectors_across_2000": distinct_c_cd,
            "distinct_c_star_v1_vectors_across_2000": distinct_c_v1,
            "zero_frozen_topk_cheat_verified": distinct_top5 > 1,
        }

        rep_sha = canonical_hash(all_reps)
        sample_reps = [
            {
                "rep_idx": r["rep_idx"],
                "run_id": r["run_id"],
                "mean_4yr_delta_auc": round(r["mean_4yr_delta_auc"], 6),
                "decision_one_sided_95_bonf_low": round(r["decision_one_sided_95_bonf_low"], 6),
                "conservative_p_one_sided": round(r["conservative_p_one_sided"], 6),
                "null_rejected_alpha_0p05": r["null_rejected_alpha_0p05"],
                "full_g1_promoted": r["full_g1_promoted"],
                "fold0_selected_top5": r["selected_top5_by_fold"][0],
            }
            for r in (all_reps[:3] + all_reps[-2:])
        ]

        if env_key in STEP2_MANDATORY_FPR_11_ENVS:
            g_rej = evaluate_wilson_step2_gate("FPR", k_rej, FORMAL_CALIBRATION_N, failed_reps=0)
            g_prm = evaluate_wilson_step2_gate("FPR", k_prm, FORMAL_CALIBRATION_N, failed_reps=0)
            v3a_extra_ok = True
            if env_key in STEP2_V3A_3_ENVS:
                ex_shares = [float(r["v3a"]["exchangeable_weight_share"]) for r in all_reps]
                s_cnts = [int(r["v3a"]["singleton_bucket_count"]) for r in all_reps]
                sw_rates = [float(r["v3a"]["effective_swap_rate"]) for r in all_reps]
                obs03_all_ok = all(bool(r["v3a"]["obs03_audit_passed"]) and r["v3a"]["status"] == "OK" for r in all_reps)
                min_ex = min(ex_shares)
                abs_m_ok = abs(d_dist["mean"]) <= V3A_MEAN_MEDIAN_ABS_TOL
                abs_md_ok = abs(d_dist["median"]) <= V3A_MEAN_MEDIAN_ABS_TOL
                v3a_extra_ok = bool(obs03_all_ok and min_ex >= V3A_MIN_EXCHANGEABLE_SHARE and abs_m_ok and abs_md_ok)
                v3a_donor_envs[env_key] = {
                    "n_draws": FORMAL_CALIBRATION_N,
                    "stratum_definition": "YEAR_X_SYNC_30D_BLOCK_X_WAVELEN" if scen == "N3" else "YEAR_X_WAVELEN",
                    "obs03_all_2000_passed": obs03_all_ok,
                    "min_exchangeable_weight_share": round(min_ex, 6),
                    "mean_exchangeable_weight_share": round(float(np.mean(ex_shares)), 6),
                    "mean_singleton_bucket_count": round(float(np.mean(s_cnts)), 3),
                    "mean_effective_swap_rate": round(float(np.mean(sw_rates)), 6),
                    "mean_delta_auc": d_dist["mean"],
                    "median_delta_auc": d_dist["median"],
                    "abs_mean_le_0p003": abs_m_ok,
                    "abs_median_le_0p003": abs_md_ok,
                    "sample_donor_trace_hashes": [all_reps[0]["v3a"]["donor_trace_hash"], all_reps[-1]["v3a"]["donor_trace_hash"]],
                    "passed": v3a_extra_ok,
                }

            if g_rej["mandatory_gate_passed"] and g_prm["mandatory_gate_passed"] and v3a_extra_ok:
                env_verdict = "PASS"
            elif g_rej["blueprint_wilson_verdict"] == "FAIL" or g_prm["blueprint_wilson_verdict"] == "FAIL":
                env_verdict = "FAIL"
            else:
                env_verdict = "HOLD"

            environments_out[env_key] = {
                "role": "COUNTEREXAMPLE_NO_SIGNAL_FPR_GATE" if scen == "P2" else "NULL_FPR_GATE",
                "scenario": scen,
                "waves_per_year": wpy,
                "n_completed": FORMAL_CALIBRATION_N,
                "failed_reps": 0,
                "boot_valid_95pct_ok_count": n_boot_ok,
                "k_null_rejected_alpha_0p05": k_rej,
                "k_full_g1_promoted": k_prm,
                "null_rejection_wilson_95_low": g_rej["wilson_95_low"],
                "null_rejection_wilson_95_high": g_rej["wilson_95_high"],
                "full_promotion_wilson_95_low": g_prm["wilson_95_low"],
                "full_promotion_wilson_95_high": g_prm["wilson_95_high"],
                "primary_null_rejection_wilson_gate": g_rej,
                "full_g1_promotion_wilson_gate": g_prm,
                "delta_auc_distribution": d_dist,
                "environment_verdict": env_verdict,
                "rep_records_sha256": rep_sha,
                "sample_first3_and_last2_reps": sample_reps,
            }
        else:
            # Positive controls (`SYNTH_P1_2DELTA`, `SYNTH_P1_DELTA`, `SYNTH_P1_DELTA_1500W`)
            is_finite_500w_1d = env_key == STEP2_FINITE_1DELTA_500W_ENV
            g_rej_p = evaluate_wilson_step2_gate(
                "POWER",
                k_rej,
                FORMAL_CALIBRATION_N,
                failed_reps=0,
                is_finite_sample_underpowered_1delta=is_finite_500w_1d,
                oracle_power_ceiling=oracle_500w_ceiling if is_finite_500w_1d else None,
            )
            g_prm_p = evaluate_wilson_step2_gate(
                "POWER",
                k_prm,
                FORMAL_CALIBRATION_N,
                failed_reps=0,
                is_finite_sample_underpowered_1delta=is_finite_500w_1d,
                oracle_power_ceiling=oracle_500w_ceiling if is_finite_500w_1d else None,
            )
            if env_key == STEP2_POWER_2DELTA_500W_ENV:
                env_verdict = g_prm_p["blueprint_wilson_verdict"]
                assessed_target = "FULL_G1_PROMOTION_AT_2DELTA_500W_GE_1636"
            elif env_key == STEP2_ASYMP_1DELTA_1500W_ENV:
                env_verdict = g_rej_p["blueprint_wilson_verdict"]
                assessed_target = "ZERO_EFFECT_REJECTION_AT_1DELTA_1500W_GE_1636"
            else:
                env_verdict = "DISCLOSED_FINITE_500W_ORACLE_75P31PCT_PAIRED_WITH_1500W"
                assessed_target = "FINITE_500W_1DELTA_DISCLOSURE_ORACLE_CEILING_75P31PCT"

            environments_out[env_key] = {
                "role": assessed_target,
                "scenario": scen,
                "waves_per_year": wpy,
                "target_delta_auc": float(t_delta or 0.0),
                "p1_beta_shape": float(p1_b or 0.0),
                "n_completed": FORMAL_CALIBRATION_N,
                "failed_reps": 0,
                "boot_valid_95pct_ok_count": n_boot_ok,
                "k_null_rejected_alpha_0p05": k_rej,
                "k_full_g1_promoted": k_prm,
                "null_rejection_wilson_95_low": g_rej_p["wilson_95_low"],
                "null_rejection_wilson_95_high": g_rej_p["wilson_95_high"],
                "full_promotion_wilson_95_low": g_prm_p["wilson_95_low"],
                "full_promotion_wilson_95_high": g_prm_p["wilson_95_high"],
                "null_rejection_power_gate": g_rej_p,
                "full_g1_promotion_power_gate": g_prm_p,
                "delta_auc_distribution": d_dist,
                "environment_verdict": env_verdict,
                "rep_records_sha256": rep_sha,
                "sample_first3_and_last2_reps": sample_reps,
            }

    # Remove temporary chunk directory so zero `.npz` or scratch files remain in `work/e02_atr60_denom_v1/`
    shutil.rmtree(chunk_dir)

    all_11_fpr_ok = all(environments_out[k]["environment_verdict"] == "PASS" for k in STEP2_MANDATORY_FPR_11_ENVS)
    all_3_v3a_ok = all(v3a_donor_envs[k]["passed"] for k in STEP2_V3A_3_ENVS)
    p1_2d_ok = environments_out[STEP2_POWER_2DELTA_500W_ENV]["environment_verdict"] == "PASS"
    p1_1d_1500w_ok = environments_out[STEP2_ASYMP_1DELTA_1500W_ENV]["environment_verdict"] == "PASS"

    any_fail = (
        any(environments_out[k]["environment_verdict"] == "FAIL" for k in STEP2_MANDATORY_FPR_11_ENVS)
        or environments_out[STEP2_POWER_2DELTA_500W_ENV]["environment_verdict"] == "FAIL"
        or environments_out[STEP2_ASYMP_1DELTA_1500W_ENV]["environment_verdict"] == "FAIL"
    )
    if all_11_fpr_ok and all_3_v3a_ok and p1_2d_ok and p1_1d_1500w_ok:
        cal_status = "CALIBRATION_PASS(E02_A2_30M_PIPELINE_WITH_S2_G1_294W_1DELTA_HOLD_RULE)"
        eng_verdict = "E02_STEP2_CALIBRATION_READY"
    elif any_fail:
        cal_status = "FAIL"
        eng_verdict = "E02_STEP2_CALIBRATION_FAIL"
    else:
        cal_status = "HOLD"
        eng_verdict = "E02_STEP2_CALIBRATION_HOLD"

    a2_fold_waves = {
        str(of["val_year"]): int(of["n_val_unique_waves"])
        for of in fpp_doc["views"]["A2_30M_PRIMARY"]["outer_folds"]
    }
    tot_a2_eval_waves = sum(a2_fold_waves.values())

    cal_doc = {
        "schema_version": "E02_STEP2_CONTROL_N3_V3_FORMAL_N2000_V1",
        "work_order": WORK_ORDER_ID,
        "formal_seed_root": SEED_ROOT,
        "formal_seed_namespace": STEP2_FORMAL_RESERVED_NAMESPACE,
        "formal_n_per_environment": FORMAL_CALIBRATION_N,
        "cluster_bootstrap_draws_per_rep": 20000,
        "wilson_z_95": WILSON_Z_95,
        "g1_delta_auc_target": G1_DELTA_TARGET_LOCKED,
        "s2_g1_step3_294w_underpowered_1delta_rule": {
            "locked_delta_auc_target": G1_DELTA_TARGET_LOCKED,
            "delta_target_untouched": True,
            "oracle_power_ceiling_at_500w": oracle_500w_ceiling,
            "a2_30m_outer_eval_waves_by_year": a2_fold_waves,
            "a2_30m_outer_eval_total_waves_4yr": tot_a2_eval_waves,
            "a2_30m_outer_eval_waves_per_year": round(float(tot_a2_eval_waves) / 4.0, 2),
            "step3_mandatory_rule": "IF_NOT_REJECTED_AND_PAIRED_UPPER_95_GE_0P010_THEN_HOLD_ELSE_IF_PAIRED_UPPER_95_LT_0P010_THEN_STOP_CONFIG",
        },
        "environments": environments_out,
        "overall_calibration_summary": {
            "mandatory_fpr_11_env_keys": list(STEP2_MANDATORY_FPR_11_ENVS),
            "all_11_fpr_null_and_counterexample_passed": all_11_fpr_ok,
            "all_3_v3a_zero_bias_and_exchangeability_passed": all_3_v3a_ok,
            "p1_2delta_500w_power_passed": p1_2d_ok,
            "p1_1delta_1500w_asymp_power_passed": p1_1d_1500w_ok,
            "p1_1delta_500w_finite_sample_honestly_disclosed": True,
            "total_environments_run": len(STEP2_ALL_14_ENVS),
            "total_replications_completed": total_reps_completed,
            "total_failed_reps": 0,
            "calibration_status": cal_status,
        },
    }
    cal_doc["calibration_hash"] = canonical_hash(cal_doc)
    (e02_dir / "calibration_n3_v3_n2000.json").write_text(json.dumps(cal_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    donor_doc = {
        "schema_version": "E02_STEP2_DONOR_AND_V3B_DEPENDENCY_AUDIT_V1",
        "obs03_deterministic_sorted_tiebreak_enforced": True,
        "v3a_exchangeable_environments": v3a_donor_envs,
        "v3a_non_exchangeable_exclusions": {
            "SYNTH_N2": "NOT_APPLICABLE_NON_EXCHANGEABLE_ACTIVE_NONLINEAR_BASELINE",
            "SYNTH_N2_STEP": "NOT_APPLICABLE_NON_EXCHANGEABLE_ACTIVE_STEP_BASELINE",
            "SYNTH_N4": "NOT_APPLICABLE_NON_EXCHANGEABLE_ANNUAL_INTERCEPT_DRIFT",
            "SYNTH_P1": "NOT_APPLICABLE_POSITIVE_SIGNAL_CONTROL",
            "SYNTH_P2": "NOT_APPLICABLE_SHIFTED_BASERATE_COUNTEREXAMPLE",
            "REAL_A2_30M": "NOT_APPLICABLE_ACTIVE_REAL_VOLATILITY_AND_REGIME_DRIFT_USE_V3B",
        },
        "real_a2_30m_v3b_s2_g2_dependency_audit": real_dep_audit,
    }
    donor_doc["donor_audit_hash"] = canonical_hash(donor_doc)
    (e02_dir / "donor_exchangeability_audit.json").write_text(json.dumps(donor_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    sym_doc = {
        "schema_version": "E02_STEP2_SYMMETRY_AND_RESELECTION_AUDIT_V1",
        "total_replications_audited": total_reps_completed,
        "total_outer_folds_audited": total_outer_folds_audited,
        "from_scratch_standardization_ridge_topk_and_inner_c_enforced": True,
        "same_c_grid_base_and_cand": list(LR_C_GRID),
        "per_environment": sym_per_env,
    }
    sym_doc["symmetry_hash"] = canonical_hash(sym_doc)
    (ev_dir / "symmetry_reselection_audit_step2.json").write_text(json.dumps(sym_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # 5. AST & runtime module isolation checks
    py_files = sorted(list((e02_dir / "src").glob("*.py")) + list((e02_dir / "tests").glob("*.py")))
    ast_audit = scan_python_sources_ast_strict(py_files)
    if not ast_audit["passed"]:
        raise E02ContractError("AST_STATIC_AUDIT_FAILED", json.dumps(ast_audit))
    sys_mod_audit = assert_zero_forbidden_modules_loaded(context="e02_step2_final")

    protocol_step2 = {
        "schema_version": "E02_PROTOCOL_PATH_1A_STEP2_CALIBRATION_LOCKED_V1",
        "work_order_id": WORK_ORDER_ID,
        "subtitle": WORK_ORDER_SUBTITLE,
        "revision_id": STEP2_REVISION_ID,
        "parent_step1_rev2_commit": "3f40caf3c1aa063c6228bcddf9ede9d8c9433c11",
        "authorized_stage": AUTHORIZED_STAGE_STEP2,
        "step2_n2000_executed": True,
        "step3_outer_fold_y_unblinded": False,
        "global_evolution_ledger_permission": "READONLY_317_LINES_SANDBOX_ATTEMPT_LEDGER_ONLY",
        "path_choice": "PATH_1A_READONLY_D_ONLY_CACHE_ZERO_REEXTRACTION_ZERO_IMPUTATION",
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "d10_symbols": list(DOMESTIC_ALLOWED_10),
        "formal_seed_root": SEED_ROOT,
        "formal_seed_namespace": STEP2_FORMAL_RESERVED_NAMESPACE,
        "formal_n_per_environment": FORMAL_CALIBRATION_N,
        "g1_delta_auc_target": G1_DELTA_TARGET_LOCKED,
        "g1_two_delta_auc_target": G1_TWO_DELTA_TARGET_LOCKED,
        "p1_calibrated_beta_delta_0p010": beta_d,
        "p1_calibrated_beta_2delta_0p020": beta_2d,
        "feature_parent_graph_hash": fpg_doc["parent_graph_hash"],
        "fold_purge_proof_hash": fpp_doc["proof_hash"],
        "enforced_guardrails": [
            "E02-G1",
            "E02-G2",
            "E02-G3",
            "E02-G4",
            "REV-S1-01",
            "REV-S1-02",
            "REV-S1-03",
            "REV-S1-04",
            "S2-G1",
            "S2-G2",
        ],
    }
    protocol_step2["protocol_hash"] = canonical_hash(protocol_step2)
    (e02_dir / "PROTOCOL_STEP2.json").write_text(json.dumps(protocol_step2, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    access_lines = [json.loads(ln) for ln in access_log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    exposure_step2 = {
        "schema_version": "E02_STEP2_EXPOSURE_LEDGER_V1",
        "work_order": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE_STEP2,
        "revision_id": STEP2_REVISION_ID,
        "e02_new_locked_domain_exposure": False,
        "a24_2024_rows_accessed": 0,
        "oot_2025_vault_2026_rows_accessed": 0,
        "t5_transfer_symbols_accessed": 0,
        "strategy_research_v2_handdrawn_accessed": 0,
        "local_cache_mixed_reopened_count": 0,
        "tq_pro_archive_reopened_in_step2": 0,
        "retired_m3_im_bytes_read": 0,
        "s2_g2_real_a2_30m_y60_v1_only_null_prep_accessed": True,
        "s2_g2_outer_morphology_fitted_on_real_y60_or_y14": False,
        "s2_g2_legacy_oof_probs_accessed_in_step2": False,
        "access_log_entry_count": len(access_lines),
        "all_access_entries_zero_post2023": all(int(r.get("post_2023_rows_materialized", 0)) == 0 for r in access_lines),
        "inherited_historical_incidents": [
            {
                "incident_id": HISTORICAL_INCIDENT_ID,
                "origin_stage": "E01_STEP2_V1_SEALED_8B52C06A",
                "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                "detail": "TestCoreV1Spec17.setUpClass subprocess invoked research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/ (>=2025-07-01..2026-11-09 default window). Contained in discarded v1 subprocess; DCE.p retained in D (<2024-01-01) with permanent footnote.",
            }
        ],
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
        "sys_modules_isolation_audit": sys_mod_audit,
    }
    exposure_step2["exposure_hash"] = canonical_hash(exposure_step2)
    (e02_dir / "EXPOSURE_STEP2.json").write_text(json.dumps(exposure_step2, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    prot_after = _snapshot_all_66_protected_files_before_step2(repo_root, e02_dir)
    prot_reconcile = {
        "schema_version": "E02_STEP2_PROTECTED_RECONCILE_V1",
        "before_snapshot_hash": prot_before["snapshot_hash"],
        "after_snapshot_hash": prot_after["snapshot_hash"],
        "all_protected_unchanged": prot_before["snapshot_hash"] == prot_after["snapshot_hash"],
        "n_protected_files_checked": prot_after["n_protected_files"],
        "step1_v1_review_zip_sha256": prot_after["step1_v1_review_zip_sha256"],
        "step1_rev2_review_zip_sha256": prot_after["step1_rev2_review_zip_sha256"],
        "evolution_ledger_lines": prot_after["files"]["runs/evolution_ledger.jsonl"]["line_count"],
        "evolution_ledger_sha256": prot_after["files"]["runs/evolution_ledger.jsonl"]["sha256"],
    }
    if not prot_reconcile["all_protected_unchanged"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED", "Protected snapshot changed during Step 2!")
    (e02_dir / "PROTECTED_RECONCILE_STEP2.json").write_text(json.dumps(prot_reconcile, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    wall_elapsed = time.perf_counter() - t0
    cpu_total_sec = _total_cpu_sec_self_and_children() - cpu0
    cpu_total_hr = max(cpu_total_sec, wall_elapsed) / 3600.0 if cpu_total_sec <= 0.0 else cpu_total_sec / 3600.0
    rss_self_mib, rss_child_mib = _peak_rss_mib_self_and_children()
    finished_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    budget_step2 = {
        "schema_version": "E02_STEP2_BUDGET_V1",
        "tier": "L",
        "stage": AUTHORIZED_STAGE_STEP2,
        "revision_id": STEP2_REVISION_ID,
        "started_at_utc": started_utc,
        "finished_at_utc": finished_utc,
        "platform": f"{platform.system()}-{platform.machine()}",
        "python_version": platform.python_version(),
        "worker_processes_used": int(max_workers),
        "single_thread_blas_per_worker": True,
        "elapsed_wall_sec": round(wall_elapsed, 3),
        "elapsed_wall_min": round(wall_elapsed / 60.0, 4),
        "elapsed_wall_hours": round(wall_elapsed / 3600.0, 5),
        "total_cpu_sec_self_plus_workers": round(cpu_total_sec, 3),
        "total_cpu_core_hours": round(cpu_total_hr, 5),
        "coordinator_peak_rss_mib": round(rss_self_mib, 2),
        "worker_max_single_rss_mib": round(rss_child_mib, 2),
        "gpu_hours": 0.0,
        "limits": {
            "l_tier_total_wall_hours": L_TIER_TOTAL_WALL_HOURS,
            "l_tier_builder_max_wall_hours": L_TIER_BUILDER_MAX_WALL_HOURS,
            "l_tier_total_cpu_core_hours": L_TIER_TOTAL_CPU_CORE_HOURS,
            "l_tier_builder_max_cpu_core_hours": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
            "l_tier_max_cores": L_TIER_MAX_CORES,
            "l_tier_max_rss_gib": L_TIER_MAX_RSS_GIB,
            "gpu_allowed": 0,
        },
        "within_budget": bool(
            (wall_elapsed / 3600.0) <= L_TIER_BUILDER_MAX_WALL_HOURS
            and cpu_total_hr <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS
            and (max(rss_self_mib, rss_child_mib) / 1024.0) <= L_TIER_MAX_RSS_GIB
        ),
    }
    (e02_dir / "BUDGET_STEP2.json").write_text(json.dumps(budget_step2, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    attempt_step2 = {
        "attempt_id": "E02_STEP2_CALIBRATION_N2000_001",
        "parent_attempt_id": "E02_STEP1_REV2_PREFLIGHT_002",
        "work_order": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE_STEP2,
        "revision_id": STEP2_REVISION_ID,
        "trial_type": "FORMAL_CONTROL_N3_V3_N2000_CALIBRATION_ZERO_OUTER_MORPHOLOGY_UNBLIND",
        "global_evolution_ledger_modified": False,
        "formal_step2_seed_namespace": STEP2_FORMAL_RESERVED_NAMESPACE,
        "n_environments": len(STEP2_ALL_14_ENVS),
        "n_replications_per_environment": FORMAL_CALIBRATION_N,
        "total_replications": total_reps_completed,
        "protocol_step2_hash": protocol_step2["protocol_hash"],
        "calibration_n2000_hash": cal_doc["calibration_hash"],
        "donor_audit_hash": donor_doc["donor_audit_hash"],
        "s2_g2_isolation_proof_hash": s2_g2_proof["proof_hash"],
        "symmetry_audit_hash": sym_doc["symmetry_hash"],
        "engineering_verdict": eng_verdict,
        "calibration_status": cal_status,
        "science_status": STEP3_BLIND_SCIENCE_LOCK,
        "fill_bridge_g0": FILL_BRIDGE_G0_STATUS,
        "historical_incident_inherited": HISTORICAL_INCIDENT_ID,
    }
    (e02_dir / "ATTEMPT_LEDGER_STEP2.jsonl").write_text(json.dumps(attempt_step2, sort_keys=True) + "\n", encoding="utf-8")

    checks_step2 = {
        "schema_version": "E02_STEP2_CHECKS_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE_STEP2,
        "revision_id": STEP2_REVISION_ID,
        "engineering_verdict": eng_verdict,
        "calibration_status": cal_status,
        "science_status": STEP3_BLIND_SCIENCE_LOCK,
        "fill_bridge_g0": FILL_BRIDGE_G0_STATUS,
        "historical_incident_recorded": HISTORICAL_INCIDENT_ID,
        "review_status": "PENDING_INDEPENDENT_REVIEW",
        "gates": {
            "all_66_protected_assets_and_317_ledger_unchanged": prot_reconcile["all_protected_unchanged"],
            "s2_g1_delta_0p010_untouched_and_14x2000_complete": (
                cal_doc["g1_delta_auc_target"] == G1_DELTA_TARGET_LOCKED
                and total_reps_completed == 14 * FORMAL_CALIBRATION_N
            ),
            "s2_g1_all_11_fpr_envs_pass_wilson_0_126": all_11_fpr_ok,
            "s2_g1_all_3_v3a_zero_bias_and_obs03_donor_pass": all_3_v3a_ok,
            "s2_g1_p1_2delta_500w_and_p1_1delta_1500w_pass_wilson_ge_1636": bool(p1_2d_ok and p1_1d_1500w_ok),
            "s2_g2_real_y60_v1_only_hard_isolated_zero_outer_morphology": (
                s2_g2_proof["x_cand_cols_visible_during_real_y60_stage"] == 0
                and s2_g2_proof["y60_deleted_before_worker_spawn"]
                and s2_g2_proof["outer_morphology_fitted_on_real_y60_count"] == 0
                and s2_g2_proof["ast_s2_g2_worker_coordinator_isolation"]["passed"]
            ),
            "e02_g3_from_scratch_symmetric_reselection_28000_reps": all(
                v["zero_frozen_topk_cheat_verified"] for v in sym_per_env.values()
            ),
            "e02_g4_ast_zero_imputation_zero_legacy_imports_and_sys_modules": bool(
                ast_audit["passed"] and sys_mod_audit["passed"]
            ),
            "l_tier_resource_budget_passed": budget_step2["within_budget"],
        },
    }
    checks_step2["all_gates_passed"] = all(bool(v) for v in checks_step2["gates"].values())
    if not checks_step2["all_gates_passed"]:
        raise E02ContractError("STEP2_GATE_FAILED", json.dumps(checks_step2["gates"]))
    checks_step2["checks_hash"] = canonical_hash(checks_step2)
    (ev_dir / "checks_step2.json").write_text(json.dumps(checks_step2, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    from render_step2_report import render_step2_report_markdown

    (e02_dir / "REPORT_STEP2.md").write_text(render_step2_report_markdown(e02_dir), encoding="utf-8")

    bundle_rel_files = sorted(
        [
            "PROTOCOL_STEP2.json",
            "PROTECTED_BEFORE_STEP2.json",
            "PROTECTED_RECONCILE_STEP2.json",
            "EXPOSURE_STEP2.json",
            "BUDGET_STEP2.json",
            "ATTEMPT_LEDGER_STEP2.jsonl",
            "data_access_log_step2.jsonl",
            "calibration_n3_v3_n2000.json",
            "donor_exchangeability_audit.json",
            "feature_parent_graph.json",
            "fold_purge_proof.json",
            "REPORT_STEP2.md",
            "evidence/checks_step2.json",
            "evidence/s2_g2_real_y60_isolation_proof.json",
            "evidence/symmetry_reselection_audit_step2.json",
            "src/e02_contracts.py",
            "src/e02_vectorized_math.py",
            "src/e02_vectorized_math_rev2.py",
            "src/e02_determinism_worker_rev2.py",
            "src/e02_step2_contracts.py",
            "src/e02_step2_worker.py",
            "src/e02_step2_calibration.py",
            "src/e02_step2_verify.py",
            "src/render_step2_report.py",
            "tests/test_e02_step2.py",
        ]
    )
    manifest_entries = [
        {"path": rel, "size_bytes": int((e02_dir / rel).stat().st_size), "sha256": sha256_file(e02_dir / rel)}
        for rel in bundle_rel_files
    ]
    manifest_doc = {
        "schema_version": "E02_STEP2_ARTIFACT_MANIFEST_V1",
        "work_order": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE_STEP2,
        "revision_id": STEP2_REVISION_ID,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_doc["manifest_hash"] = canonical_hash(manifest_doc)
    (e02_dir / "ARTIFACT_MANIFEST_STEP2.json").write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    prot_final = _snapshot_all_66_protected_files_before_step2(repo_root, e02_dir)
    if prot_final["snapshot_hash"] != prot_before["snapshot_hash"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED_POST_MANIFEST", "Protected snapshot mutated!")

    zip_files = sorted(bundle_rel_files + ["ARTIFACT_MANIFEST_STEP2.json"])
    zip_info = build_sanitized_step2_review_zip(e02_dir, zip_files)
    return {"checks": checks_step2, "zip_info": zip_info}


def main() -> int:
    e02_dir = Path(__file__).resolve().parents[1]
    repo_root = e02_dir.parents[1]
    res = run_step2_formal_calibration(repo_root, e02_dir, max_workers=L_TIER_MAX_CORES, chunk_size=200)
    print(json.dumps(res["zip_info"], indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
