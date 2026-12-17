"""E02 Step 3 Single-Shot Zero-Tuning Outer-Fold Unblinding & Scientific Closure Runner.

Strictly obeys ZPJ's written Option 1 authorization (`[x] Step 1 Rev.2 / [x] Step 2 / [x] Step 3`)
and Gemini's 3 final guardrails (`S3-G1`, `S3-G2`, `S3-G3`):
- `S3-G1`: Reuses frozen calibrated `Rev.2` math pipeline & fixed `boot_seed=20261216` (`20,000` paired draws)
  with ZERO hyperparameter/feature-pool/threshold tuning. Freezes outer-fold forecast SHA-256 hashes BEFORE
  evaluating outer labels. Executes:
  1. Legacy score bridge (`r2p_oof_predictions.parquet` `< 2024` predicate pushdown, `Y14` vs `Y60` migration & AUC decay);
  2. `A2 30m` primary `2x2` cross-evaluation matrix (`Train {Y14, Y60} x Eval {Y14, Y60}`, `V0 / V0+Sparse_Top5 / V1 / V1+Sparse_Top5`),
     with SOLE primary test `m=1`: `Train Y60 -> Eval Y60` `V1 + Sparse_Top5` vs `V1`, including `4` weighting sensitivities,
     per-year, per-symbol leave-one-out, `symbol x year x tf` within-stratum `ΔAUC`, `G2` 10-decile reliability, Top 30%,
     and Top-5 feature frequency/coefficient summaries;
  3. `P1-05` fixed volatility attribution gate (`V1_SPLINE` with leak-free inner-fold Top-5 reselection, `V_vol_tree` fixed
     `ShallowTreeConfigRev2`, explicit raw-`q` volatility proxy negative controls, `(year x TF x train q quintile)` `ΔAUC`);
  4. `10`-block morphology diagnostics (`m=10` Holm-Bonferroni correction, single-block augment + leave-one-block-out +
     non-imputed finite-row-subset diagnostics for the `4` structural-NaN blocks);
  5. Right-tail Top 10% natural-wave recall protection (`20,000`-draw dual-cluster bootstrap, causal training-fold 70th-pct
     threshold & fold Top 30% ranking diagnostic);
  6. `A2 60m` (`2,229` rows / `906` eval rows) isolated `HOLD_PARTIAL_CACHE_24P59PCT` diagnostic appendix;
  7. `A1 10m/15m` (`70,114` rows / `44,458` eval rows, retaining `TF x *` per `OBS-E02-02`) independent short-TF attachment;
  8. Deterministic scientific verdict via `evaluate_e02_step3_science_verdict` (`S2-G1` `294w/yr` finite-sample protection).
- `S3-G2`: Enforces `< 1704067200` right-open boundary, bidirectional `OBS-01b` integer-tick rational arbitration on BOTH
  `Y14` (`/14`) and `Y60` (`/60`), logs every read in `data_access_log_step3.jsonl` (`0` post-2023 rows, `0` `local_cache`
  reopens, `0` `tq-pro-archive` reopens, `0` `T5`/`strategy-research-v2`), preserves all `87` protected files and `317`-line
  `runs/evolution_ledger.jsonl` byte-for-byte untouched, and inherits `FILL_BRIDGE_G0` unsigned block + `INC-E01-S2-01`.
- `S3-G3`: Builds pure-stdlib-replayable sanitized `work/e02_atr60_denom_v1/E02_STEP3_REVIEW.zip` (`0` raw OHLC/feature/label
  slices, `0` symlinks, `0` host paths) + `BLUEPRINT_RC2.md` §10 downstream transition matrix.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import platform
import resource
import sys
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from e02_contracts import (
    DOMESTIC_ALLOWED_10,
    D_CUTOFF_SHANGHAI_SEC,
    E01_D_ONLY_CACHE_EXPECTED_SHA256,
    E02ContractError,
    FILL_BRIDGE_G0_STATUS,
    ForbiddenCutoffError,
    HISTORICAL_INCIDENT_ID,
    K_PHYS_NAMES_PURE,
    L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
    L_TIER_BUILDER_MAX_WALL_HOURS,
    L_TIER_MAX_CORES,
    L_TIER_MAX_RSS_GIB,
    L_TIER_TOTAL_CPU_CORE_HOURS,
    L_TIER_TOTAL_WALL_HOURS,
    LAYER2_18_HOLD_SLOTS,
    LR_C_GRID,
    MA_POOL_W1,
    OBS_E02_01_PROXY_EXCLUSIONS,
    OUTER_EVAL_YEARS,
    POOL_TF_VOCABS_PURE,
    PURE_MORPH_BLOCK_NAMES_PURE,
    RIDGE_ALPHA_DEFAULT,
    S_COMPACT_INDICES_PURE,
    S_COMPACT_NAMES_PURE,
    SEALED_PROTECTED_SHA256,
    SEED_ROOT,
    SPARSE_TOPK_MAX,
    SPLINE_QUANTILES,
    T_COMPACT_NAMES_PURE,
    W1_FULL_COLS_PURE,
    W1_SCHEMA_PURE,
    W1_SUBBLOCK_KEYS_PURE,
    WORK_ORDER_ID,
    WORK_ORDER_SUBTITLE,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_oof_pushdown_filters_strict,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    hash16_str,
    scan_python_sources_ast_strict,
    sha256_file,
)
from e02_determinism_worker_rev2 import load_real_a2_30m_blind_bundle_rev2
from e02_step2_contracts import (
    G1_DELTA_TARGET_LOCKED,
    OBS01B_NARROW_BAND_TOL,
)
from e02_step3_contracts import (
    AUTHORIZED_STAGE_STEP3,
    HOLM_BLOCK10_M,
    P1_05_PROXY_THRESHOLD,
    P1_05_RETENTION_MIN,
    PARENT_STEP2_COMMIT,
    RIGHT_TAIL_ALERT_BUDGET_FRAC,
    RIGHT_TAIL_RECALL_DIFF_LB_MIN,
    RIGHT_TAIL_RECALL_RETENTION_MIN,
    RIGHT_TAIL_TOP_FRAC,
    SEALED_LOCAL_A2_BLIND_NPZ_SHA256,
    SEALED_LOCAL_JOIN_SHA256,
    SEALED_STEP1_REV2_REVIEW_ZIP_SHA256,
    SEALED_STEP1_V1_REVIEW_ZIP_SHA256,
    SEALED_STEP2_REVIEW_ZIP_SHA256,
    STEP3_BOOTSTRAP_DRAWS,
    STEP3_BOOT_SEED,
    STEP3_REVISION_ID,
    arbitrate_y_obs01b_denom_n,
    build_blueprint_s10_downstream_matrix,
    evaluate_e02_step3_science_verdict,
    holm_bonferroni_adjust,
)
from e02_vectorized_math import (
    FoldIndexSplit,
    YEAR_START_SHANGHAI_TS,
    apply_platt_calibrator_1d,
    assert_all_finite_no_imputation,
    assert_candidate_names_free_of_v1_proxies,
    build_cluster_mult_matrix_pcg64,
    fast_quadratic_cluster_boot_auc_1yr,
    fit_apply_weighted_ridge_batch,
    fit_logistic_platt_calibrator_1d,
    fit_standardize_candidates_no_imputation,
    fit_weighted_l2_logistic_vec,
    predict_logistic_vec,
    select_sparse_topk_by_weighted_corr,
    weighted_brier_vec,
    weighted_quantile_1d,
    weighted_roc_auc_vec,
)
from e02_vectorized_math_rev2 import (
    PreparedPipelineDatasetRev2,
    ShallowTreeConfigRev2,
    build_raw_explicit_proxy_columns_rev2,
    fit_control_design_spec_rev2,
    fit_predict_shallow_tree_control_rev2,
    transform_control_design_spec_rev2,
)
from render_step3_report import render_step3_report_markdown


LEGACY_BRIDGE_PROB_COLS: Tuple[str, ...] = (
    "prob_R_full",
    "prob_R_pure_plus_tf",
    "prob_R_vol_only",
    "prob_TrainOnly_Top5_Pure",
    "prob_ElasticNet_Sparse_PureAll",
    "prob_TwoStage_BlockStack_Pure11",
    "prob_GBDT_Compact_Pure46",
    "prob_GBDT_Full_T624",
)


def _peak_rss_mib() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF)
    div = (1024.0 * 1024.0) if sys.platform == "darwin" else 1024.0
    return float(ru.ru_maxrss) / div


def _total_cpu_sec() -> float:
    ru = resource.getrusage(resource.RUSAGE_SELF)
    return float(ru.ru_utime + ru.ru_stime)


def _append_access_log(log_path: Path, entry: Dict[str, Any]) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, sort_keys=True, ensure_ascii=True) + "\n")


def _snapshot_all_87_protected_files_before_step3(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    """Lock all `66` files from Step 2 + `21` newly sealed Step 2 files = `87` total protected files."""
    p2_path = e02_dir / "PROTECTED_BEFORE_STEP2.json"
    m2_path = e02_dir / "ARTIFACT_MANIFEST_STEP2.json"
    if (not p2_path.is_file()) or (not m2_path.is_file()):
        raise E02ContractError("MISSING_STEP2_SEALED_MANIFEST", "Step 2 protected snapshot or manifest missing!")

    p2_doc = json.loads(p2_path.read_text(encoding="utf-8"))
    m2_doc = json.loads(m2_path.read_text(encoding="utf-8"))

    expected: Dict[str, str] = {rel: str(info["sha256"]) for rel, info in p2_doc["files"].items()}
    for entry in m2_doc["files"]:
        rel_full = f"work/e02_atr60_denom_v1/{entry['path']}"
        if rel_full in expected and expected[rel_full] != str(entry["sha256"]):
            raise E02ContractError("STEP2_REUSED_FILE_SHA_CONFLICT", rel_full)
        expected[rel_full] = str(entry["sha256"])
    expected["work/e02_atr60_denom_v1/ARTIFACT_MANIFEST_STEP2.json"] = sha256_file(m2_path)
    expected["work/e02_atr60_denom_v1/E02_STEP2_REVIEW.zip"] = SEALED_STEP2_REVIEW_ZIP_SHA256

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
    if len(records) != 87:
        raise E02ContractError("PROTECTED_COUNT_MISMATCH", f"Expected 87 protected files, got {len(records)}")

    snap = {
        "schema_version": "E02_STEP3_PROTECTED_SNAPSHOT_V1",
        "n_protected_files": len(records),
        "all_expected_matched": True,
        "step1_v1_review_zip_sha256": records["work/e02_atr60_denom_v1/E02_STEP1_REVIEW.zip"]["sha256"],
        "step1_rev2_review_zip_sha256": records["work/e02_atr60_denom_v1/E02_STEP1_REV2_REVIEW.zip"]["sha256"],
        "step2_review_zip_sha256": records["work/e02_atr60_denom_v1/E02_STEP2_REVIEW.zip"]["sha256"],
        "files": records,
    }
    snap["snapshot_hash"] = canonical_hash(snap)
    return snap


def _compute_t_compact_14d(T_raw: np.ndarray) -> np.ndarray:
    T = assert_all_finite_no_imputation(T_raw, "T_raw_336d")
    n = T.shape[0]
    n_ma = len(MA_POOL_W1)
    means = np.empty((n, n_ma), dtype=np.float64)
    accels = np.empty((n, n_ma), dtype=np.float64)
    for m in range(n_ma):
        seg32 = T[:, m * 32 : (m + 1) * 32]
        means[:, m] = np.mean(seg32[:, 16:32], axis=1)
        accels[:, m] = np.mean(seg32[:, 24:32], axis=1) - np.mean(seg32[:, 16:24], axis=1)
    return np.concatenate([means, accels], axis=1)


def _compute_purged_outer_and_inner_folds(sub: pd.DataFrame) -> Tuple[Tuple[FoldIndexSplit, ...], np.ndarray, np.ndarray, np.ndarray]:
    """Reproduce exact triple-purged outer/inner splits, fixed `1/n_wave` weights, and whole-wave 30d clusters."""
    from e02_contracts import EMBARGO_BEFORE_WIN_START_BARS, INNER_START_YEAR, INPUT_WINDOW_BARS, TF_SECONDS_PURE, TRAIN_START_YEAR

    n = len(sub)
    nw = sub["natural_wave_id"].astype(str).to_numpy()
    _, nw_inv, nw_cnts = np.unique(nw, return_inverse=True, return_counts=True)
    w_fixed = 1.0 / nw_cnts[nw_inv].astype(np.float64)

    c_ts = sub["signal_close_ts"].to_numpy(dtype=np.int64)
    syms = sub["symbol"].astype(str).to_numpy()
    wave_first_ts: Dict[str, int] = {}
    for wid, ts_val in zip(nw.tolist(), c_ts.tolist()):
        prev = wave_first_ts.get(wid)
        if prev is None or ts_val < prev:
            wave_first_ts[wid] = ts_val
    b30 = np.asarray([wave_first_ts[w] // (30 * 86400) for w in nw.tolist()], dtype=np.int64)
    cal30d = np.asarray([f"CAL30D_{b}" for b in b30.tolist()], dtype=str)
    sym30d = np.asarray([f"{s}__CAL30D_{b}" for s, b in zip(syms.tolist(), b30.tolist())], dtype=str)

    o_end = sub["outcome_end_ts"].to_numpy(dtype=np.int64)
    e1_raw = sub["e1_exit_ts"]
    e1_isna = pd.isna(e1_raw).to_numpy()
    e1_vals = np.where(e1_isna, -1, e1_raw.to_numpy(dtype=np.float64)).astype(np.int64)
    eff_end = np.where(e1_vals > 0, np.maximum(o_end, e1_vals), o_end)
    tfs_arr = sub["timeframe"].astype(str).to_numpy()
    wstarts = sub["win_start_ts"].to_numpy(dtype=np.int64)
    segs = sub["segment_key"].astype(str).to_numpy()
    bars_leg = sub["bar_idx"].to_numpy(dtype=np.int64)
    bars_str = sub["bar_idx_strict"].to_numpy(dtype=np.int64)

    def _pair(idx_pool: np.ndarray, val_yr: int) -> Tuple[np.ndarray, np.ndarray]:
        v_start = YEAR_START_SHANGHAI_TS[val_yr]
        v_end = YEAR_START_SHANGHAI_TS[val_yr + 1]
        t_start = YEAR_START_SHANGHAI_TS[TRAIN_START_YEAR]
        cp = c_ts[idx_pool]
        op = o_end[idx_pool]
        ep_eff = eff_end[idx_pool]
        nwp = nw[idx_pool]

        va_m = (cp >= v_start) & (cp < v_end) & (op < v_end)
        tr_raw_m = (cp >= t_start) & (cp < v_start)
        g1_ok = ep_eff < v_start
        val_nw_set = set(nwp[va_m].tolist())
        g2_ok = ~np.isin(nwp, list(val_nw_set))

        first_val: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for rel_vi in np.flatnonzero(va_m).tolist():
            gi = int(idx_pool[rel_vi])
            kt = (str(syms[gi]), str(tfs_arr[gi]))
            cur = first_val.get(kt)
            ws_v = int(wstarts[gi])
            ts_v = int(c_ts[gi])
            if cur is None or ws_v < cur["ws"] or (ws_v == cur["ws"] and ts_v < cur["ts"]):
                first_val[kt] = {
                    "ws": ws_v,
                    "ts": ts_v,
                    "seg": str(segs[gi]),
                    "bar_leg": int(bars_leg[gi]),
                    "bar_str": int(bars_str[gi]),
                    "tfs": TF_SECONDS_PURE[str(tfs_arr[gi])],
                }

        g3_ok = np.ones(len(idx_pool), dtype=bool)
        min_sep = (INPUT_WINDOW_BARS - 1) + EMBARGO_BEFORE_WIN_START_BARS
        for rel_ti in np.flatnonzero(tr_raw_m).tolist():
            gi = int(idx_pool[rel_ti])
            inf = first_val.get((str(syms[gi]), str(tfs_arr[gi])))
            if inf is None:
                continue
            if int(c_ts[gi]) >= inf["ws"] - EMBARGO_BEFORE_WIN_START_BARS * int(inf["tfs"]):
                g3_ok[rel_ti] = False
                continue
            if str(segs[gi]) == inf["seg"]:
                if int(bars_leg[gi]) >= inf["bar_leg"] - min_sep or int(bars_str[gi]) >= inf["bar_str"] - min_sep:
                    g3_ok[rel_ti] = False

        return idx_pool[tr_raw_m & g1_ok & g2_ok & g3_ok], idx_pool[va_m]

    all_pool = np.arange(n, dtype=np.int64)
    outer_splits: List[FoldIndexSplit] = []
    for vy in OUTER_EVAL_YEARS:
        tr_idx, va_idx = _pair(all_pool, vy)
        g2r = {int(g): pos for pos, g in enumerate(tr_idx.tolist())}
        in_sp: List[Tuple[int, np.ndarray, np.ndarray]] = []
        for ivy in range(INNER_START_YEAR, vy):
            itr_g, iva_g = _pair(tr_idx, ivy)
            in_sp.append(
                (
                    ivy,
                    np.asarray([g2r[int(g)] for g in itr_g.tolist()], dtype=np.int64),
                    np.asarray([g2r[int(g)] for g in iva_g.tolist()], dtype=np.int64),
                )
            )
        outer_splits.append(FoldIndexSplit(val_year=vy, train_idx=tr_idx, val_idx=va_idx, inner_splits=tuple(in_sp)))
    return tuple(outer_splits), w_fixed, sym30d, cal30d


def _build_view_dataset_and_obs01b_labels(
    *,
    view_key: str,
    cohort: str,
    short_tag: str,
    tfs_keep: Tuple[str, ...],
    repo_root: Path,
    df_join_all: pd.DataFrame,
    fpg_doc: Mapping[str, Any],
    access_log_path: Path,
) -> Dict[str, Any]:
    """Load D-only view (`< 1704067200`), verify zero forbidden symbols/cutoffs, extract exact `10` blocks
    with zero imputation, and construct BOTH `Y14` and `Y60` via `OBS-01b` integer-tick rational arbitration!
    """
    sub = (
        df_join_all[(df_join_all["cohort"] == cohort) & (df_join_all["timeframe"].isin(tfs_keep))]
        .sort_values("d_row_idx")
        .reset_index(drop=True)
    )
    for sym in sorted(set(sub["symbol"].astype(str).tolist())):
        assert_d_allowed_symbol(sym, context=f"step3:{view_key}")
    assert_d_cutoff_shanghai(int(sub["signal_close_ts"].max()), "signal_close_ts", f"step3:{view_key}")
    assert_d_cutoff_shanghai(int(sub["outcome_end_ts"].max()), "outcome_end_ts", f"step3:{view_key}")

    out_rel = f"work/e01_data_bridge_v1/d_only_cache/w2b_v2_strict_outcomes_{short_tag}_D_only.parquet"
    out_pq = repo_root / out_rel
    if sha256_file(out_pq) != E01_D_ONLY_CACHE_EXPECTED_SHA256[out_rel]:
        raise E02ContractError("OUTCOMES_SHA_MISMATCH", out_rel)

    out_cols = ["signal_key", "fill_status", "cross_2024_H32", "h_end_ts_H32", "net_advance_atr_H32", "cost_2t_price"]
    df_o = pd.read_parquet(out_pq, columns=out_cols)
    merged = sub.merge(df_o, left_on="event_uid", right_on="signal_key", how="left", validate="one_to_one")
    assert_d_cutoff_shanghai(int(merged["h_end_ts_H32_x"].max()), "h_end_ts_H32_x", f"step3:{view_key}")
    assert_d_cutoff_shanghai(int(merged["h_end_ts_H32_y"].max()), "h_end_ts_H32_y", f"step3:{view_key}")
    if not np.array_equal(merged["h_end_ts_H32_x"].to_numpy(dtype=np.int64), merged["h_end_ts_H32_y"].to_numpy(dtype=np.int64)):
        raise E02ContractError("STEP3_H_END_TS_MISMATCH", view_key)

    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_3",
            "module": f"load_outcomes_obs01b:{view_key}",
            "source_path": out_rel,
            "operation_mode": "STEP3_AUTHORIZED_D_ONLY_Y14_Y60_OBS01B_UNBLIND",
            "columns_projected": out_cols,
            "rows_materialized": int(len(merged)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(merged["h_end_ts_H32_y"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    na14 = merged["net_advance_atr_H32"].to_numpy(dtype=np.float64)
    a14 = merged["atr14_strict"].to_numpy(dtype=np.float64)
    a60 = merged["atr60_strict"].to_numpy(dtype=np.float64)
    c2 = merged["cost_2t_price_x"].to_numpy(dtype=np.float64)
    c2_y = merged["cost_2t_price_y"].to_numpy(dtype=np.float64)
    tk = merged["tick_size"].to_numpy(dtype=np.float64)
    str60 = merged["sum_tr_60_ticks_int"].to_numpy(dtype=np.int64)

    all_filled = bool((merged["fill_status_x"] == "FILLED").all() and (merged["fill_status_y"] == "FILLED").all())
    zero_cross24 = bool((~merged["cross_2024_H32_x"].astype(bool)).all() and (~merged["cross_2024_H32_y"].astype(bool)).all())
    max_c2_diff = float(np.max(np.abs(c2 - c2_y)))
    if (not all_filled) or (not zero_cross24) or (not bool(np.all(np.isfinite(na14)))) or max_c2_diff > 1e-12:
        raise E02ContractError("STEP3_ELIGIBILITY_OR_COST_BREACH", f"{view_key}: filled={all_filled}, c2_diff={max_c2_diff}")

    # Reconstruct exact integer MFE ticks & integer sum_tr_14 ticks for bidirectional OBS-01b (`/14` and `/60`)
    mfe_px = na14 * a14 + c2
    mfe_ticks = np.rint(mfe_px / tk).astype(np.int64)
    max_mfe_tick_err = float(np.max(np.abs(mfe_ticks.astype(np.float64) * tk - mfe_px)))
    str14 = np.rint((a14 * 14.0) / tk).astype(np.int64)
    max_atr14_tick_err = float(np.max(np.abs((str14.astype(np.float64) * tk / 14.0) - a14)))
    if max_mfe_tick_err > 1e-7 or max_atr14_tick_err > 1e-9:
        raise E02ContractError(
            "STEP3_OBS01B_TICK_GRID_DRIFT",
            f"{view_key}: mfe_err={max_mfe_tick_err}, atr14_err={max_atr14_tick_err}",
        )

    ratio14_f64 = (mfe_ticks.astype(np.float64) * tk - c2) / a14
    ratio60_f64 = (mfe_ticks.astype(np.float64) * tk - c2) / a60
    max_na14_re_err = float(np.max(np.abs(ratio14_f64 - na14)))

    y14 = (ratio14_f64 >= 1.5).astype(np.float64)
    y60 = (ratio60_f64 >= 1.5).astype(np.float64)

    margins14 = np.abs(ratio14_f64 - 1.5)
    margins60 = np.abs(ratio60_f64 - 1.5)
    nb14_idxs = np.flatnonzero(margins14 <= OBS01B_NARROW_BAND_TOL)
    nb60_idxs = np.flatnonzero(margins60 <= OBS01B_NARROW_BAND_TOL)
    flips14, flips60 = 0, 0
    for ii in nb14_idxs.tolist():
        arb14 = arbitrate_y_obs01b_denom_n(
            mfe_ticks_int=int(mfe_ticks[ii]),
            sum_tr_n_ticks_int=int(str14[ii]),
            denom_n=14,
            tick_size=float(tk[ii]),
            cost_2t_price=float(c2[ii]),
            atr_n_f64=float(a14[ii]),
        )
        y14[ii] = float(arb14["y"])
        if arb14["f64_boundary_flipped"]:
            flips14 += 1
    for ii in nb60_idxs.tolist():
        arb60 = arbitrate_y_obs01b_denom_n(
            mfe_ticks_int=int(mfe_ticks[ii]),
            sum_tr_n_ticks_int=int(str60[ii]),
            denom_n=60,
            tick_size=float(tk[ii]),
            cost_2t_price=float(c2[ii]),
            atr_n_f64=float(a60[ii]),
        )
        y60[ii] = float(arb60["y"])
        if arb60["f64_boundary_flipped"]:
            flips60 += 1

    obs01b_audit = {
        "view_key": view_key,
        "rows_checked": int(len(sub)),
        "all_filled": all_filled,
        "zero_cross_2024": zero_cross24,
        "max_mfe_tick_grid_price_err": max_mfe_tick_err,
        "max_atr14_tick_grid_price_err": max_atr14_tick_err,
        "max_net_adv14_reconstruct_err": max_na14_re_err,
        "narrow_band_tol": OBS01B_NARROW_BAND_TOL,
        "y14_narrow_band_1e11_hits": int(len(nb14_idxs)),
        "y14_f64_boundary_flips_corrected": int(flips14),
        "y14_min_abs_margin_from_1p5": float(np.min(margins14)),
        "y60_narrow_band_1e11_hits": int(len(nb60_idxs)),
        "y60_f64_boundary_flips_corrected": int(flips60),
        "y60_min_abs_margin_from_1p5": float(np.min(margins60)),
    }

    # Load D-only feature matrices (`5` allowed keys only; zero imputation!)
    npz_rel = f"work/e01_data_bridge_v1/d_only_cache/{cohort}_features_D_only.npz"
    npz_path = repo_root / npz_rel
    if sha256_file(npz_path) != E01_D_ONLY_CACHE_EXPECTED_SHA256[npz_rel]:
        raise E02ContractError("FEATURES_NPZ_SHA_MISMATCH", npz_rel)
    d_idxs = sub["d_row_idx"].to_numpy(dtype=np.int64)
    with np.load(npz_path, allow_pickle=False) as z:
        if sorted(z.files) != ["K_phys", "R", "S", "T", "W"]:
            raise E02ContractError("UNEXPECTED_NPZ_KEYS", f"{cohort}: {sorted(z.files)}")
        R_raw = z["R"][d_idxs].astype(np.float64)
        S_raw = z["S"][d_idxs].astype(np.float64)
        W_raw = z["W"][d_idxs].astype(np.float64)
        T_raw = z["T"][d_idxs].astype(np.float64)
        K_raw = z["K_phys"][d_idxs].astype(np.float64)

    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_3",
            "module": f"load_features_d_only:{view_key}",
            "source_path": npz_rel,
            "operation_mode": "STEP3_READONLY_D_ONLY_NPZ_5KEYS_ZERO_IMPUTATION",
            "npz_keys_read": ["K_phys", "R", "S", "T", "W"],
            "im_bytes_read": 0,
            "rows_materialized": int(len(sub)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(sub["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    assert_all_finite_no_imputation(R_raw, f"{view_key}_R")
    assert_all_finite_no_imputation(S_raw, f"{view_key}_S")
    assert_all_finite_no_imputation(T_raw, f"{view_key}_T")
    assert_all_finite_no_imputation(K_raw, f"{view_key}_K_phys")

    S_c16 = S_raw[:, list(S_COMPACT_INDICES_PURE)].copy()
    T_c14 = _compute_t_compact_14d(T_raw)
    w1_col_to_idx = {c: i for i, c in enumerate(W1_FULL_COLS_PURE)}

    blocks_raw: Dict[str, Tuple[np.ndarray, List[str]]] = {
        "K_phys": (K_raw, [f"K_phys__{c}" for c in K_PHYS_NAMES_PURE]),
        "S_compact_16D": (S_c16, [f"S_compact_16D__{c}" for c in S_COMPACT_NAMES_PURE]),
        "T_compact_14D": (T_c14, [f"T_compact_14D__{c}" for c in T_COMPACT_NAMES_PURE]),
    }
    for wk in W1_SUBBLOCK_KEYS_PURE:
        bname = f"W1_{wk}"
        idxs = [w1_col_to_idx[c] for c in W1_SCHEMA_PURE[wk]]
        blocks_raw[bname] = (W_raw[:, idxs].copy(), [f"{bname}__{W1_FULL_COLS_PURE[i]}" for i in idxs])

    cohort_hold_w_names = {
        f"W1_block_c_rail__{s['col_name']}"
        for s in LAYER2_18_HOLD_SLOTS
        if s["slot_type"] == "NPZ_FEATURE_COL" and s["cohort"] == cohort
    }

    flat_cols: List[np.ndarray] = []
    flat_names: List[str] = []
    flat_blocks: List[str] = []
    for bname in PURE_MORPH_BLOCK_NAMES_PURE:
        mat, cnames = blocks_raw[bname]
        for j, cn in enumerate(cnames):
            flat_cols.append(mat[:, j])
            flat_names.append(cn)
            flat_blocks.append(bname)
    X_234 = np.column_stack(flat_cols)

    # Lock primary 100%-finite columns strictly to Step 1 `feature_parent_graph.json` (zero re-screening on Y!)
    v_fpg = fpg_doc["views"][view_key]
    if "primary_feature_names" in v_fpg:
        prim_names_expected = tuple(str(x) for x in v_fpg["primary_feature_names"])
        name_to_j = {cn: j for j, cn in enumerate(flat_names)}
        prim_idxs = [name_to_j[cn] for cn in prim_names_expected]
    else:
        # `A2_60M_HOLD_DIAGNOSTIC` (diagnostic-only view) uses exact same Step 1 blind-Y rule (zero proxies, zero <60% HOLD, 100% finite)
        prim_idxs = [
            j
            for j, cn in enumerate(flat_names)
            if (cn not in OBS_E02_01_PROXY_EXCLUSIONS)
            and (cn not in cohort_hold_w_names)
            and bool(np.all(np.isfinite(X_234[:, j])))
        ]
        prim_names_expected = tuple(flat_names[j] for j in prim_idxs)
        if len(prim_names_expected) != int(v_fpg["n_primary_100pct_finite_kept"]):
            raise E02ContractError(
                "A2_60M_PRIMARY_COL_COUNT_MISMATCH",
                f"Expected {v_fpg['n_primary_100pct_finite_kept']}, got {len(prim_names_expected)}",
            )

    X_prim = assert_all_finite_no_imputation(X_234[:, prim_idxs], f"{view_key}_X_prim")
    cand_names = assert_candidate_names_free_of_v1_proxies(prim_names_expected)

    outer_folds, w_fixed, sym30d, cal30d = _compute_purged_outer_and_inner_folds(sub)
    k_tf = len(POOL_TF_VOCABS_PURE[cohort])
    native_sl = R_raw[:, k_tf + 6].copy()
    use_floor = R_raw[:, k_tf + 7].copy()

    o_end = sub["outcome_end_ts"].to_numpy(dtype=np.int64)
    e1_raw = sub["e1_exit_ts"]
    e1_isna = pd.isna(e1_raw).to_numpy()
    e1_vals = np.where(e1_isna, -1, e1_raw.to_numpy(dtype=np.float64)).astype(np.int64)
    eff_end = np.where(e1_vals > 0, np.maximum(o_end, e1_vals), o_end)

    ds = PreparedPipelineDatasetRev2(
        dataset_id=f"REAL_{view_key}_STEP3",
        tf_vocab=tfs_keep,
        has_strategy_controls=True,
        event_ids=np.asarray(sub["event_uid"].tolist(), dtype=str),
        years=sub["fold_year"].to_numpy(dtype=np.int64),
        symbols=np.asarray(sub["symbol"].tolist(), dtype=str),
        tfs=np.asarray(sub["timeframe"].tolist(), dtype=str),
        wave_ids=np.asarray(sub["natural_wave_id"].tolist(), dtype=str),
        sym30d_clusters=sym30d,
        cal30d_clusters=cal30d,
        weights=w_fixed,
        b=sub["b_log_atr60_close"].to_numpy(dtype=np.float64),
        q=sub["q_log_atr14_atr60"].to_numpy(dtype=np.float64),
        native_sl=native_sl,
        use_floor=use_floor,
        friction_ratio=sub["cost_2t_over_atr60"].to_numpy(dtype=np.float64),
        X_cand=X_prim,
        cand_names=cand_names,
        outer_folds=outer_folds,
        signal_close_ts=sub["signal_close_ts"].to_numpy(dtype=np.int64),
        win_start_ts=sub["win_start_ts"].to_numpy(dtype=np.int64),
        effective_end_ts=eff_end,
        segment_keys=np.asarray(sub["segment_key"].tolist(), dtype="U96"),
        bar_idx_strict=sub["bar_idx_strict"].to_numpy(dtype=np.int64),
    )

    return {
        "ds": ds,
        "sub": sub,
        "y14": y14,
        "y60": y60,
        "ratio14_f64": ratio14_f64,
        "ratio60_f64": ratio60_f64,
        "mfe_over_atr60_raw": (mfe_ticks.astype(np.float64) * tk) / a60,
        "obs01b_audit": obs01b_audit,
        "blocks_raw": blocks_raw,
        "cohort_hold_w_names": cohort_hold_w_names,
        "flat_names": flat_names,
        "flat_blocks": flat_blocks,
    }


def _freeze_forecast_hash(event_ids: np.ndarray, years: np.ndarray, scores: np.ndarray) -> str:
    h = hashlib.sha256()
    for eid, yr, sc in zip(event_ids.tolist(), years.tolist(), scores.tolist()):
        h.update(f"{eid}|{int(yr)}|{float(sc):.12e}\n".encode("utf-8"))
    return h.hexdigest()


def _fit_freeze_full_e02_arms_for_target(
    ds: PreparedPipelineDatasetRev2,
    y_train_target: np.ndarray,
    *,
    c_grid: Sequence[float] = LR_C_GRID,
    tree_cfg: ShallowTreeConfigRev2 = ShallowTreeConfigRev2(),
    include_p1_05_arms: bool = True,
) -> Dict[str, Any]:
    """Fit all arms strictly using training-fold `<= v-1` labels and freeze outer-fold forecasts BEFORE scoring!

    Guarantees ZERO leakage of outer `sel_out_idxs` into inner CV folds:
    - `V0`, `V1`, `V1_SPLINE`, `V1_PLUS_PROXY`, `V1_SPLINE_PLUS_PROXY`: inner-CV `C` + Platt on `in_tr -> in_va`;
    - `V1 + Sparse_Top5`: EXACT `run_e02_full_replication_rev2` pipeline (inner-fold Ridge + Top-5 reselection `sel_in_idxs`
      for `C` & Platt, outer-fold `sel_out_idxs` for outer fit);
    - `V0 + Sparse_Top5`: symmetric `V0`-residualized inner-fold + outer-fold Top-5 selection;
    - `V1_SPLINE + Sparse_Top5`: uses the EXACT same inner-fold `sel_in_idxs` inside inner CV and outer-fold `sel_out_idxs`
      on outer fit (`BLUEPRINT_RC2.md` §05 E02 L345 "将同一内折选出的稀疏形态块分别加在各自基线之上", zero outer leakage!);
    - `V_vol_tree`, `V_vol_tree + Proxy`, `V_vol_tree + Sparse_Top5`: fixed `ShallowTreeConfigRev2` (depth 3, 100 rounds,
      min_leaf 50, lr 0.05, L2=10, seed=17, early_stopping=False).
    """
    cand_names = assert_candidate_names_free_of_v1_proxies(ds.cand_names)
    y_vec = assert_all_finite_no_imputation(y_train_target, "y_train_target")

    arm_names = ["V0", "V0_plus_Sparse_Top5", "V1", "V1_plus_Sparse_Top5"]
    if include_p1_05_arms:
        arm_names.extend(
            [
                "V1_SPLINE",
                "V1_SPLINE_plus_Sparse_Top5",
                "V1_PLUS_PROXY",
                "V1_SPLINE_PLUS_PROXY",
                "V_vol_tree",
                "V_vol_tree_plus_Sparse_Top5",
                "V_vol_tree_plus_proxy",
            ]
        )

    oof_val_indices: List[np.ndarray] = []
    oof_scores: Dict[str, List[np.ndarray]] = {a: [] for a in arm_names}
    train_threshold_q70: Dict[str, List[float]] = {a: [] for a in arm_names}
    q_quintile_strata_l: List[np.ndarray] = []
    fold_details: List[Dict[str, Any]] = []

    def _select_c_and_platt(in_oof_mat: np.ndarray, in_mask: np.ndarray, y_in: np.ndarray, w_in: np.ndarray) -> Tuple[float, Tuple[float, float], bool, float]:
        best_ci, best_bs = 0, math.inf
        for ci in range(len(c_grid)):
            bs = weighted_brier_vec(y_in, in_oof_mat[ci, in_mask], w_in)
            if bs < best_bs - 1e-13:
                best_bs, best_ci = bs, ci
        cal_ab, cal_ok = fit_logistic_platt_calibrator_1d(in_oof_mat[best_ci, in_mask], y_in, w_in)
        raw_oof = in_oof_mat[best_ci, in_mask]
        bf_in = float(np.sum(w_in * y_in) / float(w_in.sum()))
        cal_oof = apply_platt_calibrator_1d(raw_oof, cal_ab, bf_in) if cal_ok else raw_oof
        q70_tr = float(weighted_quantile_1d(cal_oof, w_in, (1.0 - RIGHT_TAIL_ALERT_BUDGET_FRAC,))[0])
        return float(c_grid[best_ci]), cal_ab, bool(cal_ok), q70_tr

    for fsplit in ds.outer_folds:
        tr_idx = fsplit.train_idx
        va_idx = fsplit.val_idx
        n_tr_outer = len(tr_idx)
        n_c = len(c_grid)
        in_mask = np.zeros(n_tr_outer, dtype=bool)
        linear_arms = [a for a in arm_names if not a.startswith("V_vol_tree")]
        in_oof: Dict[str, np.ndarray] = {a: np.zeros((n_c, n_tr_outer), dtype=np.float64) for a in linear_arms}

        for _, in_tr_rel, in_va_rel in fsplit.inner_splits:
            in_tr = tr_idx[in_tr_rel]
            in_va = tr_idx[in_va_rel]
            y_itr = y_vec[in_tr]
            w_itr = ds.weights[in_tr]

            def _fit_xform(ak: str) -> Tuple[np.ndarray, np.ndarray]:
                sp, ztr = fit_control_design_spec_rev2(
                    tf_train=ds.tfs[in_tr],
                    b_train=ds.b[in_tr],
                    q_train=ds.q[in_tr],
                    weights_train=w_itr,
                    arm_kind=ak,
                    tf_vocab=ds.tf_vocab,
                    native_sl_train=ds.native_sl[in_tr] if ds.has_strategy_controls else None,
                    use_floor_train=ds.use_floor[in_tr] if ds.has_strategy_controls else None,
                    friction_ratio_train=ds.friction_ratio[in_tr] if ds.has_strategy_controls else None,
                )
                zva = transform_control_design_spec_rev2(
                    sp,
                    tf_arr=ds.tfs[in_va],
                    b_arr=ds.b[in_va],
                    q_arr=ds.q[in_va],
                    native_sl_arr=ds.native_sl[in_va] if ds.has_strategy_controls else None,
                    use_floor_arr=ds.use_floor[in_va] if ds.has_strategy_controls else None,
                    friction_ratio_arr=ds.friction_ratio[in_va] if ds.has_strategy_controls else None,
                )
                return ztr, zva

            Z_v0_itr, Z_v0_iva = _fit_xform("V0")
            Z_v1_itr, Z_v1_iva = _fit_xform("V1")

            Z_c_itr, Z_c_iva, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[in_tr], w_itr, ds.X_cand[in_va])

            # V1 inner Top-5 selection (exact Step 2 calibrated formula!)
            b_v1_ref, _, _ = fit_weighted_l2_logistic_vec(Z_v1_itr, y_itr, w_itr, c_reg=0.1)
            p_v1_ref = predict_logistic_vec(b_v1_ref, Z_v1_itr)
            res_v1_itr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_itr, Z_c_itr, w_itr)
            sel_v1_in, _, _ = select_sparse_topk_by_weighted_corr(
                res_v1_itr, y_itr - p_v1_ref, w_itr, cand_names, k_max=SPARSE_TOPK_MAX
            )

            # V0 inner Top-5 selection (symmetric with V1)
            b_v0_ref, _, _ = fit_weighted_l2_logistic_vec(Z_v0_itr, y_itr, w_itr, c_reg=0.1)
            p_v0_ref = predict_logistic_vec(b_v0_ref, Z_v0_itr)
            res_v0_itr, _, _ = fit_apply_weighted_ridge_batch(Z_v0_itr, Z_c_itr, w_itr)
            sel_v0_in, _, _ = select_sparse_topk_by_weighted_corr(
                res_v0_itr, y_itr - p_v0_ref, w_itr, cand_names, k_max=SPARSE_TOPK_MAX
            )

            mats_in: Dict[str, Tuple[np.ndarray, np.ndarray]] = {
                "V0": (Z_v0_itr, Z_v0_iva),
                "V0_plus_Sparse_Top5": (
                    np.column_stack([Z_v0_itr, Z_c_itr[:, list(sel_v0_in)]]) if sel_v0_in else Z_v0_itr,
                    np.column_stack([Z_v0_iva, Z_c_iva[:, list(sel_v0_in)]]) if sel_v0_in else Z_v0_iva,
                ),
                "V1": (Z_v1_itr, Z_v1_iva),
                "V1_plus_Sparse_Top5": (
                    np.column_stack([Z_v1_itr, Z_c_itr[:, list(sel_v1_in)]]) if sel_v1_in else Z_v1_itr,
                    np.column_stack([Z_v1_iva, Z_c_iva[:, list(sel_v1_in)]]) if sel_v1_in else Z_v1_iva,
                ),
            }
            if include_p1_05_arms:
                Z_sp_itr, Z_sp_iva = _fit_xform("V1_SPLINE")
                Z_px_itr, Z_px_iva = _fit_xform("V1_PLUS_PROXY")
                Z_spx_itr, Z_spx_iva = _fit_xform("V1_SPLINE_PLUS_PROXY")
                mats_in["V1_SPLINE"] = (Z_sp_itr, Z_sp_iva)
                mats_in["V1_SPLINE_plus_Sparse_Top5"] = (
                    np.column_stack([Z_sp_itr, Z_c_itr[:, list(sel_v1_in)]]) if sel_v1_in else Z_sp_itr,
                    np.column_stack([Z_sp_iva, Z_c_iva[:, list(sel_v1_in)]]) if sel_v1_in else Z_sp_iva,
                )
                mats_in["V1_PLUS_PROXY"] = (Z_px_itr, Z_px_iva)
                mats_in["V1_SPLINE_PLUS_PROXY"] = (Z_spx_itr, Z_spx_iva)

            for ak, (Xtr_k, Xva_k) in mats_in.items():
                prev_b: Optional[np.ndarray] = None
                for ci, cv in enumerate(c_grid):
                    prev_b, _, _ = fit_weighted_l2_logistic_vec(Xtr_k, y_itr, w_itr, c_reg=cv, init_beta=prev_b)
                    in_oof[ak][ci, in_va_rel] = predict_logistic_vec(prev_b, Xva_k)
            in_mask[in_va_rel] = True

        y_in = y_vec[tr_idx[in_mask]]
        w_in = ds.weights[tr_idx[in_mask]]
        c_stars: Dict[str, float] = {}
        cals: Dict[str, Tuple[Tuple[float, float], bool]] = {}
        for ak in linear_arms:
            cs, cab, cok, q70_ak = _select_c_and_platt(in_oof[ak], in_mask, y_in, w_in)
            c_stars[ak] = cs
            cals[ak] = (cab, cok)
            train_threshold_q70[ak].append(q70_ak)

        # Outer-fold training fit (strictly `tr_idx`, zero outer `va_idx` labels!)
        y_tr = y_vec[tr_idx]
        w_tr = ds.weights[tr_idx]
        bf_tr = float(np.sum(w_tr * y_tr) / float(w_tr.sum()))

        def _fit_xform_outer(ak: str) -> Tuple[Any, np.ndarray, np.ndarray]:
            sp, ztr = fit_control_design_spec_rev2(
                tf_train=ds.tfs[tr_idx],
                b_train=ds.b[tr_idx],
                q_train=ds.q[tr_idx],
                weights_train=w_tr,
                arm_kind=ak,
                tf_vocab=ds.tf_vocab,
                native_sl_train=ds.native_sl[tr_idx] if ds.has_strategy_controls else None,
                use_floor_train=ds.use_floor[tr_idx] if ds.has_strategy_controls else None,
                friction_ratio_train=ds.friction_ratio[tr_idx] if ds.has_strategy_controls else None,
            )
            zva = transform_control_design_spec_rev2(
                sp,
                tf_arr=ds.tfs[va_idx],
                b_arr=ds.b[va_idx],
                q_arr=ds.q[va_idx],
                native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
                use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
                friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
            )
            return sp, ztr, zva

        sp_v0, Z_v0_tr, Z_v0_va = _fit_xform_outer("V0")
        sp_v1, Z_v1_tr, Z_v1_va = _fit_xform_outer("V1")
        Z_c_tr, Z_c_va, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[tr_idx], w_tr, ds.X_cand[va_idx])

        b_v1_ro, _, _ = fit_weighted_l2_logistic_vec(Z_v1_tr, y_tr, w_tr, c_reg=0.1)
        p_v1_ro = predict_logistic_vec(b_v1_ro, Z_v1_tr)
        res_v1_tr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_tr, Z_c_tr, w_tr)
        sel_v1_out, sel_v1_names, sel_v1_corrs = select_sparse_topk_by_weighted_corr(
            res_v1_tr, y_tr - p_v1_ro, w_tr, cand_names, k_max=SPARSE_TOPK_MAX
        )

        b_v0_ro, _, _ = fit_weighted_l2_logistic_vec(Z_v0_tr, y_tr, w_tr, c_reg=0.1)
        p_v0_ro = predict_logistic_vec(b_v0_ro, Z_v0_tr)
        res_v0_tr, _, _ = fit_apply_weighted_ridge_batch(Z_v0_tr, Z_c_tr, w_tr)
        sel_v0_out, sel_v0_names, _ = select_sparse_topk_by_weighted_corr(
            res_v0_tr, y_tr - p_v0_ro, w_tr, cand_names, k_max=SPARSE_TOPK_MAX
        )

        mats_out: Dict[str, Tuple[np.ndarray, np.ndarray]] = {
            "V0": (Z_v0_tr, Z_v0_va),
            "V0_plus_Sparse_Top5": (
                np.column_stack([Z_v0_tr, Z_c_tr[:, list(sel_v0_out)]]) if sel_v0_out else Z_v0_tr,
                np.column_stack([Z_v0_va, Z_c_va[:, list(sel_v0_out)]]) if sel_v0_out else Z_v0_va,
            ),
            "V1": (Z_v1_tr, Z_v1_va),
            "V1_plus_Sparse_Top5": (
                np.column_stack([Z_v1_tr, Z_c_tr[:, list(sel_v1_out)]]) if sel_v1_out else Z_v1_tr,
                np.column_stack([Z_v1_va, Z_c_va[:, list(sel_v1_out)]]) if sel_v1_out else Z_v1_va,
            ),
        }
        sp_spline_rec: Optional[Dict[str, Any]] = None
        if include_p1_05_arms:
            sp_sp, Z_sp_tr, Z_sp_va = _fit_xform_outer("V1_SPLINE")
            _, Z_px_tr, Z_px_va = _fit_xform_outer("V1_PLUS_PROXY")
            _, Z_spx_tr, Z_spx_va = _fit_xform_outer("V1_SPLINE_PLUS_PROXY")
            mats_out["V1_SPLINE"] = (Z_sp_tr, Z_sp_va)
            mats_out["V1_SPLINE_plus_Sparse_Top5"] = (
                np.column_stack([Z_sp_tr, Z_c_tr[:, list(sel_v1_out)]]) if sel_v1_out else Z_sp_tr,
                np.column_stack([Z_sp_va, Z_c_va[:, list(sel_v1_out)]]) if sel_v1_out else Z_sp_va,
            )
            mats_out["V1_PLUS_PROXY"] = (Z_px_tr, Z_px_va)
            mats_out["V1_SPLINE_PLUS_PROXY"] = (Z_spx_tr, Z_spx_va)
            sp_spline_rec = {
                "b_knots_deduped": int(sp_sp.b_knots_deduped),
                "q_knots_deduped": int(sp_sp.q_knots_deduped),
                "n_kept_cols": len(sp_sp.kept_col_names),
            }

        cand_coefs_primary: Dict[str, float] = {}
        for ak, (Xtr_k, Xva_k) in mats_out.items():
            beta_o, _, _ = fit_weighted_l2_logistic_vec(Xtr_k, y_tr, w_tr, c_reg=c_stars[ak])
            raw_va = predict_logistic_vec(beta_o, Xva_k)
            cab, cok = cals[ak]
            p_va = apply_platt_calibrator_1d(raw_va, cab, bf_tr) if cok else raw_va
            oof_scores[ak].append(p_va)
            if ak == "V1_plus_Sparse_Top5" and sel_v1_out:
                offset = Z_v1_tr.shape[1] + 1  # +1 for intercept in beta_o[0]
                for jj, cname in enumerate(sel_v1_names):
                    cand_coefs_primary[cname] = round(float(beta_o[offset + jj]), 6)

        if include_p1_05_arms:
            q_p20_80 = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.80))
            px_tr, _ = build_raw_explicit_proxy_columns_rev2(
                ds.tfs[tr_idx], ds.q[tr_idx], sp_v0.tf_nonref_levels, float(q_p20_80[0]), float(q_p20_80[1])
            )
            px_va, _ = build_raw_explicit_proxy_columns_rev2(
                ds.tfs[va_idx], ds.q[va_idx], sp_v0.tf_nonref_levels, float(q_p20_80[0]), float(q_p20_80[1])
            )
            p_tr_va = fit_predict_shallow_tree_control_rev2(Z_v0_tr, y_tr, w_tr, Z_v0_va, tree_cfg, peer_cfg=tree_cfg)
            p_tr_tr = fit_predict_shallow_tree_control_rev2(Z_v0_tr, y_tr, w_tr, Z_v0_tr, tree_cfg, peer_cfg=tree_cfg)
            oof_scores["V_vol_tree"].append(p_tr_va)
            train_threshold_q70["V_vol_tree"].append(float(weighted_quantile_1d(p_tr_tr, w_tr, (1.0 - RIGHT_TAIL_ALERT_BUDGET_FRAC,))[0]))

            Xtr_px = np.column_stack([Z_v0_tr, px_tr])
            Xva_px = np.column_stack([Z_v0_va, px_va])
            p_tpx_va = fit_predict_shallow_tree_control_rev2(Xtr_px, y_tr, w_tr, Xva_px, tree_cfg, peer_cfg=tree_cfg)
            p_tpx_tr = fit_predict_shallow_tree_control_rev2(Xtr_px, y_tr, w_tr, Xtr_px, tree_cfg, peer_cfg=tree_cfg)
            oof_scores["V_vol_tree_plus_proxy"].append(p_tpx_va)
            train_threshold_q70["V_vol_tree_plus_proxy"].append(float(weighted_quantile_1d(p_tpx_tr, w_tr, (1.0 - RIGHT_TAIL_ALERT_BUDGET_FRAC,))[0]))

            Xtr_cd = np.column_stack([Z_v0_tr, Z_c_tr[:, list(sel_v1_out)]]) if sel_v1_out else Z_v0_tr
            Xva_cd = np.column_stack([Z_v0_va, Z_c_va[:, list(sel_v1_out)]]) if sel_v1_out else Z_v0_va
            p_tcd_va = fit_predict_shallow_tree_control_rev2(Xtr_cd, y_tr, w_tr, Xva_cd, tree_cfg, peer_cfg=tree_cfg)
            p_tcd_tr = fit_predict_shallow_tree_control_rev2(Xtr_cd, y_tr, w_tr, Xtr_cd, tree_cfg, peer_cfg=tree_cfg)
            oof_scores["V_vol_tree_plus_Sparse_Top5"].append(p_tcd_va)
            train_threshold_q70["V_vol_tree_plus_Sparse_Top5"].append(float(weighted_quantile_1d(p_tcd_tr, w_tr, (1.0 - RIGHT_TAIL_ALERT_BUDGET_FRAC,))[0]))

            q_cuts = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.40, 0.60, 0.80))
            q_bins_va = np.searchsorted(q_cuts, ds.q[va_idx], side="right")
            q_strata = np.asarray(
                [f"{fsplit.val_year}|{t}|Q{b}" for t, b in zip(ds.tfs[va_idx].tolist(), q_bins_va.tolist())], dtype=str
            )
            q_quintile_strata_l.append(q_strata)

        oof_val_indices.append(va_idx)
        fold_details.append(
            {
                "val_year": int(fsplit.val_year),
                "n_train": int(len(tr_idx)),
                "n_val": int(len(va_idx)),
                "v0_kept_cols": list(sp_v0.kept_col_names),
                "v1_kept_cols": list(sp_v1.kept_col_names),
                "c_stars": {k: float(v) for k, v in sorted(c_stars.items())},
                "platt_ok": {k: bool(v[1]) for k, v in sorted(cals.items())},
                "v0_selected_top5": list(sel_v0_names),
                "v1_selected_top5": list(sel_v1_names),
                "v1_selected_top5_train_abs_corr": {n: round(float(c), 6) for n, c in zip(sel_v1_names, sel_v1_corrs)},
                "v1_plus_sparse_top5_std_coefs": cand_coefs_primary,
                "v1_spline_knots_info": sp_spline_rec,
            }
        )

    all_va = np.concatenate(oof_val_indices)
    ev_ids_va = ds.event_ids[all_va]
    yrs_va = ds.years[all_va]
    scores_cat: Dict[str, np.ndarray] = {a: np.concatenate(v) for a, v in oof_scores.items()}
    frozen_hashes = {a: _freeze_forecast_hash(ev_ids_va, yrs_va, sc) for a, sc in scores_cat.items()}

    return {
        "val_indices": all_va,
        "scores": scores_cat,
        "frozen_forecast_sha256": frozen_hashes,
        "train_threshold_q70_by_fold": train_threshold_q70,
        "q_quintile_strata": np.concatenate(q_quintile_strata_l) if q_quintile_strata_l else None,
        "folds": fold_details,
    }


def _evaluate_paired_detailed(
    *,
    years_arr: np.ndarray,
    symbols_arr: np.ndarray,
    tfs_arr: np.ndarray,
    wave_ids_arr: np.ndarray,
    event_ids_arr: np.ndarray,
    sig_ts_arr: np.ndarray,
    y_arr: np.ndarray,
    scores_cand: np.ndarray,
    scores_base: np.ndarray,
    weights_arr: np.ndarray,
    sym30d_arr: np.ndarray,
    cal30d_arr: np.ndarray,
    eval_years: Sequence[int] = OUTER_EVAL_YEARS,
    boot_draws: int = STEP3_BOOTSTRAP_DRAWS,
    boot_seed: int = STEP3_BOOT_SEED,
    delta_target: float = G1_DELTA_TARGET_LOCKED,
    family_m: int = 1,
    include_sensitivities_and_g2: bool = False,
) -> Dict[str, Any]:
    """Full `BLUEPRINT_RC2.md` §4.2 paired evaluation using `20,000`-draw dual-cluster bootstrap:
    - Reports BOTH two-sided 95% `[q025, q975]` AND one-sided 95% `[q(0.05/m), q(0.95)]` conservative bounds;
    - Computes `symbol x year x tf` within-stratum pair-weighted `ΔAUC`, per-symbol L1O table, Brier skill;
    - Optionally computes `G2` 10-decile reliability calibration, Top 30% lift, and all `4` weighting sensitivities!
    """
    alpha_bonf = 0.05 / float(family_m)
    yr_auc_c: List[float] = []
    yr_auc_b: List[float] = []
    yr_deltas: List[float] = []
    yr_brier_c: List[float] = []
    yr_brier_b: List[float] = []

    boot_sym_sum = np.zeros(boot_draws, dtype=np.float64)
    boot_cal_sum = np.zeros(boot_draws, dtype=np.float64)
    boot_sym_valid = np.ones(boot_draws, dtype=bool)
    boot_cal_valid = np.ones(boot_draws, dtype=bool)

    for yi, yr in enumerate(eval_years):
        m = years_arr == int(yr)
        yv, sc, sb, wv = y_arr[m], scores_cand[m], scores_base[m], weights_arr[m]
        ac = weighted_roc_auc_vec(yv, sc, wv)
        ab = weighted_roc_auc_vec(yv, sb, wv)
        yr_auc_c.append(float(ac))
        yr_auc_b.append(float(ab))
        yr_deltas.append(float(ac - ab))
        yr_brier_c.append(weighted_brier_vec(yv, sc, wv))
        yr_brier_b.append(weighted_brier_vec(yv, sb, wv))

        g_sym, m_sym = build_cluster_mult_matrix_pcg64(sym30d_arr[m], draws=boot_draws, seed=boot_seed + yi * 1009)
        g_cal, m_cal = build_cluster_mult_matrix_pcg64(cal30d_arr[m], draws=boot_draws, seed=boot_seed + 500009 + yi * 1009)

        ds = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_sym, m_sym) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_sym, m_sym)
        ok_s = np.isfinite(ds)
        boot_sym_valid &= ok_s
        boot_sym_sum += np.where(ok_s, ds, 0.0)

        dc = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_cal, m_cal) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_cal, m_cal)
        ok_c = np.isfinite(dc)
        boot_cal_valid &= ok_c
        boot_cal_sum += np.where(ok_c, dc, 0.0)

    n_yrs = float(len(eval_years))
    obs_auc_c = float(sum(yr_auc_c) / n_yrs)
    obs_auc_b = float(sum(yr_auc_b) / n_yrs)
    obs_delta = float(sum(yr_deltas) / n_yrs)
    mean_brier_c = float(sum(yr_brier_c) / n_yrs)
    mean_brier_b = float(sum(yr_brier_b) / n_yrs)
    brier_skill = float(1.0 - mean_brier_c / mean_brier_b) if mean_brier_b > 1e-12 else 0.0

    def _summ(rep_sum: np.ndarray, ok_mask: np.ndarray) -> Dict[str, Any]:
        v = rep_sum[ok_mask] / n_yrs
        n_val = int(v.size)
        v_share = float(n_val) / float(boot_draws)
        if n_val == 0 or not math.isfinite(obs_delta):
            return {
                "two_sided_95_low": math.nan,
                "two_sided_95_high": math.nan,
                "one_sided_bonf95_low": math.nan,
                "one_sided_95_high": math.nan,
                "boot_sd": math.nan,
                "p_one_sided": 1.0,
                "valid_draws": 0,
                "valid_share": 0.0,
            }
        q_2s_lo, q_1s_lo, q_1s_hi, q_2s_hi = [float(x) for x in np.quantile(v, [0.025, alpha_bonf, 0.95, 0.975])]
        p_one = float((1 + int(np.sum((v - obs_delta) >= obs_delta))) / (n_val + 1))
        return {
            "two_sided_95_low": q_2s_lo,
            "two_sided_95_high": q_2s_hi,
            "one_sided_bonf95_low": q_1s_lo,
            "one_sided_95_high": q_1s_hi,
            "boot_sd": float(np.std(v, ddof=1)) if n_val > 1 else 0.0,
            "p_one_sided": p_one,
            "valid_draws": n_val,
            "valid_share": v_share,
        }

    s_sym = _summ(boot_sym_sum, boot_sym_valid)
    s_cal = _summ(boot_cal_sum, boot_cal_valid)

    cons_2s_lo = float(min(s_sym["two_sided_95_low"], s_cal["two_sided_95_low"]))
    cons_2s_hi = float(max(s_sym["two_sided_95_high"], s_cal["two_sided_95_high"]))
    cons_1s_lo = float(min(s_sym["one_sided_bonf95_low"], s_cal["one_sided_bonf95_low"]))
    cons_1s_hi = float(max(s_sym["one_sided_95_high"], s_cal["one_sided_95_high"]))
    cons_p = float(max(s_sym["p_one_sided"], s_cal["p_one_sided"]))
    cons_se = float(max(s_sym["boot_sd"], s_cal["boot_sd"]))
    valid_95_ok = bool(s_sym["valid_share"] >= 0.95 and s_cal["valid_share"] >= 0.95)
    n_pos_years = sum(1 for d in yr_deltas if d > 0.0)
    brier_ok = mean_brier_c <= mean_brier_b + 1e-12

    # Leave-one-symbol-out exact table across all D10 symbols
    uniq_syms = sorted(set(str(x) for x in symbols_arr.tolist()))
    l1o_by_sym: Dict[str, float] = {}
    min_l1o_delta = obs_delta
    if len(uniq_syms) >= 2:
        for sym_drop in uniq_syms:
            keep_s = symbols_arr != sym_drop
            d_yrs_s: List[float] = []
            for yr in eval_years:
                ms = keep_s & (years_arr == int(yr))
                if int(ms.sum()) < 10:
                    continue
                ac = weighted_roc_auc_vec(y_arr[ms], scores_cand[ms], weights_arr[ms])
                ab = weighted_roc_auc_vec(y_arr[ms], scores_base[ms], weights_arr[ms])
                if math.isfinite(ac) and math.isfinite(ab):
                    d_yrs_s.append(float(ac - ab))
            if len(d_yrs_s) == len(eval_years):
                val_s = float(sum(d_yrs_s) / len(d_yrs_s))
                l1o_by_sym[sym_drop] = round(val_s, 6)
                if obs_delta > 0.0:
                    min_l1o_delta = min(min_l1o_delta, val_s)
    l1o_retention = (min_l1o_delta / obs_delta) if obs_delta > 1e-12 else 0.0

    # Within `(symbol x year x tf)` positive-negative pair-weight-summed ΔAUC (`BLUEPRINT_RC2.md` §4.2 G1)
    pair_w_tot = 0.0
    pair_d_sum = 0.0
    n_comp_syt = 0
    n_pos_syt = 0
    syt_keys = sorted(set((str(s), int(yr), str(tf)) for s, yr, tf in zip(symbols_arr.tolist(), years_arr.tolist(), tfs_arr.tolist())))
    for s_k, yr_k, tf_k in syt_keys:
        ms = (symbols_arr == s_k) & (years_arr == yr_k) & (tfs_arr == tf_k)
        wp = float(np.sum(weights_arr[ms] * y_arr[ms]))
        wn = float(np.sum(weights_arr[ms] * (1.0 - y_arr[ms])))
        if wp > 0.0 and wn > 0.0:
            pw = wp * wn
            d_syt = float(weighted_roc_auc_vec(y_arr[ms], scores_cand[ms], weights_arr[ms]) - weighted_roc_auc_vec(y_arr[ms], scores_base[ms], weights_arr[ms]))
            pair_w_tot += pw
            pair_d_sum += pw * d_syt
            n_comp_syt += 1
            if d_syt > 0.0:
                n_pos_syt += 1
    within_syt_dauc = (pair_d_sum / pair_w_tot) if pair_w_tot > 0.0 else math.nan

    null_rejected = bool(valid_95_ok and cons_p <= alpha_bonf and cons_1s_lo > 0.0)
    full_g1_promoted = bool(
        null_rejected
        and obs_delta >= delta_target
        and brier_ok
        and n_pos_years >= 3
        and math.isfinite(within_syt_dauc)
        and within_syt_dauc > 0.0
        and l1o_retention >= 0.60
    )

    res: Dict[str, Any] = {
        "family_m": int(family_m),
        "alpha_one_sided_bonf": alpha_bonf,
        "mean_4yr_auc_cand": round(obs_auc_c, 6),
        "mean_4yr_auc_base": round(obs_auc_b, 6),
        "mean_4yr_delta_auc": round(obs_delta, 6),
        "yearly_auc_cand": {str(yr): round(v, 6) for yr, v in zip(eval_years, yr_auc_c)},
        "yearly_auc_base": {str(yr): round(v, 6) for yr, v in zip(eval_years, yr_auc_b)},
        "yearly_delta_auc": {str(yr): round(v, 6) for yr, v in zip(eval_years, yr_deltas)},
        "mean_4yr_brier_cand": round(mean_brier_c, 6),
        "mean_4yr_brier_base": round(mean_brier_b, 6),
        "brier_skill_vs_base": round(brier_skill, 6),
        "brier_not_worse": brier_ok,
        "n_positive_years": int(n_pos_years),
        "within_symbol_year_tf_delta_auc": round(within_syt_dauc, 6) if math.isfinite(within_syt_dauc) else None,
        "within_symbol_year_tf_comparable_strata": int(n_comp_syt),
        "within_symbol_year_tf_positive_strata": int(n_pos_syt),
        "leave_one_symbol_out_delta_auc": l1o_by_sym,
        "min_leave_one_symbol_out_delta_auc": round(min_l1o_delta, 6),
        "leave_top1_symbol_retention": round(l1o_retention, 6),
        "display_two_sided_95_low": round(cons_2s_lo, 6),
        "display_two_sided_95_high": round(cons_2s_hi, 6),
        "decision_one_sided_95_bonf_low": round(cons_1s_lo, 6),
        "conservative_one_sided_95_high": round(cons_1s_hi, 6),
        "conservative_boot_se": round(cons_se, 6),
        "conservative_p_one_sided": round(cons_p, 6),
        "symbol_30d_boot": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in s_sym.items()},
        "calendar_30d_boot": {k: (round(v, 6) if isinstance(v, float) else v) for k, v in s_cal.items()},
        "boot_valid_95pct_ok": valid_95_ok,
        "null_rejected_alpha_0p05": null_rejected,
        "full_g1_promoted": full_g1_promoted,
    }

    if include_sensitivities_and_g2:
        # 1) All 4 weighting sensitivities (`BLUEPRINT_RC2.md` §4.1)
        # (a) Event equal-weighted
        eq_deltas = [
            float(
                weighted_roc_auc_vec(y_arr[years_arr == yr], scores_cand[years_arr == yr], np.ones(int((years_arr == yr).sum())))
                - weighted_roc_auc_vec(y_arr[years_arr == yr], scores_base[years_arr == yr], np.ones(int((years_arr == yr).sum())))
            )
            for yr in eval_years
        ]
        # (b) First eligible signal per natural wave & (c) One vote per wave (wave mean prob, majority y tie->first)
        first_deltas: List[float] = []
        vote_deltas: List[float] = []
        vote_brier_c_l: List[float] = []
        vote_brier_b_l: List[float] = []
        for yr in eval_years:
            m = np.flatnonzero(years_arr == int(yr))
            by_w: Dict[str, List[int]] = defaultdict(list)
            for gi in m.tolist():
                by_w[str(wave_ids_arr[gi])].append(gi)
            f_y, f_sc, f_sb = [], [], []
            v_y, v_sc, v_sb, v_ym = [], [], [], []
            for wid in sorted(by_w.keys()):
                g = sorted(by_w[wid], key=lambda i: (int(sig_ts_arr[i]), str(event_ids_arr[i])))
                i0 = g[0]
                f_y.append(float(y_arr[i0]))
                f_sc.append(float(scores_cand[i0]))
                f_sb.append(float(scores_base[i0]))
                ym_val = float(np.mean(y_arr[g]))
                v_ym.append(ym_val)
                v_y.append(1.0 if ym_val > 0.5 else (0.0 if ym_val < 0.5 else float(y_arr[i0])))
                v_sc.append(float(np.mean(scores_cand[g])))
                v_sb.append(float(np.mean(scores_base[g])))
            fa_y, fa_sc, fa_sb = np.asarray(f_y), np.asarray(f_sc), np.asarray(f_sb)
            va_y, va_sc, va_sb, va_ym = np.asarray(v_y), np.asarray(v_sc), np.asarray(v_sb), np.asarray(v_ym)
            ones_w = np.ones(len(fa_y), dtype=np.float64)
            first_deltas.append(float(weighted_roc_auc_vec(fa_y, fa_sc, ones_w) - weighted_roc_auc_vec(fa_y, fa_sb, ones_w)))
            vote_deltas.append(float(weighted_roc_auc_vec(va_y, va_sc, ones_w) - weighted_roc_auc_vec(va_y, va_sb, ones_w)))
            vote_brier_c_l.append(float(np.mean((va_sc - va_ym) ** 2)))
            vote_brier_b_l.append(float(np.mean((va_sb - va_ym) ** 2)))

        res["weighting_sensitivities_4yr_mean_delta_auc"] = {
            "primary_fixed_wave_1_over_n": round(obs_delta, 6),
            "event_equal_weight": round(float(sum(eq_deltas) / n_yrs), 6),
            "first_eligible_signal_per_wave": round(float(sum(first_deltas) / n_yrs), 6),
            "one_vote_per_wave_majority": round(float(sum(vote_deltas) / n_yrs), 6),
            "one_vote_per_wave_mean_label_brier_cand": round(float(sum(vote_brier_c_l) / n_yrs), 6),
            "one_vote_per_wave_mean_label_brier_base": round(float(sum(vote_brier_b_l) / n_yrs), 6),
        }

        # 2) G2 10-decile reliability calibration & ECE (wave-weighted across outer eval)
        def _reliability_10bin(sc_vec: np.ndarray) -> Dict[str, Any]:
            edges = weighted_quantile_1d(sc_vec, weights_arr, [i / 10.0 for i in range(1, 10)])
            bins = np.searchsorted(edges, sc_vec, side="right")
            tot_w = float(np.sum(weights_arr))
            ece = 0.0
            deciles = []
            for d_i in range(10):
                dm = bins == d_i
                dw = float(np.sum(weights_arr[dm]))
                if dw <= 0.0:
                    continue
                mp = float(np.sum(weights_arr[dm] * sc_vec[dm]) / dw)
                mo = float(np.sum(weights_arr[dm] * y_arr[dm]) / dw)
                ece += (dw / tot_w) * abs(mp - mo)
                deciles.append(
                    {
                        "decile": d_i + 1,
                        "n_events": int(dm.sum()),
                        "wave_weight_sum": round(dw, 4),
                        "mean_pred_prob": round(mp, 6),
                        "observed_pos_rate": round(mo, 6),
                        "abs_gap": round(abs(mp - mo), 6),
                    }
                )
            # Calibration slope & intercept on logit(p)
            pc = np.clip(sc_vec, 1e-6, 1.0 - 1e-6)
            lp = np.log(pc / (1.0 - pc)).reshape(-1, 1)
            ab, _, _ = fit_weighted_l2_logistic_vec(lp, y_arr, weights_arr, c_reg=1e6)
            return {
                "weighted_ece_10bin": round(ece, 6),
                "calibration_intercept": round(float(ab[0]), 6),
                "calibration_slope": round(float(ab[1]), 6),
                "deciles": deciles,
            }

        res["g2_reliability_cand"] = _reliability_10bin(scores_cand)
        res["g2_reliability_base"] = _reliability_10bin(scores_base)

        # 3) Top 30% ranking diagnostic (tie-break by event_uid ascending per BLUEPRINT_RC2 §4.2)
        def _top30_stats(sc_vec: np.ndarray) -> Dict[str, float]:
            yr_prec, yr_base_r, yr_lift = [], [], []
            for yr in eval_years:
                m = np.flatnonzero(years_arr == int(yr))
                order = sorted(m.tolist(), key=lambda i: (-float(sc_vec[i]), str(event_ids_arr[i])))
                k30 = max(1, int(math.ceil(RIGHT_TAIL_ALERT_BUDGET_FRAC * len(order))))
                top_idx = np.asarray(order[:k30], dtype=np.int64)
                p_top = float(np.sum(weights_arr[top_idx] * y_arr[top_idx]) / float(np.sum(weights_arr[top_idx])))
                p_all = float(np.sum(weights_arr[m] * y_arr[m]) / float(np.sum(weights_arr[m])))
                yr_prec.append(p_top)
                yr_base_r.append(p_all)
                yr_lift.append(p_top / max(p_all, 1e-12))
            return {
                "mean_4yr_top30_pos_rate": round(float(sum(yr_prec) / n_yrs), 6),
                "mean_4yr_base_pos_rate": round(float(sum(yr_base_r) / n_yrs), 6),
                "mean_4yr_top30_lift": round(float(sum(yr_lift) / n_yrs), 6),
            }

        res["top30_ranking_cand"] = _top30_stats(scores_cand)
        res["top30_ranking_base"] = _top30_stats(scores_base)

    return res


def _evaluate_right_tail_top10_protection(
    *,
    ds: PreparedPipelineDatasetRev2,
    val_indices: np.ndarray,
    net_adv_atr60_all: np.ndarray,
    scores_cand: np.ndarray,
    scores_base: np.ndarray,
    q70_cand_by_fold: Sequence[float],
    q70_base_by_fold: Sequence[float],
    boot_draws: int = STEP3_BOOTSTRAP_DRAWS,
    boot_seed: int = STEP3_BOOT_SEED,
) -> Dict[str, Any]:
    """Exact `BLUEPRINT_RC2.md` §4.2 L256 Right-Tail Top 10% Wave Recall Protection.

    1. For each outer year `2020..2023`, identify every natural wave's FIRST eligible endpoint (`min(signal_close_ts, event_uid)`)
       and freeze the shared ex-post Top 10% waves by `net_adv_atr60_H32` (tie-break by `natural_wave_id` ascending).
    2. Evaluate BOTH:
       - Causal executable training-fold 70th-percentile alert threshold (primary executable protection rule);
       - Exact fold Top 30% equal-alert-budget ranking diagnostic (`event_uid` ascending tie-break).
    3. Compute exact `20,000`-draw dual-cluster (`sym30d` & `cal30d`) paired bootstrap of `recall_cand - recall_base`
       sharing the exact same `boot_seed` cluster draws as `G1`.
    """
    yrs_v = ds.years[val_indices]
    wids_v = ds.wave_ids[val_indices]
    eids_v = ds.event_ids[val_indices]
    ts_v = ds.signal_close_ts[val_indices]
    s30_v = ds.sym30d_clusters[val_indices]
    c30_v = ds.cal30d_clusters[val_indices]
    adv_v = net_adv_atr60_all[val_indices]
    adv_clip_v = np.clip(adv_v, -3.0, 8.0)

    def _run_mode(mode_name: str, use_fold_top30: bool) -> Dict[str, Any]:
        yr_rec_c: List[float] = []
        yr_rec_b: List[float] = []
        yr_diff: List[float] = []
        yr_missed_c: List[int] = []
        yr_missed_b: List[int] = []
        yr_n_tail: List[int] = []
        yr_cap_adv_c: List[float] = []
        yr_cap_adv_b: List[float] = []
        yr_cap_clip_c: List[float] = []
        yr_cap_clip_b: List[float] = []

        boot_sym_sum = np.zeros(boot_draws, dtype=np.float64)
        boot_cal_sum = np.zeros(boot_draws, dtype=np.float64)
        boot_sym_ok = np.ones(boot_draws, dtype=bool)
        boot_cal_ok = np.ones(boot_draws, dtype=bool)

        for yi, yr in enumerate(OUTER_EVAL_YEARS):
            m_pos = np.flatnonzero(yrs_v == int(yr))
            if use_fold_top30:
                k30 = max(1, int(math.ceil(RIGHT_TAIL_ALERT_BUDGET_FRAC * len(m_pos))))
                ord_c = sorted(m_pos.tolist(), key=lambda i: (-float(scores_cand[i]), str(eids_v[i])))
                ord_b = sorted(m_pos.tolist(), key=lambda i: (-float(scores_base[i]), str(eids_v[i])))
                alert_c = set(ord_c[:k30])
                alert_b = set(ord_b[:k30])
            else:
                tc = float(q70_cand_by_fold[yi])
                tb = float(q70_base_by_fold[yi])
                alert_c = {int(i) for i in m_pos.tolist() if float(scores_cand[i]) >= tc}
                alert_b = {int(i) for i in m_pos.tolist() if float(scores_base[i]) >= tb}

            # Group by natural wave -> first eligible endpoint determines frozen Top-10% truth
            by_w: Dict[str, List[int]] = defaultdict(list)
            for pos_i in m_pos.tolist():
                by_w[str(wids_v[pos_i])].append(pos_i)

            wave_first: List[Tuple[float, str, int]] = []
            for wid, idxs_w in by_w.items():
                i0 = min(idxs_w, key=lambda i: (int(ts_v[i]), str(eids_v[i])))
                wave_first.append((float(adv_v[i0]), wid, i0))
            wave_first.sort(key=lambda t: (-t[0], t[1]))
            k_tail = max(1, int(math.ceil(RIGHT_TAIL_TOP_FRAC * len(wave_first))))
            tail_waves = wave_first[:k_tail]

            tail_pos = np.asarray([t[2] for t in tail_waves], dtype=np.int64)
            hit_c = np.asarray([1.0 if int(i0) in alert_c else 0.0 for _, _, i0 in tail_waves], dtype=np.float64)
            hit_b = np.asarray([1.0 if int(i0) in alert_b else 0.0 for _, _, i0 in tail_waves], dtype=np.float64)

            rc = float(np.mean(hit_c))
            rb = float(np.mean(hit_b))
            yr_rec_c.append(rc)
            yr_rec_b.append(rb)
            yr_diff.append(rc - rb)
            yr_n_tail.append(k_tail)
            yr_missed_c.append(int(k_tail - int(np.sum(hit_c))))
            yr_missed_b.append(int(k_tail - int(np.sum(hit_b))))
            yr_cap_adv_c.append(float(np.mean(adv_v[tail_pos] * hit_c)))
            yr_cap_adv_b.append(float(np.mean(adv_v[tail_pos] * hit_b)))
            yr_cap_clip_c.append(float(np.mean(adv_clip_v[tail_pos] * hit_c)))
            yr_cap_clip_b.append(float(np.mean(adv_clip_v[tail_pos] * hit_b)))

            # Exact vectorized cluster bootstrap sharing the exact `G1` cluster index stream!
            for cl_arr, boot_sum, boot_ok, seed_off in (
                (s30_v[m_pos], boot_sym_sum, boot_sym_ok, yi * 1009),
                (c30_v[m_pos], boot_cal_sum, boot_cal_ok, 500009 + yi * 1009),
            ):
                g_ids, mult = build_cluster_mult_matrix_pcg64(cl_arr, draws=boot_draws, seed=boot_seed + seed_off)
                n_g = int(g_ids.max()) + 1
                pos_to_local = {int(p): loc for loc, p in enumerate(m_pos.tolist())}
                tail_g = np.asarray([int(g_ids[pos_to_local[int(p)]]) for p in tail_pos.tolist()], dtype=np.int64)
                den_g = np.bincount(tail_g, minlength=n_g).astype(np.float64)
                hc_g = np.bincount(tail_g, weights=hit_c, minlength=n_g).astype(np.float64)
                hb_g = np.bincount(tail_g, weights=hit_b, minlength=n_g).astype(np.float64)
                den_b = mult @ den_g
                ok_d = den_b > 0.0
                diff_b = np.where(ok_d, ((mult @ hc_g) - (mult @ hb_g)) / np.where(ok_d, den_b, 1.0), np.nan)
                boot_ok &= ok_d
                boot_sum += np.where(ok_d, diff_b, 0.0)

        n_yrs = float(len(OUTER_EVAL_YEARS))
        mean_rc = float(sum(yr_rec_c) / n_yrs)
        mean_rb = float(sum(yr_rec_b) / n_yrs)
        mean_diff = float(sum(yr_diff) / n_yrs)
        retention = (mean_rc / mean_rb) if mean_rb > 1e-12 else (1.0 if mean_rc >= 0.0 else 0.0)

        vs = boot_sym_sum[boot_sym_ok] / n_yrs
        vc = boot_cal_sum[boot_cal_ok] / n_yrs
        lb_1s = float(min(np.quantile(vs, 0.05), np.quantile(vc, 0.05))) if (vs.size and vc.size) else math.nan
        lo_2s = float(min(np.quantile(vs, 0.025), np.quantile(vc, 0.025))) if (vs.size and vc.size) else math.nan
        hi_2s = float(max(np.quantile(vs, 0.975), np.quantile(vc, 0.975))) if (vs.size and vc.size) else math.nan
        passed = bool(math.isfinite(lb_1s) and lb_1s >= RIGHT_TAIL_RECALL_DIFF_LB_MIN and retention >= RIGHT_TAIL_RECALL_RETENTION_MIN)

        return {
            "mode": mode_name,
            "total_top10pct_tail_waves_4yr": int(sum(yr_n_tail)),
            "tail_waves_by_year": {str(yr): int(n) for yr, n in zip(OUTER_EVAL_YEARS, yr_n_tail)},
            "mean_4yr_recall_cand": round(mean_rc, 6),
            "mean_4yr_recall_base": round(mean_rb, 6),
            "mean_4yr_recall_diff": round(mean_diff, 6),
            "recall_retention_ratio": round(retention, 6),
            "one_sided_95_conservative_recall_diff_lb": round(lb_1s, 6),
            "two_sided_95_recall_diff_ci": [round(lo_2s, 6), round(hi_2s, 6)],
            "total_missed_tail_waves_cand": int(sum(yr_missed_c)),
            "total_missed_tail_waves_base": int(sum(yr_missed_b)),
            "mean_captured_adv_atr60_unclipped_cand": round(float(sum(yr_cap_adv_c) / n_yrs), 6),
            "mean_captured_adv_atr60_unclipped_base": round(float(sum(yr_cap_adv_b) / n_yrs), 6),
            "mean_captured_adv_atr60_clipped_m3_8_cand": round(float(sum(yr_cap_clip_c) / n_yrs), 6),
            "mean_captured_adv_atr60_clipped_m3_8_base": round(float(sum(yr_cap_clip_b) / n_yrs), 6),
            "right_tail_protection_passed": passed,
        }

    m_top30 = _run_mode("FOLD_EQUAL_TOP30PCT_RANKING", use_fold_top30=True)
    m_exec = _run_mode("CAUSAL_TRAIN_FOLD_70TH_PCT_THRESHOLD", use_fold_top30=False)
    return {
        "thresholds_locked": {
            "top_wave_tail_fraction": RIGHT_TAIL_TOP_FRAC,
            "alert_budget_fraction": RIGHT_TAIL_ALERT_BUDGET_FRAC,
            "min_one_sided_95_recall_diff_lb": RIGHT_TAIL_RECALL_DIFF_LB_MIN,
            "min_point_recall_retention": RIGHT_TAIL_RECALL_RETENTION_MIN,
        },
        "causal_train_threshold_mode": m_exec,
        "equal_top30pct_ranking_mode": m_top30,
        "overall_right_tail_passed": bool(m_exec["right_tail_protection_passed"] and m_top30["right_tail_protection_passed"]),
    }


def _run_10block_diagnostics_a2_30m(
    *,
    a2_view: Dict[str, Any],
    primary_v1_scores: np.ndarray,
    primary_cand_scores: np.ndarray,
    primary_val_indices: np.ndarray,
) -> Dict[str, Any]:
    """Run all 10 pure-morphology block diagnostics on `A2 30m` `Train Y60 -> Eval Y60`:
    1. Single-block augmentation (`V1 + block_b_primary_finite_top5` vs `V1`) on all `15,827` rows (`m=10` Holm-Bonferroni);
    2. Leave-one-block-out ablation (`V1 + Sparse_Top5_without_block_b` vs `V1` and vs full `V1 + Sparse_Top5`);
    3. For the `4` blocks containing structural-NaN diagnostic columns (`W1_block_a_timing`, `W1_block_b_order`,
       `W1_block_c_rail`, `W1_block_d_fan`), run strictly NON-IMPUTED complete-case finite-row-subset augmentation
       (`0` imputation, `0` zero-fill, reporting finite coverage % and `HOLD` if `< 60%`)!
    """
    ds_base: PreparedPipelineDatasetRev2 = a2_view["ds"]
    y60 = a2_view["y60"]
    sub = a2_view["sub"]
    blocks_raw = a2_view["blocks_raw"]
    hold_w = a2_view["cohort_hold_w_names"]

    def _fit_eval_subset_cols(col_idxs_in_prim: Sequence[int], label_tag: str) -> Tuple[np.ndarray, Dict[str, Any]]:
        ds_sub = PreparedPipelineDatasetRev2(
            **{
                **ds_base.__dict__,
                "dataset_id": label_tag,
                "X_cand": ds_base.X_cand[:, list(col_idxs_in_prim)],
                "cand_names": tuple(ds_base.cand_names[i] for i in col_idxs_in_prim),
            }
        )
        fit_r = _fit_freeze_full_e02_arms_for_target(ds_sub, y60, include_p1_05_arms=False)
        if not np.array_equal(fit_r["val_indices"], primary_val_indices):
            raise E02ContractError("BLOCK10_VAL_INDEX_MISMATCH", label_tag)
        ev_vs_v1 = _evaluate_paired_detailed(
            years_arr=ds_base.years[primary_val_indices],
            symbols_arr=ds_base.symbols[primary_val_indices],
            tfs_arr=ds_base.tfs[primary_val_indices],
            wave_ids_arr=ds_base.wave_ids[primary_val_indices],
            event_ids_arr=ds_base.event_ids[primary_val_indices],
            sig_ts_arr=ds_base.signal_close_ts[primary_val_indices],
            y_arr=y60[primary_val_indices],
            scores_cand=fit_r["scores"]["V1_plus_Sparse_Top5"],
            scores_base=primary_v1_scores,
            weights_arr=ds_base.weights[primary_val_indices],
            sym30d_arr=ds_base.sym30d_clusters[primary_val_indices],
            cal30d_arr=ds_base.cal30d_clusters[primary_val_indices],
            family_m=HOLM_BLOCK10_M,
        )
        return fit_r["scores"]["V1_plus_Sparse_Top5"], {
            "n_candidate_cols": len(col_idxs_in_prim),
            "frozen_forecast_sha256": fit_r["frozen_forecast_sha256"]["V1_plus_Sparse_Top5"],
            "selected_top5_by_fold": {str(f["val_year"]): f["v1_selected_top5"] for f in fit_r["folds"]},
            "eval_vs_v1": ev_vs_v1,
        }

    single_blocks: Dict[str, Any] = {}
    leave_one_out: Dict[str, Any] = {}
    partial_finite_subsets: Dict[str, Any] = {}
    p_raw_map: Dict[str, float] = {}

    for bname in PURE_MORPH_BLOCK_NAMES_PURE:
        b_idxs = [i for i, cn in enumerate(ds_base.cand_names) if cn.startswith(f"{bname}__")]
        loo_idxs = [i for i, cn in enumerate(ds_base.cand_names) if not cn.startswith(f"{bname}__")]

        _, sb_res = _fit_eval_subset_cols(b_idxs, f"BLOCK10_ADD_{bname}")
        single_blocks[bname] = sb_res
        p_raw_map[bname] = float(sb_res["eval_vs_v1"]["conservative_p_one_sided"])

        sc_loo, loo_res = _fit_eval_subset_cols(loo_idxs, f"BLOCK10_LOO_{bname}")
        ev_vs_full = _evaluate_paired_detailed(
            years_arr=ds_base.years[primary_val_indices],
            symbols_arr=ds_base.symbols[primary_val_indices],
            tfs_arr=ds_base.tfs[primary_val_indices],
            wave_ids_arr=ds_base.wave_ids[primary_val_indices],
            event_ids_arr=ds_base.event_ids[primary_val_indices],
            sig_ts_arr=ds_base.signal_close_ts[primary_val_indices],
            y_arr=y60[primary_val_indices],
            scores_cand=primary_cand_scores,
            scores_base=sc_loo,
            weights_arr=ds_base.weights[primary_val_indices],
            sym30d_arr=ds_base.sym30d_clusters[primary_val_indices],
            cal30d_arr=ds_base.cal30d_clusters[primary_val_indices],
            family_m=HOLM_BLOCK10_M,
        )
        leave_one_out[bname] = {
            **loo_res,
            "marginal_contribution_full_minus_without_block": {
                "mean_4yr_delta_auc": ev_vs_full["mean_4yr_delta_auc"],
                "display_two_sided_95_low": ev_vs_full["display_two_sided_95_low"],
                "display_two_sided_95_high": ev_vs_full["display_two_sided_95_high"],
            },
        }

        # Check if this block has structural-NaN diagnostic columns (`60% <= valid < 100%`)
        mat_b, cnames_b = blocks_raw[bname]
        usable_cols = [
            j
            for j, cn in enumerate(cnames_b)
            if (cn not in OBS_E02_01_PROXY_EXCLUSIONS)
            and (cn not in hold_w)
            and float(np.isfinite(mat_b[:, j]).mean()) >= 0.60
        ]
        n_partial_cols = sum(1 for j in usable_cols if not bool(np.all(np.isfinite(mat_b[:, j]))))
        if n_partial_cols > 0:
            fin_mask = np.all(np.isfinite(mat_b[:, usable_cols]), axis=1)
            fin_pct = round(100.0 * float(fin_mask.mean()), 4)
            if fin_pct < 60.0:
                partial_finite_subsets[bname] = {
                    "complete_case_usable_rows": int(fin_mask.sum()),
                    "complete_case_usable_pct": fin_pct,
                    "status": "HOLD_PARTIAL_FINITE_BLOCK_LT60PCT",
                }
            else:
                sub_fin = sub.loc[fin_mask].reset_index(drop=True)
                X_b_fin = assert_all_finite_no_imputation(mat_b[fin_mask][:, usable_cols], f"block10_fin_{bname}")
                names_b_fin = assert_candidate_names_free_of_v1_proxies([cnames_b[j] for j in usable_cols])
                f_fin, w_fin, s30_fin, c30_fin = _compute_purged_outer_and_inner_folds(sub_fin)
                ds_fin = PreparedPipelineDatasetRev2(
                    dataset_id=f"BLOCK10_FINITE_SUBSET_{bname}",
                    tf_vocab=("30m",),
                    has_strategy_controls=True,
                    event_ids=np.asarray(sub_fin["event_uid"].tolist(), dtype=str),
                    years=sub_fin["fold_year"].to_numpy(dtype=np.int64),
                    symbols=np.asarray(sub_fin["symbol"].tolist(), dtype=str),
                    tfs=np.asarray(sub_fin["timeframe"].tolist(), dtype=str),
                    wave_ids=np.asarray(sub_fin["natural_wave_id"].tolist(), dtype=str),
                    sym30d_clusters=s30_fin,
                    cal30d_clusters=c30_fin,
                    weights=w_fin,
                    b=sub_fin["b_log_atr60_close"].to_numpy(dtype=np.float64),
                    q=sub_fin["q_log_atr14_atr60"].to_numpy(dtype=np.float64),
                    native_sl=ds_base.native_sl[fin_mask],
                    use_floor=ds_base.use_floor[fin_mask],
                    friction_ratio=sub_fin["cost_2t_over_atr60"].to_numpy(dtype=np.float64),
                    X_cand=X_b_fin,
                    cand_names=names_b_fin,
                    outer_folds=f_fin,
                    signal_close_ts=sub_fin["signal_close_ts"].to_numpy(dtype=np.int64),
                    win_start_ts=sub_fin["win_start_ts"].to_numpy(dtype=np.int64),
                    effective_end_ts=ds_base.effective_end_ts[fin_mask],
                    segment_keys=ds_base.segment_keys[fin_mask],
                    bar_idx_strict=ds_base.bar_idx_strict[fin_mask],
                )
                y60_fin = y60[fin_mask]
                fit_fin = _fit_freeze_full_e02_arms_for_target(ds_fin, y60_fin, include_p1_05_arms=False)
                vi_f = fit_fin["val_indices"]
                ev_fin = _evaluate_paired_detailed(
                    years_arr=ds_fin.years[vi_f],
                    symbols_arr=ds_fin.symbols[vi_f],
                    tfs_arr=ds_fin.tfs[vi_f],
                    wave_ids_arr=ds_fin.wave_ids[vi_f],
                    event_ids_arr=ds_fin.event_ids[vi_f],
                    sig_ts_arr=ds_fin.signal_close_ts[vi_f],
                    y_arr=y60_fin[vi_f],
                    scores_cand=fit_fin["scores"]["V1_plus_Sparse_Top5"],
                    scores_base=fit_fin["scores"]["V1"],
                    weights_arr=ds_fin.weights[vi_f],
                    sym30d_arr=ds_fin.sym30d_clusters[vi_f],
                    cal30d_arr=ds_fin.cal30d_clusters[vi_f],
                    family_m=HOLM_BLOCK10_M,
                )
                partial_finite_subsets[bname] = {
                    "status": "OK_FINITE_SUBSET_NO_IMPUTATION",
                    "n_usable_cols_incl_partial": len(usable_cols),
                    "n_structural_nan_cols_included": n_partial_cols,
                    "complete_case_usable_rows": int(fin_mask.sum()),
                    "complete_case_usable_pct": fin_pct,
                    "outer_eval_rows_on_finite_subset": int(len(vi_f)),
                    "zero_imputation_verified": True,
                    "eval_vs_v1_on_finite_subset": ev_fin,
                }

    holm_m10 = holm_bonferroni_adjust(p_raw_map, alpha=0.05, expected_m=HOLM_BLOCK10_M)
    for bname in PURE_MORPH_BLOCK_NAMES_PURE:
        single_blocks[bname]["holm_m10"] = holm_m10[bname]

    return {
        "schema_version": "E02_STEP3_BLOCK10_DIAGNOSTICS_V1",
        "role_disclaimer": "DIAGNOSTIC_ONLY_NEVER_OVERRIDES_OR_RESCUES_PRIMARY_M1",
        "family_m": HOLM_BLOCK10_M,
        "zero_imputation_enforced": True,
        "holm_bonferroni_m10_summary": holm_m10,
        "single_block_augmentation_primary_finite": single_blocks,
        "leave_one_block_out_ablation": leave_one_out,
        "structural_nan_non_imputed_finite_subset_diagnostics": partial_finite_subsets,
    }


def _run_legacy_score_bridge_for_view(
    *,
    view_key: str,
    cohort: str,
    tfs_keep: Tuple[str, ...],
    view_bundle: Dict[str, Any],
    df_oof_pre2024: pd.DataFrame,
    val_indices: np.ndarray,
) -> Dict[str, Any]:
    """Evaluate frozen `< 2024` `WO-R2-PARSIMONY-01` scores on identical common outer eval rows for `Y14` vs `Y60`."""
    ds: PreparedPipelineDatasetRev2 = view_bundle["ds"]
    y14_va = view_bundle["y14"][val_indices]
    y60_va = view_bundle["y60"][val_indices]
    yrs_va = ds.years[val_indices]
    w_va = ds.weights[val_indices]
    eids_va = ds.event_ids[val_indices]
    ehashes_va = np.asarray([hash16_str(e) for e in eids_va.tolist()], dtype=str)

    oof_sub = df_oof_pre2024[
        (df_oof_pre2024["cohort"] == cohort) & (df_oof_pre2024["timeframe"].isin(tfs_keep))
    ].copy()
    if len(oof_sub) != len(val_indices):
        raise E02ContractError("LEGACY_BRIDGE_LEN_MISMATCH", f"{view_key}: oof={len(oof_sub)} vs val={len(val_indices)}")

    idx_df = pd.DataFrame(
        {
            "event_uid_hash": ehashes_va,
            "pos_va": np.arange(len(val_indices), dtype=np.int64),
            "y14_obs01b": y14_va,
            "y60_obs01b": y60_va,
            "fold_year": yrs_va,
            "w": w_va,
        }
    )
    jm = idx_df.merge(oof_sub, on="event_uid_hash", how="inner", validate="one_to_one").sort_values("pos_va").reset_index(drop=True)
    if len(jm) != len(val_indices):
        raise E02ContractError("LEGACY_BRIDGE_JOIN_LOSS", f"{view_key}: joined={len(jm)} vs {len(val_indices)}")

    y_prim_oof = jm["y_primary"].to_numpy(dtype=np.float64)
    y14_parity_mismatch = int(np.sum(np.abs(y_prim_oof - y14_va) > 1e-12))

    # 2x2 label migration matrix (raw counts & wave-weighted shares)
    tot_w = float(np.sum(w_va))
    mig: Dict[str, Any] = {}
    for a_v in (0, 1):
        for b_v in (0, 1):
            m_ab = (y14_va == float(a_v)) & (y60_va == float(b_v))
            mig[f"Y14_{a_v}_to_Y60_{b_v}"] = {
                "raw_count": int(m_ab.sum()),
                "raw_share": round(float(m_ab.mean()), 6),
                "wave_weight_sum": round(float(np.sum(w_va[m_ab])), 4),
                "wave_weight_share": round(float(np.sum(w_va[m_ab]) / tot_w), 6),
            }

    br_y14_w = float(np.sum(w_va * y14_va) / tot_w)
    br_y60_w = float(np.sum(w_va * y60_va) / tot_w)
    yearly_br = {}
    for yr in OUTER_EVAL_YEARS:
        my = yrs_va == int(yr)
        wy = float(np.sum(w_va[my]))
        yearly_br[str(yr)] = {
            "n_events": int(my.sum()),
            "y14_wave_weighted_base_rate": round(float(np.sum(w_va[my] * y14_va[my]) / wy), 6),
            "y60_wave_weighted_base_rate": round(float(np.sum(w_va[my] * y60_va[my]) / wy), 6),
        }

    legacy_models: Dict[str, Any] = {}
    for col in LEGACY_BRIDGE_PROB_COLS:
        if col not in jm.columns:
            continue
        p_leg = jm[col].to_numpy(dtype=np.float64)
        a14_yrs, a60_yrs, b14_yrs, b60_yrs = [], [], [], []
        for yr in OUTER_EVAL_YEARS:
            my = yrs_va == int(yr)
            a14_yrs.append(weighted_roc_auc_vec(y14_va[my], p_leg[my], w_va[my]))
            a60_yrs.append(weighted_roc_auc_vec(y60_va[my], p_leg[my], w_va[my]))
            b14_yrs.append(weighted_brier_vec(y14_va[my], p_leg[my], w_va[my]))
            b60_yrs.append(weighted_brier_vec(y60_va[my], p_leg[my], w_va[my]))
        m14 = float(sum(a14_yrs) / len(OUTER_EVAL_YEARS))
        m60 = float(sum(a60_yrs) / len(OUTER_EVAL_YEARS))
        legacy_models[col] = {
            "mean_4yr_auc_on_Y14": round(m14, 6),
            "mean_4yr_auc_on_Y60": round(m60, 6),
            "auc_degradation_Y60_minus_Y14": round(m60 - m14, 6),
            "mean_4yr_brier_on_Y14": round(float(sum(b14_yrs) / len(OUTER_EVAL_YEARS)), 6),
            "mean_4yr_brier_on_Y60": round(float(sum(b60_yrs) / len(OUTER_EVAL_YEARS)), 6),
            "yearly_auc_on_Y14": {str(yr): round(v, 6) for yr, v in zip(OUTER_EVAL_YEARS, a14_yrs)},
            "yearly_auc_on_Y60": {str(yr): round(v, 6) for yr, v in zip(OUTER_EVAL_YEARS, a60_yrs)},
        }

    return {
        "view_key": view_key,
        "n_common_outer_eval_rows": int(len(val_indices)),
        "exact_1to1_oof_match": True,
        "y14_obs01b_vs_legacy_y_primary_mismatches": y14_parity_mismatch,
        "y14_wave_weighted_base_rate": round(br_y14_w, 6),
        "y60_wave_weighted_base_rate": round(br_y60_w, 6),
        "y14_unweighted_base_rate": round(float(np.mean(y14_va)), 6),
        "y60_unweighted_base_rate": round(float(np.mean(y60_va)), 6),
        "yearly_base_rates": yearly_br,
        "label_migration_2x2": mig,
        "frozen_legacy_scores_evaluation": legacy_models,
    }


def _evaluate_p1_05_from_frozen_fit(
    *,
    ds: PreparedPipelineDatasetRev2,
    fit_pack: Dict[str, Any],
    y_eval: np.ndarray,
    target_tag: str,
) -> Dict[str, Any]:
    """Evaluate `P1-05` fixed volatility attribution gate from frozen outer-fold forecasts (`20,000` draws)."""
    vi = fit_pack["val_indices"]
    sc = fit_pack["scores"]
    q_st_all = fit_pack["q_quintile_strata"]
    yv = y_eval[vi]
    wv = ds.weights[vi]
    yrv = ds.years[vi]
    symv = ds.symbols[vi]
    tfv = ds.tfs[vi]
    widv = ds.wave_ids[vi]
    eidv = ds.event_ids[vi]
    tsv = ds.signal_close_ts[vi]
    s30v = ds.sym30d_clusters[vi]
    c30v = ds.cal30d_clusters[vi]

    def _pg(c_name: str, b_name: str) -> Dict[str, Any]:
        return _evaluate_paired_detailed(
            years_arr=yrv,
            symbols_arr=symv,
            tfs_arr=tfv,
            wave_ids_arr=widv,
            event_ids_arr=eidv,
            sig_ts_arr=tsv,
            y_arr=yv,
            scores_cand=sc[c_name],
            scores_base=sc[b_name],
            weights_arr=wv,
            sym30d_arr=s30v,
            cal30d_arr=c30v,
            family_m=1,
        )

    g_v1_shape = _pg("V1_plus_Sparse_Top5", "V1")
    g_sp_shape = _pg("V1_SPLINE_plus_Sparse_Top5", "V1_SPLINE")
    g_tr_shape = _pg("V_vol_tree_plus_Sparse_Top5", "V_vol_tree")
    g_v1_proxy = _pg("V1_PLUS_PROXY", "V1")
    g_sp_proxy = _pg("V1_SPLINE_PLUS_PROXY", "V1_SPLINE")
    g_tr_proxy = _pg("V_vol_tree_plus_proxy", "V_vol_tree")

    # Within `(year x TF x training q quintile)` pair-weight-summed ΔAUC
    pair_w_tot = 0.0
    pair_d_sum = 0.0
    strata_rows: List[Dict[str, Any]] = []
    for st in sorted(set(q_st_all.tolist())):
        ms = q_st_all == st
        wp_s = float(np.sum(wv[ms] * yv[ms]))
        wn_s = float(np.sum(wv[ms] * (1.0 - yv[ms])))
        if wp_s > 0.0 and wn_s > 0.0:
            pw = wp_s * wn_s
            ac = weighted_roc_auc_vec(yv[ms], sc["V1_plus_Sparse_Top5"][ms], wv[ms])
            ab = weighted_roc_auc_vec(yv[ms], sc["V1"][ms], wv[ms])
            d_s = float(ac - ab)
            pair_w_tot += pw
            pair_d_sum += pw * d_s
            strata_rows.append(
                {
                    "stratum": st,
                    "n_events": int(ms.sum()),
                    "pair_weight": round(pw, 4),
                    "delta_auc": round(d_s, 6),
                    "comparable": True,
                }
            )
        else:
            strata_rows.append({"stratum": st, "n_events": int(ms.sum()), "pair_weight": 0.0, "delta_auc": None, "comparable": False})

    within_tf_q5_dauc = (pair_d_sum / pair_w_tot) if pair_w_tot > 0.0 else math.nan

    d_v1 = float(g_v1_shape["mean_4yr_delta_auc"])
    d_sp = float(g_sp_shape["mean_4yr_delta_auc"])
    d_tr = float(g_tr_shape["mean_4yr_delta_auc"])
    ret_sp = (d_sp / d_v1) if d_v1 > 1e-12 else 0.0
    ret_tr = (d_tr / d_v1) if d_v1 > 1e-12 else 0.0

    v1_underfit = float(g_v1_proxy["mean_4yr_delta_auc"]) >= P1_05_PROXY_THRESHOLD
    strong_proxy_hold = bool(
        float(g_sp_proxy["mean_4yr_delta_auc"]) >= P1_05_PROXY_THRESHOLD
        or float(g_tr_proxy["mean_4yr_delta_auc"]) >= P1_05_PROXY_THRESHOLD
    )
    sp_ok = bool(ret_sp >= P1_05_RETENTION_MIN and float(g_sp_shape["decision_one_sided_95_bonf_low"]) > 0.0)
    tr_ok = bool(ret_tr >= P1_05_RETENTION_MIN and float(g_tr_shape["decision_one_sided_95_bonf_low"]) > 0.0)
    q5_pos = bool(math.isfinite(within_tf_q5_dauc) and within_tf_q5_dauc > 0.0)

    if strong_proxy_hold:
        p1_05_verdict = "HOLD_STRONG_CONTROL_PROXY_GE_0P005"
    elif not g_v1_shape["full_g1_promoted"]:
        p1_05_verdict = (
            "HOLD_V1_UNDERFIT_PROXY_GE_0P005_AND_BELOW_G1" if v1_underfit else "PRIMARY_V1_BELOW_G1_NO_PROMOTION"
        )
    elif not (sp_ok and tr_ok and q5_pos):
        p1_05_verdict = "HOLD_VOL_UNDERFIT_OR_INSUFFICIENT_STRONG_CONTROL_RETENTION"
    else:
        p1_05_verdict = "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"

    return {
        "target_tag": target_tag,
        "shallow_tree_fixed_config": {
            "max_depth": 3,
            "max_iter": 100,
            "min_samples_leaf": 50,
            "learning_rate": 0.05,
            "l2_regularization": 10.0,
            "seed": 17,
            "early_stopping": False,
        },
        "v1_shape_vs_v1": g_v1_shape,
        "v1_spline_shape_vs_v1_spline": g_sp_shape,
        "v_vol_tree_shape_vs_v_vol_tree": g_tr_shape,
        "proxy_vs_v1": g_v1_proxy,
        "proxy_vs_v1_spline": g_sp_proxy,
        "proxy_vs_v_vol_tree": g_tr_proxy,
        "v1_spline_retention_ratio": round(ret_sp, 6),
        "v1_spline_retains_60pct_and_lb_pos": sp_ok,
        "v_vol_tree_retention_ratio": round(ret_tr, 6),
        "v_vol_tree_retains_60pct_and_lb_pos": tr_ok,
        "v1_underfit_flag_ge_0p005": v1_underfit,
        "strong_control_proxy_hold_flag_ge_0p005": strong_proxy_hold,
        "within_tf_q5_pair_weighted_delta_auc": round(within_tf_q5_dauc, 6) if math.isfinite(within_tf_q5_dauc) else None,
        "within_tf_q5_comparable_strata": sum(1 for r in strata_rows if r["comparable"]),
        "within_tf_q5_total_strata": len(strata_rows),
        "within_tf_q5_positive": q5_pos,
        "within_tf_q5_strata_breakdown": strata_rows,
        "p1_05_attribution_verdict": p1_05_verdict,
    }


def _evaluate_2x2_grid_for_view(
    *,
    view_bundle: Dict[str, Any],
    fit_y14: Dict[str, Any],
    fit_y60: Dict[str, Any],
    include_sensitivities_on_primary: bool = True,
) -> Dict[str, Any]:
    """Evaluate all 4 cells `(Train {Y14, Y60} x Eval {Y14, Y60})` on identical frozen forecasts & common rows."""
    ds: PreparedPipelineDatasetRev2 = view_bundle["ds"]
    vi = fit_y60["val_indices"]
    if not np.array_equal(fit_y14["val_indices"], vi):
        raise E02ContractError("GRID_2X2_VAL_INDEX_MISMATCH", ds.dataset_id)

    yrv = ds.years[vi]
    symv = ds.symbols[vi]
    tfv = ds.tfs[vi]
    widv = ds.wave_ids[vi]
    eidv = ds.event_ids[vi]
    tsv = ds.signal_close_ts[vi]
    wv = ds.weights[vi]
    s30v = ds.sym30d_clusters[vi]
    c30v = ds.cal30d_clusters[vi]

    targets = {"Y14": view_bundle["y14"][vi], "Y60": view_bundle["y60"][vi]}
    fits = {"Y14": fit_y14, "Y60": fit_y60}

    cells: Dict[str, Any] = {}
    for tr_t in ("Y14", "Y60"):
        sc_tr = fits[tr_t]["scores"]
        for ev_t in ("Y14", "Y60"):
            ckey = f"Train_{tr_t}__Eval_{ev_t}"
            is_prim = include_sensitivities_on_primary and tr_t == "Y60" and ev_t == "Y60"
            ye = targets[ev_t]
            v1_vs_v0 = _evaluate_paired_detailed(
                years_arr=yrv, symbols_arr=symv, tfs_arr=tfv, wave_ids_arr=widv, event_ids_arr=eidv, sig_ts_arr=tsv,
                y_arr=ye, scores_cand=sc_tr["V1"], scores_base=sc_tr["V0"], weights_arr=wv, sym30d_arr=s30v, cal30d_arr=c30v,
            )
            v0s_vs_v0 = _evaluate_paired_detailed(
                years_arr=yrv, symbols_arr=symv, tfs_arr=tfv, wave_ids_arr=widv, event_ids_arr=eidv, sig_ts_arr=tsv,
                y_arr=ye, scores_cand=sc_tr["V0_plus_Sparse_Top5"], scores_base=sc_tr["V0"], weights_arr=wv, sym30d_arr=s30v, cal30d_arr=c30v,
            )
            v1s_vs_v1 = _evaluate_paired_detailed(
                years_arr=yrv, symbols_arr=symv, tfs_arr=tfv, wave_ids_arr=widv, event_ids_arr=eidv, sig_ts_arr=tsv,
                y_arr=ye, scores_cand=sc_tr["V1_plus_Sparse_Top5"], scores_base=sc_tr["V1"], weights_arr=wv, sym30d_arr=s30v, cal30d_arr=c30v,
                include_sensitivities_and_g2=is_prim,
            )
            cells[ckey] = {
                "train_target": tr_t,
                "eval_target": ev_t,
                "is_sole_primary_m1_hypothesis": bool(tr_t == "Y60" and ev_t == "Y60"),
                "v1_vs_v0": v1_vs_v0,
                "v0_plus_sparse_top5_vs_v0": v0s_vs_v0,
                "v1_plus_sparse_top5_vs_v1": v1s_vs_v1,
            }

    # Summarize Top-5 feature frequency across the 4 outer folds
    def _top5_freq(folds_list: Sequence[Mapping[str, Any]]) -> Dict[str, int]:
        cnt: Counter[str] = Counter()
        for f in folds_list:
            for col in f["v1_selected_top5"]:
                cnt[str(col)] += 1
        return dict(sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0])))

    return {
        "dataset_id": ds.dataset_id,
        "n_total_common_rows": int(len(ds.years)),
        "n_outer_eval_rows": int(len(vi)),
        "n_outer_eval_unique_waves": int(len(set(widv.tolist()))),
        "outer_eval_waves_per_year_mean": round(float(len(set(widv.tolist()))) / float(len(OUTER_EVAL_YEARS)), 2),
        "cells": cells,
        "train_Y14_fold_models": fit_y14["folds"],
        "train_Y60_fold_models": fit_y60["folds"],
        "train_Y14_top5_selection_freq": _top5_freq(fit_y14["folds"]),
        "train_Y60_top5_selection_freq": _top5_freq(fit_y60["folds"]),
    }


def build_sanitized_step3_review_zip(e02_dir: Path, manifest_files: Sequence[str]) -> Dict[str, Any]:
    zip_path = e02_dir / "E02_STEP3_REVIEW.zip"
    forbidden_exts = {".parquet", ".npz", ".npy", ".pt", ".pth", ".onnx", ".pkl", ".pickle", ".csv", ".feather", ".arrow"}

    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in sorted(manifest_files):
            p = e02_dir / rel
            if p.is_symlink():
                raise E02ContractError("SYMLINK_FORBIDDEN_IN_REVIEW_ZIP", rel)
            if p.suffix.lower() in forbidden_exts or rel.startswith(("d_only_cache/", "d_only_local/", "tmp_")):
                raise E02ContractError("RAW_OR_CACHE_DATA_FORBIDDEN_IN_REVIEW_ZIP", rel)
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 16, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, p.read_bytes())

    return {
        "zip_filename": "E02_STEP3_REVIEW.zip",
        "file_count": len(manifest_files),
        "size_bytes": int(zip_path.stat().st_size),
        "sha256": sha256_file(zip_path),
    }


def run_step3_single_shot_unblind(repo_root: Path, e02_dir: Path) -> Dict[str, Any]:
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[k] = "1"
    os.environ["PYTHONHASHSEED"] = "0"

    t0 = time.perf_counter()
    cpu0 = _total_cpu_sec()
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    ev_dir = e02_dir / "evidence"
    ev_dir.mkdir(parents=True, exist_ok=True)
    access_log_path = e02_dir / "data_access_log_step3.jsonl"
    if access_log_path.exists():
        access_log_path.unlink()

    # 1. Snapshot and verify all `87` sealed protected files BEFORE Step 3 starts (`S3-G2`)
    prot_before = _snapshot_all_87_protected_files_before_step3(repo_root, e02_dir)
    (e02_dir / "PROTECTED_BEFORE_STEP3.json").write_text(
        json.dumps(prot_before, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Verify Step 2 calibration status == CALIBRATION_PASS
    cal_step2 = json.loads((e02_dir / "calibration_n3_v3_n2000.json").read_text(encoding="utf-8"))
    cal_status_s2 = str(cal_step2["overall_calibration_summary"]["calibration_status"])
    if cal_status_s2 != "CALIBRATION_PASS(E02_A2_30M_PIPELINE_WITH_S2_G1_294W_1DELTA_HOLD_RULE)":
        raise E02ContractError("STEP2_CALIBRATION_NOT_PASSED", cal_status_s2)

    fpg_doc = json.loads((e02_dir / "feature_parent_graph.json").read_text(encoding="utf-8"))
    fpp_doc = json.loads((e02_dir / "fold_purge_proof.json").read_text(encoding="utf-8"))
    proto_s2 = json.loads((e02_dir / "PROTOCOL_STEP2.json").read_text(encoding="utf-8"))

    # Verify local blind join table SHA-256 (ZERO reopen of tq-pro-archive or local_cache!)
    join_pq = e02_dir / "d_only_local" / "d_only_a2_a1_atr60_blind_prefix_join.parquet"
    a2_blind_npz = e02_dir / "d_only_local" / "a2_30m_blind_x_bundle.npz"
    if sha256_file(join_pq) != SEALED_LOCAL_JOIN_SHA256:
        raise E02ContractError("LOCAL_JOIN_SHA_MISMATCH", str(join_pq))
    if sha256_file(a2_blind_npz) != SEALED_LOCAL_A2_BLIND_NPZ_SHA256:
        raise E02ContractError("LOCAL_A2_BLIND_NPZ_SHA_MISMATCH", str(a2_blind_npz))

    df_join_all = pd.read_parquet(join_pq)
    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_3",
            "module": "load_sealed_local_atr60_join",
            "source_path": "work/e02_atr60_denom_v1/d_only_local/d_only_a2_a1_atr60_blind_prefix_join.parquet",
            "operation_mode": "STEP3_READONLY_SEALED_PRE2024_PREFIX_JOIN_ZERO_TQ_REOPEN",
            "sha256_verified": SEALED_LOCAL_JOIN_SHA256,
            "rows_materialized": int(len(df_join_all)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(df_join_all["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # 2. Load legacy OOF predictions with strict PyArrow predicate pushdown `< 2024` (`HAZ-E02-02` + `S3-G2`)
    oof_rel = "runs/wo_r2_parsimony_20261215/recompute_evidence_r2p/r2p_oof_predictions.parquet"
    oof_path = repo_root / oof_rel
    oof_filters = [("fold", "<", 2024), ("is_2024_already_viewed", "==", False)]
    assert_oof_pushdown_filters_strict(oof_filters, context="step3_legacy_oof_bridge")
    oof_cols = ["cohort", "fold", "is_2024_already_viewed", "event_uid_hash", "timeframe", "y_primary", *LEGACY_BRIDGE_PROB_COLS]
    pf_oof = pq.ParquetFile(oof_path)
    footer_oof_rows = int(pf_oof.metadata.num_rows)
    df_oof = pq.read_table(oof_path, columns=oof_cols, filters=oof_filters).to_pandas()
    if bool(df_oof["is_2024_already_viewed"].any()) or int(df_oof["fold"].max()) >= 2024:
        raise ForbiddenCutoffError("STEP3_OOF_2024_LEAK", "Materialized >= 2024 fold rows from r2p_oof_predictions.parquet!")

    _append_access_log(
        access_log_path,
        {
            "step": "E02_STEP_3",
            "module": "load_legacy_oof_bridge",
            "source_path": oof_rel,
            "operation_mode": "STEP3_PYARROW_PREDICATE_PUSHDOWN_PRE2024_LEGACY_SCORE_BRIDGE",
            "pushdown_predicate": str(oof_filters),
            "columns_projected": oof_cols,
            "footer_total_rows_incl_2024": footer_oof_rows,
            "rows_materialized": int(len(df_oof)),
            "post_2023_rows_materialized": 0,
            "max_fold_year": int(df_oof["fold"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    # 3. Build all 3 views (`A2_30M_PRIMARY`, `A2_60M_HOLD_DIAGNOSTIC`, `A1_SHORT_TF_10M_15M`) + bidirectional OBS-01b
    print("[E02 Step 3] Loading D-only views & running bidirectional OBS-01b (`/14` & `/60`) arbitration...", flush=True)
    a2_30 = _build_view_dataset_and_obs01b_labels(
        view_key="A2_30M_PRIMARY",
        cohort="Cohort_W2_A2_SB1_MainTF",
        short_tag="A2",
        tfs_keep=("30m",),
        repo_root=repo_root,
        df_join_all=df_join_all,
        fpg_doc=fpg_doc,
        access_log_path=access_log_path,
    )
    # Bit-exact parity check against Step 2 calibrated `a2_30m_blind_x_bundle.npz`!
    ds_s2_ref = load_real_a2_30m_blind_bundle_rev2(a2_blind_npz, join_pq)
    if (
        not np.array_equal(a2_30["ds"].event_ids, ds_s2_ref.event_ids)
        or not np.array_equal(a2_30["ds"].X_cand, ds_s2_ref.X_cand)
        or not np.array_equal(a2_30["ds"].weights, ds_s2_ref.weights)
        or a2_30["ds"].cand_names != ds_s2_ref.cand_names
    ):
        raise E02ContractError("STEP3_A2_30M_PARITY_DRIFT_VS_STEP2", "Reconstructed A2 30m differs from Step 2 bundle!")
    del ds_s2_ref

    a2_60 = _build_view_dataset_and_obs01b_labels(
        view_key="A2_60M_HOLD_DIAGNOSTIC",
        cohort="Cohort_W2_A2_SB1_MainTF",
        short_tag="A2",
        tfs_keep=("60m",),
        repo_root=repo_root,
        df_join_all=df_join_all,
        fpg_doc=fpg_doc,
        access_log_path=access_log_path,
    )
    a1_short = _build_view_dataset_and_obs01b_labels(
        view_key="A1_SHORT_TF_10M_15M",
        cohort="Cohort_W2_A1_SB1_ShortTF",
        short_tag="A1",
        tfs_keep=("10m", "15m"),
        repo_root=repo_root,
        df_join_all=df_join_all,
        fpg_doc=fpg_doc,
        access_log_path=access_log_path,
    )

    # 4. Fit & FREEZE all outer-fold forecasts BEFORE scoring (`BLUEPRINT_RC2.md` §3.2 & §12.2 #5)
    print("[E02 Step 3] Fitting & freezing outer-fold forecasts for A2 30m (Y14 & Y60)...", flush=True)
    a2_30_fit_y14 = _fit_freeze_full_e02_arms_for_target(a2_30["ds"], a2_30["y14"], include_p1_05_arms=True)
    a2_30_fit_y60 = _fit_freeze_full_e02_arms_for_target(a2_30["ds"], a2_30["y60"], include_p1_05_arms=True)

    print("[E02 Step 3] Fitting & freezing outer-fold forecasts for A2 60m HOLD diagnostic...", flush=True)
    a2_60_fit_y14 = _fit_freeze_full_e02_arms_for_target(a2_60["ds"], a2_60["y14"], include_p1_05_arms=False)
    a2_60_fit_y60 = _fit_freeze_full_e02_arms_for_target(a2_60["ds"], a2_60["y60"], include_p1_05_arms=False)

    print("[E02 Step 3] Fitting & freezing outer-fold forecasts for A1 10m/15m attachment...", flush=True)
    a1_fit_y14 = _fit_freeze_full_e02_arms_for_target(a1_short["ds"], a1_short["y14"], include_p1_05_arms=False)
    a1_fit_y60 = _fit_freeze_full_e02_arms_for_target(a1_short["ds"], a1_short["y60"], include_p1_05_arms=True)

    frozen_manifest = {
        "schema_version": "E02_STEP3_FROZEN_FORECASTS_MANIFEST_V1",
        "forecasts_frozen_before_outer_scoring": True,
        "zero_post_unblind_tuning": True,
        "A2_30M_PRIMARY": {
            "n_outer_eval_rows": int(len(a2_30_fit_y60["val_indices"])),
            "train_Y14_arm_sha256": a2_30_fit_y14["frozen_forecast_sha256"],
            "train_Y60_arm_sha256": a2_30_fit_y60["frozen_forecast_sha256"],
        },
        "A2_60M_HOLD_DIAGNOSTIC": {
            "n_outer_eval_rows": int(len(a2_60_fit_y60["val_indices"])),
            "train_Y14_arm_sha256": a2_60_fit_y14["frozen_forecast_sha256"],
            "train_Y60_arm_sha256": a2_60_fit_y60["frozen_forecast_sha256"],
        },
        "A1_SHORT_TF_10M_15M": {
            "n_outer_eval_rows": int(len(a1_fit_y60["val_indices"])),
            "train_Y14_arm_sha256": a1_fit_y14["frozen_forecast_sha256"],
            "train_Y60_arm_sha256": a1_fit_y60["frozen_forecast_sha256"],
        },
    }
    frozen_manifest["manifest_hash"] = canonical_hash(frozen_manifest)
    (ev_dir / "frozen_forecasts_manifest_step3.json").write_text(
        json.dumps(frozen_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 5. Evaluate Legacy Score Bridge across all 3 views
    print("[E02 Step 3] Evaluating Legacy Score Bridge (`Y14` vs `Y60` migration & AUC decay)...", flush=True)
    legacy_bridge = {
        "schema_version": "E02_STEP3_LEGACY_SCORE_BRIDGE_V1",
        "source_oof_rel_path": oof_rel,
        "pushdown_predicate": str(oof_filters),
        "footer_total_rows_incl_2024": footer_oof_rows,
        "pre2024_rows_materialized": int(len(df_oof)),
        "post_2023_rows_materialized": 0,
        "views": {
            "A2_30M_PRIMARY": _run_legacy_score_bridge_for_view(
                view_key="A2_30M_PRIMARY",
                cohort="Cohort_W2_A2_SB1_MainTF",
                tfs_keep=("30m",),
                view_bundle=a2_30,
                df_oof_pre2024=df_oof,
                val_indices=a2_30_fit_y60["val_indices"],
            ),
            "A2_60M_HOLD_DIAGNOSTIC": _run_legacy_score_bridge_for_view(
                view_key="A2_60M_HOLD_DIAGNOSTIC",
                cohort="Cohort_W2_A2_SB1_MainTF",
                tfs_keep=("60m",),
                view_bundle=a2_60,
                df_oof_pre2024=df_oof,
                val_indices=a2_60_fit_y60["val_indices"],
            ),
            "A1_SHORT_TF_10M_15M": _run_legacy_score_bridge_for_view(
                view_key="A1_SHORT_TF_10M_15M",
                cohort="Cohort_W2_A1_SB1_ShortTF",
                tfs_keep=("10m", "15m"),
                view_bundle=a1_short,
                df_oof_pre2024=df_oof,
                val_indices=a1_fit_y60["val_indices"],
            ),
        },
    }
    legacy_bridge["bridge_hash"] = canonical_hash(legacy_bridge)
    (e02_dir / "legacy_score_bridge.json").write_text(
        json.dumps(legacy_bridge, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 6. Evaluate A2 30m Primary `2x2` Cross-Evaluation Matrix
    print("[E02 Step 3] Evaluating A2 30m Primary 2x2 Matrix (20,000 dual-cluster draws)...", flush=True)
    grid_2x2 = {
        "schema_version": "E02_STEP3_GRID_2X2_A2_30M_V1",
        "boot_draws": STEP3_BOOTSTRAP_DRAWS,
        "boot_seed": STEP3_BOOT_SEED,
        "obs01b_bidirectional_audit": a2_30["obs01b_audit"],
        **_evaluate_2x2_grid_for_view(
            view_bundle=a2_30,
            fit_y14=a2_30_fit_y14,
            fit_y60=a2_30_fit_y60,
            include_sensitivities_on_primary=True,
        ),
    }
    grid_2x2["grid_hash"] = canonical_hash(grid_2x2)
    (e02_dir / "grid_2x2_results.json").write_text(
        json.dumps(grid_2x2, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 7. Evaluate P1-05 Fixed Volatility Attribution Gate on A2 30m (`Y60` Primary + `Y14` Diagnostic)
    print("[E02 Step 3] Evaluating P1-05 Fixed Volatility Attribution Gate on A2 30m...", flush=True)
    p1_05_y60 = _evaluate_p1_05_from_frozen_fit(
        ds=a2_30["ds"], fit_pack=a2_30_fit_y60, y_eval=a2_30["y60"], target_tag="A2_30M_TRAIN_Y60_EVAL_Y60_PRIMARY"
    )
    p1_05_y14 = _evaluate_p1_05_from_frozen_fit(
        ds=a2_30["ds"], fit_pack=a2_30_fit_y14, y_eval=a2_30["y14"], target_tag="A2_30M_TRAIN_Y14_EVAL_Y14_DIAGNOSTIC"
    )
    p1_05_doc = {
        "schema_version": "E02_STEP3_P1_05_ATTRIBUTION_V1",
        "boot_draws": STEP3_BOOTSTRAP_DRAWS,
        "boot_seed": STEP3_BOOT_SEED,
        "primary_train_Y60_eval_Y60": p1_05_y60,
        "diagnostic_train_Y14_eval_Y14": p1_05_y14,
    }
    p1_05_doc["p1_05_hash"] = canonical_hash(p1_05_doc)
    (e02_dir / "p1_05_attribution.json").write_text(
        json.dumps(p1_05_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 8. Evaluate Right-Tail Top 10% Wave Protection on A2 30m (`Y60` Primary)
    print("[E02 Step 3] Evaluating Right-Tail Top 10% Wave Protection on A2 30m...", flush=True)
    rt_a2_30 = {
        "schema_version": "E02_STEP3_RIGHT_TAIL_AUDIT_V1",
        "view_key": "A2_30M_PRIMARY",
        "target": "Train_Y60__Eval_Y60",
        "boot_draws": STEP3_BOOTSTRAP_DRAWS,
        "boot_seed": STEP3_BOOT_SEED,
        **_evaluate_right_tail_top10_protection(
            ds=a2_30["ds"],
            val_indices=a2_30_fit_y60["val_indices"],
            net_adv_atr60_all=a2_30["ratio60_f64"],
            scores_cand=a2_30_fit_y60["scores"]["V1_plus_Sparse_Top5"],
            scores_base=a2_30_fit_y60["scores"]["V1"],
            q70_cand_by_fold=a2_30_fit_y60["train_threshold_q70_by_fold"]["V1_plus_Sparse_Top5"],
            q70_base_by_fold=a2_30_fit_y60["train_threshold_q70_by_fold"]["V1"],
        ),
    }
    rt_a2_30["right_tail_hash"] = canonical_hash(rt_a2_30)
    (e02_dir / "right_tail_audit.json").write_text(
        json.dumps(rt_a2_30, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 9. Evaluate 10-Block Diagnostics on A2 30m (`m=10` Holm-Bonferroni + non-imputed finite subsets)
    print("[E02 Step 3] Running 10-Block Morphology Diagnostics (m=10 Holm + zero-imputation subsets)...", flush=True)
    block10_doc = _run_10block_diagnostics_a2_30m(
        a2_view=a2_30,
        primary_v1_scores=a2_30_fit_y60["scores"]["V1"],
        primary_cand_scores=a2_30_fit_y60["scores"]["V1_plus_Sparse_Top5"],
        primary_val_indices=a2_30_fit_y60["val_indices"],
    )
    block10_doc["block10_hash"] = canonical_hash(block10_doc)
    (e02_dir / "block10_diagnostics.json").write_text(
        json.dumps(block10_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 10. Evaluate A2 60m Isolated `HOLD_PARTIAL_CACHE_24P59PCT` Diagnostic Appendix
    print("[E02 Step 3] Evaluating A2 60m isolated HOLD_PARTIAL_CACHE_24P59PCT diagnostic...", flush=True)
    a2_60_doc = {
        "schema_version": "E02_STEP3_A2_60M_HOLD_DIAGNOSTIC_V1",
        "disposition": "HOLD_PARTIAL_CACHE_24P59PCT",
        "cache_coverage_pct": 24.5891,
        "mixed_into_primary_vote": False,
        "a2_240m_disposition": "HOLD_ZERO_W128_CACHE_0P00PCT",
        "obs01b_bidirectional_audit": a2_60["obs01b_audit"],
        "legacy_score_bridge": legacy_bridge["views"]["A2_60M_HOLD_DIAGNOSTIC"],
        "grid_2x2": _evaluate_2x2_grid_for_view(
            view_bundle=a2_60,
            fit_y14=a2_60_fit_y14,
            fit_y60=a2_60_fit_y60,
            include_sensitivities_on_primary=False,
        ),
    }
    a2_60_doc["a2_60m_hash"] = canonical_hash(a2_60_doc)
    (e02_dir / "a2_60m_hold_diagnostic.json").write_text(
        json.dumps(a2_60_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 11. Evaluate A1 10m/15m Independent Short-TF Attachment (`OBS-E02-02` TF interactions retained!)
    print("[E02 Step 3] Evaluating A1 10m/15m independent short-TF attachment...", flush=True)
    a1_grid = _evaluate_2x2_grid_for_view(
        view_bundle=a1_short,
        fit_y14=a1_fit_y14,
        fit_y60=a1_fit_y60,
        include_sensitivities_on_primary=True,
    )
    a1_p1_05 = _evaluate_p1_05_from_frozen_fit(
        ds=a1_short["ds"], fit_pack=a1_fit_y60, y_eval=a1_short["y60"], target_tag="A1_10M_15M_TRAIN_Y60_EVAL_Y60_ATTACHMENT"
    )
    a1_rt = _evaluate_right_tail_top10_protection(
        ds=a1_short["ds"],
        val_indices=a1_fit_y60["val_indices"],
        net_adv_atr60_all=a1_short["ratio60_f64"],
        scores_cand=a1_fit_y60["scores"]["V1_plus_Sparse_Top5"],
        scores_base=a1_fit_y60["scores"]["V1"],
        q70_cand_by_fold=a1_fit_y60["train_threshold_q70_by_fold"]["V1_plus_Sparse_Top5"],
        q70_base_by_fold=a1_fit_y60["train_threshold_q70_by_fold"]["V1"],
    )
    # Per-TF split (`10m` vs `15m`) on A1 outer eval `Train Y60 -> Eval Y60`
    a1_vi = a1_fit_y60["val_indices"]
    a1_per_tf: Dict[str, Any] = {}
    for tf_k in ("10m", "15m"):
        mt = a1_short["ds"].tfs[a1_vi] == tf_k
        a1_per_tf[tf_k] = _evaluate_paired_detailed(
            years_arr=a1_short["ds"].years[a1_vi][mt],
            symbols_arr=a1_short["ds"].symbols[a1_vi][mt],
            tfs_arr=a1_short["ds"].tfs[a1_vi][mt],
            wave_ids_arr=a1_short["ds"].wave_ids[a1_vi][mt],
            event_ids_arr=a1_short["ds"].event_ids[a1_vi][mt],
            sig_ts_arr=a1_short["ds"].signal_close_ts[a1_vi][mt],
            y_arr=a1_short["y60"][a1_vi][mt],
            scores_cand=a1_fit_y60["scores"]["V1_plus_Sparse_Top5"][mt],
            scores_base=a1_fit_y60["scores"]["V1"][mt],
            weights_arr=a1_short["ds"].weights[a1_vi][mt],
            sym30d_arr=a1_short["ds"].sym30d_clusters[a1_vi][mt],
            cal30d_arr=a1_short["ds"].cal30d_clusters[a1_vi][mt],
        )

    a1_doc = {
        "schema_version": "E02_STEP3_A1_SHORT_TF_ATTACHMENT_V1",
        "role_disposition": "INDEPENDENT_SHORT_TF_ATTACHMENT_NEVER_MIXED_WITH_A2",
        "cache_coverage_pct": 92.3646,
        "tf_interactions_retained_per_obs_e02_02": any(
            "tf_is_15m" in f["v1_kept_cols"] for f in a1_fit_y60["folds"]
        ),
        "obs01b_bidirectional_audit": a1_short["obs01b_audit"],
        "legacy_score_bridge": legacy_bridge["views"]["A1_SHORT_TF_10M_15M"],
        "grid_2x2": a1_grid,
        "p1_05_attribution_Y60": a1_p1_05,
        "right_tail_Y60": a1_rt,
        "per_tf_split_Y60_v1_plus_sparse_vs_v1": a1_per_tf,
    }
    a1_doc["a1_hash"] = canonical_hash(a1_doc)
    (e02_dir / "a1_short_tf_attachment.json").write_text(
        json.dumps(a1_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 12. Deterministic Primary Science Verdict (`m=1`, `A2 30m Train Y60 -> Eval Y60`) + Blueprint §10 Matrix
    prim_m1 = grid_2x2["cells"]["Train_Y60__Eval_Y60"]["v1_plus_sparse_top5_vs_v1"]
    verdict_doc = evaluate_e02_step3_science_verdict(
        calibration_passed=True,
        boot_valid_95pct_ok=bool(prim_m1["boot_valid_95pct_ok"]),
        mean_4yr_delta_auc=float(prim_m1["mean_4yr_delta_auc"]),
        decision_one_sided_95_bonf_low=float(prim_m1["decision_one_sided_95_bonf_low"]),
        conservative_p_one_sided=float(prim_m1["conservative_p_one_sided"]),
        conservative_two_sided_95_high=float(prim_m1["display_two_sided_95_high"]),
        conservative_one_sided_95_high=float(prim_m1["conservative_one_sided_95_high"]),
        brier_not_worse=bool(prim_m1["brier_not_worse"]),
        n_positive_years=int(prim_m1["n_positive_years"]),
        within_sym_yr_tf_delta_auc=float(prim_m1["within_symbol_year_tf_delta_auc"]),
        leave_top1_symbol_retention=float(prim_m1["leave_top1_symbol_retention"]),
        p1_05_strong_proxy_hold=bool(p1_05_y60["strong_control_proxy_hold_flag_ge_0p005"]),
        p1_05_v1_underfit_flag=bool(p1_05_y60["v1_underfit_flag_ge_0p005"]),
        p1_05_spline_retains_60pct_and_lb_pos=bool(p1_05_y60["v1_spline_retains_60pct_and_lb_pos"]),
        p1_05_tree_retains_60pct_and_lb_pos=bool(p1_05_y60["v_vol_tree_retains_60pct_and_lb_pos"]),
        p1_05_within_tf_q5_positive=bool(p1_05_y60["within_tf_q5_positive"]),
        right_tail_passed=bool(rt_a2_30["overall_right_tail_passed"]),
        delta_target=G1_DELTA_TARGET_LOCKED,
    )
    downstream_s10 = build_blueprint_s10_downstream_matrix(
        e02_science_verdict=verdict_doc["science_verdict"],
        fill_bridge_g0_status=FILL_BRIDGE_G0_STATUS,
    )

    results_doc = {
        "schema_version": "E02_STEP3_RESULTS_V1",
        "work_order_id": WORK_ORDER_ID,
        "subtitle": WORK_ORDER_SUBTITLE,
        "authorized_stage": AUTHORIZED_STAGE_STEP3,
        "calibration_status_inherited_from_step2": cal_status_s2,
        "primary_m1_hypothesis": "A2_30M_PRIMARY :: Train_Y60 -> Eval_Y60 :: V1_plus_Sparse_Top5 vs V1",
        "primary_m1_metrics": {
            "mean_4yr_auc_v0": grid_2x2["cells"]["Train_Y60__Eval_Y60"]["v1_vs_v0"]["mean_4yr_auc_base"],
            "mean_4yr_auc_v1": prim_m1["mean_4yr_auc_base"],
            "mean_4yr_auc_v1_plus_sparse_top5": prim_m1["mean_4yr_auc_cand"],
            "mean_4yr_delta_auc": prim_m1["mean_4yr_delta_auc"],
            "display_two_sided_95_ci": [prim_m1["display_two_sided_95_low"], prim_m1["display_two_sided_95_high"]],
            "decision_one_sided_95_bonf_low": prim_m1["decision_one_sided_95_bonf_low"],
            "conservative_one_sided_95_high": prim_m1["conservative_one_sided_95_high"],
            "conservative_p_one_sided": prim_m1["conservative_p_one_sided"],
            "mean_4yr_brier_v1": prim_m1["mean_4yr_brier_base"],
            "mean_4yr_brier_v1_plus_sparse_top5": prim_m1["mean_4yr_brier_cand"],
            "brier_skill_vs_v1": prim_m1["brier_skill_vs_base"],
            "n_positive_years": prim_m1["n_positive_years"],
            "within_symbol_year_tf_delta_auc": prim_m1["within_symbol_year_tf_delta_auc"],
            "leave_top1_symbol_retention": prim_m1["leave_top1_symbol_retention"],
        },
        "p1_05_summary": {
            "v1_spline_delta_auc": p1_05_y60["v1_spline_shape_vs_v1_spline"]["mean_4yr_delta_auc"],
            "v1_spline_retention_ratio": p1_05_y60["v1_spline_retention_ratio"],
            "v_vol_tree_delta_auc": p1_05_y60["v_vol_tree_shape_vs_v_vol_tree"]["mean_4yr_delta_auc"],
            "v_vol_tree_retention_ratio": p1_05_y60["v_vol_tree_retention_ratio"],
            "proxy_vs_v1_delta_auc": p1_05_y60["proxy_vs_v1"]["mean_4yr_delta_auc"],
            "proxy_vs_v1_spline_delta_auc": p1_05_y60["proxy_vs_v1_spline"]["mean_4yr_delta_auc"],
            "proxy_vs_v_vol_tree_delta_auc": p1_05_y60["proxy_vs_v_vol_tree"]["mean_4yr_delta_auc"],
            "within_tf_q5_pair_weighted_delta_auc": p1_05_y60["within_tf_q5_pair_weighted_delta_auc"],
            "p1_05_attribution_verdict": p1_05_y60["p1_05_attribution_verdict"],
        },
        "right_tail_summary": {
            "causal_train_q70_recall_diff": rt_a2_30["causal_train_threshold_mode"]["mean_4yr_recall_diff"],
            "causal_train_q70_recall_retention": rt_a2_30["causal_train_threshold_mode"]["recall_retention_ratio"],
            "causal_train_q70_one_sided_lb": rt_a2_30["causal_train_threshold_mode"]["one_sided_95_conservative_recall_diff_lb"],
            "top30_ranking_recall_diff": rt_a2_30["equal_top30pct_ranking_mode"]["mean_4yr_recall_diff"],
            "top30_ranking_recall_retention": rt_a2_30["equal_top30pct_ranking_mode"]["recall_retention_ratio"],
            "top30_ranking_one_sided_lb": rt_a2_30["equal_top30pct_ranking_mode"]["one_sided_95_conservative_recall_diff_lb"],
            "overall_right_tail_passed": rt_a2_30["overall_right_tail_passed"],
        },
        "science_verdict_decision": verdict_doc,
        "downstream_s10_eligibility_matrix": downstream_s10,
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
        "historical_incident_inherited": HISTORICAL_INCIDENT_ID,
    }
    results_doc["results_hash"] = canonical_hash(results_doc)
    (e02_dir / "results_step3.json").write_text(
        json.dumps(results_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 13. Write PROTOCOL_STEP3.json, ATTEMPT_LEDGER_STEP3.jsonl, EXPOSURE_STEP3.json, BUDGET_STEP3.json, PROTECTED_RECONCILE_STEP3.json
    proto_step3 = {
        "schema_version": "E02_PROTOCOL_PATH_1A_STEP3_CLOSURE_V1",
        "work_order_id": WORK_ORDER_ID,
        "subtitle": WORK_ORDER_SUBTITLE,
        "revision_id": STEP3_REVISION_ID,
        "authorized_stage": AUTHORIZED_STAGE_STEP3,
        "parent_step2_commit": PARENT_STEP2_COMMIT,
        "parent_step2_review_zip_sha256": SEALED_STEP2_REVIEW_ZIP_SHA256,
        "path_choice": "PATH_1A_READONLY_D_ONLY_CACHE_ZERO_REEXTRACTION_ZERO_IMPUTATION",
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "d10_symbols": list(DOMESTIC_ALLOWED_10),
        "g1_delta_auc_target": G1_DELTA_TARGET_LOCKED,
        "boot_draws": STEP3_BOOTSTRAP_DRAWS,
        "boot_seed": STEP3_BOOT_SEED,
        "holm_block10_m": HOLM_BLOCK10_M,
        "zero_post_unblind_tuning": True,
        "forecasts_frozen_before_scoring": True,
        "step2_n2000_calibration_status": cal_status_s2,
        "step3_outer_fold_y_unblinded": True,
        "global_evolution_ledger_permission": "READONLY_317_LINES_SANDBOX_ATTEMPT_LEDGER_STEP3_ONLY",
        "feature_parent_graph_hash": fpg_doc["parent_graph_hash"],
        "fold_purge_proof_hash": fpp_doc["proof_hash"],
        "step2_protocol_hash": proto_s2["protocol_hash"],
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
            "S3-G1",
            "S3-G2",
            "S3-G3",
        ],
    }
    proto_step3["protocol_hash"] = canonical_hash(proto_step3)
    (e02_dir / "PROTOCOL_STEP3.json").write_text(
        json.dumps(proto_step3, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # ATTEMPT_LEDGER_STEP3.jsonl (1 primary scientific trial + 5 pre-registered companion/diagnostic entries; global ledger untouched!)
    ledger_entries = [
        {
            "attempt_id": "E02_S3_PRIMARY_M1_A2_30M_Y60",
            "work_order_id": WORK_ORDER_ID,
            "stage": AUTHORIZED_STAGE_STEP3,
            "role": "SOLE_PRIMARY_HYPOTHESIS_M1",
            "view": "A2_30M_PRIMARY",
            "train_target": "Y60",
            "eval_target": "Y60",
            "family_m": 1,
            "mean_4yr_delta_auc": prim_m1["mean_4yr_delta_auc"],
            "decision_one_sided_95_bonf_low": prim_m1["decision_one_sided_95_bonf_low"],
            "display_two_sided_95_high": prim_m1["display_two_sided_95_high"],
            "conservative_p_one_sided": prim_m1["conservative_p_one_sided"],
            "p1_05_verdict": p1_05_y60["p1_05_attribution_verdict"],
            "right_tail_passed": rt_a2_30["overall_right_tail_passed"],
            "science_verdict": verdict_doc["science_verdict"],
            "science_verdict_reason_code": verdict_doc["science_verdict_reason_code"],
            "global_evolution_ledger_modified": False,
        },
        {
            "attempt_id": "E02_S3_GRID2X2_A2_30M_Y14_BRIDGE",
            "work_order_id": WORK_ORDER_ID,
            "stage": AUTHORIZED_STAGE_STEP3,
            "role": "PRE_REGISTERED_2X2_CROSS_EVAL_DIAGNOSTIC",
            "view": "A2_30M_PRIMARY",
            "train_Y14_eval_Y14_delta_auc": grid_2x2["cells"]["Train_Y14__Eval_Y14"]["v1_plus_sparse_top5_vs_v1"]["mean_4yr_delta_auc"],
            "train_Y14_eval_Y60_delta_auc": grid_2x2["cells"]["Train_Y14__Eval_Y60"]["v1_plus_sparse_top5_vs_v1"]["mean_4yr_delta_auc"],
            "train_Y60_eval_Y14_delta_auc": grid_2x2["cells"]["Train_Y60__Eval_Y14"]["v1_plus_sparse_top5_vs_v1"]["mean_4yr_delta_auc"],
            "global_evolution_ledger_modified": False,
        },
        {
            "attempt_id": "E02_S3_BLOCK10_DIAGNOSTICS_A2_30M_M10",
            "work_order_id": WORK_ORDER_ID,
            "stage": AUTHORIZED_STAGE_STEP3,
            "role": "PRE_REGISTERED_10BLOCK_DIAGNOSTIC_M10_HOLM",
            "view": "A2_30M_PRIMARY",
            "family_m": HOLM_BLOCK10_M,
            "n_blocks_holm_rejected": sum(1 for v in block10_doc["holm_bonferroni_m10_summary"].values() if v["holm_rejected_alpha_0p05"]),
            "global_evolution_ledger_modified": False,
        },
        {
            "attempt_id": "E02_S3_A2_60M_HOLD_DIAGNOSTIC",
            "work_order_id": WORK_ORDER_ID,
            "stage": AUTHORIZED_STAGE_STEP3,
            "role": "HOLD_PARTIAL_CACHE_24P59PCT_DIAGNOSTIC_ONLY",
            "view": "A2_60M_HOLD_DIAGNOSTIC",
            "train_Y60_eval_Y60_delta_auc": a2_60_doc["grid_2x2"]["cells"]["Train_Y60__Eval_Y60"]["v1_plus_sparse_top5_vs_v1"]["mean_4yr_delta_auc"],
            "mixed_into_primary": False,
            "global_evolution_ledger_modified": False,
        },
        {
            "attempt_id": "E02_S3_A1_SHORT_TF_10M_15M_ATTACHMENT",
            "work_order_id": WORK_ORDER_ID,
            "stage": AUTHORIZED_STAGE_STEP3,
            "role": "INDEPENDENT_SHORT_TF_ATTACHMENT_NO_POOL_MIXING",
            "view": "A1_SHORT_TF_10M_15M",
            "train_Y60_eval_Y60_delta_auc": a1_grid["cells"]["Train_Y60__Eval_Y60"]["v1_plus_sparse_top5_vs_v1"]["mean_4yr_delta_auc"],
            "p1_05_verdict": a1_p1_05["p1_05_attribution_verdict"],
            "global_evolution_ledger_modified": False,
        },
    ]
    (e02_dir / "ATTEMPT_LEDGER_STEP3.jsonl").write_text(
        "\n".join(json.dumps(x, sort_keys=True, ensure_ascii=True) for x in ledger_entries) + "\n", encoding="utf-8"
    )

    # Check runtime `sys.modules` & AST isolation
    sys_mod_audit = assert_zero_forbidden_modules_loaded(context="e02_step3_unblind_end")
    py_scan = scan_python_sources_ast_strict(
        sorted(list((e02_dir / "src").glob("*.py")) + list((e02_dir / "tests").glob("*.py")))
    )
    if not py_scan["passed"]:
        raise E02ContractError("AST_ISOLATION_FAILED", json.dumps(py_scan))

    # Reconcile all 87 protected files
    prot_after = _snapshot_all_87_protected_files_before_step3(repo_root, e02_dir)
    prot_reconcile = {
        "schema_version": "E02_STEP3_PROTECTED_RECONCILE_V1",
        "n_protected_files_checked": int(prot_after["n_protected_files"]),
        "before_snapshot_hash": prot_before["snapshot_hash"],
        "after_snapshot_hash": prot_after["snapshot_hash"],
        "all_protected_unchanged": prot_before["snapshot_hash"] == prot_after["snapshot_hash"],
        "evolution_ledger_lines": int(prot_after["files"]["runs/evolution_ledger.jsonl"]["line_count"]),
        "evolution_ledger_sha256": prot_after["files"]["runs/evolution_ledger.jsonl"]["sha256"],
        "step1_v1_review_zip_sha256": SEALED_STEP1_V1_REVIEW_ZIP_SHA256,
        "step1_rev2_review_zip_sha256": SEALED_STEP1_REV2_REVIEW_ZIP_SHA256,
        "step2_review_zip_sha256": SEALED_STEP2_REVIEW_ZIP_SHA256,
    }
    if not prot_reconcile["all_protected_unchanged"]:
        raise E02ContractError("PROTECTED_ASSET_MUTATED_DURING_STEP3", json.dumps(prot_reconcile))
    (e02_dir / "PROTECTED_RECONCILE_STEP3.json").write_text(
        json.dumps(prot_reconcile, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    exposure_s3 = {
        "schema_version": "E02_STEP3_EXPOSURE_V1",
        "work_order_id": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE_STEP3,
        "authorized_domain": "D_ONLY_10_SYMBOLS_PRE2024_LT_1704067200",
        "e02_new_locked_domain_exposure": False,
        "outer_eval_years_unblinded_once": list(OUTER_EVAL_YEARS),
        "zero_post_unblind_tuning": True,
        "post_2023_rows_materialized": 0,
        "t5_transfer_symbols_read": 0,
        "precious_metals_read": 0,
        "strategy_research_v2_handdrawn_read": 0,
        "local_cache_mixed_reopened_count": 0,
        "tq_pro_archive_reopened_in_step3": 0,
        "legacy_oof_pushdown_pre2024_enforced": True,
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
        "sys_modules_isolation_audit": sys_mod_audit,
        "inherited_historical_incidents": [
            {
                "incident_id": HISTORICAL_INCIDENT_ID,
                "origin_stage": "E01_STEP2_V1_INVALIDATED",
                "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
                "underlying_path": "research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/ (2025-07-01..2026-11-09)",
                "disposition": "PERMANENT_FOOTNOTE_INHERITED_FROM_E01_AND_E02_STEP1_STEP2",
            }
        ],
    }
    exposure_s3["exposure_hash"] = canonical_hash(exposure_s3)
    (e02_dir / "EXPOSURE_STEP3.json").write_text(
        json.dumps(exposure_s3, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    elapsed_wall_sec = time.perf_counter() - t0
    elapsed_cpu_sec = _total_cpu_sec() - cpu0
    step2_budget = json.loads((e02_dir / "BUDGET_STEP2.json").read_text(encoding="utf-8"))
    cum_wall_h = float(step2_budget["elapsed_wall_hours"]) + (elapsed_wall_sec / 3600.0)
    cum_cpu_h = float(step2_budget["total_cpu_core_hours"]) + (elapsed_cpu_sec / 3600.0)
    budget_s3 = {
        "schema_version": "E02_STEP3_BUDGET_V1",
        "tier": "L",
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "platform": f"{platform.system()}-{platform.machine()}",
        "python_version": platform.python_version(),
        "thread_env": {k: os.environ.get(k, "") for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS")},
        "step3_elapsed_wall_sec": round(elapsed_wall_sec, 3),
        "step3_elapsed_wall_hours": round(elapsed_wall_sec / 3600.0, 6),
        "step3_cpu_core_hours": round(elapsed_cpu_sec / 3600.0, 6),
        "peak_rss_mib": round(_peak_rss_mib(), 2),
        "step2_plus_step3_cumulative_wall_hours": round(cum_wall_h, 4),
        "step2_plus_step3_cumulative_cpu_core_hours": round(cum_cpu_h, 4),
        "l_tier_builder_max_wall_hours": L_TIER_BUILDER_MAX_WALL_HOURS,
        "l_tier_builder_max_cpu_core_hours": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
        "l_tier_total_wall_hours": L_TIER_TOTAL_WALL_HOURS,
        "l_tier_total_cpu_core_hours": L_TIER_TOTAL_CPU_CORE_HOURS,
        "l_tier_max_rss_gib": L_TIER_MAX_RSS_GIB,
        "within_budget": bool(cum_wall_h <= L_TIER_BUILDER_MAX_WALL_HOURS and cum_cpu_h <= L_TIER_BUILDER_MAX_CPU_CORE_HOURS),
    }
    (e02_dir / "BUDGET_STEP3.json").write_text(
        json.dumps(budget_s3, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    checks_s3 = {
        "schema_version": "E02_STEP3_CHECKS_V1",
        "engineering_status": "E02_STEP3_CLOSURE_READY",
        "calibration_status": cal_status_s2,
        "science_status": verdict_doc["science_verdict"],
        "science_verdict_reason_code": verdict_doc["science_verdict_reason_code"],
        "fill_bridge_g0": FILL_BRIDGE_G0_STATUS,
        "historical_incident_inherited": HISTORICAL_INCIDENT_ID,
        "all_87_protected_unchanged": True,
        "global_evolution_ledger_317_unchanged": True,
        "ast_zero_imputation_and_zero_legacy_imports": py_scan["passed"],
        "sys_modules_clean": sys_mod_audit["passed"],
        "forecasts_frozen_before_scoring": True,
        "obs01b_bidirectional_audited_all_3_views": True,
        "legacy_oof_pre2024_pushdown_and_y14_parity_0_mismatch": all(
            v["y14_obs01b_vs_legacy_y_primary_mismatches"] == 0 for v in legacy_bridge["views"].values()
        ),
        "within_l_tier_budget": budget_s3["within_budget"],
        "all_gates_passed": bool(
            prot_reconcile["all_protected_unchanged"]
            and py_scan["passed"]
            and sys_mod_audit["passed"]
            and budget_s3["within_budget"]
        ),
    }
    checks_s3["checks_hash"] = canonical_hash(checks_s3)
    (ev_dir / "checks_step3.json").write_text(
        json.dumps(checks_s3, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # 14. Render deterministic REPORT_STEP3.md
    report_md = render_step3_report_markdown(e02_dir)
    (e02_dir / "REPORT_STEP3.md").write_text(report_md, encoding="utf-8")

    # 15. Build ARTIFACT_MANIFEST_STEP3.json and sanitized E02_STEP3_REVIEW.zip (pure-stdlib replayable!)
    bundle_rel_files = sorted(
        [
            "PROTOCOL_STEP3.json",
            "PROTECTED_BEFORE_STEP3.json",
            "PROTECTED_RECONCILE_STEP3.json",
            "EXPOSURE_STEP3.json",
            "BUDGET_STEP3.json",
            "ATTEMPT_LEDGER_STEP3.jsonl",
            "data_access_log_step3.jsonl",
            "feature_parent_graph.json",
            "fold_purge_proof.json",
            "calibration_n3_v3_n2000.json",
            "legacy_score_bridge.json",
            "grid_2x2_results.json",
            "p1_05_attribution.json",
            "block10_diagnostics.json",
            "right_tail_audit.json",
            "a2_60m_hold_diagnostic.json",
            "a1_short_tf_attachment.json",
            "results_step3.json",
            "REPORT_STEP3.md",
            "evidence/checks_step3.json",
            "evidence/frozen_forecasts_manifest_step3.json",
            "src/e02_contracts.py",
            "src/e02_vectorized_math.py",
            "src/e02_vectorized_math_rev2.py",
            "src/e02_determinism_worker_rev2.py",
            "src/e02_step2_contracts.py",
            "src/e02_step3_contracts.py",
            "src/e02_step3_unblind.py",
            "src/render_step3_report.py",
            "src/e02_step3_verify.py",
            "tests/test_e02_step3.py",
        ]
    )
    manifest_entries = [
        {"path": rel, "size_bytes": int((e02_dir / rel).stat().st_size), "sha256": sha256_file(e02_dir / rel)}
        for rel in bundle_rel_files
    ]
    manifest_doc = {
        "schema_version": "E02_STEP3_ARTIFACT_MANIFEST_V1",
        "work_order_id": WORK_ORDER_ID,
        "authorized_stage": AUTHORIZED_STAGE_STEP3,
        "file_count": len(manifest_entries),
        "files": manifest_entries,
    }
    manifest_doc["manifest_hash"] = canonical_hash(manifest_doc)
    (e02_dir / "ARTIFACT_MANIFEST_STEP3.json").write_text(
        json.dumps(manifest_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    zip_info = build_sanitized_step3_review_zip(e02_dir, bundle_rel_files + ["ARTIFACT_MANIFEST_STEP3.json"])
    print(f"[E02 Step 3] DONE! Verdict={verdict_doc['science_verdict']} ({verdict_doc['science_verdict_reason_code']})", flush=True)
    print(f"[E02 Step 3] ZIP: {json.dumps(zip_info)}", flush=True)
    return {"results": results_doc, "budget": budget_s3, "zip_info": zip_info}


def main() -> int:
    repo_root = Path(__file__).resolve().parents[3]
    e02_dir = repo_root / "work/e02_atr60_denom_v1"
    run_step3_single_shot_unblind(repo_root, e02_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
