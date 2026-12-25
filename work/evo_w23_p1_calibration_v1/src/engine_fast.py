"""Fast vectorized NumPy/SciPy engine for local W23-P1 calibration runs (lazy imports ONLY).

100% mathematically isomorphic to `src/logreg_g1_stdlib.py` (parity-verified to < 1e-9).
All numpy/scipy imports are strictly lazy inside functions so pure-stdlib offline verification
on `/usr/bin/python3` (Python 3.9.6, zero third-party packages) NEVER imports numpy/scipy.
"""

from __future__ import annotations

import gzip
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    C_GRID,
    D_START_2016_SHANGHAI_SEC,
    G1_ALPHA,
    G1_DELTA,
    G1_LOSO_MIN_RETENTION,
    G1_MIN_POSITIVE_YEARS,
    IRLS_ARMIJO_C1,
    IRLS_MAX_ITERS,
    IRLS_TOL,
    M_PREREGISTERED,
    OUTER_VAL_YEARS,
    P2_SCALE_MULTIPLIER,
    SYNC_30D_SEC,
    W23_G0_OUTER_COUNTS,
)
from .dgp_spec import annual_drift_n4, build_v3a_buckets_and_base_labels
from .exact_math import student_t_ppf, student_t_sf
from .features_p0 import (
    BINARY_INDICATOR_FEATURES,
    M0_DIM,
    M1_DIM,
    M1_UNORDERED_DIM,
    RAW_CAUSAL_FEATURE_NAMES,
)


_NP: Any = None
_SLA: Any = None
_SSP: Any = None


def _lazy_np_sp() -> Tuple[Any, Any, Any]:
    global _NP, _SLA, _SSP
    if _NP is None:
        import numpy as np
        import scipy.linalg as sla
        import scipy.special as ssp

        _NP, _SLA, _SSP = np, sla, ssp
    return _NP, _SLA, _SSP


def _compute_wave_weights_np(wave_ids: Any) -> Any:
    np, _, _ = _lazy_np_sp()
    uniq, inv, cnts = np.unique(wave_ids, return_inverse=True, return_counts=True)
    return (1.0 / cnts[inv].astype(np.float64)).astype(np.float64)


def _fit_and_standardize_pair_np(
    raw_fit: Any,
    w_fit: Any,
    raw_eval: Any,
) -> Tuple[Any, Any]:
    """Fit V1 quadratic standardizer and z-score feature standardizer on fit split; transform fit & eval."""
    np, _, _ = _lazy_np_sp()

    def _v1_params(raw_x: Any, w: Any) -> Tuple[float, float, float, float]:
        qv = raw_x[:, 1] > 0.5
        bv = raw_x[:, 3] > 0.5
        wq = w[qv]
        wb = w[bv]
        if wq.sum() > 0.0:
            mu_q = float(np.sum(wq * raw_x[qv, 0]) / np.sum(wq))
            sd_q = float(math.sqrt(max(0.0, float(np.sum(wq * (raw_x[qv, 0] - mu_q) ** 2) / np.sum(wq)))))
            if sd_q <= 1e-12:
                sd_q = 1.0
        else:
            mu_q, sd_q = 0.0, 1.0
        if wb.sum() > 0.0:
            mu_b = float(np.sum(wb * raw_x[bv, 2]) / np.sum(wb))
            sd_b = float(math.sqrt(max(0.0, float(np.sum(wb * (raw_x[bv, 2] - mu_b) ** 2) / np.sum(wb)))))
            if sd_b <= 1e-12:
                sd_b = 1.0
        else:
            mu_b, sd_b = 0.0, 1.0
        return mu_b, sd_b, mu_q, sd_q

    def _expand(raw_x: Any, mu_b: float, sd_b: float, mu_q: float, sd_q: float) -> Any:
        n = raw_x.shape[0]
        out = np.empty((n, M1_DIM), dtype=np.float64)
        out[:, :10] = raw_x[:, :10]
        bv = raw_x[:, 3] > 0.5
        qv = raw_x[:, 1] > 0.5
        bz = np.where(bv, (raw_x[:, 2] - mu_b) / sd_b, 0.0)
        qz = np.where(qv, (raw_x[:, 0] - mu_q) / sd_q, 0.0)
        out[:, 10] = np.where(bv, bz * bz, 0.0)
        out[:, 11] = np.where(qv, qz * qz, 0.0)
        out[:, 12] = np.where(bv & qv, bz * qz, 0.0)
        out[:, 13:] = raw_x[:, 10:]
        return out

    mu_b, sd_b, mu_q, sd_q = _v1_params(raw_fit, w_fit)
    x_fit = _expand(raw_fit, mu_b, sd_b, mu_q, sd_q)
    x_eval = _expand(raw_eval, mu_b, sd_b, mu_q, sd_q)

    w_tot = float(np.sum(w_fit))
    w_col = (w_fit / w_tot)[:, None]
    mus = np.sum(w_col * x_fit, axis=0)
    vars_ = np.sum(w_col * (x_fit - mus) ** 2, axis=0)
    sds = np.sqrt(np.maximum(0.0, vars_))
    is_const = sds <= 1e-12
    safe_sd = np.where(is_const, 1.0, sds)

    x_fit_std = np.where(is_const[None, :], 0.0, (x_fit - mus[None, :]) / safe_sd[None, :])
    x_eval_std = np.where(is_const[None, :], 0.0, (x_eval - mus[None, :]) / safe_sd[None, :])
    return np.ascontiguousarray(x_fit_std, dtype=np.float64), np.ascontiguousarray(x_eval_std, dtype=np.float64)


def load_pool_bundle(
    repo_root: Path,
    pool_name: str,
) -> Dict[str, Any]:
    """Load frozen W23-G0 events & fold_mapping + W23-P0 features for one surviving pool (ZERO real Y)."""
    np, sla, _ = _lazy_np_sp()

    events_path = repo_root / "work/evo_w23_census_v1/private_local/events.jsonl.gz"
    fm_path = repo_root / "work/evo_w23_census_v1/private_local/fold_mapping.jsonl.gz"
    feat_path = repo_root / f"work/evo_w23_p0_pregate_v1/private_local/{pool_name}_features_p0.jsonl.gz"

    # 1. Load events for this pool
    events_map: Dict[str, Dict[str, Any]] = {}
    with gzip.open(events_path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["event_type"] == pool_name:
                events_map[r["event_id"]] = r

    # 2. Load fold_mapping eligible rows (outer_v_train, outer_v_val, outer_v_inner_{v-1}_train)
    fold_sets: Dict[str, List[str]] = {}
    fold_meta_audit: Dict[str, Dict[str, Any]] = {}
    with gzip.open(fm_path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["event_type"] != pool_name or not r["eligible_fold"]:
                continue
            fid = r["fold_id"]
            if r["fold_kind"] == "outer" or (
                r["fold_kind"] == "inner"
                and r["role"] == "train"
                and int(r["split_val_year"]) == int(r["outer_val_year"]) - 1
            ):
                fold_sets.setdefault(fid, []).append(r["event_id"])
                m = fold_meta_audit.setdefault(fid, {"max_t_h36": 0, "max_t_h32": 0, "min_year": 9999, "max_year": 0})
                if r.get("t_h36") is not None and int(r["t_h36"]) > m["max_t_h36"]:
                    m["max_t_h36"] = int(r["t_h36"])
                if r.get("t_h32") is not None and int(r["t_h32"]) > m["max_t_h32"]:
                    m["max_t_h32"] = int(r["t_h32"])
                yr = int(r["year"])
                if yr < m["min_year"]:
                    m["min_year"] = yr
                if yr > m["max_year"]:
                    m["max_year"] = yr

    # Verify exact inherited W23-G0 outer-fold counts
    expected_counts = W23_G0_OUTER_COUNTS[pool_name]
    for fid, exp_n in expected_counts.items():
        actual_n = len(fold_sets.get(fid, ()))
        if actual_n != exp_n:
            raise RuntimeError(f"W23-G0 count mismatch for {pool_name}.{fid}: actual={actual_n} != expected={exp_n}")

    # 3. Load features_p0
    feats_map: Dict[str, Dict[str, float]] = {}
    with gzip.open(feat_path, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            feats_map[r["event_id"]] = r["features"]

    # 4. Canonical sorted union of all outer-fold eligible event_ids
    all_id_set = set()
    for v in OUTER_VAL_YEARS:
        all_id_set.update(fold_sets[f"outer_{v}_train"])
        all_id_set.update(fold_sets[f"outer_{v}_val"])
    all_ids = sorted(all_id_set)
    id_to_idx = {eid: i for i, eid in enumerate(all_ids)}
    n_all = len(all_ids)

    raw_x = np.empty((n_all, len(RAW_CAUSAL_FEATURE_NAMES)), dtype=np.float64)
    years = np.empty(n_all, dtype=np.int32)
    t_observes = np.empty(n_all, dtype=np.int64)
    wave_keys: List[str] = []
    symbols: List[str] = []

    for i, eid in enumerate(all_ids):
        ev = events_map[eid]
        ft = feats_map[eid]
        years[i] = int(ev["year"])
        t_observes[i] = int(ev["t_observe"])
        wave_keys.append(str(ev["causal_wave_key"]))
        symbols.append(str(ev["symbol"]))
        for j, fname in enumerate(RAW_CAUSAL_FEATURE_NAMES):
            raw_x[i, j] = float(ft[fname])

    if not bool(np.isfinite(raw_x).all()):
        raise RuntimeError(f"Non-finite feature detected in {pool_name}")

    # Canonical integer mappings for waves, sync_30d blocks, symbols
    uniq_waves = sorted(set(wave_keys))
    wave_to_id = {wk: i for i, wk in enumerate(uniq_waves)}
    wave_ids = np.array([wave_to_id[wk] for wk in wave_keys], dtype=np.int32)

    # Whole-wave start timestamp = min(t_observe) within each wave
    wave_start_ts = np.full(len(uniq_waves), np.iinfo(np.int64).max, dtype=np.int64)
    for i, wid in enumerate(wave_ids):
        if t_observes[i] < wave_start_ts[wid]:
            wave_start_ts[wid] = t_observes[i]
    sync30_raw = ((wave_start_ts[wave_ids] - D_START_2016_SHANGHAI_SEC) // SYNC_30D_SEC).astype(np.int32)
    uniq_sync30 = sorted(set(int(x) for x in sync30_raw))
    sync30_to_id = {b: i for i, b in enumerate(uniq_sync30)}
    sync30_ids = np.array([sync30_to_id[int(b)] for b in sync30_raw], dtype=np.int32)

    uniq_syms = sorted(set(symbols))
    sym_to_id = {s: i for i, s in enumerate(uniq_syms)}
    sym_ids = np.array([sym_to_id[s] for s in symbols], dtype=np.int32)

    # 5. Deterministic pool-level DGP covariates (strictly <= t0 frozen features)
    bv = raw_x[:, 3] > 0.5
    qv = raw_x[:, 1] > 0.5
    b_raw = raw_x[:, 2]
    q_raw = raw_x[:, 0]
    mu_b = float(b_raw[bv].mean())
    sd_b = float(b_raw[bv].std())
    mu_q = float(q_raw[qv].mean())
    sd_q = float(q_raw[qv].std())
    b_z = np.where(bv, (b_raw - mu_b) / sd_b, 0.0)
    q_z = np.where(qv, (q_raw - mu_q) / sd_q, 0.0)
    eta_m0 = -0.3 + 0.5 * b_z + 0.4 * q_z + 0.3 * b_z * q_z + 0.2 * (q_z ** 2)

    # Build pool-level M0 (13), M1_unordered_extra (31), M1_unordered (44), M1_ordered_extra (27)
    x_m0_pool = np.column_stack(
        [
            raw_x[:, :10],
            np.where(bv, b_z * b_z, 0.0),
            np.where(qv, q_z * q_z, 0.0),
            np.where(bv & qv, b_z * q_z, 0.0),
        ]
    )
    x_unord_extra = raw_x[:, 10:41]  # 31 cols
    x_ord_extra = raw_x[:, 41:]      # 27 cols
    x_unord_pool = np.column_stack([x_m0_pool, x_unord_extra])  # 44 cols

    # u_unord: standardized fixed composite of M1_unordered \ M0 (strictly ZERO weight on M1 \ M1_unordered)
    u_sd = x_unord_extra.std(axis=0)
    u_mu = x_unord_extra.mean(axis=0)
    u_norm = np.where(u_sd[None, :] > 1e-12, (x_unord_extra - u_mu[None, :]) / np.where(u_sd > 1e-12, u_sd, 1.0)[None, :], 0.0)
    u_raw_comp = u_norm.mean(axis=1)
    u_unord = (u_raw_comp - u_raw_comp.mean()) / u_raw_comp.std()

    # z_ord: fixed composite of M1_ordered_extra orthogonally residualized against [1, M1_unordered] via pivoted QR
    o_sd = x_ord_extra.std(axis=0)
    o_mu = x_ord_extra.mean(axis=0)
    o_norm = np.where(o_sd[None, :] > 1e-12, (x_ord_extra - o_mu[None, :]) / np.where(o_sd > 1e-12, o_sd, 1.0)[None, :], 0.0)
    z_raw_comp = o_norm.mean(axis=1)

    design_unord = np.column_stack([np.ones(n_all, dtype=np.float64), x_unord_pool])
    q_mat, r_mat, _ = sla.qr(design_unord, mode="economic", pivoting=True)
    diag_abs = np.abs(np.diag(r_mat))
    rank = int(np.sum(diag_abs > 1e-10 * diag_abs[0]))
    q_r = q_mat[:, :rank]
    # Double-pass Gram-Schmidt orthogonal projection for full float64 precision
    z_perp = z_raw_comp - q_r @ (q_r.T @ z_raw_comp)
    z_perp = z_perp - q_r @ (q_r.T @ z_perp)
    z_ord = (z_perp - z_perp.mean()) / z_perp.std()

    # Verify orthogonality: max |corr(z_ord, M1_unordered)| < 1e-12
    max_corr = 0.0
    for j in range(x_unord_pool.shape[1]):
        col = x_unord_pool[:, j]
        if col.std() > 1e-12:
            c_val = abs(float(np.corrcoef(z_ord, col)[0, 1]))
            if c_val > max_corr:
                max_corr = c_val
    if max_corr >= 1e-12:
        raise RuntimeError(f"z_ord orthogonality failed on {pool_name}: max_corr={max_corr:.3e}")

    # Verify R^2(z_ord ~ [1, M1]) == 1.0
    x_full_pool = np.column_stack([np.ones(n_all), x_unord_pool, x_ord_extra])
    coef_chk, *_ = np.linalg.lstsq(x_full_pool, z_ord, rcond=None)
    r2_z_ord_m1 = float(np.corrcoef(z_ord, x_full_pool @ coef_chk)[0, 1] ** 2)

    # Precompute continuous scaling mask for P2_neg_ctrl
    scale_vec = np.array(
        [1.0 if name in BINARY_INDICATOR_FEATURES else P2_SCALE_MULTIPLIER for name in RAW_CAUSAL_FEATURE_NAMES],
        dtype=np.float64,
    )
    raw_x_p2 = raw_x * scale_vec[None, :]

    # 6. Precompute exact fold splits and fold-standardized matrices for scale=1.0 and scale=3.5 (P2_neg_ctrl)
    folds_std_unit: List[Dict[str, Any]] = []
    folds_std_p2: List[Dict[str, Any]] = []
    fold_proof_rows: Dict[str, Dict[str, Any]] = {}
    p2_max_std_diff = 0.0

    for v in OUTER_VAL_YEARS:
        tr_ids = sorted(fold_sets[f"outer_{v}_train"])
        va_ids = sorted(fold_sets[f"outer_{v}_val"])
        itr_ids = sorted(fold_sets[f"outer_{v}_inner_{v - 1}_train"])
        tr_set = set(tr_ids)
        va_set = set(va_ids)
        itr_set = set(itr_ids)
        iva_ids = sorted(eid for eid in tr_ids if int(events_map[eid]["year"]) == v - 1)
        iva_set = set(iva_ids)

        # Hard fold-isolation assertions
        assert itr_set.issubset(tr_set), f"{pool_name} outer_{v}: inner_train not subset of outer_train"
        assert iva_set.issubset(tr_set), f"{pool_name} outer_{v}: inner_val not subset of outer_train"
        assert len(itr_set & iva_set) == 0, f"{pool_name} outer_{v}: inner_train overlaps inner_val"
        assert len(tr_set & va_set) == 0, f"{pool_name} outer_{v}: outer_train overlaps outer_val"

        idx_tr = np.array([id_to_idx[e] for e in tr_ids], dtype=np.int32)
        idx_va = np.array([id_to_idx[e] for e in va_ids], dtype=np.int32)
        idx_itr = np.array([id_to_idx[e] for e in itr_ids], dtype=np.int32)
        idx_iva = np.array([id_to_idx[e] for e in iva_ids], dtype=np.int32)

        w_tr = _compute_wave_weights_np(wave_ids[idx_tr])
        w_va = _compute_wave_weights_np(wave_ids[idx_va])
        w_itr = _compute_wave_weights_np(wave_ids[idx_itr])
        w_iva = _compute_wave_weights_np(wave_ids[idx_iva])

        x_itr_1, x_iva_1 = _fit_and_standardize_pair_np(raw_x[idx_itr], w_itr, raw_x[idx_iva])
        x_tr_1, x_va_1 = _fit_and_standardize_pair_np(raw_x[idx_tr], w_tr, raw_x[idx_va])

        x_itr_p2, x_iva_p2 = _fit_and_standardize_pair_np(raw_x_p2[idx_itr], w_itr, raw_x_p2[idx_iva])
        x_tr_p2, x_va_p2 = _fit_and_standardize_pair_np(raw_x_p2[idx_tr], w_tr, raw_x_p2[idx_va])

        p2_max_std_diff = max(
            p2_max_std_diff,
            float(np.max(np.abs(x_itr_p2 - x_itr_1))),
            float(np.max(np.abs(x_iva_p2 - x_iva_1))),
            float(np.max(np.abs(x_tr_p2 - x_tr_1))),
            float(np.max(np.abs(x_va_p2 - x_va_1))),
        )

        # Precompute contiguous per-arm augmented matrices & transposes for fast BLAS DSYRK/DGEMM
        arm_widths = (1 + M0_DIM, 1 + M1_UNORDERED_DIM, 1 + M1_DIM)

        def _pack(xi_tr: Any, xi_va: Any, xo_tr: Any, xo_va: Any) -> Dict[str, Any]:
            x_itr_full = np.column_stack([np.ones(len(idx_itr)), xi_tr])
            x_iva_full = np.column_stack([np.ones(len(idx_iva)), xi_va])
            x_tr_full = np.column_stack([np.ones(len(idx_tr)), xo_tr])
            x_va_full = np.column_stack([np.ones(len(idx_va)), xo_va])
            return {
                "year": v,
                "idx_itr": idx_itr,
                "idx_iva": idx_iva,
                "idx_tr": idx_tr,
                "idx_va": idx_va,
                "w_itr": w_itr,
                "w_iva": w_iva,
                "w_tr": w_tr,
                "w_va": w_va,
                "w_iva_sum": float(np.sum(w_iva)),
                "w_va_sum": float(np.sum(w_va)),
                "X_itr_arms": tuple(np.ascontiguousarray(x_itr_full[:, :w_dim]) for w_dim in arm_widths),
                "X_itr_T_arms": tuple(np.ascontiguousarray(x_itr_full[:, :w_dim].T) for w_dim in arm_widths),
                "X_iva_arms": tuple(np.ascontiguousarray(x_iva_full[:, :w_dim]) for w_dim in arm_widths),
                "X_tr_arms": tuple(np.ascontiguousarray(x_tr_full[:, :w_dim]) for w_dim in arm_widths),
                "X_tr_T_arms": tuple(np.ascontiguousarray(x_tr_full[:, :w_dim].T) for w_dim in arm_widths),
                "X_va_arms": tuple(np.ascontiguousarray(x_va_full[:, :w_dim]) for w_dim in arm_widths),
                "sym_va": sym_ids[idx_va],
            }

        folds_std_unit.append(_pack(x_itr_1, x_iva_1, x_tr_1, x_va_1))
        folds_std_p2.append(_pack(x_itr_p2, x_iva_p2, x_tr_p2, x_va_p2))

        fold_proof_rows[f"outer_{v}"] = {
            "outer_val_year": v,
            "outer_train_n": len(tr_ids),
            "outer_val_n": len(va_ids),
            "inner_train_n": len(itr_ids),
            "inner_val_n": len(iva_ids),
            "inner_train_subset_of_outer_train": True,
            "inner_val_subset_of_outer_train": True,
            "inner_disjoint": True,
            "outer_disjoint": True,
            "outer_train_max_t_h36": int(fold_meta_audit[f"outer_{v}_train"]["max_t_h36"]),
            "inner_train_max_t_h36": int(fold_meta_audit[f"outer_{v}_inner_{v - 1}_train"]["max_t_h36"]),
        }

    # 7. Precompute 3-scheme cluster group index arrays & exact t_crit_bonf across the 4 outer val folds
    val_wave_keys_all: List[int] = []
    val_sym30_keys_all: List[Tuple[int, int]] = []
    val_sync30_keys_all: List[int] = []
    val_offsets: List[Tuple[int, int]] = []
    cursor = 0
    for fobj in folds_std_unit:
        idx_va = fobj["idx_va"]
        n_v = len(idx_va)
        val_offsets.append((cursor, cursor + n_v))
        cursor += n_v
        for i in idx_va:
            wid = int(wave_ids[i])
            sid = int(sym_ids[i])
            sblk = int(sync30_raw[i])
            val_wave_keys_all.append(wid)
            val_sym30_keys_all.append((sid, sblk))
            val_sync30_keys_all.append(sblk)

    def _remap_int_keys(keys: Sequence[Any]) -> Tuple[Any, int, float]:
        uniq = sorted(set(keys))
        k2i = {k: i for i, k in enumerate(uniq)}
        arr = np.array([k2i[k] for k in keys], dtype=np.int32)
        g_cnt = len(uniq)
        t_crit = student_t_ppf(1.0 - G1_ALPHA / float(M_PREREGISTERED), float(g_cnt - 1))
        return arr, g_cnt, float(t_crit)

    cl_wave_idx, cl_wave_g, cl_wave_tcrit = _remap_int_keys(val_wave_keys_all)
    cl_sym30_idx, cl_sym30_g, cl_sym30_tcrit = _remap_int_keys(val_sym30_keys_all)
    cl_sync30_idx, cl_sync30_g, cl_sync30_tcrit = _remap_int_keys(val_sync30_keys_all)

    # 8. Precompute v3A exact equal-length whole-wave permutation plan
    v3a_plan = build_v3a_buckets_and_base_labels(all_ids, [int(y) for y in years], wave_keys)
    # Compact numpy bucket structure for fast v3A permutations
    v3a_buckets_np: List[Tuple[Any, Any]] = []
    for bspec in v3a_plan["buckets"]:
        wlist = bspec["waves"]
        if len(wlist) <= 1:
            continue
        # Shape (n_waves, wave_len) of event indices
        idx_mat = np.array([v3a_plan["wave_to_indices"][wk] for wk in wlist], dtype=np.int32)
        v3a_buckets_np.append((idx_mat, np.array(v3a_plan["base_y"], dtype=np.int8)[idx_mat]))

    # 9. Precompute base logits for all non-power Gaussian copula environments
    drift_vec = np.array([annual_drift_n4(int(yr)) for yr in years], dtype=np.float64)
    logits_fixed = {
        "N0": np.zeros(n_all, dtype=np.float64),
        "N1": np.zeros(n_all, dtype=np.float64),
        "N2": eta_m0 + 0.35 * u_unord,
        "N2_step": -0.6 + 1.4 * (q_z < -0.65).astype(np.float64) + 0.35 * u_unord,
        "N3": eta_m0 + 0.35 * u_unord,
        "N4": drift_vec + 0.5 * b_z + 0.4 * q_z + 0.3 * b_z * q_z + 0.2 * (q_z ** 2) + 0.35 * u_unord,
        "v3B": eta_m0 + 0.35 * u_unord,
        "P2_neg_ctrl": -0.9 + eta_m0 + 0.35 * u_unord,
        "P1_base": eta_m0 + 0.35 * u_unord,
    }

    return {
        "pool_name": pool_name,
        "n_all": n_all,
        "n_waves": len(uniq_waves),
        "n_sync30": len(uniq_sync30),
        "n_symbols": len(uniq_syms),
        "unique_symbols": uniq_syms,
        "all_ids": all_ids,
        "years": years,
        "wave_ids": wave_ids,
        "sync30_ids": sync30_ids,
        "sym_ids": sym_ids,
        "b_z": b_z,
        "q_z": q_z,
        "eta_m0": eta_m0,
        "u_unord": u_unord,
        "z_ord": z_ord,
        "logits_fixed": logits_fixed,
        "folds_unit": folds_std_unit,
        "folds_p2": folds_std_p2,
        "val_offsets": val_offsets,
        "val_total_n": cursor,
        "clusters": {
            "causal_wave": (cl_wave_idx, cl_wave_g, cl_wave_tcrit),
            "symbol_x_30d": (cl_sym30_idx, cl_sym30_g, cl_sym30_tcrit),
            "sync_30d": (cl_sync30_idx, cl_sync30_g, cl_sync30_tcrit),
        },
        "v3a_base_y": np.array(v3a_plan["base_y"], dtype=np.int8),
        "v3a_buckets_np": v3a_buckets_np,
        "v3a_meta": {
            "total_waves": v3a_plan["total_waves"],
            "exchangeable_waves": v3a_plan["exchangeable_waves"],
            "exchangeable_weight_share": v3a_plan["exchangeable_weight_share"],
            "singleton_bucket_count": v3a_plan["singleton_bucket_count"],
            "bucket_count": v3a_plan["bucket_count"],
        },
        "diagnostics": {
            "unord_design_rank": rank,
            "z_ord_max_abs_corr_with_m1_unordered": max_corr,
            "z_ord_r2_on_m1": r2_z_ord_m1,
            "p2_scale_standardization_max_abs_diff": p2_max_std_diff,
            "cluster_counts_4yr_val": {
                "causal_wave": cl_wave_g,
                "symbol_x_30d": cl_sym30_g,
                "sync_30d": cl_sync30_g,
            },
            "fold_proof": fold_proof_rows,
        },
    }


def fit_l2_logistic_irls_np(
    x_aug: Any,
    y: Any,
    w: Any,
    c_reg: float,
    *,
    x_aug_t: Any = None,
    init_theta: Any = None,
    tol: float = IRLS_TOL,
    max_iters: int = IRLS_MAX_ITERS,
) -> Tuple[Any, bool, int]:
    """Damped Newton-IRLS weighted L2 logistic regression in NumPy/SciPy (unpenalized intercept)."""
    np, sla, ssp = _lazy_np_sp()
    d = x_aug.shape[1]
    inv_c = 1.0 / float(c_reg)
    y_f = y.astype(np.float64, copy=False)
    w_sum = float(np.sum(w))
    p_bar = float(np.dot(w, y_f)) / w_sum if w_sum > 0.0 else 0.5
    if p_bar <= 1e-12 or p_bar >= 1.0 - 1e-12:
        p_clip = min(1.0 - 1e-9, max(1e-9, p_bar))
        th = np.zeros(d, dtype=np.float64)
        th[0] = math.log(p_clip / (1.0 - p_clip))
        return th, True, 0

    if init_theta is not None:
        theta = init_theta.copy()
    else:
        theta = np.zeros(d, dtype=np.float64)
        theta[0] = math.log(p_bar / (1.0 - p_bar))

    pen_diag = np.full(d, inv_c, dtype=np.float64)
    pen_diag[0] = 1e-12
    xt = x_aug_t if x_aug_t is not None else np.ascontiguousarray(x_aug.T)
    dsyrk = sla.blas.dsyrk

    eta = x_aug @ theta
    cur_loss = float(np.dot(w, np.logaddexp(0.0, eta) - y_f * eta)) + 0.5 * inv_c * float(np.dot(theta[1:], theta[1:]))

    converged = False
    iters_done = 0

    for it in range(1, max_iters + 1):
        iters_done = it
        prob = ssp.expit(eta)
        diff = w * (prob - y_f)
        grad = xt @ diff
        grad[1:] += inv_c * theta[1:]

        sqrt_s = np.sqrt(w * np.maximum(prob * (1.0 - prob), 1e-15))
        # Fast BLAS symmetric lower-triangle Hessian H = (X^T * sqrt_s) @ (X^T * sqrt_s)^T
        ws_xt = xt * sqrt_s[None, :]
        hess = dsyrk(1.0, ws_xt, trans=0, lower=1)
        hess.flat[:: d + 1] += pen_diag

        try:
            cho = sla.cho_factor(hess, lower=True, overwrite_a=True, check_finite=False)
            step = sla.cho_solve(cho, -grad, check_finite=False)
        except Exception:
            hess = (xt * (sqrt_s * sqrt_s)[None, :]) @ x_aug
            hess.flat[:: d + 1] += pen_diag + 1e-8
            step = np.linalg.solve(hess, -grad)

        g_dot_step = float(np.dot(grad, step))
        if g_dot_step >= 0.0:
            step = -grad
            g_dot_step = float(np.dot(grad, step))

        x_step = x_aug @ step
        alpha = 1.0
        new_theta = theta
        new_eta = eta
        new_loss = cur_loss
        for _ in range(30):
            cand_theta = theta + alpha * step
            cand_eta = eta + alpha * x_step
            cand_loss = float(np.dot(w, np.logaddexp(0.0, cand_eta) - y_f * cand_eta)) + 0.5 * inv_c * float(
                np.dot(cand_theta[1:], cand_theta[1:])
            )
            if cand_loss <= cur_loss + IRLS_ARMIJO_C1 * alpha * g_dot_step + 1e-14:
                new_theta = cand_theta
                new_eta = cand_eta
                new_loss = cand_loss
                break
            alpha *= 0.5
        else:
            new_theta = theta + alpha * step
            new_eta = eta + alpha * x_step
            new_loss = float(np.dot(w, np.logaddexp(0.0, new_eta) - y_f * new_eta)) + 0.5 * inv_c * float(
                np.dot(new_theta[1:], new_theta[1:])
            )

        max_step = float(np.max(np.abs(new_theta - theta)))
        theta = new_theta
        eta = new_eta
        cur_loss = new_loss
        if max_step < tol:
            converged = True
            break

    return theta, converged, iters_done


def weighted_delong_np(y: Any, scores: Any, w: Any) -> Tuple[float, Any]:
    """Exact O(n log n) weighted AUC and DeLong influence u_i (sum u_i == 0) in NumPy."""
    np, _, _ = _lazy_np_sp()
    n = len(y)
    is_pos = y == 1
    w1 = float(np.sum(w[is_pos]))
    w0 = float(np.sum(w[~is_pos]))
    if w1 <= 0.0 or w0 <= 0.0:
        return 0.5, np.zeros(n, dtype=np.float64)

    order = np.argsort(scores, kind="mergesort")
    s_sorted = scores[order]
    y_sorted = is_pos[order]
    w_sorted = w[order]

    w1_s = np.where(y_sorted, w_sorted, 0.0)
    w0_s = np.where(y_sorted, 0.0, w_sorted)

    # Identify exact tie group boundaries
    diff_mask = np.empty(n, dtype=bool)
    diff_mask[0] = True
    diff_mask[1:] = s_sorted[1:] != s_sorted[:-1]
    starts = np.flatnonzero(diff_mask)

    if len(starts) == n:
        # Fast path: zero ties (vast majority of continuous logistic predictions)
        cum_w0 = np.cumsum(w0_s) - w0_s
        cum_w1 = np.cumsum(w1_s)
        above_w1 = w1 - cum_w1
        v_sorted = np.where(y_sorted, cum_w0 / w0, above_w1 / w1)
        auc = float(np.dot(w1_s, cum_w0)) / (w1 * w0)
    else:
        # Exact tie-group path
        g_w0 = np.add.reduceat(w0_s, starts)
        g_w1 = np.add.reduceat(w1_s, starts)
        g_cum_w0 = np.cumsum(g_w0) - g_w0
        g_cum_w1 = np.cumsum(g_w1)
        g_above_w1 = w1 - g_cum_w1

        g_v10 = (g_cum_w0 + 0.5 * g_w0) / w0
        g_v01 = (g_above_w1 + 0.5 * g_w1) / w1
        auc = float(np.dot(g_w1, g_cum_w0 + 0.5 * g_w0)) / (w1 * w0)

        counts = np.diff(np.append(starts, n))
        v10_exp = np.repeat(g_v10, counts)
        v01_exp = np.repeat(g_v01, counts)
        v_sorted = np.where(y_sorted, v10_exp, v01_exp)

    u_sorted = np.where(y_sorted, (w_sorted / w1) * (v_sorted - auc), (w_sorted / w0) * (v_sorted - auc))
    u = np.empty(n, dtype=np.float64)
    u[order] = u_sorted
    return auc, u


def weighted_auc_only_np(y: Any, scores: Any, w: Any) -> float:
    auc, _ = weighted_delong_np(y, scores, w)
    return auc


def generate_synthetic_labels_np(
    bundle: Dict[str, Any],
    env_id: str,
    gamma: float,
    seed: int,
) -> Tuple[Any, Optional[float]]:
    """Generate deterministic synthetic binary labels Y* for one draw (returns (y_all, swap_rate_or_None))."""
    np, _, ssp = _lazy_np_sp()
    rng = np.random.default_rng(int(seed))

    if env_id == "v3A":
        y_perm = bundle["v3a_base_y"].copy()
        swapped = 0
        total_w = int(bundle["v3a_meta"]["total_waves"])
        for idx_mat, base_lbl_mat in bundle["v3a_buckets_np"]:
            k = idx_mat.shape[0]
            perm = rng.permutation(k)
            swapped += int(np.sum(perm != np.arange(k)))
            y_perm[idx_mat] = base_lbl_mat[perm]
        swap_rate = float(swapped) / float(total_w) if total_w > 0 else 0.0
        return y_perm, swap_rate

    if env_id in ("P1_delta", "P1_2delta"):
        logit = bundle["logits_fixed"]["P1_base"] + float(gamma) * bundle["z_ord"]
        rho_w, rho_s = 0.4, 0.2
    else:
        logit = bundle["logits_fixed"][env_id]
        if env_id == "N0" or env_id == "N2" or env_id == "N2_step":
            rho_w, rho_s = 0.0, 0.0
        elif env_id == "N1":
            rho_w, rho_s = 0.4, 0.0
        elif env_id in ("N3", "v3B"):
            rho_w, rho_s = 0.4, 0.2
        elif env_id in ("N4", "P2_neg_ctrl"):
            rho_w, rho_s = 0.2, 0.1
        else:
            raise ValueError(f"Unknown env_id: {env_id}")

    rho_ind = max(0.0, 1.0 - rho_w - rho_s)
    z_lat = np.zeros(bundle["n_all"], dtype=np.float64)
    if rho_w > 0.0:
        eps_w = rng.standard_normal(bundle["n_waves"])
        z_lat += math.sqrt(rho_w) * eps_w[bundle["wave_ids"]]
    if rho_s > 0.0:
        eps_s = rng.standard_normal(bundle["n_sync30"])
        z_lat += math.sqrt(rho_s) * eps_s[bundle["sync30_ids"]]
    if rho_ind > 0.0:
        eps_i = rng.standard_normal(bundle["n_all"])
        z_lat += math.sqrt(rho_ind) * eps_i

    y_star = (ssp.ndtr(z_lat) < ssp.expit(logit)).astype(np.int8)
    return y_star, None


def evaluate_one_round_np(
    bundle: Dict[str, Any],
    env_id: str,
    gamma: float,
    seed: int,
    *,
    full_gates: bool = True,
) -> Dict[str, Any]:
    """Run one complete synthetic round (4 outer folds x 3 arms x 6-C inner CV + refit + IU G1 test)."""
    np, _, ssp = _lazy_np_sp()
    y_all, swap_rate = generate_synthetic_labels_np(bundle, env_id, gamma, seed)
    folds = bundle["folds_p2"] if env_id == "P2_neg_ctrl" else bundle["folds_unit"]

    n_val_tot = int(bundle["val_total_n"])
    d_inf_m0_all = np.empty(n_val_tot, dtype=np.float64)
    d_inf_un_all = np.empty(n_val_tot, dtype=np.float64)

    d_auc_m0_yrs: List[float] = []
    d_auc_un_yrs: List[float] = []
    bs_m0_yrs: List[float] = []
    bs_un_yrs: List[float] = []
    bs_m1_yrs: List[float] = []
    val_preds_per_fold: List[Tuple[Any, Any, Any, Any, Any, Any]] = []
    non_converged = 0

    for f_idx, fobj in enumerate(folds):
        y_itr = y_all[fobj["idx_itr"]]
        y_iva = y_all[fobj["idx_iva"]]
        y_tr = y_all[fobj["idx_tr"]]
        y_va = y_all[fobj["idx_va"]]
        w_itr = fobj["w_itr"]
        w_iva = fobj["w_iva"]
        w_tr = fobj["w_tr"]
        w_va = fobj["w_va"]
        w_iva_sum = fobj["w_iva_sum"]
        w_va_sum = fobj["w_va_sum"]

        arm_preds: List[Any] = []
        for a_idx in range(3):
            X_itr = fobj["X_itr_arms"][a_idx]
            X_itr_t = fobj["X_itr_T_arms"][a_idx]
            X_iva = fobj["X_iva_arms"][a_idx]
            best_c = C_GRID[0]
            best_bs = float("inf")
            best_th = None
            prev_th = None
            for c_val in C_GRID:
                th, conv, _ = fit_l2_logistic_irls_np(
                    X_itr, y_itr, w_itr, c_val, x_aug_t=X_itr_t, init_theta=prev_th
                )
                if not conv:
                    non_converged += 1
                prev_th = th
                p_iva = ssp.expit(X_iva @ th)
                bs = float(np.dot(w_iva, (p_iva - y_iva) ** 2)) / w_iva_sum
                if bs < best_bs:
                    best_bs = bs
                    best_c = c_val
                    best_th = th

            X_tr = fobj["X_tr_arms"][a_idx]
            X_tr_t = fobj["X_tr_T_arms"][a_idx]
            X_va = fobj["X_va_arms"][a_idx]
            th_out, conv_out, _ = fit_l2_logistic_irls_np(
                X_tr, y_tr, w_tr, best_c, x_aug_t=X_tr_t, init_theta=best_th
            )
            if not conv_out:
                non_converged += 1
            arm_preds.append(ssp.expit(X_va @ th_out))

        p_m0, p_un, p_m1 = arm_preds
        auc_m0, u_m0 = weighted_delong_np(y_va, p_m0, w_va)
        auc_un, u_un = weighted_delong_np(y_va, p_un, w_va)
        auc_m1, u_m1 = weighted_delong_np(y_va, p_m1, w_va)

        d_auc_m0_yrs.append(auc_m1 - auc_m0)
        d_auc_un_yrs.append(auc_m1 - auc_un)

        if full_gates:
            bs_m0_yrs.append(float(np.dot(w_va, (p_m0 - y_va) ** 2)) / w_va_sum)
            bs_un_yrs.append(float(np.dot(w_va, (p_un - y_va) ** 2)) / w_va_sum)
            bs_m1_yrs.append(float(np.dot(w_va, (p_m1 - y_va) ** 2)) / w_va_sum)
            s0, s1 = bundle["val_offsets"][f_idx]
            d_inf_m0_all[s0:s1] = 0.25 * (u_m1 - u_m0)
            d_inf_un_all[s0:s1] = 0.25 * (u_m1 - u_un)
            val_preds_per_fold.append((y_va, w_va, fobj["sym_va"], p_m0, p_un, p_m1))

    delta_m0 = 0.25 * sum(d_auc_m0_yrs)
    delta_un = 0.25 * sum(d_auc_un_yrs)
    eff = min(delta_m0, delta_un)

    if not full_gates:
        return {
            "seed": int(seed),
            "eff": float(eff),
            "delta_m1_vs_m0": float(delta_m0),
            "delta_m1_vs_m1_unordered": float(delta_un),
            "non_converged": non_converged,
        }

    def _cluster_cons(delta_4yr: float, z_vec: Any) -> Tuple[float, float]:
        p_max = 0.0
        lb_min = float("inf")
        for _, (c_idx, g_cnt, t_crit) in bundle["clusters"].items():
            sums = np.bincount(c_idx, weights=z_vec, minlength=g_cnt)
            df = g_cnt - 1
            var = (float(g_cnt) / float(df)) * float(np.dot(sums, sums))
            se = math.sqrt(max(0.0, var))
            if se <= 1e-15:
                p_1s = 1.0
                lb = 0.0
            else:
                p_1s = student_t_sf(delta_4yr / se, float(df))
                lb = delta_4yr - t_crit * se
            if p_1s > p_max:
                p_max = p_1s
            if lb < lb_min:
                lb_min = lb
        return p_max, lb_min

    p_cons_m0, lb_cons_m0 = _cluster_cons(delta_m0, d_inf_m0_all)
    p_cons_un, lb_cons_un = _cluster_cons(delta_un, d_inf_un_all)

    rej_nom = bool(eff > 0.0 and p_cons_m0 <= G1_ALPHA and p_cons_un <= G1_ALPHA)

    bonf_alpha = G1_ALPHA / float(M_PREREGISTERED)
    bs_m0 = 0.25 * sum(bs_m0_yrs)
    bs_un = 0.25 * sum(bs_un_yrs)
    bs_m1 = 0.25 * sum(bs_m1_yrs)
    pos_yrs_m0 = sum(1 for d in d_auc_m0_yrs if d > 0.0)
    pos_yrs_un = sum(1 for d in d_auc_un_yrs if d > 0.0)

    # Short-circuit LOSO only if all 4 prerequisite promotion conditions hold (exact equivalence!)
    pre_pro_m0 = (
        delta_m0 >= G1_DELTA
        and p_cons_m0 <= bonf_alpha
        and lb_cons_m0 > 0.0
        and bs_m1 <= bs_m0
        and pos_yrs_m0 >= G1_MIN_POSITIVE_YEARS
    )
    pre_pro_un = (
        delta_un >= G1_DELTA
        and p_cons_un <= bonf_alpha
        and lb_cons_un > 0.0
        and bs_m1 <= bs_un
        and pos_yrs_un >= G1_MIN_POSITIVE_YEARS
    )

    rej_pro = False
    if pre_pro_m0 and pre_pro_un:
        n_syms = int(bundle["n_symbols"])
        min_loso_m0 = delta_m0
        min_loso_un = delta_un
        for drop_sid in range(n_syms):
            acc_m0 = 0.0
            acc_un = 0.0
            for y_va, w_va, sym_va, p_m0, p_un, p_m1 in val_preds_per_fold:
                keep = sym_va != drop_sid
                yk = y_va[keep]
                wk = w_va[keep]
                a1 = weighted_auc_only_np(yk, p_m1[keep], wk)
                a0 = weighted_auc_only_np(yk, p_m0[keep], wk)
                au = weighted_auc_only_np(yk, p_un[keep], wk)
                acc_m0 += a1 - a0
                acc_un += a1 - au
            d_m0_k = 0.25 * acc_m0
            d_un_k = 0.25 * acc_un
            if d_m0_k < min_loso_m0:
                min_loso_m0 = d_m0_k
            if d_un_k < min_loso_un:
                min_loso_un = d_un_k
        if (
            min_loso_m0 >= G1_LOSO_MIN_RETENTION * delta_m0
            and min_loso_un >= G1_LOSO_MIN_RETENTION * delta_un
        ):
            rej_pro = True

    return {
        "seed": int(seed),
        "eff": float(eff),
        "delta_m1_vs_m0": float(delta_m0),
        "delta_m1_vs_m1_unordered": float(delta_un),
        "p_cons_m0": float(p_cons_m0),
        "p_cons_unord": float(p_cons_un),
        "lb_cons_m0": float(lb_cons_m0),
        "lb_cons_unord": float(lb_cons_un),
        "rej_nom": bool(rej_nom),
        "rej_pro": bool(rej_pro),
        "swap_rate": swap_rate,
        "non_converged": non_converged,
    }


# =============================================================================================
# Spawn Worker Pool Entrypoints (<= 4 workers, each inside its own active SandboxAuditGuard)
# =============================================================================================

_WORKER_BUNDLE: Optional[Dict[str, Any]] = None
_WORKER_GUARD: Optional[Any] = None


def worker_init_pool(repo_root_str: str, sandbox_root_str: str, pool_name: str) -> None:
    """Initializer for spawned worker process: enforces 1-thread BLAS + SandboxAuditGuard."""
    global _WORKER_BUNDLE, _WORKER_GUARD
    import os

    from .guard import SandboxAuditGuard

    os.environ["OMP_NUM_THREADS"] = "1"
    os.environ["OPENBLAS_NUM_THREADS"] = "1"
    os.environ["MKL_NUM_THREADS"] = "1"
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    os.environ["NUMEXPR_NUM_THREADS"] = "1"
    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

    repo_root = Path(repo_root_str).resolve()
    sandbox_root = Path(sandbox_root_str).resolve()
    os.chdir(sandbox_root)
    allowed_files = [
        repo_root / "work/evo_w23_census_v1/private_local/events.jsonl.gz",
        repo_root / "work/evo_w23_census_v1/private_local/fold_mapping.jsonl.gz",
        repo_root / "work/evo_w23_census_v1/private_local/clock_index.jsonl.gz",
        repo_root / f"work/evo_w23_p0_pregate_v1/private_local/{pool_name}_features_p0.jsonl.gz",
    ]
    guard = SandboxAuditGuard(
        sandbox_root=sandbox_root,
        local=True,
        repo_root=repo_root,
        allowed_read_files=allowed_files,
        allowed_write_dirs=(sandbox_root / "tmp",),
        allow_subprocess_exe=frozenset(),
    )
    guard.activate(f"worker_{pool_name}").__enter__()
    _WORKER_GUARD = guard
    _WORKER_BUNDLE = load_pool_bundle(repo_root, pool_name)


def worker_eval_batch(args: Tuple[str, float, List[int], bool]) -> List[Dict[str, Any]]:
    """Evaluate a deterministic batch of seeds inside a guarded worker process."""
    if _WORKER_BUNDLE is None:
        raise RuntimeError("Worker bundle not initialized")
    env_id, gamma, seeds, full_gates = args
    return [evaluate_one_round_np(_WORKER_BUNDLE, env_id, float(gamma), int(s), full_gates=full_gates) for s in seeds]


def worker_get_audit_snapshot(_: int) -> Dict[str, Any]:
    """Return the worker's SandboxAuditGuard audit snapshot."""
    if _WORKER_GUARD is None:
        return {"unexpected_denial_count": 0, "unexpected_denials": []}
    return _WORKER_GUARD.snapshot_audit()

