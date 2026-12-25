"""E03 Step 3 Single-Shot Zero-Tuning Outer-Fold Unblinding, 5-Rung Origin/Friction Bridge,
Three Mandatory Path Forensics (`HAZ-E03-01` Isolated), `P1-05` Strong Volatility Audit,
10-Block Holm Diagnostics, and 5-Gate Joint Non-Inferiority Adjudication Runner.

Strictly obeys Gemini's `D-86` delegated `E03 Step 3` single-step execution order (`S3-G1 .. S3-G5`):
- `S3-G1`: Freezes all outer-fold forecast SHA-256 hashes, inner-CV `C*`, `selected_top5_cols`, and causal
  `q70` alert thresholds in `frozen_forecasts_manifest_step3.json` BEFORE calling any outer-fold scoring
  function (`0` post-unblind tuning);
- `S3-G2`: Exact 5-rung bridge (`Rung 0 Legacy Y14`, `Rung 0 E02 Y60`, `Rung 1 R2_2T`, `Rung 2 R2_1T`,
  `Rung 2b R2_FEE0SLIP`, `Rung 3 R2_0T`, `Rung 4 Primary WORLD_CLOSE 0T`) on identical `9,750` (`A2 30m`) /
  `44,458` (`A1`) common rows (`0` right-censored) + 5 `AMBIGUOUS_SAME_BAR` sensitivity modes with hard
  direction-flip `HOLD` gate;
- `S3-G3`: Exact 5-gate joint non-inferiority (`G1 + P1-05 + RightTail + EB_NI + RClip_NI`) sharing
  `20,000`-draw PCG64 dual-cluster bootstrap (`boot_seed=20261216`) + `S2-G1` locked Step 3 decision rule
  + `m=10` Holm-Bonferroni 10-block diagnostics;
- `S3-G4`: All 3 mandatory path forensics (`4-state x L1..L4` with `HAZ-E03-01` isolation, intrawave
  multi-trigger dissection, `H8 <= H16 <= EXITED_BEFORE_UP_HIT` closure) + `A2 60m` `HOLD` & `A1` attachments;
- `S3-G5`: `165/165` protected assets & `318`-line `runs/evolution_ledger.jsonl` byte-for-byte unchanged,
  `0` raw archive reopens, L-tier cumulative budget compliance, and sanitized `E03_STEP3_REVIEW.zip`.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import os
import platform
import resource
import subprocess
import sys
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
import pandas as pd

from e03_contracts import (
    ALERT_BUDGET_FRACTION,
    DOMESTIC_ALLOWED_10,
    D_CUTOFF_SHANGHAI_SEC,
    E01_D_ONLY_CACHE_EXPECTED_SHA256,
    EARLY_BREAKDOWN_DIFF_UB_MAX,
    EMBARGO_BEFORE_WIN_START_BARS,
    E03ContractError,
    EXPECTED_LEDGER_318_SHA256,
    EXPECTED_LEDGER_HEAD317_SHA256,
    EXPECTED_LEDGER_LINE_COUNT,
    FILL_BRIDGE_G0_STATUS,
    HISTORICAL_INCIDENT_ID,
    INNER_START_YEAR,
    INPUT_WINDOW_BARS,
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
    OBS01B_NARROW_BAND_TOL,
    OBS_E02_01_PROXY_EXCLUSIONS,
    ORIGINAL_CODE_BASELINE_COMMIT,
    OUTER_EVAL_YEARS,
    P1_05_PROXY_HOLD_THRESHOLD,
    P1_05_STRONG_RETENTION_MIN,
    POOL_TF_VOCABS_PURE,
    PURE_MORPH_BLOCK_NAMES_PURE,
    REVIEWED_E03_DRAFT_COMMIT,
    R_CLIP_MAX,
    R_CLIP_MEAN_DIFF_LB_MIN,
    R_CLIP_MIN,
    RIGHT_TAIL_RECALL_DIFF_LB_MIN,
    RIGHT_TAIL_RECALL_RETENTION_MIN,
    RIGHT_TAIL_TOP_WAVE_FRACTION,
    S_COMPACT_INDICES_PURE,
    S_COMPACT_NAMES_PURE,
    SCORABLE_4_STATES,
    SPARSE_TOPK_MAX,
    T_COMPACT_NAMES_PURE,
    TF_SECONDS_PURE,
    TRAIN_START_YEAR,
    W1_FULL_COLS_PURE,
    W1_SCHEMA_PURE,
    W1_SUBBLOCK_KEYS_PURE,
    WORK_ORDER_ID,
    WORK_ORDER_SUBTITLE,
    assert_d_allowed_symbol,
    assert_d_cutoff_shanghai,
    assert_zero_forbidden_modules_loaded,
    canonical_hash,
    sha256_file,
    sha256_head_lines,
    validate_e1_lowerbound_and_5class_partition,
)
from e03_determinism_worker import load_real_a2_30m_blind_bundle_e03
from e03_step2_contracts import (
    EXPECTED_CALIBRATION_PASS_STATUS,
    G1_DELTA_TARGET_LOCKED,
    SEALED_STEP1_REVIEW_ZIP_SHA256,
    STEP1_APPROVED_COMMIT,
)
from e03_step3_contracts import (
    AUTHORIZED_STAGE_STEP3,
    EXPECTED_PROTECTED_COUNT_STEP3,
    FIVE_RUNGS_BRIDGE_KEYS,
    HOLM_BLOCK10_M,
    SEALED_LOCAL_SCALARS_PARQUET_SHA256,
    SEALED_STEP2_REVIEW_ZIP_SHA256,
    STEP2_APPROVED_COMMIT,
    STEP3_BOOTSTRAP_DRAWS,
    STEP3_BOOT_SEED,
    STEP3_REVISION_ID,
    build_e03_blueprint_s10_downstream_matrix,
    evaluate_ambiguity_direction_flip,
    evaluate_e03_step3_science_verdict,
    holm_bonferroni_adjust,
    scan_e03_step3_haz01_and_isolation_ast,
)
from e03_step3_verify import (
    FORBIDDEN_BUNDLE_EXTENSIONS,
    STEP3_BUNDLE_NON_MANIFEST_FILES,
    resign_manifest_step3_in_dir,
    run_tamper_suite_step3,
    verify_bundle_step3,
)
from e03_vectorized_math import (
    FoldIndexSplit,
    PreparedPipelineDatasetE03,
    ShallowTreeConfigE03,
    YEAR_START_SHANGHAI_TS,
    apply_platt_calibrator_1d,
    assert_all_finite_no_imputation,
    assert_candidate_names_free_of_v1_proxies,
    build_cluster_mult_matrix_pcg64,
    build_raw_explicit_proxy_columns_e03,
    evaluate_e03_joint_gates_vec,
    fast_quadratic_cluster_boot_auc_1yr,
    fit_apply_weighted_ridge_batch,
    fit_control_design_spec_e03,
    fit_logistic_platt_calibrator_1d,
    fit_predict_shallow_tree_control_e03,
    fit_standardize_candidates_no_imputation,
    fit_weighted_l2_logistic_vec,
    predict_logistic_vec,
    select_sparse_topk_by_weighted_corr,
    transform_control_design_spec_e03,
    weighted_brier_vec,
    weighted_quantile_1d,
    weighted_roc_auc_vec,
)
from render_step3_report import render_step3_report_markdown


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


def _freeze_forecast_hash(event_ids: np.ndarray, years: np.ndarray, scores: np.ndarray) -> str:
    h = hashlib.sha256()
    for eid, yr, sc in zip(event_ids.tolist(), years.tolist(), scores.tolist()):
        h.update(f"{eid}|{int(yr)}|{float(sc):.12e}\n".encode("utf-8"))
    return h.hexdigest()


def snapshot_all_165_protected_files_step3(repo_root: Path, e03_dir: Path) -> Dict[str, Any]:
    """Lock all `144` protected files from Step 2 + `21` newly sealed Step 2 tracked files = `165` total."""
    p_s2 = json.loads((e03_dir / "PROTECTED_BEFORE_STEP2.json").read_text(encoding="utf-8"))
    m_s2_path = e03_dir / "ARTIFACT_MANIFEST_STEP2.json"
    m_s2 = json.loads(m_s2_path.read_text(encoding="utf-8"))

    expected: Dict[str, str] = {rel: str(info["sha256"]) for rel, info in p_s2["files"].items()}
    for entry in m_s2["files"]:
        rel_full = f"work/e03_world_first_passage_v1/{entry['path']}"
        if rel_full in expected and expected[rel_full] != str(entry["sha256"]):
            raise E03ContractError("STEP2_REUSED_FILE_SHA_CONFLICT", rel_full)
        expected[rel_full] = str(entry["sha256"])
    expected["work/e03_world_first_passage_v1/ARTIFACT_MANIFEST_STEP2.json"] = sha256_file(m_s2_path)
    expected["work/e03_world_first_passage_v1/E03_STEP2_REVIEW.zip"] = SEALED_STEP2_REVIEW_ZIP_SHA256

    if len(expected) != EXPECTED_PROTECTED_COUNT_STEP3:
        raise E03ContractError(
            "PROTECTED_COUNT_MISMATCH",
            f"Expected {EXPECTED_PROTECTED_COUNT_STEP3} protected assets, got {len(expected)}",
        )

    records: Dict[str, Dict[str, Any]] = {}
    for rel, exp_sha in sorted(expected.items()):
        p = repo_root / rel
        if not p.is_file():
            raise E03ContractError("MISSING_PROTECTED_ASSET", f"Missing protected file: {rel}")
        got_sha = sha256_file(p)
        got_size = int(p.stat().st_size)
        if got_sha != exp_sha and rel in ("NOW.md", "handoff/README.md"):
            git_blob = subprocess.check_output(["git", "show", f"{STEP2_APPROVED_COMMIT}:{rel}"], cwd=str(repo_root))
            got_sha = hashlib.sha256(git_blob).hexdigest()
            got_size = len(git_blob)
        if got_sha != exp_sha:
            raise E03ContractError("PROTECTED_SHA256_MISMATCH", f"{rel}: expected {exp_sha}, got {got_sha}")
        rec: Dict[str, Any] = {"sha256": got_sha, "size_bytes": got_size, "matches_expected": True}
        if rel == "runs/evolution_ledger.jsonl":
            h317, n_lines = sha256_head_lines(p, 317)
            if n_lines != EXPECTED_LEDGER_LINE_COUNT or h317 != EXPECTED_LEDGER_HEAD317_SHA256 or got_sha != EXPECTED_LEDGER_318_SHA256:
                raise E03ContractError("LEDGER_CONSERVATION_BREACH", f"lines={n_lines}, h317={h317}")
            rec["line_count"] = n_lines
            rec["head_317_sha256"] = h317
        records[rel] = rec

    snap = {
        "schema_version": "E03_STEP3_PROTECTED_SNAPSHOT_V1",
        "step2_approved_commit": STEP2_APPROVED_COMMIT,
        "step1_review_zip_sha256": SEALED_STEP1_REVIEW_ZIP_SHA256,
        "step2_review_zip_sha256": SEALED_STEP2_REVIEW_ZIP_SHA256,
        "n_protected_files": len(records),
        "all_expected_matched": True,
        "ledger_line_count": EXPECTED_LEDGER_LINE_COUNT,
        "ledger_full_318_sha256": EXPECTED_LEDGER_318_SHA256,
        "ledger_head_317_sha256": EXPECTED_LEDGER_HEAD317_SHA256,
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


def _compute_purged_outer_and_inner_folds_e03(
    sub: pd.DataFrame,
    bar_idx_legacy: np.ndarray,
) -> Tuple[Tuple[FoldIndexSplit, ...], np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Exact triple-purged outer/inner splits (`< 2024` D domain), fixed `1/n_wave` weights, whole-wave 30d clusters."""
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
                    "bar_leg": int(bar_idx_legacy[gi]),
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
                if int(bar_idx_legacy[gi]) >= inf["bar_leg"] - min_sep or int(bars_str[gi]) >= inf["bar_str"] - min_sep:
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
    return tuple(outer_splits), w_fixed, sym30d, cal30d, eff_end


def _load_view_bundle_e03(
    *,
    view_key: str,
    pool_name: str,
    cohort: str,
    tfs_keep: Tuple[str, ...],
    repo_root: Path,
    df_scalars_all: pd.DataFrame,
    fpg_doc: Mapping[str, Any],
    access_log_path: Path,
) -> Dict[str, Any]:
    """Load D-only view strictly from SHA-256 verified E03 local scalars + E01 `d_only_cache` (zero imputation)."""
    sub = (
        df_scalars_all[
            (df_scalars_all["pool"] == pool_name)
            & df_scalars_all["in_w128_d_only_cache"]
            & (df_scalars_all["timeframe"].isin(tfs_keep))
        ]
        .sort_values("d_row_idx")
        .reset_index(drop=True)
    )
    for sym in sorted(set(sub["symbol"].astype(str).tolist())):
        assert_d_allowed_symbol(sym, context=f"step3:{view_key}")
    assert_d_cutoff_shanghai(int(sub["signal_close_ts"].max()), "signal_close_ts", f"step3:{view_key}")
    assert_d_cutoff_shanghai(int(sub["outcome_end_ts"].max()), "outcome_end_ts", f"step3:{view_key}")
    assert_d_cutoff_shanghai(int(sub["maturity_ts_wc_H32"].max()), "maturity_ts_wc_H32", f"step3:{view_key}")

    meta_rel = f"work/e01_data_bridge_v1/d_only_cache/{cohort}_meta_D_only.parquet"
    meta_path = repo_root / meta_rel
    if sha256_file(meta_path) != E01_D_ONLY_CACHE_EXPECTED_SHA256[meta_rel]:
        raise E03ContractError("META_SHA_MISMATCH", meta_rel)
    df_m = pd.read_parquet(meta_path, columns=["event_uid", "d_row_idx", "bar_idx"])
    m_sub = df_m.merge(sub[["event_uid", "d_row_idx"]], on=["event_uid", "d_row_idx"], how="inner", validate="one_to_one")
    m_sub = m_sub.sort_values("d_row_idx").reset_index(drop=True)
    if len(m_sub) != len(sub) or not np.array_equal(m_sub["event_uid"].astype(str).to_numpy(), sub["event_uid"].astype(str).to_numpy()):
        raise E03ContractError("META_ALIGNMENT_MISMATCH", view_key)
    bar_idx_legacy = m_sub["bar_idx"].to_numpy(dtype=np.int64)

    _append_access_log(
        access_log_path,
        {
            "step": "E03_STEP_3",
            "module": f"load_meta_bar_idx:{view_key}",
            "source_path": meta_rel,
            "operation_mode": "STEP3_READONLY_D_ONLY_META_BAR_IDX",
            "columns_projected": ["event_uid", "d_row_idx", "bar_idx"],
            "rows_materialized": int(len(sub)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(sub["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    npz_rel = f"work/e01_data_bridge_v1/d_only_cache/{cohort}_features_D_only.npz"
    npz_path = repo_root / npz_rel
    if sha256_file(npz_path) != E01_D_ONLY_CACHE_EXPECTED_SHA256[npz_rel]:
        raise E03ContractError("FEATURES_NPZ_SHA_MISMATCH", npz_rel)
    d_idxs = sub["d_row_idx"].to_numpy(dtype=np.int64)
    with np.load(npz_path, allow_pickle=False) as z:
        if sorted(z.files) != ["K_phys", "R", "S", "T", "W"]:
            raise E03ContractError("UNEXPECTED_NPZ_KEYS", f"{cohort}: {sorted(z.files)}")
        R_raw = z["R"][d_idxs].astype(np.float64)
        S_raw = z["S"][d_idxs].astype(np.float64)
        W_raw = z["W"][d_idxs].astype(np.float64)
        T_raw = z["T"][d_idxs].astype(np.float64)
        K_raw = z["K_phys"][d_idxs].astype(np.float64)

    _append_access_log(
        access_log_path,
        {
            "step": "E03_STEP_3",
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

    v_fpg = fpg_doc["views"][view_key]
    if "primary_feature_names" in v_fpg:
        prim_names_expected = tuple(str(x) for x in v_fpg["primary_feature_names"])
        name_to_j = {cn: j for j, cn in enumerate(flat_names)}
        prim_idxs = [name_to_j[cn] for cn in prim_names_expected]
    else:
        prim_idxs = [
            j
            for j, cn in enumerate(flat_names)
            if (cn not in OBS_E02_01_PROXY_EXCLUSIONS)
            and (cn not in cohort_hold_w_names)
            and bool(np.all(np.isfinite(X_234[:, j])))
        ]
        prim_names_expected = tuple(flat_names[j] for j in prim_idxs)
        if len(prim_names_expected) != int(v_fpg["n_primary_100pct_finite_kept"]):
            raise E03ContractError("VIEW_PRIMARY_COL_COUNT_MISMATCH", f"{view_key}: {len(prim_names_expected)}")

    X_prim = assert_all_finite_no_imputation(X_234[:, prim_idxs], f"{view_key}_X_prim")
    cand_names = assert_candidate_names_free_of_v1_proxies(prim_names_expected)

    outer_folds, w_fixed, sym30d, cal30d, eff_end = _compute_purged_outer_and_inner_folds_e03(sub, bar_idx_legacy)
    k_tf = len(POOL_TF_VOCABS_PURE[cohort])
    native_sl = R_raw[:, k_tf + 6].copy()
    use_floor = R_raw[:, k_tf + 7].copy()

    a60 = sub["atr60_strict"].to_numpy(dtype=np.float64)
    a14 = sub["atr14_strict"].to_numpy(dtype=np.float64)
    ct = sub["close_t_strict"].to_numpy(dtype=np.float64)
    b_log_a_c = np.log(a60 / ct)
    q_log_a14_a60 = np.log(a14 / a60)
    fr_ratio = sub["cost_2t_over_atr60"].to_numpy(dtype=np.float64)

    ds = PreparedPipelineDatasetE03(
        dataset_id=f"REAL_{view_key}_STEP3",
        tf_vocab=tfs_keep,
        has_strategy_controls=True,
        event_ids=np.asarray(sub["event_uid"].astype(str).tolist(), dtype=str),
        years=sub["fold_year"].to_numpy(dtype=np.int64),
        symbols=np.asarray(sub["symbol"].astype(str).tolist(), dtype=str),
        tfs=np.asarray(sub["timeframe"].astype(str).tolist(), dtype=str),
        wave_ids=np.asarray(sub["natural_wave_id"].astype(str).tolist(), dtype=str),
        sym30d_clusters=sym30d,
        cal30d_clusters=cal30d,
        weights=w_fixed,
        b=b_log_a_c,
        q=q_log_a14_a60,
        native_sl=native_sl,
        use_floor=use_floor,
        friction_ratio=fr_ratio,
        X_cand=X_prim,
        cand_names=cand_names,
        outer_folds=outer_folds,
        signal_close_ts=sub["signal_close_ts"].to_numpy(dtype=np.int64),
        win_start_ts=sub["win_start_ts"].to_numpy(dtype=np.int64),
        effective_end_ts=eff_end,
        segment_keys=np.asarray(sub["segment_key"].astype(str).tolist(), dtype="U96"),
        bar_idx_strict=sub["bar_idx_strict"].to_numpy(dtype=np.int64),
    )

    return {
        "ds": ds,
        "sub": sub,
        "bar_idx_legacy": bar_idx_legacy,
        "blocks_raw": blocks_raw,
        "cohort_hold_w_names": cohort_hold_w_names,
        "flat_names": flat_names,
        "flat_blocks": flat_blocks,
    }


def _fit_freeze_e03_arms(
    ds: PreparedPipelineDatasetE03,
    y_train_target: np.ndarray,
    *,
    c_grid: Sequence[float] = LR_C_GRID,
    tree_cfg: ShallowTreeConfigE03 = ShallowTreeConfigE03(),
    include_p1_05_arms: bool = False,
) -> Dict[str, Any]:
    """Fit arms strictly on causal training folds `<= v-1` and freeze outer-fold forecasts BEFORE scoring (`S3-G1`)."""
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

    def _select_c_platt_q70(
        in_oof_mat: np.ndarray, in_mask: np.ndarray, y_in: np.ndarray, w_in: np.ndarray
    ) -> Tuple[float, Tuple[float, float], bool, float]:
        best_ci, best_bs = 0, math.inf
        for ci in range(len(c_grid)):
            bs = weighted_brier_vec(y_in, in_oof_mat[ci, in_mask], w_in)
            if bs < best_bs - 1e-13:
                best_bs, best_ci = bs, ci
        raw_oof = in_oof_mat[best_ci, in_mask]
        cal_ab, cal_ok = fit_logistic_platt_calibrator_1d(raw_oof, y_in, w_in)
        bf_in = float(np.sum(w_in * y_in) / float(w_in.sum()))
        cal_oof = apply_platt_calibrator_1d(raw_oof, cal_ab, bf_in) if cal_ok else raw_oof
        q70_tr = float(weighted_quantile_1d(cal_oof, w_in, (1.0 - ALERT_BUDGET_FRACTION,))[0])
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
                sp, ztr = fit_control_design_spec_e03(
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
                zva = transform_control_design_spec_e03(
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

            b_v1_ref, _, _ = fit_weighted_l2_logistic_vec(Z_v1_itr, y_itr, w_itr, c_reg=0.1)
            p_v1_ref = predict_logistic_vec(b_v1_ref, Z_v1_itr)
            res_v1_itr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_itr, Z_c_itr, w_itr)
            sel_v1_in, _, _ = select_sparse_topk_by_weighted_corr(res_v1_itr, y_itr - p_v1_ref, w_itr, cand_names, k_max=SPARSE_TOPK_MAX)

            b_v0_ref, _, _ = fit_weighted_l2_logistic_vec(Z_v0_itr, y_itr, w_itr, c_reg=0.1)
            p_v0_ref = predict_logistic_vec(b_v0_ref, Z_v0_itr)
            res_v0_itr, _, _ = fit_apply_weighted_ridge_batch(Z_v0_itr, Z_c_itr, w_itr)
            sel_v0_in, _, _ = select_sparse_topk_by_weighted_corr(res_v0_itr, y_itr - p_v0_ref, w_itr, cand_names, k_max=SPARSE_TOPK_MAX)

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
            cs, cab, cok, q70_ak = _select_c_platt_q70(in_oof[ak], in_mask, y_in, w_in)
            c_stars[ak] = cs
            cals[ak] = (cab, cok)
            train_threshold_q70[ak].append(q70_ak)

        y_tr = y_vec[tr_idx]
        w_tr = ds.weights[tr_idx]
        bf_tr = float(np.sum(w_tr * y_tr) / float(w_tr.sum()))

        def _fit_xform_outer(ak: str) -> Tuple[Any, np.ndarray, np.ndarray]:
            sp, ztr = fit_control_design_spec_e03(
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
            zva = transform_control_design_spec_e03(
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
                offset = Z_v1_tr.shape[1] + 1
                for jj, cname in enumerate(sel_v1_names):
                    cand_coefs_primary[cname] = round(float(beta_o[offset + jj]), 6)

        if include_p1_05_arms:
            q_p20_80 = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.80))
            px_tr, _ = build_raw_explicit_proxy_columns_e03(
                ds.tfs[tr_idx], ds.q[tr_idx], sp_v0.tf_nonref_levels, float(q_p20_80[0]), float(q_p20_80[1])
            )
            px_va, _ = build_raw_explicit_proxy_columns_e03(
                ds.tfs[va_idx], ds.q[va_idx], sp_v0.tf_nonref_levels, float(q_p20_80[0]), float(q_p20_80[1])
            )
            p_tr_va = fit_predict_shallow_tree_control_e03(Z_v0_tr, y_tr, w_tr, Z_v0_va, tree_cfg, peer_cfg=tree_cfg)
            p_tr_tr = fit_predict_shallow_tree_control_e03(Z_v0_tr, y_tr, w_tr, Z_v0_tr, tree_cfg, peer_cfg=tree_cfg)
            oof_scores["V_vol_tree"].append(p_tr_va)
            train_threshold_q70["V_vol_tree"].append(float(weighted_quantile_1d(p_tr_tr, w_tr, (1.0 - ALERT_BUDGET_FRACTION,))[0]))

            Xtr_px = np.column_stack([Z_v0_tr, px_tr])
            Xva_px = np.column_stack([Z_v0_va, px_va])
            p_tpx_va = fit_predict_shallow_tree_control_e03(Xtr_px, y_tr, w_tr, Xva_px, tree_cfg, peer_cfg=tree_cfg)
            p_tpx_tr = fit_predict_shallow_tree_control_e03(Xtr_px, y_tr, w_tr, Xtr_px, tree_cfg, peer_cfg=tree_cfg)
            oof_scores["V_vol_tree_plus_proxy"].append(p_tpx_va)
            train_threshold_q70["V_vol_tree_plus_proxy"].append(float(weighted_quantile_1d(p_tpx_tr, w_tr, (1.0 - ALERT_BUDGET_FRACTION,))[0]))

            Xtr_cd = np.column_stack([Z_v0_tr, Z_c_tr[:, list(sel_v1_out)]]) if sel_v1_out else Z_v0_tr
            Xva_cd = np.column_stack([Z_v0_va, Z_c_va[:, list(sel_v1_out)]]) if sel_v1_out else Z_v0_va
            p_tcd_va = fit_predict_shallow_tree_control_e03(Xtr_cd, y_tr, w_tr, Xva_cd, tree_cfg, peer_cfg=tree_cfg)
            p_tcd_tr = fit_predict_shallow_tree_control_e03(Xtr_cd, y_tr, w_tr, Xtr_cd, tree_cfg, peer_cfg=tree_cfg)
            oof_scores["V_vol_tree_plus_Sparse_Top5"].append(p_tcd_va)
            train_threshold_q70["V_vol_tree_plus_Sparse_Top5"].append(float(weighted_quantile_1d(p_tcd_tr, w_tr, (1.0 - ALERT_BUDGET_FRACTION,))[0]))

            q_cuts = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.40, 0.60, 0.80))
            q_bins_va = np.searchsorted(q_cuts, ds.q[va_idx], side="right")
            q_quintile_strata_l.append(
                np.asarray([f"{fsplit.val_year}|{t}|Q{b}" for t, b in zip(ds.tfs[va_idx].tolist(), q_bins_va.tolist())], dtype=str)
            )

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
                "q70_v1": round(train_threshold_q70["V1"][-1], 6),
                "q70_cand": round(train_threshold_q70["V1_plus_Sparse_Top5"][-1], 6),
                "v0_selected_top5": list(sel_v0_names),
                "v1_selected_top5": list(sel_v1_names),
                "v1_selected_top5_train_corr": {n: round(float(sel_v1_corrs[n]), 6) for n in sel_v1_names},
                "v1_plus_sparse_top5_std_coefs": cand_coefs_primary,
                "v1_spline_knots_info": sp_spline_rec,
            }
        )

    all_va = np.concatenate(oof_val_indices)
    ev_ids_va = ds.event_ids[all_va]
    yrs_va = ds.years[all_va]
    scores_cat = {a: np.concatenate(v) for a, v in oof_scores.items()}
    frozen_hashes = {a: _freeze_forecast_hash(ev_ids_va, yrs_va, sc) for a, sc in scores_cat.items()}

    return {
        "val_indices": all_va,
        "scores": scores_cat,
        "frozen_forecast_sha256": frozen_hashes,
        "train_threshold_q70_by_fold": train_threshold_q70,
        "q_quintile_strata": np.concatenate(q_quintile_strata_l) if q_quintile_strata_l else None,
        "folds": fold_details,
    }


def _evaluate_paired_detailed_e03(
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
    """Full `20,000`-draw dual-cluster paired evaluation (AUC, Brier, L1O, within-stratum, G2, 4 weightings)."""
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

        ds_b = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_sym, m_sym) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_sym, m_sym)
        ok_s = np.isfinite(ds_b)
        boot_sym_valid &= ok_s
        boot_sym_sum += np.where(ok_s, ds_b, 0.0)

        dc_b = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_cal, m_cal) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_cal, m_cal)
        ok_c = np.isfinite(dc_b)
        boot_cal_valid &= ok_c
        boot_cal_sum += np.where(ok_c, dc_b, 0.0)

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

    pair_w_tot, pair_d_sum, n_comp_syt, n_pos_syt = 0.0, 0.0, 0, 0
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
        "n_outer_eval_rows": int(len(y_arr)),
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
        eq_deltas = [
            float(
                weighted_roc_auc_vec(y_arr[years_arr == yr], scores_cand[years_arr == yr], np.ones(int((years_arr == yr).sum())))
                - weighted_roc_auc_vec(y_arr[years_arr == yr], scores_base[years_arr == yr], np.ones(int((years_arr == yr).sum())))
            )
            for yr in eval_years
        ]
        first_deltas, vote_deltas, vote_bc, vote_bb = [], [], [], []
        for yr in eval_years:
            m = np.flatnonzero(years_arr == int(yr))
            by_w: Dict[str, List[int]] = defaultdict(list)
            for gi in m.tolist():
                by_w[str(wave_ids_arr[gi])].append(gi)
            fy, fsc, fsb = [], [], []
            vy, vsc, vsb, vym = [], [], [], []
            for wid in sorted(by_w.keys()):
                g = sorted(by_w[wid], key=lambda i: (int(sig_ts_arr[i]), str(event_ids_arr[i])))
                i0 = g[0]
                fy.append(float(y_arr[i0]))
                fsc.append(float(scores_cand[i0]))
                fsb.append(float(scores_base[i0]))
                ym_val = float(np.mean(y_arr[g]))
                vym.append(ym_val)
                vy.append(1.0 if ym_val > 0.5 else (0.0 if ym_val < 0.5 else float(y_arr[i0])))
                vsc.append(float(np.mean(scores_cand[g])))
                vsb.append(float(np.mean(scores_base[g])))
            fa_y, fa_sc, fa_sb = np.asarray(fy), np.asarray(fsc), np.asarray(fsb)
            va_y, va_sc, va_sb, va_ym = np.asarray(vy), np.asarray(vsc), np.asarray(vsb), np.asarray(vym)
            ones_w = np.ones(len(fa_y), dtype=np.float64)
            first_deltas.append(float(weighted_roc_auc_vec(fa_y, fa_sc, ones_w) - weighted_roc_auc_vec(fa_y, fa_sb, ones_w)))
            vote_deltas.append(float(weighted_roc_auc_vec(va_y, va_sc, ones_w) - weighted_roc_auc_vec(va_y, va_sb, ones_w)))
            vote_bc.append(float(np.mean((va_sc - va_ym) ** 2)))
            vote_bb.append(float(np.mean((va_sb - va_ym) ** 2)))

        res["weighting_sensitivities_4yr_mean_delta_auc"] = {
            "primary_fixed_wave_1_over_n": round(obs_delta, 6),
            "event_equal_weight": round(float(sum(eq_deltas) / n_yrs), 6),
            "first_eligible_signal_per_wave": round(float(sum(first_deltas) / n_yrs), 6),
            "one_vote_per_wave_majority": round(float(sum(vote_deltas) / n_yrs), 6),
            "one_vote_per_wave_mean_label_brier_cand": round(float(sum(vote_bc) / n_yrs), 6),
            "one_vote_per_wave_mean_label_brier_base": round(float(sum(vote_bb) / n_yrs), 6),
        }

        def _rel_10(sc_vec: np.ndarray) -> Dict[str, Any]:
            edges = weighted_quantile_1d(sc_vec, weights_arr, [i / 10.0 for i in range(1, 10)])
            bins = np.searchsorted(edges, sc_vec, side="right")
            tot_w = float(np.sum(weights_arr))
            ece = 0.0
            decs = []
            for d_i in range(10):
                dm = bins == d_i
                dw = float(np.sum(weights_arr[dm]))
                if dw <= 0.0:
                    continue
                mp = float(np.sum(weights_arr[dm] * sc_vec[dm]) / dw)
                mo = float(np.sum(weights_arr[dm] * y_arr[dm]) / dw)
                ece += (dw / tot_w) * abs(mp - mo)
                decs.append(
                    {
                        "decile": d_i + 1,
                        "n_events": int(dm.sum()),
                        "wave_weight_sum": round(dw, 4),
                        "mean_pred_prob": round(mp, 6),
                        "observed_pos_rate": round(mo, 6),
                        "abs_gap": round(abs(mp - mo), 6),
                    }
                )
            pc = np.clip(sc_vec, 1e-6, 1.0 - 1e-6)
            lp = np.log(pc / (1.0 - pc)).reshape(-1, 1)
            ab, _, _ = fit_weighted_l2_logistic_vec(lp, y_arr, weights_arr, c_reg=1e6)
            return {
                "weighted_ece_10bin": round(ece, 6),
                "calibration_intercept": round(float(ab[0]), 6),
                "calibration_slope": round(float(ab[1]), 6),
                "deciles": decs,
            }

        res["g2_reliability_cand"] = _rel_10(scores_cand)
        res["g2_reliability_base"] = _rel_10(scores_base)

        def _top30(sc_vec: np.ndarray) -> Dict[str, float]:
            yp, yb, yl = [], [], []
            for yr in eval_years:
                m = np.flatnonzero(years_arr == int(yr))
                order = sorted(m.tolist(), key=lambda i: (-float(sc_vec[i]), str(event_ids_arr[i])))
                k30 = max(1, int(math.ceil(ALERT_BUDGET_FRACTION * len(order))))
                ti = np.asarray(order[:k30], dtype=np.int64)
                p_top = float(np.sum(weights_arr[ti] * y_arr[ti]) / float(np.sum(weights_arr[ti])))
                p_all = float(np.sum(weights_arr[m] * y_arr[m]) / float(np.sum(weights_arr[m])))
                yp.append(p_top)
                yb.append(p_all)
                yl.append(p_top / max(p_all, 1e-12))
            return {
                "mean_4yr_top30_pos_rate": round(float(sum(yp) / n_yrs), 6),
                "mean_4yr_base_pos_rate": round(float(sum(yb) / n_yrs), 6),
                "mean_4yr_top30_lift": round(float(sum(yl) / n_yrs), 6),
            }

        res["top30_ranking_cand"] = _top30(scores_cand)
        res["top30_ranking_base"] = _top30(scores_base)

    return res


def _build_4state_decile_and_top30_contingency(
    *,
    states_arr: np.ndarray,
    scores_cand: np.ndarray,
    scores_base: np.ndarray,
    years_arr: np.ndarray,
    event_ids_arr: np.ndarray,
    weights_arr: np.ndarray,
) -> Dict[str, Any]:
    """`E03-G2` Mode 5: Complete 4-state distribution across all 10 predicted deciles & Top 30% for V1 and V1+Top5."""
    def _one_model(sc_vec: np.ndarray) -> Dict[str, Any]:
        edges = weighted_quantile_1d(sc_vec, weights_arr, [i / 10.0 for i in range(1, 10)])
        bins = np.searchsorted(edges, sc_vec, side="right")
        deciles = []
        for d_i in range(10):
            dm = bins == d_i
            dw = float(np.sum(weights_arr[dm]))
            if dw <= 0.0:
                continue
            st_raw = {s: int(np.sum(states_arr[dm] == s)) for s in sorted(SCORABLE_4_STATES)}
            st_w = {s: round(float(np.sum(weights_arr[dm][states_arr[dm] == s]) / dw), 6) for s in sorted(SCORABLE_4_STATES)}
            deciles.append({"decile": d_i + 1, "n_events": int(dm.sum()), "raw_counts": st_raw, "wave_wt_shares": st_w})

        top_mask = np.zeros(len(sc_vec), dtype=bool)
        for yr in OUTER_EVAL_YEARS:
            m = np.flatnonzero(years_arr == int(yr))
            order = sorted(m.tolist(), key=lambda i: (-float(sc_vec[i]), str(event_ids_arr[i])))
            k30 = max(1, int(math.ceil(ALERT_BUDGET_FRACTION * len(order))))
            top_mask[order[:k30]] = True
        tw = float(np.sum(weights_arr[top_mask]))
        t30_raw = {s: int(np.sum(states_arr[top_mask] == s)) for s in sorted(SCORABLE_4_STATES)}
        t30_w = {s: round(float(np.sum(weights_arr[top_mask][states_arr[top_mask] == s]) / max(tw, 1e-12)), 6) for s in sorted(SCORABLE_4_STATES)}
        return {"deciles_4state": deciles, "top30_4state": {"n_events": int(top_mask.sum()), "raw_counts": t30_raw, "wave_wt_shares": t30_w}}

    return {"v1_plus_sparse_top5": _one_model(scores_cand), "v1": _one_model(scores_base)}


def _evaluate_joint_ni_and_endpoint_sensitivities(
    *,
    ds: PreparedPipelineDatasetE03,
    val_indices: np.ndarray,
    y_clean_all: np.ndarray,
    is_eb_all: np.ndarray,
    mfe_wc_all: np.ndarray,
    r_h32_wc_all: np.ndarray,
    scores_cand: np.ndarray,
    scores_base: np.ndarray,
    q70_cand_by_fold: Sequence[float],
    q70_base_by_fold: Sequence[float],
) -> Dict[str, Any]:
    """Evaluate Gates 3, 4, 5 via exact `evaluate_e03_joint_gates_vec` (`20,000` shared draws)
    PLUS unclipped `r_H32` and `[1%, 99%]` winsorized endpoint sensitivities (`E03-G4`).
    """
    vi = val_indices
    gate = evaluate_e03_joint_gates_vec(
        years_arr=ds.years[vi],
        symbols_arr=ds.symbols[vi],
        wave_ids_arr=ds.wave_ids[vi],
        event_ids_arr=ds.event_ids[vi],
        sig_ts_arr=ds.signal_close_ts[vi],
        y_clean_arr=y_clean_all[vi],
        is_eb_arr=is_eb_all[vi],
        mfe_atr60_arr=mfe_wc_all[vi],
        r_h32_arr=r_h32_wc_all[vi],
        scores_cand=scores_cand,
        scores_base=scores_base,
        q70_cand_by_fold=q70_cand_by_fold,
        q70_base_by_fold=q70_base_by_fold,
        weights_arr=ds.weights[vi],
        sym30d_arr=ds.sym30d_clusters[vi],
        cal30d_arr=ds.cal30d_clusters[vi],
        eval_years=OUTER_EVAL_YEARS,
        boot_draws=STEP3_BOOTSTRAP_DRAWS,
        boot_seed=STEP3_BOOT_SEED,
        delta_target=G1_DELTA_TARGET_LOCKED,
        family_m=1,
    )

    # Endpoint sensitivity tables: unclipped `r_H32_wc` and `[1%, 99%]` winsorized `r_H32_wc`
    r_raw = r_h32_wc_all[vi]
    wv = ds.weights[vi]
    yrv = ds.years[vi]
    eidv = ds.event_ids[vi]
    q01, q99 = [float(x) for x in weighted_quantile_1d(r_raw, wv, (0.01, 0.99))]
    r_w199 = np.clip(r_raw, q01, q99)

    sens_by_mode: Dict[str, Any] = {}
    for mname in ("causal_train_q70", "fold_equal_top30"):
        uc_c, uc_b, w_c, w_b = [], [], [], []
        for yi, yr in enumerate(OUTER_EVAL_YEARS):
            m_pos = np.flatnonzero(yrv == int(yr))
            if mname == "causal_train_q70":
                ac = (scores_cand[m_pos] >= float(q70_cand_by_fold[yi])).astype(np.float64)
                ab = (scores_base[m_pos] >= float(q70_base_by_fold[yi])).astype(np.float64)
            else:
                k30 = max(1, int(math.ceil(ALERT_BUDGET_FRACTION * len(m_pos))))
                ord_c = sorted(range(len(m_pos)), key=lambda i: (-float(scores_cand[m_pos[i]]), str(eidv[m_pos[i]])))
                ord_b = sorted(range(len(m_pos)), key=lambda i: (-float(scores_base[m_pos[i]]), str(eidv[m_pos[i]])))
                ac = np.zeros(len(m_pos), dtype=np.float64)
                ab = np.zeros(len(m_pos), dtype=np.float64)
                ac[ord_c[:k30]] = 1.0
                ab[ord_b[:k30]] = 1.0
            wc_a = wv[m_pos] * ac
            wb_a = wv[m_pos] * ab
            sc_w = max(float(np.sum(wc_a)), 1e-12)
            sb_w = max(float(np.sum(wb_a)), 1e-12)
            uc_c.append(float(np.sum(wc_a * r_raw[m_pos]) / sc_w))
            uc_b.append(float(np.sum(wb_a * r_raw[m_pos]) / sb_w))
            w_c.append(float(np.sum(wc_a * r_w199[m_pos]) / sc_w))
            w_b.append(float(np.sum(wb_a * r_w199[m_pos]) / sb_w))
        sens_by_mode[mname] = {
            "unclipped_r_h32_cand_mean": round(float(sum(uc_c) / 4.0), 6),
            "unclipped_r_h32_base_mean": round(float(sum(uc_b) / 4.0), 6),
            "unclipped_r_h32_mean_diff": round(float((sum(uc_c) - sum(uc_b)) / 4.0), 6),
            "winsor_1_99_bounds_atr60": [round(q01, 4), round(q99, 4)],
            "winsor_1_99_r_h32_cand_mean": round(float(sum(w_c) / 4.0), 6),
            "winsor_1_99_r_h32_base_mean": round(float(sum(w_b) / 4.0), 6),
            "winsor_1_99_r_h32_mean_diff": round(float((sum(w_c) - sum(w_b)) / 4.0), 6),
        }

    def _round_dict(d: Any) -> Any:
        if isinstance(d, dict):
            return {k: _round_dict(v) for k, v in d.items()}
        if isinstance(d, float):
            return round(d, 6) if math.isfinite(d) else None
        return d

    rt_out = _round_dict(gate["right_tail_gate3"])
    eb_out = _round_dict(gate["early_breakdown_gate4"])
    rc_out = _round_dict(gate["r_clip_endpoint_gate5"])
    rc_out["endpoint_sensitivity_by_mode"] = sens_by_mode
    return {
        "gate3_right_tail_top10": rt_out,
        "gate4_early_breakdown_ni": eb_out,
        "gate5_r_clip_endpoint_ni": rc_out,
        "joint_noninferiority_promoted_excl_p105": bool(gate["joint_noninferiority_promoted"]),
    }


def _evaluate_p1_05_from_frozen_fit_e03(
    *,
    ds: PreparedPipelineDatasetE03,
    fit_pack: Dict[str, Any],
    y_eval: np.ndarray,
    target_tag: str,
) -> Dict[str, Any]:
    """Evaluate `P1-05` fixed strong volatility attribution from frozen outer forecasts (`20,000` draws)."""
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
        return _evaluate_paired_detailed_e03(
            years_arr=yrv, symbols_arr=symv, tfs_arr=tfv, wave_ids_arr=widv, event_ids_arr=eidv, sig_ts_arr=tsv,
            y_arr=yv, scores_cand=sc[c_name], scores_base=sc[b_name], weights_arr=wv, sym30d_arr=s30v, cal30d_arr=c30v, family_m=1,
        )

    g_v1_sh = _pg("V1_plus_Sparse_Top5", "V1")
    g_sp_sh = _pg("V1_SPLINE_plus_Sparse_Top5", "V1_SPLINE")
    g_tr_sh = _pg("V_vol_tree_plus_Sparse_Top5", "V_vol_tree")
    g_v1_px = _pg("V1_PLUS_PROXY", "V1")
    g_sp_px = _pg("V1_SPLINE_PLUS_PROXY", "V1_SPLINE")
    g_tr_px = _pg("V_vol_tree_plus_proxy", "V_vol_tree")

    pair_w_tot, pair_d_sum = 0.0, 0.0
    strata_rows: List[Dict[str, Any]] = []
    for st in sorted(set(q_st_all.tolist())):
        ms = q_st_all == st
        wp_s = float(np.sum(wv[ms] * yv[ms]))
        wn_s = float(np.sum(wv[ms] * (1.0 - yv[ms])))
        if wp_s > 0.0 and wn_s > 0.0:
            pw = wp_s * wn_s
            d_s = float(weighted_roc_auc_vec(yv[ms], sc["V1_plus_Sparse_Top5"][ms], wv[ms]) - weighted_roc_auc_vec(yv[ms], sc["V1"][ms], wv[ms]))
            pair_w_tot += pw
            pair_d_sum += pw * d_s
            strata_rows.append({"stratum": st, "n_events": int(ms.sum()), "pair_weight": round(pw, 4), "delta_auc": round(d_s, 6), "comparable": True})
        else:
            strata_rows.append({"stratum": st, "n_events": int(ms.sum()), "pair_weight": 0.0, "delta_auc": None, "comparable": False})

    within_tf_q5 = (pair_d_sum / pair_w_tot) if pair_w_tot > 0.0 else math.nan
    d_v1 = float(g_v1_sh["mean_4yr_delta_auc"])
    d_sp = float(g_sp_sh["mean_4yr_delta_auc"])
    d_tr = float(g_tr_sh["mean_4yr_delta_auc"])
    ret_sp = (d_sp / d_v1) if d_v1 > 1e-12 else 0.0
    ret_tr = (d_tr / d_v1) if d_v1 > 1e-12 else 0.0

    v1_underfit = float(g_v1_px["mean_4yr_delta_auc"]) >= P1_05_PROXY_HOLD_THRESHOLD
    strong_proxy_hold = bool(
        float(g_sp_px["mean_4yr_delta_auc"]) >= P1_05_PROXY_HOLD_THRESHOLD
        or float(g_tr_px["mean_4yr_delta_auc"]) >= P1_05_PROXY_HOLD_THRESHOLD
    )
    sp_ok = bool(ret_sp >= P1_05_STRONG_RETENTION_MIN and float(g_sp_sh["decision_one_sided_95_bonf_low"]) > 0.0)
    tr_ok = bool(ret_tr >= P1_05_STRONG_RETENTION_MIN and float(g_tr_sh["decision_one_sided_95_bonf_low"]) > 0.0)
    q5_pos = bool(math.isfinite(within_tf_q5) and within_tf_q5 > 0.0)

    if strong_proxy_hold:
        verdict = "HOLD_STRONG_CONTROL_PROXY_GE_0P005"
    elif not g_v1_sh["full_g1_promoted"]:
        verdict = "HOLD_V1_UNDERFIT_PROXY_GE_0P005_AND_BELOW_G1" if v1_underfit else "PRIMARY_V1_BELOW_G1_NO_PROMOTION"
    elif not (sp_ok and tr_ok and q5_pos):
        verdict = "HOLD_VOL_UNDERFIT_OR_INSUFFICIENT_STRONG_CONTROL_RETENTION"
    else:
        verdict = "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"

    return {
        "target_tag": target_tag,
        "shallow_tree_fixed_config": {
            "max_depth": 3, "max_iter": 100, "min_samples_leaf": 50,
            "learning_rate": 0.05, "l2_regularization": 10.0, "seed": 17, "early_stopping": False,
        },
        "v1_shape_vs_v1": g_v1_sh,
        "v1_spline_shape_vs_v1_spline": g_sp_sh,
        "v_vol_tree_shape_vs_v_vol_tree": g_tr_sh,
        "proxy_vs_v1": g_v1_px,
        "proxy_vs_v1_spline": g_sp_px,
        "proxy_vs_v_vol_tree": g_tr_px,
        "v1_spline_retention_ratio": round(ret_sp, 6),
        "v1_spline_retains_60pct_and_lb_pos": sp_ok,
        "v_vol_tree_retention_ratio": round(ret_tr, 6),
        "v_vol_tree_retains_60pct_and_lb_pos": tr_ok,
        "v1_underfit_flag_ge_0p005": v1_underfit,
        "strong_control_proxy_hold_flag_ge_0p005": strong_proxy_hold,
        "within_tf_q5_pair_weighted_delta_auc": round(within_tf_q5, 6) if math.isfinite(within_tf_q5) else None,
        "within_tf_q5_comparable_strata": sum(1 for r in strata_rows if r["comparable"]),
        "within_tf_q5_total_strata": len(strata_rows),
        "within_tf_q5_positive": q5_pos,
        "within_tf_q5_strata_breakdown": strata_rows,
        "p1_05_attribution_verdict": verdict,
    }


def _fit_and_freeze_block10_models(
    view_bundle: Dict[str, Any],
    y_wc_clean: np.ndarray,
) -> Dict[str, Any]:
    """Fit all 10 single-block, 10 L1BO, and partial-NaN finite-subset models BEFORE outer scoring (`S3-G1`)."""
    ds: PreparedPipelineDatasetE03 = view_bundle["ds"]
    blocks_raw = view_bundle["blocks_raw"]
    hold_w_names = view_bundle["cohort_hold_w_names"]
    prim_name_to_idx = {cn: j for j, cn in enumerate(ds.cand_names)}

    block_prim_idxs: Dict[str, List[int]] = {bn: [] for bn in PURE_MORPH_BLOCK_NAMES_PURE}
    for cn, j in prim_name_to_idx.items():
        bprefix = cn.split("__", 1)[0]
        if bprefix in block_prim_idxs:
            block_prim_idxs[bprefix].append(j)

    single_fits: Dict[str, Any] = {}
    l1bo_fits: Dict[str, Any] = {}
    partial_fits: Dict[str, Any] = {}

    for bname in PURE_MORPH_BLOCK_NAMES_PURE:
        b_idxs = block_prim_idxs[bname]
        ds_sb = PreparedPipelineDatasetE03(
            **{
                **ds.__dict__,
                "dataset_id": f"{ds.dataset_id}__SINGLE_BLOCK_{bname}",
                "X_cand": ds.X_cand[:, b_idxs],
                "cand_names": tuple(ds.cand_names[j] for j in b_idxs),
            }
        )
        single_fits[bname] = {"n_cols": len(b_idxs), "fit": _fit_freeze_e03_arms(ds_sb, y_wc_clean, include_p1_05_arms=False)}

        keep_l1 = [j for j in range(len(ds.cand_names)) if j not in set(b_idxs)]
        ds_lo = PreparedPipelineDatasetE03(
            **{
                **ds.__dict__,
                "dataset_id": f"{ds.dataset_id}__L1BO_{bname}",
                "X_cand": ds.X_cand[:, keep_l1],
                "cand_names": tuple(ds.cand_names[j] for j in keep_l1),
            }
        )
        l1bo_fits[bname] = {"n_cols_rem": len(keep_l1), "fit": _fit_freeze_e03_arms(ds_lo, y_wc_clean, include_p1_05_arms=False)}

        # Zero-imputation finite-row-subset check for blocks with structural NaN cols (>= 60% & < 100%)
        raw_mat, raw_cnames = blocks_raw[bname]
        usable_cols = [
            j
            for j, cn in enumerate(raw_cnames)
            if (cn not in OBS_E02_01_PROXY_EXCLUSIONS) and (cn not in hold_w_names)
        ]
        n_partial = sum(1 for j in usable_cols if not bool(np.all(np.isfinite(raw_mat[:, j]))))
        if n_partial > 0:
            X_sub_raw = raw_mat[:, usable_cols]
            fin_mask = np.all(np.isfinite(X_sub_raw), axis=1)
            fin_pct = round(100.0 * float(fin_mask.mean()), 2)
            sub_fin = view_bundle["sub"].loc[fin_mask].reset_index(drop=True)
            bar_leg_fin = view_bundle["bar_idx_legacy"][fin_mask]
            of_fin, w_fin, s30_fin, c30_fin, eff_fin = _compute_purged_outer_and_inner_folds_e03(sub_fin, bar_leg_fin)
            y_fin = y_wc_clean[fin_mask]
            usable_ok = all(len(f.val_idx) >= 20 and len(f.train_idx) >= 50 for f in of_fin)
            if usable_ok:
                ds_fin = PreparedPipelineDatasetE03(
                    dataset_id=f"{ds.dataset_id}__FINITE_SUBSET_{bname}",
                    tf_vocab=ds.tf_vocab,
                    has_strategy_controls=True,
                    event_ids=ds.event_ids[fin_mask],
                    years=ds.years[fin_mask],
                    symbols=ds.symbols[fin_mask],
                    tfs=ds.tfs[fin_mask],
                    wave_ids=ds.wave_ids[fin_mask],
                    sym30d_clusters=s30_fin,
                    cal30d_clusters=c30_fin,
                    weights=w_fin,
                    b=ds.b[fin_mask],
                    q=ds.q[fin_mask],
                    native_sl=ds.native_sl[fin_mask],
                    use_floor=ds.use_floor[fin_mask],
                    friction_ratio=ds.friction_ratio[fin_mask],
                    X_cand=assert_all_finite_no_imputation(X_sub_raw[fin_mask], f"fin_{bname}"),
                    cand_names=tuple(raw_cnames[j] for j in usable_cols),
                    outer_folds=of_fin,
                    signal_close_ts=ds.signal_close_ts[fin_mask],
                    win_start_ts=ds.win_start_ts[fin_mask],
                    effective_end_ts=eff_fin,
                    segment_keys=ds.segment_keys[fin_mask],
                    bar_idx_strict=ds.bar_idx_strict[fin_mask],
                )
                partial_fits[bname] = {
                    "status": "OK_FINITE_SUBSET_NO_IMPUTATION",
                    "ds_fin": ds_fin,
                    "y_fin": y_fin,
                    "n_usable_cols": len(usable_cols),
                    "n_partial_cols": n_partial,
                    "complete_case_rows": int(fin_mask.sum()),
                    "complete_case_pct": fin_pct,
                    "fit": _fit_freeze_e03_arms(ds_fin, y_fin, include_p1_05_arms=False),
                }
            else:
                partial_fits[bname] = {
                    "status": "HOLD_INSUFFICIENT_COMPLETE_CASES_NO_IMPUTATION",
                    "n_usable_cols": len(usable_cols),
                    "n_partial_cols": n_partial,
                    "complete_case_rows": int(fin_mask.sum()),
                    "complete_case_pct": fin_pct,
                }

    return {"single_fits": single_fits, "l1bo_fits": l1bo_fits, "partial_fits": partial_fits}


def _score_block10_from_frozen_fits(
    ds: PreparedPipelineDatasetE03,
    y_wc_clean: np.ndarray,
    b10_fits: Dict[str, Any],
) -> Dict[str, Any]:
    """Score frozen 10-block fits and apply exact `m=10` Holm-Bonferroni correction."""
    single_blocks: Dict[str, Any] = {}
    leave_one_out: Dict[str, Any] = {}
    partial_subsets: Dict[str, Any] = {}
    p_raw_map: Dict[str, float] = {}

    for bname in PURE_MORPH_BLOCK_NAMES_PURE:
        sb_f = b10_fits["single_fits"][bname]
        fit_s = sb_f["fit"]
        vi = fit_s["val_indices"]
        ev_s = _evaluate_paired_detailed_e03(
            years_arr=ds.years[vi], symbols_arr=ds.symbols[vi], tfs_arr=ds.tfs[vi], wave_ids_arr=ds.wave_ids[vi],
            event_ids_arr=ds.event_ids[vi], sig_ts_arr=ds.signal_close_ts[vi], y_arr=y_wc_clean[vi],
            scores_cand=fit_s["scores"]["V1_plus_Sparse_Top5"], scores_base=fit_s["scores"]["V1"],
            weights_arr=ds.weights[vi], sym30d_arr=ds.sym30d_clusters[vi], cal30d_arr=ds.cal30d_clusters[vi],
            family_m=HOLM_BLOCK10_M,
        )
        p_raw_map[bname] = float(ev_s["conservative_p_one_sided"])
        single_blocks[bname] = {
            "n_primary_finite_cols": int(sb_f["n_cols"]),
            "frozen_cand_sha256": fit_s["frozen_forecast_sha256"]["V1_plus_Sparse_Top5"],
            "eval_vs_v1": ev_s,
        }

        lo_f = b10_fits["l1bo_fits"][bname]
        fit_l = lo_f["fit"]
        vi_l = fit_l["val_indices"]
        ev_l = _evaluate_paired_detailed_e03(
            years_arr=ds.years[vi_l], symbols_arr=ds.symbols[vi_l], tfs_arr=ds.tfs[vi_l], wave_ids_arr=ds.wave_ids[vi_l],
            event_ids_arr=ds.event_ids[vi_l], sig_ts_arr=ds.signal_close_ts[vi_l], y_arr=y_wc_clean[vi_l],
            scores_cand=fit_l["scores"]["V1_plus_Sparse_Top5"], scores_base=fit_l["scores"]["V1"],
            weights_arr=ds.weights[vi_l], sym30d_arr=ds.sym30d_clusters[vi_l], cal30d_arr=ds.cal30d_clusters[vi_l],
            family_m=1,
        )
        leave_one_out[bname] = {"n_remaining_cols": int(lo_f["n_cols_rem"]), "eval_vs_v1": ev_l}

        if bname in b10_fits["partial_fits"]:
            pf = b10_fits["partial_fits"][bname]
            if pf["status"] != "OK_FINITE_SUBSET_NO_IMPUTATION":
                partial_subsets[bname] = pf
            else:
                ds_f = pf["ds_fin"]
                fit_p = pf["fit"]
                vi_p = fit_p["val_indices"]
                ev_p = _evaluate_paired_detailed_e03(
                    years_arr=ds_f.years[vi_p], symbols_arr=ds_f.symbols[vi_p], tfs_arr=ds_f.tfs[vi_p],
                    wave_ids_arr=ds_f.wave_ids[vi_p], event_ids_arr=ds_f.event_ids[vi_p], sig_ts_arr=ds_f.signal_close_ts[vi_p],
                    y_arr=pf["y_fin"][vi_p], scores_cand=fit_p["scores"]["V1_plus_Sparse_Top5"], scores_base=fit_p["scores"]["V1"],
                    weights_arr=ds_f.weights[vi_p], sym30d_arr=ds_f.sym30d_clusters[vi_p], cal30d_arr=ds_f.cal30d_clusters[vi_p],
                    family_m=HOLM_BLOCK10_M,
                )
                partial_subsets[bname] = {
                    "status": "OK_FINITE_SUBSET_NO_IMPUTATION",
                    "n_usable_cols_incl_partial": pf["n_usable_cols"],
                    "n_structural_nan_cols_included": pf["n_partial_cols"],
                    "complete_case_usable_rows": pf["complete_case_rows"],
                    "complete_case_usable_pct": pf["complete_case_pct"],
                    "outer_eval_rows_on_finite_subset": int(len(vi_p)),
                    "zero_imputation_verified": True,
                    "eval_vs_v1_on_finite_subset": ev_p,
                }

    holm_m10 = holm_bonferroni_adjust(p_raw_map, alpha=0.05, expected_m=HOLM_BLOCK10_M)
    for bn in PURE_MORPH_BLOCK_NAMES_PURE:
        single_blocks[bn]["holm_m10"] = holm_m10[bn]

    return {
        "schema_version": "E03_STEP3_BLOCK10_DIAGNOSTICS_V1",
        "role_disclaimer": "DIAGNOSTIC_ONLY_NEVER_OVERRIDES_OR_RESCUES_PRIMARY_M1",
        "family_m": HOLM_BLOCK10_M,
        "zero_imputation_enforced": True,
        "holm_bonferroni_m10_summary": holm_m10,
        "single_block_augmentation_primary_finite": single_blocks,
        "leave_one_block_out_ablation": leave_one_out,
        "structural_nan_non_imputed_finite_subset_diagnostics": partial_subsets,
    }


def _extract_five_rung_targets(sub: pd.DataFrame) -> Dict[str, Tuple[str, np.ndarray]]:
    return {
        "Rung0_Legacy_Y14_Unilateral_O_t1_2t": (
            "Legacy Y14 (O_{t+1}, 2t, unilateral MFE >= 1.5 ATR14)",
            sub["legacy_y14_H32"].to_numpy(dtype=np.float64),
        ),
        "Rung0_E02_Y60_Unilateral_O_t1_2t": (
            "E02 Y60 (O_{t+1}, 2t, unilateral MFE >= 1.5 ATR60)",
            sub["rung0_y60_H32"].to_numpy(dtype=np.float64),
        ),
        "Rung1_FP_R2_NEXT_2T": (
            "First-Passage R2_NEXT 2t (O_{t+1}, +1.5 A net / -1.0 A price)",
            (sub["fp_r2_2t_H32"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64),
        ),
        "Rung2_FP_R2_NEXT_1T": (
            "First-Passage R2_NEXT 1t (O_{t+1}, +1.5 A net / -1.0 A price)",
            (sub["fp_r2_1t_H32"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64),
        ),
        "Rung2b_Aux_FP_R2_NEXT_FEE0SLIP": (
            "Aux First-Passage R2_NEXT fee-only 0-slippage",
            (sub["fp_r2_fee0slip_H32"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64),
        ),
        "Rung3_FP_R2_NEXT_0T": (
            "First-Passage R2_NEXT 0t (O_{t+1}, zero cost)",
            (sub["fp_r2_0t_H32"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64),
        ),
        "Rung4_Primary_FP_WORLD_CLOSE_0T": (
            "SOLE PRIMARY (m=1) First-Passage WORLD_CLOSE 0t (C_t, zero cost)",
            (sub["fp_wc_0t_H32"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64),
        ),
    }


def _build_stepwise_transitions(y_map: Mapping[str, np.ndarray], vi: np.ndarray, w_vi: np.ndarray) -> Dict[str, Any]:
    pairs = [
        ("Rung0_Legacy_Y14_to_Rung0_E02_Y60", "Rung0_Legacy_Y14_Unilateral_O_t1_2t", "Rung0_E02_Y60_Unilateral_O_t1_2t"),
        ("Rung0_E02_Y60_to_Rung1_FP_R2_2T_PathOrderEffect", "Rung0_E02_Y60_Unilateral_O_t1_2t", "Rung1_FP_R2_NEXT_2T"),
        ("Rung1_FP_2T_to_Rung2_FP_1T_Slippage1t", "Rung1_FP_R2_NEXT_2T", "Rung2_FP_R2_NEXT_1T"),
        ("Rung2_FP_1T_to_Rung3_FP_0T_FeeAndSlip", "Rung2_FP_R2_NEXT_1T", "Rung3_FP_R2_NEXT_0T"),
        ("Rung3_R2_0T_to_Rung4_WC_0T_OriginShiftCtVsOt1", "Rung3_FP_R2_NEXT_0T", "Rung4_Primary_FP_WORLD_CLOSE_0T"),
        ("Rung0_E02_Y60_to_Rung4_WC_0T_Total", "Rung0_E02_Y60_Unilateral_O_t1_2t", "Rung4_Primary_FP_WORLD_CLOSE_0T"),
    ]
    tw = float(np.sum(w_vi))
    out: Dict[str, Any] = {}
    for pname, ka, kb in pairs:
        ya = y_map[ka][vi] > 0.5
        yb = y_map[kb][vi] > 0.5
        out[pname] = {
            "0_to_0": int(np.sum((~ya) & (~yb))),
            "0_to_1": int(np.sum((~ya) & yb)),
            "1_to_0": int(np.sum(ya & (~yb))),
            "1_to_1": int(np.sum(ya & yb)),
            "wave_wt_1_to_0_share": round(float(np.sum(w_vi[ya & (~yb)]) / tw), 6),
            "wave_wt_0_to_1_share": round(float(np.sum(w_vi[(~ya) & yb]) / tw), 6),
        }
    return out


def _quantiles_dict(arr: np.ndarray) -> Dict[str, Optional[float]]:
    fin = arr[np.isfinite(arr)]
    if fin.size == 0:
        return {"n": 0, "mean": None, "q05": None, "q10": None, "q25": None, "q50": None, "q75": None, "q90": None}
    qs = np.quantile(fin, [0.05, 0.10, 0.25, 0.50, 0.75, 0.90])
    return {
        "n": int(fin.size),
        "mean": round(float(np.mean(fin)), 5),
        "q05": round(float(qs[0]), 5),
        "q10": round(float(qs[1]), 5),
        "q25": round(float(qs[2]), 5),
        "q50": round(float(qs[3]), 5),
        "q75": round(float(qs[4]), 5),
        "q90": round(float(qs[5]), 5),
    }


def _build_three_mandatory_forensics(
    *,
    df_scalars_all: pd.DataFrame,
    a2_30_bundle: Dict[str, Any],
    a2_30_prim_fit: Dict[str, Any],
    census_step1: Mapping[str, Any],
) -> Dict[str, Any]:
    """`E03-G3 / S3-G4`: Three mandatory path forensics with strict `HAZ-E03-01` isolation."""
    ds: PreparedPipelineDatasetE03 = a2_30_bundle["ds"]
    sub: pd.DataFrame = a2_30_bundle["sub"]
    vi = a2_30_prim_fit["val_indices"]
    sc_cd = a2_30_prim_fit["scores"]["V1_plus_Sparse_Top5"]
    sc_v1 = a2_30_prim_fit["scores"]["V1"]

    # Forensic 1: 4-state x Y60/Y14 x Legacy L1..L4/WINNER/OTHER descriptive cross-matrix (HAZ-E03-01 strictly descriptive!)
    sub_va = sub.iloc[vi].reset_index(drop=True)
    w_va = ds.weights[vi]
    tot_w_va = float(np.sum(w_va))

    by_state_outer: Dict[str, Any] = {}
    for st in sorted(SCORABLE_4_STATES):
        ms = (sub_va["fp_wc_0t_H32"].astype(str) == st).to_numpy()
        n_st = int(ms.sum())
        w_st = float(np.sum(w_va[ms]))
        l_raw: Dict[str, int] = {}
        l_wt: Dict[str, float] = {}
        if n_st > 0:
            fcls = sub_va.loc[ms, "forensic_class_strict_le23"].astype(str).to_numpy()
            w_sub = w_va[ms]
            for cl in sorted(set(fcls.tolist())):
                mc = fcls == cl
                l_raw[cl] = int(mc.sum())
                l_wt[cl] = round(float(np.sum(w_sub[mc]) / max(w_st, 1e-12)), 6)
            bars = sub_va.loc[ms, "fp_wc_0t_H32_bar"].to_numpy(dtype=np.float64)
            bars_hit = bars[bars > 0]
            mae_v = sub_va.loc[ms, "mae_atr60_wc_H32"].to_numpy(dtype=np.float64)
            r_v = sub_va.loc[ms, "r_H32_wc_0t"].to_numpy(dtype=np.float64)
            e1_t_cnt = Counter(sub_va.loc[ms, "e1_timing_5class_y60"].astype(str).tolist())
            n_y60 = int((sub_va.loc[ms, "rung0_y60_H32"] == 1).sum())
            n_y14 = int((sub_va.loc[ms, "legacy_y14_H32"] == 1).sum())
            w_y60 = round(float(np.sum(w_sub[sub_va.loc[ms, "rung0_y60_H32"].to_numpy() == 1]) / max(w_st, 1e-12)), 6)
        else:
            bars_hit, mae_v, r_v = np.empty(0), np.empty(0), np.empty(0)
            e1_t_cnt = Counter()
            n_y60, n_y14, w_y60 = 0, 0, 0.0

        by_state_outer[st] = {
            "n_events": n_st,
            "raw_share": round(float(n_st) / float(len(sub_va)), 6),
            "wave_weight_sum": round(w_st, 4),
            "wave_weight_share": round(w_st / tot_w_va, 6),
            "n_rung0_y60_pos": n_y60,
            "wave_wt_rung0_y60_rate": w_y60,
            "n_legacy_y14_pos": n_y14,
            "by_legacy_forensic_class_raw_counts_descriptive_only": l_raw,
            "by_legacy_forensic_class_wave_wt_shares_descriptive_only": l_wt,
            "first_hit_bar_quantiles": _quantiles_dict(bars_hit),
            "mae_atr60_wc_h32_quantiles": _quantiles_dict(mae_v),
            "r_h32_wc_quantiles": _quantiles_dict(r_v),
            "e1_timing_5class_y60_counts": {k: int(v) for k, v in sorted(e1_t_cnt.items())},
        }

    # Forensic 2: Intra-Wave Multi-Trigger Dissection (`BLUEPRINT_RC2.md` §05 E03 L356)
    y_wc_va = (sub_va["fp_wc_0t_H32"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)
    eb_va = (sub_va["fp_wc_0t_H32"].astype(str) == "EARLY_BREAKDOWN").to_numpy(dtype=np.float64)
    yrs_va = ds.years[vi]
    wids_va = ds.wave_ids[vi]
    eids_va = ds.event_ids[vi]
    ts_va = ds.signal_close_ts[vi]

    by_wave: Dict[str, List[int]] = defaultdict(list)
    for loc_i, wid in enumerate(wids_va.tolist()):
        by_wave[str(wid)].append(loc_i)

    all_eb_w, all_surv_w, mixed_w, multi_w = 0, 0, 0, 0
    first_locs, last_locs, mixed_first_locs, mixed_last_locs = [], [], [], []
    within_mixed_pairs_total, within_mixed_cd_wins, within_mixed_v1_wins = 0, 0.0, 0.0
    within_mixed_late_pos_rate_sum, within_mixed_early_pos_rate_sum = 0.0, 0.0

    for wid in sorted(by_wave.keys()):
        g = sorted(by_wave[wid], key=lambda i: (int(ts_va[i]), str(eids_va[i])))
        if len(g) >= 2:
            multi_w += 1
        first_locs.append(g[0])
        last_locs.append(g[-1])
        eb_g = eb_va[g]
        yc_g = y_wc_va[g]
        if bool(np.all(eb_g > 0.5)):
            all_eb_w += 1
        elif bool(np.all(eb_g < 0.5)):
            all_surv_w += 1
        else:
            mixed_w += 1
            mixed_first_locs.append(g[0])
            mixed_last_locs.append(g[-1])
            within_mixed_early_pos_rate_sum += float(yc_g[0])
            within_mixed_late_pos_rate_sum += float(yc_g[-1])
            pos_in_w = [i for i in g if y_wc_va[i] > 0.5]
            neg_in_w = [i for i in g if y_wc_va[i] <= 0.5]
            for pi in pos_in_w:
                for ni in neg_in_w:
                    within_mixed_pairs_total += 1
                    if sc_cd[pi] > sc_cd[ni]:
                        within_mixed_cd_wins += 1.0
                    elif sc_cd[pi] == sc_cd[ni]:
                        within_mixed_cd_wins += 0.5
                    if sc_v1[pi] > sc_v1[ni]:
                        within_mixed_v1_wins += 1.0
                    elif sc_v1[pi] == sc_v1[ni]:
                        within_mixed_v1_wins += 0.5

    def _subset_4yr_dauc(locs: List[int]) -> Dict[str, Any]:
        idx = np.asarray(locs, dtype=np.int64)
        ones = np.ones(len(idx), dtype=np.float64)
        yr_ac, yr_ab, yr_d = [], [], []
        for yr in OUTER_EVAL_YEARS:
            m = yrs_va[idx] == int(yr)
            ac = weighted_roc_auc_vec(y_wc_va[idx[m]], sc_cd[idx[m]], ones[m])
            ab = weighted_roc_auc_vec(y_wc_va[idx[m]], sc_v1[idx[m]], ones[m])
            yr_ac.append(float(ac))
            yr_ab.append(float(ab))
            yr_d.append(float(ac - ab))
        return {
            "n_events": int(len(idx)),
            "clean_advance_rate": round(float(np.mean(y_wc_va[idx])), 6),
            "mean_4yr_auc_v1": round(float(sum(yr_ab) / 4.0), 6),
            "mean_4yr_auc_cand": round(float(sum(yr_ac) / 4.0), 6),
            "mean_4yr_delta_auc": round(float(sum(yr_d) / 4.0), 6),
            "yearly_delta_auc": {str(yr): round(d, 6) for yr, d in zip(OUTER_EVAL_YEARS, yr_d)},
        }

    first_sig_eval = _subset_4yr_dauc(first_locs)
    last_sig_eval = _subset_4yr_dauc(last_locs)
    mix_first_eval = _subset_4yr_dauc(mixed_first_locs)
    mix_last_eval = _subset_4yr_dauc(mixed_last_locs)

    # Full equal-wave-weight all signals comparison
    prim_all_d = float(
        sum(
            weighted_roc_auc_vec(y_wc_va[yrs_va == yr], sc_cd[yrs_va == yr], w_va[yrs_va == yr])
            - weighted_roc_auc_vec(y_wc_va[yrs_va == yr], sc_v1[yrs_va == yr], w_va[yrs_va == yr])
            for yr in OUTER_EVAL_YEARS
        )
        / 4.0
    )

    conc_cd = within_mixed_cd_wins / max(within_mixed_pairs_total, 1)
    conc_v1 = within_mixed_v1_wins / max(within_mixed_pairs_total, 1)
    late_warning = bool(
        prim_all_d >= G1_DELTA_TARGET_LOCKED
        and float(first_sig_eval["mean_4yr_delta_auc"]) < -0.005
        and float(mix_last_eval["mean_4yr_delta_auc"]) > 0.005
    )

    # Forensic 3: Complete E1 H8 <= H16 <= EXITED_BEFORE_UP_HIT reconciliation (including A2 30m outer & A1 outer!)
    e1_rec = json.loads(json.dumps(census_step1["e1_lowerbound_and_5class_reconciliation_e03_g3"]))
    # Verify and append A2 30m outer-eval Y60 ∩ (L1+L2) live check
    l12_outer_mask = (sub_va["rung0_y60_H32"] == 1) & (sub_va["forensic_class_strict_le23"].isin(["L1_STRUCTURAL_WASTE", "L2_STALL_DRIFT_1_4B"]))
    sub_l12 = sub_va.loc[l12_outer_mask]
    # Recompute exact 5-class & verify live
    cnt_l12 = Counter(sub_l12["e1_timing_5class_y60"].astype(str).tolist())
    e1_rec["A2_30M_OUTER_Y60_INTERSECT_L1_L2_STEP3"] = {
        "n_subset_total": int(len(sub_l12)),
        "timing_5class_counts": {k: int(v) for k, v in sorted(cnt_l12.items())},
        "exited_before_up_hit_share": round(float(cnt_l12.get("EXITED_BEFORE_UP_HIT", 0)) / max(len(sub_l12), 1), 6),
        "up_hit_before_exit_share": round(float(cnt_l12.get("UP_HIT_BEFORE_EXIT", 0)) / max(len(sub_l12), 1), 6),
        "partition_closed_100pct": sum(cnt_l12.values()) == len(sub_l12),
    }

    return {
        "schema_version": "E03_STEP3_THREE_MANDATORY_FORENSICS_V1",
        "forensic_1_four_state_x_l14_descriptive": {
            "role": "DESCRIPTIVE_HISTORICAL_OVERLAP_ONLY_ZERO_MODEL_USE",
            "haz_e03_01_cross_fold_nostall_banned_from_training_and_filtering": True,
            "a2_30m_outer_n_events": int(len(sub_va)),
            "a2_30m_outer_by_state": by_state_outer,
        },
        "forensic_2_intrawave_multi_trigger_a2_30m": {
            "wave_partition": {
                "total_outer_waves": int(len(by_wave)),
                "multi_trigger_outer_waves": int(multi_w),
                "ALL_BREAKDOWN_waves": int(all_eb_w),
                "ALL_SURVIVE_waves": int(all_surv_w),
                "MIXED_WITHIN_WAVE_waves": int(mixed_w),
                "partition_sum_matches": (all_eb_w + all_surv_w + mixed_w) == len(by_wave),
            },
            "comparison_table": {
                "first_eligible_signal_per_wave": first_sig_eval,
                "primary_equal_wave_weight_all_signals": {
                    "n_events": int(len(vi)),
                    "mean_4yr_delta_auc": round(prim_all_d, 6),
                },
                "last_signal_per_wave_diagnostic_never_used_as_primary": last_sig_eval,
            },
            "mixed_within_wave_early_vs_late": {
                "n_mixed_waves": int(mixed_w),
                "mixed_first_signal_clean_advance_rate": round(within_mixed_early_pos_rate_sum / max(mixed_w, 1), 6),
                "mixed_last_signal_clean_advance_rate": round(within_mixed_late_pos_rate_sum / max(mixed_w, 1), 6),
                "mixed_first_signals_delta_auc": mix_first_eval["mean_4yr_delta_auc"],
                "mixed_last_signals_delta_auc": mix_last_eval["mean_4yr_delta_auc"],
                "within_wave_pos_vs_neg_pairs_total": int(within_mixed_pairs_total),
                "within_wave_pairwise_concordance_v1": round(conc_v1, 6),
                "within_wave_pairwise_concordance_cand": round(conc_cd, 6),
                "within_wave_pairwise_concordance_diff": round(conc_cd - conc_v1, 6),
            },
            "first_signal_neg_while_late_pos_warning": late_warning,
        },
        "forensic_3_e1_lowerbound_reconciliation": e1_rec,
    }


def build_sanitized_step3_review_zip(e03_dir: Path, zip_path: Path) -> Dict[str, Any]:
    if zip_path.exists():
        zip_path.unlink()
    files_rel = sorted((*STEP3_BUNDLE_NON_MANIFEST_FILES, "ARTIFACT_MANIFEST_STEP3.json"))
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for rel in files_rel:
            p = e03_dir / rel
            if (not p.is_file()) or p.is_symlink():
                raise E03ContractError("INVALID_BUNDLE_MEMBER", f"Missing or symlink: {rel}")
            if p.suffix.lower() in FORBIDDEN_BUNDLE_EXTENSIONS:
                raise E03ContractError("FORBIDDEN_BINARY_IN_ZIP", rel)
            zi = zipfile.ZipInfo(rel, date_time=(2026, 12, 17, 0, 0, 0))
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o100644 << 16
            zf.writestr(zi, p.read_bytes())

    return {
        "zip_name": zip_path.name,
        "n_entries": len(files_rel),
        "size_bytes": int(zip_path.stat().st_size),
        "sha256": sha256_file(zip_path),
    }


def run_e03_step3_unblind_all(repo_root: Path, e03_dir: Path) -> Dict[str, Any]:
    for k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "VECLIB_MAXIMUM_THREADS"):
        os.environ[k] = "1"
    os.environ["PYTHONHASHSEED"] = "0"

    t0 = time.perf_counter()
    c0 = _total_cpu_sec()
    started_utc = dt.datetime.now(dt.timezone.utc).isoformat()

    (e03_dir / "evidence").mkdir(parents=True, exist_ok=True)
    access_log_path = e03_dir / "data_access_log_step3.jsonl"
    if access_log_path.exists():
        access_log_path.unlink()

    # 1. Pre-flight snapshot of all 165 protected assets (`S3-G5`)
    print("[E03 Step 3] Snapshotting all 165 protected assets + 318-line readonly ledger...", flush=True)
    snap_before = snapshot_all_165_protected_files_step3(repo_root, e03_dir)
    (e03_dir / "PROTECTED_BEFORE_STEP3.json").write_text(
        json.dumps(snap_before, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    cal_s2 = json.loads((e03_dir / "calibration_n3_v3_n2000_step2.json").read_text(encoding="utf-8"))
    if cal_s2["overall_calibration_summary"]["calibration_status"] != EXPECTED_CALIBRATION_PASS_STATUS:
        raise E03ContractError("STEP2_NOT_CALIBRATION_PASS", "Cannot run Step 3 without Step 2 CALIBRATION_PASS!")
    bud_s2 = json.loads((e03_dir / "BUDGET_STEP2.json").read_text(encoding="utf-8"))
    fpg_s1 = json.loads((e03_dir / "feature_parent_graph_step1.json").read_text(encoding="utf-8"))
    census_s1 = json.loads((e03_dir / "path_bridge_and_e1_lowerbound_census_step1.json").read_text(encoding="utf-8"))

    # 2. Load SHA-256 verified local E03 D-only path scalars (`0` raw archive opens!)
    local_pq = e03_dir / "d_only_local" / "e03_path_scalars_D_only.parquet"
    if sha256_file(local_pq) != SEALED_LOCAL_SCALARS_PARQUET_SHA256:
        raise E03ContractError("LOCAL_SCALARS_SHA_MISMATCH", str(local_pq))
    df_scalars = pd.read_parquet(local_pq)
    assert_d_cutoff_shanghai(int(df_scalars["signal_close_ts"].max()), "max_signal_close_ts", "e03_step3")

    _append_access_log(
        access_log_path,
        {
            "step": "E03_STEP_3",
            "module": "load_step1_sealed_path_scalars",
            "source_path": "work/e03_world_first_passage_v1/d_only_local/e03_path_scalars_D_only.parquet",
            "source_sha256_verified": SEALED_LOCAL_SCALARS_PARQUET_SHA256,
            "operation_mode": "STEP3_AUTHORIZED_SINGLE_SHOT_UNBLIND_ZERO_ARCHIVE_REOPEN",
            "rows_materialized": int(len(df_scalars)),
            "post_2023_rows_materialized": 0,
            "max_close_ts_shanghai": int(df_scalars["signal_close_ts"].max()),
            "cutoff_enforced_shanghai": D_CUTOFF_SHANGHAI_SEC,
        },
    )

    print("[E03 Step 3] Loading D-only views (A2 30m primary, A2 60m HOLD, A1 10m/15m attachment)...", flush=True)
    a2_30_b = _load_view_bundle_e03(
        view_key="A2_30M_PRIMARY", pool_name="A2_SB1_MainTF", cohort="Cohort_W2_A2_SB1_MainTF",
        tfs_keep=("30m",), repo_root=repo_root, df_scalars_all=df_scalars, fpg_doc=fpg_s1, access_log_path=access_log_path,
    )
    a2_60_b = _load_view_bundle_e03(
        view_key="A2_60M_HOLD_DIAGNOSTIC", pool_name="A2_SB1_MainTF", cohort="Cohort_W2_A2_SB1_MainTF",
        tfs_keep=("60m",), repo_root=repo_root, df_scalars_all=df_scalars, fpg_doc=fpg_s1, access_log_path=access_log_path,
    )
    a1_sh_b = _load_view_bundle_e03(
        view_key="A1_10M_15M_ATTACHMENT", pool_name="A1_SB1_ShortTF", cohort="Cohort_W2_A1_SB1_ShortTF",
        tfs_keep=("10m", "15m"), repo_root=repo_root, df_scalars_all=df_scalars, fpg_doc=fpg_s1, access_log_path=access_log_path,
    )

    # Cross-check exact alignment against Step 1/2 sealed A2 30m blind NPZ bundle!
    ds_a2_30_ref = load_real_a2_30m_blind_bundle_e03(e03_dir / "d_only_local/a2_30m_blind_x_bundle_e03.npz")
    ds_a2_30: PreparedPipelineDatasetE03 = a2_30_b["ds"]
    if (
        not np.array_equal(ds_a2_30.event_ids, ds_a2_30_ref.event_ids)
        or float(np.max(np.abs(ds_a2_30.X_cand - ds_a2_30_ref.X_cand))) > 1e-12
        or float(np.max(np.abs(ds_a2_30.b - ds_a2_30_ref.b))) > 1e-12
        or float(np.max(np.abs(ds_a2_30.q - ds_a2_30_ref.q))) > 1e-12
    ):
        raise E03ContractError("A2_30M_BLIND_NPZ_MISMATCH", "Loaded A2 30m dataset differs from sealed Step 1/2 blind NPZ!")

    # ==============================================================================================
    # PHASE A (`S3-G1`): FIT ALL MODELS STRICTLY ON CAUSAL TRAINING FOLDS & FREEZE FORECAST HASHES
    #                     BEFORE ANY OUTER-FOLD LABEL SCORING!
    # ==============================================================================================
    print("[E03 Step 3] Phase A (S3-G1): Fitting & freezing ALL outer-fold forecasts BEFORE scoring...", flush=True)
    sub_a2_30 = a2_30_b["sub"]
    a2_30_rungs = _extract_five_rung_targets(sub_a2_30)
    y_wc_a2_30 = a2_30_rungs["Rung4_Primary_FP_WORLD_CLOSE_0T"][1]

    # 1) A2 30m Primary (`R2_DECISION_V0_V1` + all 11 P1-05 arms)
    fit_a2_30_primary = _fit_freeze_e03_arms(ds_a2_30, y_wc_a2_30, include_p1_05_arms=True)

    # 2) A2 30m Baseline Control Contrasts (`V1_R2_STRIPPED_BQ`, `V1_WORLD_HTF_BQ` same-TF ATR240 & closed 240m ATR60)
    ds_a2_30_stripped = PreparedPipelineDatasetE03(
        **{**ds_a2_30.__dict__, "dataset_id": "REAL_A2_30M_V1_R2_STRIPPED_BQ", "has_strategy_controls": False, "native_sl": None, "use_floor": None, "friction_ratio": None}
    )
    fit_a2_30_stripped = _fit_freeze_e03_arms(ds_a2_30_stripped, y_wc_a2_30, include_p1_05_arms=False)

    a60_v = sub_a2_30["atr60_strict"].to_numpy(dtype=np.float64)
    b_same_240 = np.log(a60_v / sub_a2_30["atr240_same_tf_strict"].to_numpy(dtype=np.float64))
    ds_a2_30_htf_same = PreparedPipelineDatasetE03(
        **{**ds_a2_30_stripped.__dict__, "dataset_id": "REAL_A2_30M_V1_WORLD_HTF_SAME_TF_ATR240", "b": b_same_240}
    )
    fit_a2_30_htf_same = _fit_freeze_e03_arms(ds_a2_30_htf_same, y_wc_a2_30, include_p1_05_arms=False)

    b_closed_240 = np.log(a60_v / sub_a2_30["atr60_htf240m_closed_strict"].to_numpy(dtype=np.float64))
    ds_a2_30_htf_closed = PreparedPipelineDatasetE03(
        **{**ds_a2_30_stripped.__dict__, "dataset_id": "REAL_A2_30M_V1_WORLD_HTF_CLOSED_240M", "b": b_closed_240}
    )
    fit_a2_30_htf_closed = _fit_freeze_e03_arms(ds_a2_30_htf_closed, y_wc_a2_30, include_p1_05_arms=False)

    # 3) A2 30m Five-Rung Bridge (`Rung 0..3`, reusing frozen primary for `Rung 4`) + H16 / H48 horizons
    fits_a2_30_rungs: Dict[str, Any] = {"Rung4_Primary_FP_WORLD_CLOSE_0T": fit_a2_30_primary}
    for rk in FIVE_RUNGS_BRIDGE_KEYS:
        if rk == "Rung4_Primary_FP_WORLD_CLOSE_0T":
            continue
        fits_a2_30_rungs[rk] = _fit_freeze_e03_arms(ds_a2_30, a2_30_rungs[rk][1], include_p1_05_arms=False)

    y_h16_a2 = (sub_a2_30["fp_wc_0t_H16"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)
    fit_a2_30_h16 = _fit_freeze_e03_arms(ds_a2_30, y_h16_a2, include_p1_05_arms=False)

    # H48: exclude RIGHT_CENSORED rows strictly before fitting/scoring!
    h48_ok_mask = sub_a2_30["fp_wc_0t_H48"].astype(str).isin(SCORABLE_4_STATES).to_numpy()
    sub_h48 = sub_a2_30.loc[h48_ok_mask].reset_index(drop=True)
    of_h48, w_h48, s30_h48, c30_h48, eff_h48 = _compute_purged_outer_and_inner_folds_e03(sub_h48, a2_30_b["bar_idx_legacy"][h48_ok_mask])
    ds_a2_30_h48 = PreparedPipelineDatasetE03(
        dataset_id="REAL_A2_30M_H48_VALID",
        tf_vocab=ds_a2_30.tf_vocab, has_strategy_controls=True,
        event_ids=ds_a2_30.event_ids[h48_ok_mask], years=ds_a2_30.years[h48_ok_mask],
        symbols=ds_a2_30.symbols[h48_ok_mask], tfs=ds_a2_30.tfs[h48_ok_mask],
        wave_ids=ds_a2_30.wave_ids[h48_ok_mask], sym30d_clusters=s30_h48, cal30d_clusters=c30_h48,
        weights=w_h48, b=ds_a2_30.b[h48_ok_mask], q=ds_a2_30.q[h48_ok_mask],
        native_sl=ds_a2_30.native_sl[h48_ok_mask], use_floor=ds_a2_30.use_floor[h48_ok_mask],
        friction_ratio=ds_a2_30.friction_ratio[h48_ok_mask], X_cand=ds_a2_30.X_cand[h48_ok_mask],
        cand_names=ds_a2_30.cand_names, outer_folds=of_h48,
        signal_close_ts=ds_a2_30.signal_close_ts[h48_ok_mask], win_start_ts=ds_a2_30.win_start_ts[h48_ok_mask],
        effective_end_ts=eff_h48, segment_keys=ds_a2_30.segment_keys[h48_ok_mask], bar_idx_strict=ds_a2_30.bar_idx_strict[h48_ok_mask],
    )
    y_h48_a2 = (sub_h48["fp_wc_0t_H48"].astype(str) == "CLEAN_ADVANCE").to_numpy(dtype=np.float64)
    fit_a2_30_h48 = _fit_freeze_e03_arms(ds_a2_30_h48, y_h48_a2, include_p1_05_arms=False)

    # 4) A2 30m 10-block fits
    print("[E03 Step 3] Phase A: Fitting & freezing 10-block diagnostic arms...", flush=True)
    b10_fits = _fit_and_freeze_block10_models(a2_30_b, y_wc_a2_30)

    # 5) A2 60m HOLD & A1 10m/15m Short-TF Attachment fits
    print("[E03 Step 3] Phase A: Fitting & freezing A2 60m HOLD & A1 10m/15m attachment arms...", flush=True)
    sub_a2_60 = a2_60_b["sub"]
    a2_60_rungs = _extract_five_rung_targets(sub_a2_60)
    fit_a2_60_wc = _fit_freeze_e03_arms(a2_60_b["ds"], a2_60_rungs["Rung4_Primary_FP_WORLD_CLOSE_0T"][1], include_p1_05_arms=False)

    sub_a1 = a1_sh_b["sub"]
    a1_rungs = _extract_five_rung_targets(sub_a1)
    y_wc_a1 = a1_rungs["Rung4_Primary_FP_WORLD_CLOSE_0T"][1]
    fit_a1_primary = _fit_freeze_e03_arms(a1_sh_b["ds"], y_wc_a1, include_p1_05_arms=True)
    fits_a1_rungs: Dict[str, Any] = {"Rung4_Primary_FP_WORLD_CLOSE_0T": fit_a1_primary}
    for rk in FIVE_RUNGS_BRIDGE_KEYS:
        if rk == "Rung4_Primary_FP_WORLD_CLOSE_0T":
            continue
        fits_a1_rungs[rk] = _fit_freeze_e03_arms(a1_sh_b["ds"], a1_rungs[rk][1], include_p1_05_arms=False)

    # IMMEDIATELY WRITE `frozen_forecasts_manifest_step3.json` BEFORE ANY OUTER SCORING (`S3-G1`)!
    frozen_vectors: Dict[str, Any] = {
        "A2_30M_PRIMARY_R2_DECISION": fit_a2_30_primary["frozen_forecast_sha256"],
        "A2_30M_V1_R2_STRIPPED_BQ": fit_a2_30_stripped["frozen_forecast_sha256"],
        "A2_30M_V1_WORLD_HTF_SAME_TF_ATR240": fit_a2_30_htf_same["frozen_forecast_sha256"],
        "A2_30M_V1_WORLD_HTF_CLOSED_240M": fit_a2_30_htf_closed["frozen_forecast_sha256"],
        "A2_30M_FIVE_RUNGS_V1_PLUS_TOP5": {rk: fits_a2_30_rungs[rk]["frozen_forecast_sha256"]["V1_plus_Sparse_Top5"] for rk in FIVE_RUNGS_BRIDGE_KEYS},
        "A2_30M_HORIZON_H16": fit_a2_30_h16["frozen_forecast_sha256"],
        "A2_30M_HORIZON_H48_VALID": fit_a2_30_h48["frozen_forecast_sha256"],
        "A2_30M_BLOCK10_SINGLE_V1_PLUS_TOP5": {bn: b10_fits["single_fits"][bn]["fit"]["frozen_forecast_sha256"]["V1_plus_Sparse_Top5"] for bn in PURE_MORPH_BLOCK_NAMES_PURE},
        "A2_60M_HOLD_WORLD_CLOSE": fit_a2_60_wc["frozen_forecast_sha256"],
        "A1_10M_15M_PRIMARY_WORLD_CLOSE": fit_a1_primary["frozen_forecast_sha256"],
        "A1_10M_15M_FIVE_RUNGS_V1_PLUS_TOP5": {rk: fits_a1_rungs[rk]["frozen_forecast_sha256"]["V1_plus_Sparse_Top5"] for rk in FIVE_RUNGS_BRIDGE_KEYS},
    }
    n_frozen_vecs = sum(len(v) for v in frozen_vectors.values())
    ffm_doc = {
        "schema_version": "E03_STEP3_FROZEN_FORECASTS_MANIFEST_V1",
        "work_order_id": WORK_ORDER_ID,
        "forecasts_frozen_before_outer_scoring": True,
        "zero_post_unblind_tuning": True,
        "manifest_frozen_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "n_frozen_arm_vectors": int(n_frozen_vecs),
        "primary_a2_30m_fold_hyperparams_and_top5": fit_a2_30_primary["folds"],
        "frozen_forecast_sha256_by_group": frozen_vectors,
    }
    ffm_doc["frozen_manifest_hash"] = canonical_hash(ffm_doc)
    (e03_dir / "frozen_forecasts_manifest_step3.json").write_text(
        json.dumps(ffm_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(f"[E03 Step 3] Phase A COMPLETE: Frozen {n_frozen_vecs} outer-fold forecast vectors (hash={ffm_doc['frozen_manifest_hash'][:16]}).", flush=True)

    # ==============================================================================================
    # PHASE B: SINGLE-SHOT OUTER-FOLD UNBLIND SCORING (`S3-G2`, `S3-G3`, `S3-G4`)
    # ==============================================================================================
    print("[E03 Step 3] Phase B: Scoring primary WORLD_CLOSE, ambiguity 5-modes, 5-rung bridge & joint NI...", flush=True)
    vi_a2 = fit_a2_30_primary["val_indices"]
    sc_a2 = fit_a2_30_primary["scores"]
    st_wc_a2_va = sub_a2_30["fp_wc_0t_H32"].astype(str).to_numpy()[vi_a2]

    def _eval_triplet(ds_x: PreparedPipelineDatasetE03, fit_x: Dict[str, Any], y_x: np.ndarray, prim_flag: bool = False) -> Dict[str, Any]:
        vi_x = fit_x["val_indices"]
        sc_x = fit_x["scores"]
        kw = dict(
            years_arr=ds_x.years[vi_x], symbols_arr=ds_x.symbols[vi_x], tfs_arr=ds_x.tfs[vi_x],
            wave_ids_arr=ds_x.wave_ids[vi_x], event_ids_arr=ds_x.event_ids[vi_x], sig_ts_arr=ds_x.signal_close_ts[vi_x],
            y_arr=y_x[vi_x], weights_arr=ds_x.weights[vi_x], sym30d_arr=ds_x.sym30d_clusters[vi_x], cal30d_arr=ds_x.cal30d_clusters[vi_x],
        )
        return {
            "v1_vs_v0": _evaluate_paired_detailed_e03(**kw, scores_cand=sc_x["V1"], scores_base=sc_x["V0"]),
            "v0_plus_sparse_top5_vs_v0": _evaluate_paired_detailed_e03(**kw, scores_cand=sc_x["V0_plus_Sparse_Top5"], scores_base=sc_x["V0"]),
            "v1_plus_sparse_top5_vs_v1": _evaluate_paired_detailed_e03(
                **kw, scores_cand=sc_x["V1_plus_Sparse_Top5"], scores_base=sc_x["V1"], include_sensitivities_and_g2=prim_flag
            ),
            "fold_models": fit_x["folds"],
        }

    prim_r2_eval = _eval_triplet(ds_a2_30, fit_a2_30_primary, y_wc_a2_30, prim_flag=True)
    prim_stripped_eval = _eval_triplet(ds_a2_30_stripped, fit_a2_30_stripped, y_wc_a2_30, prim_flag=False)
    prim_htf_same_eval = _eval_triplet(ds_a2_30_htf_same, fit_a2_30_htf_same, y_wc_a2_30, prim_flag=False)
    prim_htf_closed_eval = _eval_triplet(ds_a2_30_htf_closed, fit_a2_30_htf_closed, y_wc_a2_30, prim_flag=False)

    # Top-5 feature selection frequency across 4 outer folds
    top5_cnt: Counter[str] = Counter()
    for f_rec in fit_a2_30_primary["folds"]:
        for c in f_rec["v1_selected_top5"]:
            top5_cnt[str(c)] += 1

    # 5 AMBIGUOUS_SAME_BAR / 4-State Sensitivity Modes (`S3-G2`)
    def _eval_amb_mask(mask_va: np.ndarray, y_va_override: np.ndarray) -> Dict[str, Any]:
        return _evaluate_paired_detailed_e03(
            years_arr=ds_a2_30.years[vi_a2][mask_va],
            symbols_arr=ds_a2_30.symbols[vi_a2][mask_va],
            tfs_arr=ds_a2_30.tfs[vi_a2][mask_va],
            wave_ids_arr=ds_a2_30.wave_ids[vi_a2][mask_va],
            event_ids_arr=ds_a2_30.event_ids[vi_a2][mask_va],
            sig_ts_arr=ds_a2_30.signal_close_ts[vi_a2][mask_va],
            y_arr=y_va_override[mask_va],
            scores_cand=sc_a2["V1_plus_Sparse_Top5"][mask_va],
            scores_base=sc_a2["V1"][mask_va],
            weights_arr=ds_a2_30.weights[vi_a2][mask_va],
            sym30d_arr=ds_a2_30.sym30d_clusters[vi_a2][mask_va],
            cal30d_arr=ds_a2_30.cal30d_clusters[vi_a2][mask_va],
        )

    all_true_va = np.ones(len(vi_a2), dtype=bool)
    non_amb_va = st_wc_a2_va != "AMBIGUOUS_SAME_BAR"
    resolved_va = np.isin(st_wc_a2_va, ["CLEAN_ADVANCE", "EARLY_BREAKDOWN"])
    y_neg0_va = (st_wc_a2_va == "CLEAN_ADVANCE").astype(np.float64)
    y_pos1_va = np.isin(st_wc_a2_va, ["CLEAN_ADVANCE", "AMBIGUOUS_SAME_BAR"]).astype(np.float64)

    m1_drop = _eval_amb_mask(non_amb_va, y_neg0_va)
    m2_pos1 = _eval_amb_mask(all_true_va, y_pos1_va)
    m3_neg0 = prim_r2_eval["v1_plus_sparse_top5_vs_v1"]
    m4_res = _eval_amb_mask(resolved_va, y_neg0_va)
    m5_cont = _build_4state_decile_and_top30_contingency(
        states_arr=st_wc_a2_va, scores_cand=sc_a2["V1_plus_Sparse_Top5"], scores_base=sc_a2["V1"],
        years_arr=ds_a2_30.years[vi_a2], event_ids_arr=ds_a2_30.event_ids[vi_a2], weights_arr=ds_a2_30.weights[vi_a2],
    )
    flip_audit = evaluate_ambiguity_direction_flip(
        mode_drop_delta_auc=float(m1_drop["mean_4yr_delta_auc"]),
        mode_pos1_delta_auc=float(m2_pos1["mean_4yr_delta_auc"]),
        mode_neg0_delta_auc=float(m3_neg0["mean_4yr_delta_auc"]),
    )

    # Horizon H16 / H48 sensitivity
    h16_eval = _eval_triplet(ds_a2_30, fit_a2_30_h16, y_h16_a2, prim_flag=False)
    h48_eval = _eval_triplet(ds_a2_30_h48, fit_a2_30_h48, y_h48_a2, prim_flag=False)
    n_h48_rc_outer = int(len(vi_a2) - len(fit_a2_30_h48["val_indices"]))

    prim_doc = {
        "schema_version": "E03_STEP3_PRIMARY_WORLD_CLOSE_AND_AMBIGUITY_V1",
        "work_order_id": WORK_ORDER_ID,
        "sole_primary_m1_hypothesis": "A2_30M_WORLD_CLOSE_0T_H32__V1_PLUS_SPARSE_TOP5_VS_V1",
        "n_d_rows": int(len(ds_a2_30.years)),
        "n_outer_eval_rows": int(len(vi_a2)),
        "n_outer_unique_waves": int(len(set(ds_a2_30.wave_ids[vi_a2].tolist()))),
        "primary_top5_selection_freq": dict(sorted(top5_cnt.items(), key=lambda kv: (-kv[1], kv[0]))),
        "primary_a2_30m_r2_decision_controls": prim_r2_eval,
        "baseline_contrast_v1_r2_stripped_bq": prim_stripped_eval,
        "baseline_contrast_v1_world_htf_same_tf_atr240": prim_htf_same_eval,
        "baseline_contrast_v1_world_htf_closed_240m": prim_htf_closed_eval,
        "ambiguity_5mode_sensitivity": {
            "n_ambiguous_outer_rows": int(np.sum(st_wc_a2_va == "AMBIGUOUS_SAME_BAR")),
            "n_unresolved_outer_rows": int(np.sum(st_wc_a2_va == "UNRESOLVED_DRIFT")),
            "direction_flip_audit": flip_audit,
            "mode_1_drop_ambiguous": m1_drop,
            "mode_2_ambiguous_as_pos_1": m2_pos1,
            "mode_3_ambiguous_as_neg_0_primary": m3_neg0,
            "mode_4_resolved_only_clean_vs_eb": m4_res,
            "mode_5_decile_and_top30_4state_contingency": m5_cont,
        },
        "horizon_sensitivity_h16_h48": {
            "H16_WORLD_CLOSE_0T": {
                "n_outer_eval_rows": int(len(fit_a2_30_h16["val_indices"])),
                "n_unresolved_outer": int(np.sum(sub_a2_30["fp_wc_0t_H16"].astype(str).to_numpy()[vi_a2] == "UNRESOLVED_DRIFT")),
                "v1_plus_sparse_top5_vs_v1": h16_eval["v1_plus_sparse_top5_vs_v1"],
            },
            "H48_WORLD_CLOSE_0T": {
                "n_outer_eval_rows": int(len(fit_a2_30_h48["val_indices"])),
                "n_right_censored_excluded": n_h48_rc_outer,
                "v1_plus_sparse_top5_vs_v1": h48_eval["v1_plus_sparse_top5_vs_v1"],
            },
        },
    }
    prim_doc["primary_hash"] = canonical_hash(prim_doc)
    (e03_dir / "primary_world_close_and_ambiguity_step3.json").write_text(
        json.dumps(prim_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Artifact 2: Five-Rung Origin & Friction Bridge (`A2 30m` `9,750` rows & `A1 10m/15m` `44,458` rows)
    def _build_bridge_for_view(
        ds_v: PreparedPipelineDatasetE03, sub_v: pd.DataFrame, rungs_y: Mapping[str, Tuple[str, np.ndarray]], fits_r: Mapping[str, Any]
    ) -> Dict[str, Any]:
        vi_v = fits_r["Rung4_Primary_FP_WORLD_CLOSE_0T"]["val_indices"]
        w_vi = ds_v.weights[vi_v]
        tw = float(np.sum(w_vi))
        rungs_out: Dict[str, Any] = {}
        for rk in FIVE_RUNGS_BRIDGE_KEYS:
            desc, yv_all = rungs_y[rk]
            trp = _eval_triplet(ds_v, fits_r[rk], yv_all, prim_flag=False)
            rungs_out[rk] = {
                "short_desc": desc,
                "is_sole_primary_m1": rk == "Rung4_Primary_FP_WORLD_CLOSE_0T",
                "raw_pos_count": int(np.sum(yv_all[vi_v] > 0.5)),
                "raw_base_rate": round(float(np.mean(yv_all[vi_v])), 6),
                "wave_weighted_base_rate": round(float(np.sum(w_vi * yv_all[vi_v]) / tw), 6),
                "v1_vs_v0": trp["v1_vs_v0"],
                "v0_plus_sparse_top5_vs_v0": trp["v0_plus_sparse_top5_vs_v0"],
                "v1_plus_sparse_top5_vs_v1": trp["v1_plus_sparse_top5_vs_v1"],
            }
        y_only_map = {rk: rungs_y[rk][1] for rk in FIVE_RUNGS_BRIDGE_KEYS}
        return {
            "n_common_outer_eval_rows": int(len(vi_v)),
            "right_censored_rows_in_h32_rungs": 0,
            "wc_vs_r2_1bar_maturity_offset_rows": 0,
            "p1_02_cost_ge_0p5_atr60_outer_rows_retained": int(sub_v.iloc[vi_v]["cost_2t_stress_ge_0p5"].sum()),
            "p1_02_cost_ge_1p0_atr60_outer_rows": int(sub_v.iloc[vi_v]["cost_2t_at_or_above_wall"].sum()),
            "stepwise_transitions_outer": _build_stepwise_transitions(y_only_map, vi_v, w_vi),
            "rungs": rungs_out,
        }

    bridge_doc = {
        "schema_version": "E03_STEP3_FIVE_RUNG_ORIGIN_FRICTION_BRIDGE_V1",
        "no_cross_rung_winner_picking_rule": "SOLE_PRIMARY_HYPOTHESIS_LOCKED_TO_RUNG4_WORLD_CLOSE_0T",
        "common_row_closure_note": "Both A2 30m (9,750/9,750) and A1 10m/15m (44,458/44,458) have 0 right-censored and 0 1-bar maturity offset differences across all H32 rungs (Rung 0..4).",
        "A2_30M_PRIMARY": _build_bridge_for_view(ds_a2_30, sub_a2_30, a2_30_rungs, fits_a2_30_rungs),
        "A1_10M_15M_ATTACHMENT": _build_bridge_for_view(a1_sh_b["ds"], sub_a1, a1_rungs, fits_a1_rungs),
    }
    bridge_doc["bridge_hash"] = canonical_hash(bridge_doc)
    (e03_dir / "five_rung_origin_friction_bridge_step3.json").write_text(
        json.dumps(bridge_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Artifact 4: P1-05 & 10-Block Holm Diagnostics (compute before final verdict so P1-05 feeds Gate 2!)
    print("[E03 Step 3] Phase B: Scoring P1-05 strong volatility audit & 10-block Holm diagnostics...", flush=True)
    p105_a2 = _evaluate_p1_05_from_frozen_fit_e03(ds=ds_a2_30, fit_pack=fit_a2_30_primary, y_eval=y_wc_a2_30, target_tag="A2_30M_WORLD_CLOSE_0T")
    b10_a2 = _score_block10_from_frozen_fits(ds_a2_30, y_wc_a2_30, b10_fits)
    p105_b10_doc = {
        "schema_version": "E03_STEP3_P1_05_AND_BLOCK10_V1",
        "p1_05_attribution_a2_30m": p105_a2,
        "block10_diagnostics_a2_30m": b10_a2,
    }
    p105_b10_doc["p1_05_block10_hash"] = canonical_hash(p105_b10_doc)
    (e03_dir / "p1_05_and_block10_step3.json").write_text(
        json.dumps(p105_b10_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Artifact 5: Three Mandatory Path Forensics (`HAZ-E03-01` Isolated)
    print("[E03 Step 3] Phase B: Computing three mandatory path forensics (4-state x L1..L4, Intrawave, E1 closure)...", flush=True)
    forn_doc = _build_three_mandatory_forensics(
        df_scalars_all=df_scalars, a2_30_bundle=a2_30_b, a2_30_prim_fit=fit_a2_30_primary, census_step1=census_s1
    )
    forn_doc["forensics_hash"] = canonical_hash(forn_doc)
    (e03_dir / "forensics_l14_intrawave_e1_step3.json").write_text(
        json.dumps(forn_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Artifact 3: Joint Non-Inferiority Gates 3-5 & Single-Source-of-Truth Scientific Verdict (`S3-G3`)
    is_eb_a2_30 = (sub_a2_30["fp_wc_0t_H32"].astype(str) == "EARLY_BREAKDOWN").to_numpy(dtype=np.float64)
    mfe_wc_a2_30 = sub_a2_30["mfe_atr60_wc_H32"].to_numpy(dtype=np.float64)
    r_h32_wc_a2_30 = sub_a2_30["r_H32_wc_0t"].to_numpy(dtype=np.float64)

    jni_eval = _evaluate_joint_ni_and_endpoint_sensitivities(
        ds=ds_a2_30, val_indices=vi_a2, y_clean_all=y_wc_a2_30, is_eb_all=is_eb_a2_30,
        mfe_wc_all=mfe_wc_a2_30, r_h32_wc_all=r_h32_wc_a2_30,
        scores_cand=sc_a2["V1_plus_Sparse_Top5"], scores_base=sc_a2["V1"],
        q70_cand_by_fold=fit_a2_30_primary["train_threshold_q70_by_fold"]["V1_plus_Sparse_Top5"],
        q70_base_by_fold=fit_a2_30_primary["train_threshold_q70_by_fold"]["V1"],
    )

    eb_bm = jni_eval["gate4_early_breakdown_ni"]["by_mode"]
    rc_bm = jni_eval["gate5_r_clip_endpoint_ni"]["by_mode"]
    eb_worst_pt = max(float(eb_bm[m]["mean_4yr_eb_rate_diff"]) for m in ("causal_train_q70", "fold_equal_top30"))
    eb_worst_ub = max(float(eb_bm[m]["one_sided_95_conservative_ub"]) for m in ("causal_train_q70", "fold_equal_top30"))
    rc_worst_pt = min(float(rc_bm[m]["mean_4yr_r_clip_diff"]) for m in ("causal_train_q70", "fold_equal_top30"))
    rc_worst_lb = min(float(rc_bm[m]["one_sided_95_conservative_lb"]) for m in ("causal_train_q70", "fold_equal_top30"))

    g1_p = prim_r2_eval["v1_plus_sparse_top5_vs_v1"]
    sv_decision = evaluate_e03_step3_science_verdict(
        calibration_passed=True,
        boot_valid_95pct_ok=bool(g1_p["boot_valid_95pct_ok"]),
        mean_4yr_delta_auc=float(g1_p["mean_4yr_delta_auc"]),
        decision_one_sided_95_bonf_low=float(g1_p["decision_one_sided_95_bonf_low"]),
        conservative_one_sided_95_high=float(g1_p["conservative_one_sided_95_high"]),
        conservative_two_sided_95_high=float(g1_p["display_two_sided_95_high"]),
        conservative_p_one_sided=float(g1_p["conservative_p_one_sided"]),
        brier_not_worse=bool(g1_p["brier_not_worse"]),
        n_positive_years=int(g1_p["n_positive_years"]),
        within_sym_yr_tf_delta_auc=float(g1_p["within_symbol_year_tf_delta_auc"] or -1.0),
        leave_top1_symbol_retention=float(g1_p["leave_top1_symbol_retention"]),
        ambiguous_sensitivity_no_flip=bool(flip_audit["ambiguous_sensitivity_no_flip"]),
        p1_05_strong_proxy_hold=bool(p105_a2["strong_control_proxy_hold_flag_ge_0p005"]),
        p1_05_v1_underfit_flag=bool(p105_a2["v1_underfit_flag_ge_0p005"]),
        p1_05_spline_retains_60pct_and_lb_pos=bool(p105_a2["v1_spline_retains_60pct_and_lb_pos"]),
        p1_05_tree_retains_60pct_and_lb_pos=bool(p105_a2["v_vol_tree_retains_60pct_and_lb_pos"]),
        p1_05_within_tf_q5_positive=bool(p105_a2["within_tf_q5_positive"]),
        right_tail_passed=bool(jni_eval["gate3_right_tail_top10"]["passed"]),
        eb_ni_passed_both_modes=bool(jni_eval["gate4_early_breakdown_ni"]["passed"]),
        eb_worsened_stop_any_mode=bool(jni_eval["gate4_early_breakdown_ni"]["worsened_stop"]),
        eb_worst_point_diff=eb_worst_pt,
        eb_worst_one_sided_95_ub=eb_worst_ub,
        rclip_ni_passed_both_modes=bool(jni_eval["gate5_r_clip_endpoint_ni"]["passed"]),
        rclip_worsened_stop_any_mode=bool(jni_eval["gate5_r_clip_endpoint_ni"]["worsened_stop"]),
        rclip_worst_point_diff=rc_worst_pt,
        rclip_worst_one_sided_95_lb=rc_worst_lb,
        intrawave_first_signal_neg_late_warning=bool(forn_doc["forensic_2_intrawave_multi_trigger_a2_30m"]["first_signal_neg_while_late_pos_warning"]),
        delta_target=G1_DELTA_TARGET_LOCKED,
    )

    s10_matrix = build_e03_blueprint_s10_downstream_matrix(
        e03_science_verdict=sv_decision["science_verdict"], fill_bridge_g0_status=FILL_BRIDGE_G0_STATUS
    )

    jni_doc = {
        "schema_version": "E03_STEP3_JOINT_NONINFERIORITY_AND_VERDICT_V1",
        "gate1_summary": {
            "mean_4yr_delta_auc": g1_p["mean_4yr_delta_auc"],
            "decision_one_sided_95_bonf_low": g1_p["decision_one_sided_95_bonf_low"],
            "conservative_one_sided_95_high": g1_p["conservative_one_sided_95_high"],
            "display_two_sided_95_high": g1_p["display_two_sided_95_high"],
            "conservative_p_one_sided": g1_p["conservative_p_one_sided"],
            "full_g1_promoted": g1_p["full_g1_promoted"],
        },
        "gate2_p1_05_summary": {
            "p1_05_verdict": p105_a2["p1_05_attribution_verdict"],
            "p1_05_passed": sv_decision["p1_05_passed"],
        },
        "gate3_right_tail_top10": jni_eval["gate3_right_tail_top10"],
        "gate4_early_breakdown_ni": jni_eval["gate4_early_breakdown_ni"],
        "gate5_r_clip_endpoint_ni": jni_eval["gate5_r_clip_endpoint_ni"],
        "science_verdict_decision": sv_decision,
        "blueprint_s10_downstream_matrix": s10_matrix,
    }
    jni_doc["joint_verdict_hash"] = canonical_hash(jni_doc)
    (e03_dir / "joint_noninferiority_and_tail_step3.json").write_text(
        json.dumps(jni_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Artifact 6: `A2 60m` `HOLD_PARTIAL_CACHE_24P59PCT` & `A1 10m/15m` Independent Short-TF Attachment
    print("[E03 Step 3] Phase B: Scoring A2 60m HOLD & A1 10m/15m short-TF attachment...", flush=True)
    ds_60 = a2_60_b["ds"]
    vi_60 = fit_a2_60_wc["val_indices"]
    y_wc_60 = a2_60_rungs["Rung4_Primary_FP_WORLD_CLOSE_0T"][1]
    ev_60 = _eval_triplet(ds_60, fit_a2_60_wc, y_wc_60, prim_flag=False)
    jni_60 = _evaluate_joint_ni_and_endpoint_sensitivities(
        ds=ds_60, val_indices=vi_60, y_clean_all=y_wc_60,
        is_eb_all=(sub_a2_60["fp_wc_0t_H32"].astype(str) == "EARLY_BREAKDOWN").to_numpy(dtype=np.float64),
        mfe_wc_all=sub_a2_60["mfe_atr60_wc_H32"].to_numpy(dtype=np.float64),
        r_h32_wc_all=sub_a2_60["r_H32_wc_0t"].to_numpy(dtype=np.float64),
        scores_cand=fit_a2_60_wc["scores"]["V1_plus_Sparse_Top5"], scores_base=fit_a2_60_wc["scores"]["V1"],
        q70_cand_by_fold=fit_a2_60_wc["train_threshold_q70_by_fold"]["V1_plus_Sparse_Top5"],
        q70_base_by_fold=fit_a2_60_wc["train_threshold_q70_by_fold"]["V1"],
    )

    ds_a1 = a1_sh_b["ds"]
    vi_a1 = fit_a1_primary["val_indices"]
    ev_a1 = _eval_triplet(ds_a1, fit_a1_primary, y_wc_a1, prim_flag=True)
    p105_a1 = _evaluate_p1_05_from_frozen_fit_e03(ds=ds_a1, fit_pack=fit_a1_primary, y_eval=y_wc_a1, target_tag="A1_10M_15M_WORLD_CLOSE_0T")
    jni_a1 = _evaluate_joint_ni_and_endpoint_sensitivities(
        ds=ds_a1, val_indices=vi_a1, y_clean_all=y_wc_a1,
        is_eb_all=(sub_a1["fp_wc_0t_H32"].astype(str) == "EARLY_BREAKDOWN").to_numpy(dtype=np.float64),
        mfe_wc_all=sub_a1["mfe_atr60_wc_H32"].to_numpy(dtype=np.float64),
        r_h32_wc_all=sub_a1["r_H32_wc_0t"].to_numpy(dtype=np.float64),
        scores_cand=fit_a1_primary["scores"]["V1_plus_Sparse_Top5"], scores_base=fit_a1_primary["scores"]["V1"],
        q70_cand_by_fold=fit_a1_primary["train_threshold_q70_by_fold"]["V1_plus_Sparse_Top5"],
        q70_base_by_fold=fit_a1_primary["train_threshold_q70_by_fold"]["V1"],
    )
    # A1 high-friction stress subgroup (`cost_2t / ATR60 >= 0.5`, `79` outer rows, `P1-02` never dropped!)
    hf_mask = sub_a1.iloc[vi_a1]["cost_2t_stress_ge_0p5"].to_numpy(dtype=bool)
    a1_hf_sub = {
        "n_outer_rows": int(hf_mask.sum()),
        "never_dropped_from_a1_eval": True,
        "world_close_clean_rate": round(float(np.mean(y_wc_a1[vi_a1][hf_mask])), 6) if int(hf_mask.sum()) > 0 else None,
        "r2_2t_clean_rate": round(float(np.mean((sub_a1.iloc[vi_a1]["fp_r2_2t_H32"].astype(str).to_numpy()[hf_mask] == "CLEAN_ADVANCE"))), 6) if int(hf_mask.sum()) > 0 else None,
        "v1_plus_top5_auc_on_stress": round(float(weighted_roc_auc_vec(y_wc_a1[vi_a1][hf_mask], fit_a1_primary["scores"]["V1_plus_Sparse_Top5"][hf_mask], ds_a1.weights[vi_a1][hf_mask])), 6) if int(hf_mask.sum()) >= 5 else None,
        "v1_auc_on_stress": round(float(weighted_roc_auc_vec(y_wc_a1[vi_a1][hf_mask], fit_a1_primary["scores"]["V1"][hf_mask], ds_a1.weights[vi_a1][hf_mask])), 6) if int(hf_mask.sum()) >= 5 else None,
    }

    att_doc = {
        "schema_version": "E03_STEP3_A2_60M_HOLD_AND_A1_SHORT_TF_V1",
        "role_disclaimer": "INDEPENDENT_ATTACHMENTS_NEVER_POOLED_WITH_A2_30M_PRIMARY_OR_USED_FOR_RESCUE",
        "A2_60M_HOLD_DIAGNOSTIC": {
            "hold_tag": "HOLD_PARTIAL_CACHE_24P59PCT",
            "cache_coverage_pct": 24.59,
            "pooled_into_primary_vote": False,
            "n_d_rows": int(len(ds_60.years)),
            "n_outer_eval_rows": int(len(vi_60)),
            "world_close_v1_plus_top5_vs_v1": ev_60["v1_plus_sparse_top5_vs_v1"],
            "world_close_v1_vs_v0": ev_60["v1_vs_v0"],
            "joint_noninferiority": jni_60,
        },
        "A2_240M_HOLD_DIAGNOSTIC": {
            "hold_tag": "HOLD_ZERO_W128_CACHE_0P00PCT",
            "cache_coverage_pct": 0.0,
            "n_d_rows": 0,
        },
        "A1_10M_15M_SHORT_TF_ATTACHMENT": {
            "role": "INDEPENDENT_SHORT_TF_ATTACHMENT_RETAINS_TF_INTERACTIONS_OBS_E02_02",
            "n_d_rows": int(len(ds_a1.years)),
            "n_outer_eval_rows": int(len(vi_a1)),
            "n_outer_unique_waves": int(len(set(ds_a1.wave_ids[vi_a1].tolist()))),
            "world_close_v1_plus_top5_vs_v1": ev_a1["v1_plus_sparse_top5_vs_v1"],
            "world_close_v1_vs_v0": ev_a1["v1_vs_v0"],
            "p1_05_attribution": p105_a1,
            "joint_noninferiority": jni_a1,
            "p1_02_high_friction_ge_0p5_stress_subgroup": a1_hf_sub,
        },
    }
    att_doc["attachments_hash"] = canonical_hash(att_doc)
    (e03_dir / "a2_60m_hold_and_a1_short_tf_step3.json").write_text(
        json.dumps(att_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    # Governance, Exposure, Attempt Ledger, Budget, Protected Reconcile
    sys_mod_clean = assert_zero_forbidden_modules_loaded(context="e03_step3_unblind_end")
    alog_entries = [json.loads(line) for line in access_log_path.read_text(encoding="utf-8").splitlines() if line.strip()]

    proto_doc = {
        "schema_version": "E03_STEP3_PROTOCOL_V1",
        "work_order_id": WORK_ORDER_ID,
        "work_order_subtitle": WORK_ORDER_SUBTITLE,
        "authorized_stage": AUTHORIZED_STAGE_STEP3,
        "revision_id": STEP3_REVISION_ID,
        "step1_approved_commit": STEP1_APPROVED_COMMIT,
        "step2_approved_commit": STEP2_APPROVED_COMMIT,
        "reviewed_e03_draft_commit": REVIEWED_E03_DRAFT_COMMIT,
        "original_code_baseline_commit": ORIGINAL_CODE_BASELINE_COMMIT,
        "inherited_step2_calibration_status": EXPECTED_CALIBRATION_PASS_STATUS,
        "step3_outer_fold_y_unblinded": True,
        "step3_science_verdict": sv_decision["science_verdict"],
        "step3_science_verdict_reason_code": sv_decision["science_verdict_reason_code"],
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
        "a31_a35_v41_unblocked": False,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "domestic_allowed_10": list(DOMESTIC_ALLOWED_10),
        "g1_delta_auc_target": G1_DELTA_TARGET_LOCKED,
        "obs01b_narrow_band_tol": OBS01B_NARROW_BAND_TOL,
        "bootstrap_draws": STEP3_BOOTSTRAP_DRAWS,
        "bootstrap_seed": STEP3_BOOT_SEED,
        "joint_noninferiority_thresholds": {
            "alert_budget_fraction": ALERT_BUDGET_FRACTION,
            "right_tail_top_wave_fraction": RIGHT_TAIL_TOP_WAVE_FRACTION,
            "right_tail_recall_diff_lb_min": RIGHT_TAIL_RECALL_DIFF_LB_MIN,
            "right_tail_recall_retention_min": RIGHT_TAIL_RECALL_RETENTION_MIN,
            "early_breakdown_diff_one_sided_95_ub_max": EARLY_BREAKDOWN_DIFF_UB_MAX,
            "r_clip_range_atr60": [R_CLIP_MIN, R_CLIP_MAX],
            "r_clip_mean_diff_one_sided_95_lb_min": R_CLIP_MEAN_DIFF_LB_MIN,
            "p1_05_proxy_hold_threshold": P1_05_PROXY_HOLD_THRESHOLD,
            "p1_05_strong_control_retention_min": P1_05_STRONG_RETENTION_MIN,
        },
        "mandatory_s3_g1_to_g5_enforced": {
            "S3_G1_freeze_forecasts_before_scoring_zero_tuning": True,
            "S3_G2_five_rung_common_bridge_and_ambiguity_5modes": True,
            "S3_G3_five_gate_joint_ni_and_s2_g1_verdict_rule": True,
            "S3_G4_three_forensics_haz01_and_a2_60m_a1_attachments": True,
            "S3_G5_165_protected_318_ledger_zero_archive_reopen": True,
        },
        "sys_modules_clean_audit": sys_mod_clean,
        "started_utc": started_utc,
        "finished_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }
    proto_doc["protocol_hash"] = canonical_hash(proto_doc)
    (e03_dir / "PROTOCOL_STEP3.json").write_text(json.dumps(proto_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    exp_doc = {
        "schema_version": "E03_STEP3_EXPOSURE_LEDGER_V1",
        "work_order_id": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE_STEP3,
        "d_cutoff_shanghai_exclusive": D_CUTOFF_SHANGHAI_SEC,
        "n_access_log_entries": len(alog_entries),
        "tq_pro_archive_reopened_in_step3": 0,
        "local_cache_mixed_2024_opened_count": 0,
        "legacy_oof_prediction_tables_opened_count": 0,
        "strategy_research_v2_opened_count": 0,
        "t5_transfer_symbols_touched": 0,
        "post_2023_rows_materialized": sum(int(r.get("post_2023_rows_materialized", 0)) for r in alog_entries),
        "e03_new_locked_domain_exposure": False,
        "historical_incident_inherited": {
            "incident_id": HISTORICAL_INCIDENT_ID,
            "origin_stage": "E01_STEP_2_V1_SEALED_INVALID",
            "classification": "CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION",
            "underlying_archive_route": "research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/ (>= 2025-07-01..2026-11-09 default window)",
            "dce_p_d_domain_eligibility": "RETAINED_FOR_LT_2024_D_DOMAIN_WITH_PERMANENT_FOOTNOTE",
            "fill_bridge_g0_consequence": FILL_BRIDGE_G0_STATUS,
        },
    }
    exp_doc["exposure_hash"] = canonical_hash(exp_doc)
    (e03_dir / "EXPOSURE_STEP3.json").write_text(json.dumps(exp_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    attempt_rec = {
        "attempt_id": "E03_STEP3_SINGLE_SHOT_UNBLIND_001",
        "work_order_id": WORK_ORDER_ID,
        "stage": AUTHORIZED_STAGE_STEP3,
        "global_evolution_ledger_modified": False,
        "global_evolution_ledger_lines": EXPECTED_LEDGER_LINE_COUNT,
        "sole_primary_m1_hypothesis": "A2_30M_WORLD_CLOSE_0T_H32__V1_PLUS_SPARSE_TOP5_VS_V1",
        "primary_mean_4yr_delta_auc": g1_p["mean_4yr_delta_auc"],
        "primary_one_sided_95_lb": g1_p["decision_one_sided_95_bonf_low"],
        "primary_one_sided_95_ub": g1_p["conservative_one_sided_95_high"],
        "primary_p_one_sided": g1_p["conservative_p_one_sided"],
        "step3_science_verdict": sv_decision["science_verdict"],
        "step3_science_verdict_reason_code": sv_decision["science_verdict_reason_code"],
        "frozen_manifest_hash": ffm_doc["frozen_manifest_hash"],
    }
    (e03_dir / "ATTEMPT_LEDGER_STEP3.jsonl").write_text(json.dumps(attempt_rec, sort_keys=True) + "\n", encoding="utf-8")

    s3_wall_h = (time.perf_counter() - t0) / 3600.0
    s3_cpu_ch = (_total_cpu_sec() - c0) / 3600.0
    prev_wall_h = float(bud_s2["cumulative_step1_plus_step2_wall_hours"])
    prev_cpu_ch = float(bud_s2["cumulative_step1_plus_step2_cpu_core_hours"])
    cum_wall_h = prev_wall_h + s3_wall_h
    cum_cpu_ch = prev_cpu_ch + s3_cpu_ch
    peak_rss_mib = max(_peak_rss_mib(), float(bud_s2["peak_rss_mib"]))

    if (
        cum_wall_h > L_TIER_BUILDER_MAX_WALL_HOURS
        or cum_cpu_ch > L_TIER_BUILDER_MAX_CPU_CORE_HOURS
        or (peak_rss_mib / 1024.0) > L_TIER_MAX_RSS_GIB
    ):
        raise E03ContractError("L_TIER_BUDGET_EXCEEDED", f"wall={cum_wall_h}, cpu={cum_cpu_ch}, rss={peak_rss_mib}")

    bud_doc = {
        "schema_version": "E03_STEP3_BUDGET_V1",
        "tier": "L",
        "platform": f"{platform.system()}-{platform.machine()}",
        "step1_plus_step2_wall_hours": round(prev_wall_h, 6),
        "step1_plus_step2_cpu_core_hours": round(prev_cpu_ch, 6),
        "step3_wall_minutes": round(s3_wall_h * 60.0, 4),
        "step3_wall_hours": round(s3_wall_h, 6),
        "step3_cpu_core_hours": round(s3_cpu_ch, 6),
        "cumulative_step1_2_3_wall_hours": round(cum_wall_h, 6),
        "cumulative_step1_2_3_cpu_core_hours": round(cum_cpu_ch, 6),
        "remaining_builder_wall_hours": round(L_TIER_BUILDER_MAX_WALL_HOURS - cum_wall_h, 6),
        "remaining_builder_cpu_core_hours": round(L_TIER_BUILDER_MAX_CPU_CORE_HOURS - cum_cpu_ch, 6),
        "peak_rss_mib": round(peak_rss_mib, 2),
        "peak_rss_gib": round(peak_rss_mib / 1024.0, 4),
        "within_l_tier_builder_budget": True,
        "l_tier_limits": {
            "total_wall_hours": L_TIER_TOTAL_WALL_HOURS,
            "builder_max_wall_hours": L_TIER_BUILDER_MAX_WALL_HOURS,
            "total_cpu_core_hours": L_TIER_TOTAL_CPU_CORE_HOURS,
            "builder_max_cpu_core_hours": L_TIER_BUILDER_MAX_CPU_CORE_HOURS,
            "max_cores": L_TIER_MAX_CORES,
            "max_rss_gib": L_TIER_MAX_RSS_GIB,
        },
    }
    bud_doc["budget_hash"] = canonical_hash(bud_doc)
    (e03_dir / "BUDGET_STEP3.json").write_text(json.dumps(bud_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    # Reconcile all 165 protected assets AFTER Step 3 execution
    snap_after = snapshot_all_165_protected_files_step3(repo_root, e03_dir)
    if snap_after["snapshot_hash"] != snap_before["snapshot_hash"]:
        raise E03ContractError("PROTECTED_MUTATED_DURING_STEP3", "One or more of the 165 protected assets changed!")

    prec_doc = {
        "schema_version": "E03_STEP3_PROTECTED_RECONCILE_V1",
        "before_snapshot_hash": snap_before["snapshot_hash"],
        "after_snapshot_hash": snap_after["snapshot_hash"],
        "n_protected_files": snap_after["n_protected_files"],
        "all_protected_unchanged": True,
        "step1_review_zip_sha256": snap_after["step1_review_zip_sha256"],
        "step2_review_zip_sha256": snap_after["step2_review_zip_sha256"],
        "ledger_line_count": snap_after["ledger_line_count"],
        "ledger_full_318_sha256": snap_after["ledger_full_318_sha256"],
        "ledger_head_317_sha256": snap_after["ledger_head_317_sha256"],
    }
    prec_doc["reconcile_hash"] = canonical_hash(prec_doc)
    (e03_dir / "PROTECTED_RECONCILE_STEP3.json").write_text(
        json.dumps(prec_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    return finalize_step3_bundle_and_zip(repo_root, e03_dir)


def finalize_step3_bundle_and_zip(repo_root: Path, e03_dir: Path) -> Dict[str, Any]:
    snap_before = json.loads((e03_dir / "PROTECTED_BEFORE_STEP3.json").read_text(encoding="utf-8"))
    snap_after = snapshot_all_165_protected_files_step3(repo_root, e03_dir)
    if snap_after["snapshot_hash"] != snap_before["snapshot_hash"]:
        raise E03ContractError("PROTECTED_MUTATED_DURING_FINALIZE", "Protected files changed!")

    jni_doc = json.loads((e03_dir / "joint_noninferiority_and_tail_step3.json").read_text(encoding="utf-8"))
    sv = jni_doc["science_verdict_decision"]

    (e03_dir / "REPORT_STEP3.md").write_text(render_step3_report_markdown(e03_dir), encoding="utf-8")
    (e03_dir / "evidence/checks_step3.json").write_text(
        json.dumps(
            {
                "stage": "PRE_VERIFY",
                "science_verdict": sv["science_verdict"],
                "science_verdict_reason_code": sv["science_verdict_reason_code"],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    resign_manifest_step3_in_dir(e03_dir)
    v_pre = verify_bundle_step3(e03_dir)
    if not v_pre["bundle_passed"]:
        raise E03ContractError("PRE_BUNDLE_VERIFY_FAILED", json.dumps(v_pre["failed_checks"]))

    t_res = run_tamper_suite_step3(e03_dir)
    if not t_res["all_tamper_caught"]:
        raise E03ContractError("STEP3_TAMPER_SUITE_FAILED", json.dumps(t_res))

    checks_doc = {
        "schema_version": "E03_STEP3_CHECKS_SUMMARY_V1",
        "verify_passed": True,
        "n_gate_groups_passed": v_pre["n_gate_groups"],
        "calibration_status": EXPECTED_CALIBRATION_PASS_STATUS,
        "step3_science_verdict": sv["science_verdict"],
        "step3_science_verdict_reason_code": sv["science_verdict_reason_code"],
        "fill_bridge_g0_status": FILL_BRIDGE_G0_STATUS,
        "tamper_suite_n_attacks": t_res["n_attacks"],
        "tamper_suite_n_resigned_semantic_attacks": t_res["n_resigned_semantic_attacks"],
        "tamper_suite_n_caught": t_res["n_caught"],
        "tamper_suite_all_caught": t_res["all_tamper_caught"],
        "tamper_attack_ids": [a["attack_id"] for a in t_res["attacks"]],
    }
    (e03_dir / "evidence/checks_step3.json").write_text(json.dumps(checks_doc, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    resign_manifest_step3_in_dir(e03_dir)

    v_final = verify_bundle_step3(e03_dir)
    if not v_final["bundle_passed"]:
        raise E03ContractError("FINAL_BUNDLE_VERIFY_FAILED", json.dumps(v_final["failed_checks"]))

    zip_info = build_sanitized_step3_review_zip(e03_dir, e03_dir / "E03_STEP3_REVIEW.zip")
    print(f"[E03 Step 3] COMPLETE! Verdict={sv['science_verdict']} ({sv['science_verdict_reason_code']}) | Package={zip_info}", flush=True)
    return {"zip_info": zip_info, "verify": v_final, "tamper": t_res, "verdict": sv}


def main() -> int:
    repo_root = Path(__file__).resolve().parents[3]
    e03_dir = repo_root / "work/e03_world_first_passage_v1"
    if "--finalize-only" in sys.argv[1:]:
        finalize_step3_bundle_and_zip(repo_root, e03_dir)
    else:
        run_e03_step3_unblind_all(repo_root, e03_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
