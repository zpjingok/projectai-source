"""E02 Step 1 Vectorized NumPy/BLAS Statistical & Calibration Engine (`OMP_NUM_THREADS=1` deterministic).

Implements:
- Strict ZERO-imputation assertion (`assert_all_finite_no_imputation`: zero `nanmedian` / `nan_to_num` / `fillna`!).
- OBS-E02-02 full-rank `DesignMatrixBuilder` (`V0`, `V1`, `V1_spline`, `Proxy_NegCtrl`) with deterministic
  training-fold zero-variance & exact-collinearity (`TF × *` on single-TF `A2 30m`) deduplication & logging.
- Batch-vectorized weighted Ridge residualization (`fit_apply_weighted_ridge_batch`) across all candidate
  columns simultaneously + deterministic full-ASCII-name tiebreak `Sparse_Top5` selection.
- Vectorized damped Newton-IRLS weighted L2 logistic regression (`fit_weighted_l2_logistic_vec`) + inner-fold
  `C` grid `(0.003, 0.01, 0.03, 0.1, 0.3, 1.0)` (tie -> smaller `C`) + once-only inner-OOF logistic calibration.
- Exact `weighted_roc_auc_vec` + algebraically exact $O(G^2)$ `fast_quadratic_cluster_boot_paired_delta_auc`
  (computes 20,000 paired dual-cluster bootstrap draws across 4 outer years in milliseconds, matching direct
  per-draw sorting to `<= 1e-14`).
- Formal-scale (`500 waves/year × 8 years × 10 symbols`) synthetic scenario generator (`N0..N4, N2_STEP, P1, P2`),
  disjoint-design-set `P1` bisection calibrator (`beta_delta`, `beta_2delta`), `v3A` equal-length group permutation
  (`OBS-03` `sorted(don_gids)[0]`), `v3B` conditional null (with training-fold cross-fitted `V1`), and full
  end-to-end single-replication runner `run_e02_full_replication`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np

from e02_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    E02ContractError,
    HomologousProxyLeakError,
    ImputationForbiddenError,
    LR_C_GRID,
    OBS_E02_01_PROXY_EXCLUSIONS,
    OUTER_EVAL_YEARS,
    RIDGE_ALPHA_DEFAULT,
    SPARSE_TOPK_MAX,
    SPLINE_QUANTILES,
    audit_v3a_donor_trace_sorted,
    canonical_hash,
)

YEAR_START_SHANGHAI_TS: Dict[int, int] = {
    2016: 1451606400,
    2017: 1483228800,
    2018: 1514764800,
    2019: 1546300800,
    2020: 1577836800,
    2021: 1609459200,
    2022: 1640995200,
    2023: 1672531200,
    2024: 1704067200,
}

VIRTUAL_SYMBOLS_10: Tuple[str, ...] = tuple(f"VSYM_{i:02d}" for i in range(10))
SYNTH_TFS_3: Tuple[str, ...] = ("30m", "60m", "240m")
WAVE_LEN_CHOICES_4: Tuple[int, ...] = (1, 2, 4, 8)


def assert_all_finite_no_imputation(arr: np.ndarray, name: str = "matrix") -> np.ndarray:
    """Hard anti-imputation gate (E02-G1 / HAZ-E02-03): physically refuses any NaN or Inf instead of imputing."""
    a = np.asarray(arr, dtype=np.float64)
    if not bool(np.isfinite(a).all()):
        n_bad = int((~np.isfinite(a)).sum())
        raise ImputationForbiddenError(
            "NON_FINITE_FEATURE_IMPUTATION_FORBIDDEN",
            f"[{name}] contains {n_bad} non-finite values; E02 Path 1A strictly forbids imputation or zero-filling.",
        )
    return a


def assert_candidate_names_free_of_v1_proxies(col_names: Sequence[str]) -> Tuple[str, ...]:
    names = tuple(str(c) for c in col_names)
    bad: List[str] = []
    for c in names:
        cl = c.lower()
        if c in OBS_E02_01_PROXY_EXCLUSIONS:
            bad.append(c)
        elif cl.startswith("r__") or cl in ("b", "q", "side", "log_atr14_close", "native_sl_atr", "use_half_atr_floor"):
            bad.append(c)
        elif "atr_ratio_14_60" in cl or "sess_" in cl or "cost_2t" in cl:
            bad.append(c)
    if bad:
        raise HomologousProxyLeakError(
            "HOMOLOGOUS_VOL_OR_NON_D75_PROXY_IN_CANDIDATE_POOL",
            f"Candidate pool contains forbidden V1-homologous or non-D75 columns: {bad}",
        )
    return names


def sigmoid_vec(z: np.ndarray) -> np.ndarray:
    zc = np.clip(np.asarray(z, dtype=np.float64), -500.0, 500.0)
    return np.where(zc >= 0.0, 1.0 / (1.0 + np.exp(-zc)), np.exp(zc) / (1.0 + np.exp(zc)))


def normal_cdf_vec(z: np.ndarray) -> np.ndarray:
    # Pure erfc via math/vectorize or scipy.special.ndtr if available; exact IEEE754 float64
    from scipy.special import ndtr

    return ndtr(np.asarray(z, dtype=np.float64))


def weighted_quantile_1d(values: np.ndarray, weights: np.ndarray, quantiles: Sequence[float]) -> np.ndarray:
    v = assert_all_finite_no_imputation(values, "weighted_quantile_values")
    w = assert_all_finite_no_imputation(weights, "weighted_quantile_weights")
    order = np.argsort(v, kind="mergesort")
    v_s = v[order]
    w_s = w[order]
    cw = np.cumsum(w_s)
    tot = float(cw[-1])
    if tot <= 0.0:
        raise E02ContractError("NONPOSITIVE_WEIGHT_SUM", "Total weight <= 0 in weighted_quantile_1d.")
    out = np.empty(len(quantiles), dtype=np.float64)
    for idx, q in enumerate(quantiles):
        target = float(q) * tot
        pos = int(np.searchsorted(cw, target, side="left"))
        pos = min(max(pos, 0), len(v_s) - 1)
        out[idx] = float(v_s[pos])
    return out


def dedup_sorted_knots(knots: Sequence[float], eps: float = 1e-12) -> Tuple[Tuple[float, ...], int]:
    kept: List[float] = []
    removed = 0
    for k in sorted(float(x) for x in knots):
        if not kept or abs(k - kept[-1]) > eps:
            kept.append(k)
        else:
            removed += 1
    return tuple(kept), removed


@dataclass(frozen=True)
class FittedDesignSpec:
    arm_kind: str  # "V0", "V1", "V1_SPLINE", "V1_PLUS_PROXY"
    tf_nonref_levels: Tuple[str, ...]
    cont_means: np.ndarray  # for [b, q, native_sl, use_floor, friction_ratio] (5,)
    cont_stds: np.ndarray
    b_knots: Tuple[float, ...]
    q_knots: Tuple[float, ...]
    b_knots_deduped: int
    q_knots_deduped: int
    q20_thresh: float
    q80_thresh: float
    raw_col_names: Tuple[str, ...]
    kept_col_indices: Tuple[int, ...]
    kept_col_names: Tuple[str, ...]
    dropped_degenerate_cols: Tuple[Dict[str, str], ...]
    post_std_means: np.ndarray
    post_std_stds: np.ndarray


def _build_raw_control_columns(
    tf_arr: np.ndarray,
    b_z: np.ndarray,
    q_z: np.ndarray,
    sl_z: np.ndarray,
    fl_z: np.ndarray,
    fr_z: np.ndarray,
    has_strategy_controls: bool,
    arm_kind: str,
    tf_nonref_levels: Tuple[str, ...],
    b_knots: Tuple[float, ...],
    q_knots: Tuple[float, ...],
    q20_thresh: float,
    q80_thresh: float,
) -> Tuple[np.ndarray, List[str]]:
    cols: List[np.ndarray] = []
    names: List[str] = []

    tf_dummies: List[Tuple[str, np.ndarray]] = []
    for lv in tf_nonref_levels:
        d = (tf_arr == lv).astype(np.float64)
        cols.append(d)
        names.append(f"tf_is_{lv}")
        tf_dummies.append((lv, d))

    cols.extend([b_z, q_z])
    names.extend(["b_std", "q_std"])

    if has_strategy_controls:
        cols.extend([sl_z, fl_z, fr_z])
        names.extend(["native_sl_atr_std", "use_half_atr_floor_std", "cost_2t_over_atr60_std"])

    if arm_kind in ("V1", "V1_SPLINE", "V1_PLUS_PROXY"):
        cols.extend([b_z * b_z, q_z * q_z, b_z * q_z])
        names.extend(["b_std_sq", "q_std_sq", "b_q_std_inter"])

    if arm_kind == "V1_SPLINE":
        # P1-05: TF*b, TF*q, 20/40/60/80 linear spline hinges on b_z & q_z, and TF*hinges
        for lv, d in tf_dummies:
            cols.extend([d * b_z, d * q_z])
            names.extend([f"tf_{lv}__x__b_std", f"tf_{lv}__x__q_std"])
        for ki, kv in enumerate(b_knots):
            hb = np.maximum(0.0, b_z - kv)
            cols.append(hb)
            names.append(f"b_hinge_q{int(SPLINE_QUANTILES[min(ki, 3)]*100)}_{ki}")
            for lv, d in tf_dummies:
                cols.append(d * hb)
                names.append(f"tf_{lv}__x__b_hinge_{ki}")
        for ki, kv in enumerate(q_knots):
            hq = np.maximum(0.0, q_z - kv)
            cols.append(hq)
            names.append(f"q_hinge_q{int(SPLINE_QUANTILES[min(ki, 3)]*100)}_{ki}")
            for lv, d in tf_dummies:
                cols.append(d * hq)
                names.append(f"tf_{lv}__x__q_hinge_{ki}")

    if arm_kind == "V1_PLUS_PROXY":
        # Explicit volatility proxy negative controls (BLUEPRINT_RC2 §05 E02 P1-05.2)
        exp_q = np.exp(np.clip(q_z, -5.0, 5.0))
        low_q = (q_z < q20_thresh).astype(np.float64)
        high_q = (q_z > q80_thresh).astype(np.float64)
        cols.extend([exp_q, low_q, high_q])
        names.extend(["proxy_exp_q", "proxy_q_lt_q20", "proxy_q_gt_q80"])
        for lv, d in tf_dummies:
            cols.extend([d * q_z, d * low_q, d * high_q])
            names.extend([f"proxy_tf_{lv}__x__q", f"proxy_tf_{lv}__x__q_lt_q20", f"proxy_tf_{lv}__x__q_gt_q80"])

    mat = np.column_stack(cols) if cols else np.empty((len(b_z), 0), dtype=np.float64)
    return mat, names


def fit_control_design_spec(
    *,
    tf_train: np.ndarray,
    b_train: np.ndarray,
    q_train: np.ndarray,
    weights_train: np.ndarray,
    arm_kind: str,
    tf_vocab: Sequence[str],
    native_sl_train: Optional[np.ndarray] = None,
    use_floor_train: Optional[np.ndarray] = None,
    friction_ratio_train: Optional[np.ndarray] = None,
) -> Tuple[FittedDesignSpec, np.ndarray]:
    """Fit strictly training-fold-only V0 / V1 / V1_SPLINE / V1_PLUS_PROXY design spec with OBS-E02-02 deduplication."""
    b_tr = assert_all_finite_no_imputation(b_train, "b_train")
    q_tr = assert_all_finite_no_imputation(q_train, "q_train")
    w_tr = assert_all_finite_no_imputation(weights_train, "weights_train")
    w_sum = float(w_tr.sum())
    if w_sum <= 0.0:
        raise E02ContractError("NONPOSITIVE_WEIGHTS", "Training weights sum <= 0.")
    wn = w_tr / w_sum

    has_strat = native_sl_train is not None
    if has_strat:
        sl_tr = assert_all_finite_no_imputation(native_sl_train, "native_sl_train")
        fl_tr = assert_all_finite_no_imputation(use_floor_train, "use_floor_train")
        fr_tr = assert_all_finite_no_imputation(friction_ratio_train, "friction_ratio_train")
    else:
        z0 = np.zeros_like(b_tr)
        sl_tr, fl_tr, fr_tr = z0, z0, z0

    raw5 = np.column_stack([b_tr, q_tr, sl_tr, fl_tr, fr_tr])
    means5 = np.sum(wn[:, None] * raw5, axis=0)
    vars5 = np.sum(wn[:, None] * ((raw5 - means5[None, :]) ** 2), axis=0)
    stds5 = np.where(vars5 > 1e-24, np.sqrt(vars5), 1.0)
    std5 = (raw5 - means5[None, :]) / stds5[None, :]
    b_z, q_z, sl_z, fl_z, fr_z = std5[:, 0], std5[:, 1], std5[:, 2], std5[:, 3], std5[:, 4]

    # OBS-E02-02: Drop reference TF level; if single-TF (e.g. A2 30m), ALL TF dummies & TF*x interactions are omitted/deduped!
    present_tfs = [t for t in tf_vocab if bool(np.any(tf_train == t))]
    tf_nonref = tuple(present_tfs[1:]) if len(present_tfs) >= 2 else ()

    dropped_records: List[Dict[str, str]] = []
    for t_cand in tf_vocab:
        if t_cand not in present_tfs:
            dropped_records.append({"column": f"tf_is_{t_cand}", "reason": "ZERO_VARIANCE_ABSENT_TF_LEVEL"})
    if len(present_tfs) == 1:
        dropped_records.append({"column": f"tf_is_{present_tfs[0]}_and_TF_interactions", "reason": "SINGLE_TF_CONSTANT_COLLINEAR_WITH_INTERCEPT_AND_MAIN_TERMS"})

    if arm_kind in ("V1_SPLINE", "V1_PLUS_PROXY"):
        q_grid = weighted_quantile_1d(q_z, w_tr, SPLINE_QUANTILES)
        q20, q80 = float(q_grid[0]), float(q_grid[-1])
    else:
        q_grid = np.zeros(4, dtype=np.float64)
        q20, q80 = 0.0, 0.0

    if arm_kind == "V1_SPLINE":
        b_grid = weighted_quantile_1d(b_z, w_tr, SPLINE_QUANTILES)
        b_knots, b_dedup = dedup_sorted_knots(b_grid)
        q_knots, q_dedup = dedup_sorted_knots(q_grid)
    else:
        b_knots, b_dedup = (), 0
        q_knots, q_dedup = (), 0

    raw_mat, raw_names = _build_raw_control_columns(
        tf_train, b_z, q_z, sl_z, fl_z, fr_z, has_strat, arm_kind, tf_nonref, b_knots, q_knots, q20, q80
    )

    # OBS-E02-02 deterministic zero-variance & exact-collinearity scan on raw_mat
    kept_idxs: List[int] = []
    kept_unit_cols: List[np.ndarray] = []
    for j, cname in enumerate(raw_names):
        col = raw_mat[:, j]
        c_mean = float(np.sum(wn * col))
        c_centered = col - c_mean
        c_norm = float(math.sqrt(max(float(np.sum(wn * c_centered * c_centered)), 0.0)))
        if c_norm <= 1e-12:
            dropped_records.append({"column": cname, "reason": "ZERO_WEIGHTED_VARIANCE_IN_TRAIN_FOLD"})
            continue
        u = c_centered / c_norm
        dup_of: Optional[str] = None
        for k_prev_pos, u_prev in enumerate(kept_unit_cols):
            corr_abs = abs(float(np.sum(wn * u * u_prev)))
            if corr_abs >= 1.0 - 1e-11:
                dup_of = raw_names[kept_idxs[k_prev_pos]]
                break
        if dup_of is not None:
            dropped_records.append({"column": cname, "reason": f"EXACT_COLLINEAR_WITH:{dup_of}"})
            continue
        kept_idxs.append(j)
        kept_unit_cols.append(u)

    X_kept = raw_mat[:, kept_idxs]
    kept_names = tuple(raw_names[j] for j in kept_idxs)

    # Post-standardize kept columns on training fold so L2 regularization treats all control terms symmetrically
    p_means = np.sum(wn[:, None] * X_kept, axis=0) if kept_idxs else np.empty(0, dtype=np.float64)
    p_vars = np.sum(wn[:, None] * ((X_kept - p_means[None, :]) ** 2), axis=0) if kept_idxs else np.empty(0, dtype=np.float64)
    p_stds = np.where(p_vars > 1e-24, np.sqrt(p_vars), 1.0)
    Z_kept = (X_kept - p_means[None, :]) / p_stds[None, :] if kept_idxs else X_kept

    spec = FittedDesignSpec(
        arm_kind=arm_kind,
        tf_nonref_levels=tf_nonref,
        cont_means=means5,
        cont_stds=stds5,
        b_knots=b_knots,
        q_knots=q_knots,
        b_knots_deduped=b_dedup,
        q_knots_deduped=q_dedup,
        q20_thresh=q20,
        q80_thresh=q80,
        raw_col_names=tuple(raw_names),
        kept_col_indices=tuple(kept_idxs),
        kept_col_names=kept_names,
        dropped_degenerate_cols=tuple(dropped_records),
        post_std_means=p_means,
        post_std_stds=p_stds,
    )
    return spec, Z_kept


def transform_control_design_spec(
    spec: FittedDesignSpec,
    *,
    tf_arr: np.ndarray,
    b_arr: np.ndarray,
    q_arr: np.ndarray,
    native_sl_arr: Optional[np.ndarray] = None,
    use_floor_arr: Optional[np.ndarray] = None,
    friction_ratio_arr: Optional[np.ndarray] = None,
) -> np.ndarray:
    b_v = assert_all_finite_no_imputation(b_arr, "b_eval")
    q_v = assert_all_finite_no_imputation(q_arr, "q_eval")
    has_strat = native_sl_arr is not None
    if has_strat:
        sl_v = assert_all_finite_no_imputation(native_sl_arr, "native_sl_eval")
        fl_v = assert_all_finite_no_imputation(use_floor_arr, "use_floor_eval")
        fr_v = assert_all_finite_no_imputation(friction_ratio_arr, "friction_ratio_eval")
    else:
        z0 = np.zeros_like(b_v)
        sl_v, fl_v, fr_v = z0, z0, z0

    raw5 = np.column_stack([b_v, q_v, sl_v, fl_v, fr_v])
    std5 = (raw5 - spec.cont_means[None, :]) / spec.cont_stds[None, :]
    raw_mat, _ = _build_raw_control_columns(
        tf_arr,
        std5[:, 0],
        std5[:, 1],
        std5[:, 2],
        std5[:, 3],
        std5[:, 4],
        has_strat,
        spec.arm_kind,
        spec.tf_nonref_levels,
        spec.b_knots,
        spec.q_knots,
        spec.q20_thresh,
        spec.q80_thresh,
    )
    if not spec.kept_col_indices:
        return np.empty((len(b_v), 0), dtype=np.float64)
    X_kept = raw_mat[:, list(spec.kept_col_indices)]
    return (X_kept - spec.post_std_means[None, :]) / spec.post_std_stds[None, :]


def fit_standardize_candidates_no_imputation(
    X_train: np.ndarray,
    weights_train: np.ndarray,
    X_eval: Optional[np.ndarray] = None,
    clip_val: float = 8.0,
) -> Tuple[np.ndarray, Optional[np.ndarray], np.ndarray, np.ndarray]:
    """Training-fold weighted standardization with ZERO NaN imputation (raises if any NaN/Inf)."""
    Xtr = assert_all_finite_no_imputation(X_train, "X_cand_train")
    w = assert_all_finite_no_imputation(weights_train, "weights_cand_train")
    wn = w / float(w.sum())
    mu = np.sum(wn[:, None] * Xtr, axis=0)
    var = np.sum(wn[:, None] * ((Xtr - mu[None, :]) ** 2), axis=0)
    sd = np.where(var > 1e-24, np.sqrt(var), 1.0)
    Ztr = np.clip((Xtr - mu[None, :]) / sd[None, :], -clip_val, clip_val)
    Zev: Optional[np.ndarray] = None
    if X_eval is not None:
        Xev = assert_all_finite_no_imputation(X_eval, "X_cand_eval")
        Zev = np.clip((Xev - mu[None, :]) / sd[None, :], -clip_val, clip_val)
    return Ztr, Zev, mu, sd


def fit_apply_weighted_ridge_batch(
    Z_ctrl_tr: np.ndarray,
    Z_cand_tr: np.ndarray,
    weights_tr: np.ndarray,
    Z_ctrl_ev: Optional[np.ndarray] = None,
    Z_cand_ev: Optional[np.ndarray] = None,
    ridge_alpha: float = RIDGE_ALPHA_DEFAULT,
) -> Tuple[np.ndarray, Optional[np.ndarray], np.ndarray]:
    """Simultaneously residualize ALL `P` candidate columns on `[1, Z_ctrl_tr]` via a single BLAS solve.
    Also returns training-fold weighted R^2 of `[1, Z_ctrl_tr]` explaining each candidate column `j` (for OBS-E02-01!).
    """
    n = Z_ctrl_tr.shape[0]
    w = weights_tr * (float(n) / float(weights_tr.sum()))
    A_tr = np.column_stack([np.ones(n, dtype=np.float64), Z_ctrl_tr])
    d = A_tr.shape[1]
    Aw = A_tr * w[:, None]
    gram = Aw.T @ A_tr
    reg = np.full(d, float(ridge_alpha), dtype=np.float64)
    reg[0] = 1e-10  # unpenalized intercept
    gram[np.diag_indices(d)] += reg
    rhs = Aw.T @ Z_cand_tr
    beta = np.linalg.solve(gram, rhs)  # shape (d, P)
    pred_tr = A_tr @ beta
    res_tr = Z_cand_tr - pred_tr

    # Weighted R^2 per candidate column (blind-Y collinearity diagnostic for OBS-E02-01)
    wn = weights_tr / float(weights_tr.sum())
    y_mean = np.sum(wn[:, None] * Z_cand_tr, axis=0)
    tss = np.sum(wn[:, None] * ((Z_cand_tr - y_mean[None, :]) ** 2), axis=0)
    rss = np.sum(wn[:, None] * (res_tr**2), axis=0)
    r2_vec = np.where(tss > 1e-24, np.clip(1.0 - rss / np.where(tss > 1e-24, tss, 1.0), 0.0, 1.0), 0.0)

    res_ev: Optional[np.ndarray] = None
    if Z_ctrl_ev is not None and Z_cand_ev is not None:
        A_ev = np.column_stack([np.ones(Z_ctrl_ev.shape[0], dtype=np.float64), Z_ctrl_ev])
        res_ev = Z_cand_ev - (A_ev @ beta)
    return res_tr, res_ev, r2_vec


def select_sparse_topk_by_weighted_corr(
    res_cand_tr: np.ndarray,
    y_resid_tr: np.ndarray,
    weights_tr: np.ndarray,
    cand_names: Sequence[str],
    k_max: int = SPARSE_TOPK_MAX,
) -> Tuple[Tuple[int, ...], Tuple[str, ...], np.ndarray]:
    """Select up to `k_max` columns by descending `|corr_w(r_j, Y - p_V1)|`; ties broken by full column name ASCII ascending."""
    names = assert_candidate_names_free_of_v1_proxies(cand_names)
    P = res_cand_tr.shape[1]
    if P == 0 or k_max <= 0:
        return (), (), np.empty(0, dtype=np.float64)
    wn = weights_tr / float(weights_tr.sum())
    yr_c = y_resid_tr - float(np.sum(wn * y_resid_tr))
    vy = float(np.sum(wn * yr_c * yr_c))
    if vy <= 1e-24:
        abs_corr = np.zeros(P, dtype=np.float64)
    else:
        rc = res_cand_tr - np.sum(wn[:, None] * res_cand_tr, axis=0)[None, :]
        vx = np.sum(wn[:, None] * (rc**2), axis=0)
        cov = (wn * yr_c) @ rc
        denom = np.sqrt(np.maximum(vx * vy, 0.0))
        abs_corr = np.where(denom > 1e-15, np.abs(cov / np.where(denom > 1e-15, denom, 1.0)), 0.0)

    # Round at 1e-14 so machine-epsilon ties break deterministically by full column name ASCII ascending
    quant_neg_corr = -np.round(abs_corr, 14)
    name_arr = np.asarray(names, dtype=str)
    order = np.lexsort((name_arr, quant_neg_corr))
    take = order[: min(int(k_max), P)]
    sel_idxs = tuple(int(i) for i in take)
    sel_names = tuple(names[i] for i in sel_idxs)
    return sel_idxs, sel_names, abs_corr


def fit_weighted_l2_logistic_vec(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    weights_tr: np.ndarray,
    c_reg: float,
    *,
    init_beta: Optional[np.ndarray] = None,
    max_iter: int = 30,
    tol: float = 1e-10,
) -> Tuple[np.ndarray, bool, int]:
    """Deterministic vectorized damped Newton-IRLS weighted L2 logistic regression (unpenalized intercept).
    Matches E00 `fit_weighted_l2_logistic` objective to `<= 1e-10`.
    """
    n, p = X_tr.shape
    if n == 0:
        raise E02ContractError("EMPTY_LOGISTIC_TRAIN", "Empty X_tr in fit_weighted_l2_logistic_vec.")
    y_f = np.asarray(y_tr, dtype=np.float64)
    w_sum = float(weights_tr.sum())
    w_norm = weights_tr * (float(n) / w_sum)
    lam = 1.0 / max(float(c_reg), 1e-9)

    X_aug = np.column_stack([np.ones(n, dtype=np.float64), X_tr])
    dim = p + 1
    if init_beta is not None and init_beta.shape == (dim,):
        beta = init_beta.copy()
    else:
        beta = np.zeros(dim, dtype=np.float64)
        pos_rate = float(np.sum(w_norm * y_f)) / float(n)
        pos_rate = min(max(pos_rate, 1e-6), 1.0 - 1e-6)
        beta[0] = math.log(pos_rate / (1.0 - pos_rate))

    reg_vec = np.full(dim, lam, dtype=np.float64)
    reg_vec[0] = 0.0
    diag_idx = np.diag_indices(dim)

    def _loss(b: np.ndarray) -> float:
        z = X_aug @ b
        ll = np.where(z > 0.0, z + np.log1p(np.exp(-np.clip(z, -500.0, 500.0))), np.log1p(np.exp(np.clip(z, -500.0, 500.0)))) - y_f * z
        return float(np.sum(w_norm * ll) + 0.5 * lam * np.sum(b[1:] ** 2))

    cur_loss = _loss(beta)
    converged = False
    n_iter = 0
    for it in range(1, max_iter + 1):
        n_iter = it
        z = X_aug @ beta
        prob = sigmoid_vec(z)
        grad = X_aug.T @ (w_norm * (prob - y_f)) + reg_vec * beta
        h_wt = w_norm * np.maximum(prob * (1.0 - prob), 1e-9)
        hess = (X_aug * h_wt[:, None]).T @ X_aug
        hess[diag_idx] += reg_vec
        hess[0, 0] += 1e-8
        try:
            delta = np.linalg.solve(hess, grad)
        except np.linalg.LinAlgError:
            hess[diag_idx] += 1e-6
            delta = np.linalg.solve(hess, grad)

        step_norm = float(np.max(np.abs(delta)))
        step_scale = 1.0
        accepted = False
        while step_scale >= 1.0 / 64.0:
            cand = beta - step_scale * delta
            cand_loss = _loss(cand)
            if cand_loss <= cur_loss + 1e-11:
                beta = cand
                cur_loss = cand_loss
                accepted = True
                break
            step_scale *= 0.5
        if not accepted:
            beta = beta - (1.0 / 64.0) * delta
            cur_loss = _loss(beta)
        if step_norm * step_scale < tol:
            converged = True
            break
    return beta, converged, n_iter


def predict_logistic_vec(beta: np.ndarray, X: np.ndarray) -> np.ndarray:
    return sigmoid_vec(beta[0] + (X @ beta[1:]))


def weighted_brier_vec(y: np.ndarray, probs: np.ndarray, weights: np.ndarray) -> float:
    return float(np.sum(weights * ((y - probs) ** 2)) / float(weights.sum()))


def weighted_roc_auc_vec(y: np.ndarray, scores: np.ndarray, weights: np.ndarray) -> float:
    y_f = np.asarray(y, dtype=np.float64)
    s = np.asarray(scores, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    if y_f.size == 0:
        return math.nan
    order = np.argsort(s, kind="mergesort")
    s_o = s[order]
    wp = w[order] * y_f[order]
    wn = w[order] * (1.0 - y_f[order])
    tot_p = float(wp.sum())
    tot_n = float(wn.sum())
    if tot_p <= 0.0 or tot_n <= 0.0:
        return math.nan
    change = np.r_[True, s_o[1:] != s_o[:-1]]
    starts = np.flatnonzero(change)
    if len(starts) < len(s_o):
        wp = np.add.reduceat(wp, starts)
        wn = np.add.reduceat(wn, starts)
    cum_wn_prev = np.cumsum(wn) - wn
    return float(np.sum(wp * (cum_wn_prev + 0.5 * wn))) / (tot_p * tot_n)


def fit_logistic_platt_calibrator_1d(
    oof_probs: np.ndarray,
    oof_y: np.ndarray,
    oof_weights: np.ndarray,
) -> Tuple[Optional[np.ndarray], bool]:
    """BLUEPRINT_RC2 §4.1: fit once-only fixed 1D logistic probability calibration on inner-fold OOF logits.
    If inner OOF is single-class or non-monotonic (slope <= 0), falls back to base frequency / raw calibrated score and flags failure.
    """
    pos_w = float(np.sum(oof_weights * oof_y))
    neg_w = float(np.sum(oof_weights * (1.0 - oof_y)))
    if oof_probs.size < 20 or pos_w <= 0.0 or neg_w <= 0.0:
        return None, False
    p_clip = np.clip(oof_probs, 1e-6, 1.0 - 1e-6)
    logits = np.log(p_clip / (1.0 - p_clip))[:, None]
    beta_cal, conv, _ = fit_weighted_l2_logistic_vec(logits, oof_y, oof_weights, c_reg=10.0)
    if (not conv) or float(beta_cal[1]) <= 0.0:
        return None, False
    return beta_cal, True


def apply_platt_calibrator_1d(raw_probs: np.ndarray, beta_cal: Optional[np.ndarray], fallback_freq: float) -> np.ndarray:
    if beta_cal is None:
        return np.full(len(raw_probs), float(fallback_freq), dtype=np.float64)
    p_clip = np.clip(raw_probs, 1e-6, 1.0 - 1e-6)
    logits = np.log(p_clip / (1.0 - p_clip))[:, None]
    return predict_logistic_vec(beta_cal, logits)


def fast_quadratic_cluster_boot_auc_1yr(
    y: np.ndarray,
    scores: np.ndarray,
    weights: np.ndarray,
    g_inv: np.ndarray,
    g_mult: np.ndarray,
) -> np.ndarray:
    """Exact $O(G^2)$ quadratic-form cluster bootstrap weighted ROC-AUC for `D` draws simultaneously.
    Mathematically identical (`<= 1e-14`) to sorting & summing `n` items per draw!
    """
    n_g = g_mult.shape[1]
    y_f = np.asarray(y, dtype=np.float64)
    s = np.asarray(scores, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)

    order = np.argsort(s, kind="mergesort")
    s_o = s[order]
    wp_o = w[order] * y_f[order]
    wn_o = w[order] * (1.0 - y_f[order])
    g_o = g_inv[order]

    change = np.r_[True, s_o[1:] != s_o[:-1]]
    level_id = np.cumsum(change) - 1
    n_levels = int(level_id[-1]) + 1

    WP = np.zeros((n_levels, n_g), dtype=np.float64)
    WN = np.zeros((n_levels, n_g), dtype=np.float64)
    np.add.at(WP, (level_id, g_o), wp_o)
    np.add.at(WN, (level_id, g_o), wn_o)

    eff_WN = (np.cumsum(WN, axis=0) - WN) + 0.5 * WN
    Q = WP.T @ eff_WN  # (n_g, n_g)
    p_vec = WP.sum(axis=0)
    n_vec = WN.sum(axis=0)

    M = g_mult.astype(np.float64)  # (draws, n_g)
    tot_p = M @ p_vec
    tot_n = M @ n_vec
    valid = (tot_p > 0.0) & (tot_n > 0.0)
    out = np.full(M.shape[0], np.nan, dtype=np.float64)
    if bool(np.any(valid)):
        Mv = M[valid]
        num = np.sum((Mv @ Q) * Mv, axis=1)
        out[valid] = num / (tot_p[valid] * tot_n[valid])
    return out


def build_cluster_mult_matrix_pcg64(cluster_ids: np.ndarray, *, draws: int, seed: int) -> Tuple[np.ndarray, np.ndarray]:
    _, g_inv = np.unique(np.asarray(cluster_ids, dtype=str), return_inverse=True)
    n_g = int(g_inv.max()) + 1 if g_inv.size else 0
    if n_g == 0:
        return g_inv, np.zeros((draws, 0), dtype=np.int32)
    rng = np.random.Generator(np.random.PCG64(int(seed)))
    idx = rng.integers(0, n_g, size=(draws, n_g), dtype=np.int32)
    mult = np.zeros((draws, n_g), dtype=np.int32)
    rows = np.repeat(np.arange(draws, dtype=np.int32), n_g)
    np.add.at(mult, (rows, idx.ravel()), 1)
    return g_inv, mult


def evaluate_4yr_equal_weight_paired_gate(
    *,
    years_arr: np.ndarray,
    symbols_arr: np.ndarray,
    y_arr: np.ndarray,
    scores_cand: np.ndarray,
    scores_base: np.ndarray,
    weights_arr: np.ndarray,
    sym30d_arr: np.ndarray,
    cal30d_arr: np.ndarray,
    eval_years: Sequence[int] = OUTER_EVAL_YEARS,
    boot_draws: int = 20000,
    boot_seed: int = 20261216,
    delta_target: float = 0.010,
) -> Dict[str, Any]:
    """BLUEPRINT_RC2 §4.2 G1 primary paired test:
    - Year-stratified equal-weight 4-year mean of wave-weighted ΔAUC;
    - Shared 20,000 draws of `symbol × 30d` and `cross-symbol calendar 30d` whole-wave cluster bootstrap;
    - Conservative lower bound, upper bound, and centered one-sided p-value `(1 + count(Δ* - Δhat >= Δhat)) / (1 + n_valid)`;
    - Brier non-inferiority (`BS_cand <= BS_base`), `>= 3/4` years positive, leave-top-1-symbol-out retention `>= 60%`.
    """
    yr_deltas: List[float] = []
    yr_brier_cand: List[float] = []
    yr_brier_base: List[float] = []
    boot_sym_sum = np.zeros(boot_draws, dtype=np.float64)
    boot_cal_sum = np.zeros(boot_draws, dtype=np.float64)
    boot_sym_valid = np.ones(boot_draws, dtype=bool)
    boot_cal_valid = np.ones(boot_draws, dtype=bool)

    for yi, yr in enumerate(eval_years):
        m = years_arr == int(yr)
        yv = y_arr[m]
        sc = scores_cand[m]
        sb = scores_base[m]
        wv = weights_arr[m]
        auc_c = weighted_roc_auc_vec(yv, sc, wv)
        auc_b = weighted_roc_auc_vec(yv, sb, wv)
        yr_deltas.append(float(auc_c - auc_b))
        yr_brier_cand.append(weighted_brier_vec(yv, sc, wv))
        yr_brier_base.append(weighted_brier_vec(yv, sb, wv))

        g_sym, m_sym = build_cluster_mult_matrix_pcg64(sym30d_arr[m], draws=boot_draws, seed=boot_seed + yi * 1009)
        g_cal, m_cal = build_cluster_mult_matrix_pcg64(cal30d_arr[m], draws=boot_draws, seed=boot_seed + 500009 + yi * 1009)

        bs_c = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_sym, m_sym)
        bs_b = fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_sym, m_sym)
        ds = bs_c - bs_b
        ok_s = np.isfinite(ds)
        boot_sym_valid &= ok_s
        boot_sym_sum += np.where(ok_s, ds, 0.0)

        bc_c = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_cal, m_cal)
        bc_b = fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_cal, m_cal)
        dc = bc_c - bc_b
        ok_c = np.isfinite(dc)
        boot_cal_valid &= ok_c
        boot_cal_sum += np.where(ok_c, dc, 0.0)

    n_yrs = float(len(eval_years))
    obs_delta = float(sum(yr_deltas) / n_yrs)
    mean_brier_c = float(sum(yr_brier_cand) / n_yrs)
    mean_brier_b = float(sum(yr_brier_base) / n_yrs)

    def _summ(rep_sum: np.ndarray, ok_mask: np.ndarray) -> Dict[str, Any]:
        v = rep_sum[ok_mask] / n_yrs
        n_val = int(v.size)
        valid_share = float(n_val) / float(boot_draws)
        if n_val == 0 or not math.isfinite(obs_delta):
            return {"ci_low": math.nan, "ci_high": math.nan, "p_one_sided": 1.0, "valid_draws": 0, "valid_share": 0.0}
        lo, hi = [float(x) for x in np.quantile(v, [0.025, 0.975])]
        p_one = float((1 + int(np.sum((v - obs_delta) >= obs_delta))) / (n_val + 1))
        return {"ci_low": lo, "ci_high": hi, "p_one_sided": p_one, "valid_draws": n_val, "valid_share": valid_share}

    s_sym = _summ(boot_sym_sum, boot_sym_valid)
    s_cal = _summ(boot_cal_sum, boot_cal_valid)
    cons_lo = float(min(s_sym["ci_low"], s_cal["ci_low"]))
    cons_hi = float(max(s_sym["ci_high"], s_cal["ci_high"]))
    cons_p = float(max(s_sym["p_one_sided"], s_cal["p_one_sided"]))
    valid_95_ok = bool(s_sym["valid_share"] >= 0.95 and s_cal["valid_share"] >= 0.95)

    n_pos_years = sum(1 for d in yr_deltas if d > 0.0)
    brier_ok = mean_brier_c <= mean_brier_b + 1e-12

    # Leave-top-1-symbol-out retention check
    uniq_syms = sorted(set(str(x) for x in symbols_arr.tolist()))
    min_l1o_delta = obs_delta
    if len(uniq_syms) >= 2 and obs_delta > 0.0:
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
                min_l1o_delta = min(min_l1o_delta, float(sum(d_yrs_s) / len(d_yrs_s)))
    l1o_retention = (min_l1o_delta / obs_delta) if obs_delta > 1e-12 else 0.0

    null_rejected = bool(valid_95_ok and cons_p <= 0.05 and cons_lo > 0.0)
    full_g1_promoted = bool(
        null_rejected
        and obs_delta >= delta_target
        and brier_ok
        and n_pos_years >= 3
        and l1o_retention >= 0.60
    )

    return {
        "mean_4yr_delta_auc": obs_delta,
        "yearly_delta_auc": {str(yr): float(d) for yr, d in zip(eval_years, yr_deltas)},
        "mean_4yr_brier_cand": mean_brier_c,
        "mean_4yr_brier_base": mean_brier_b,
        "brier_not_worse": brier_ok,
        "n_positive_years": int(n_pos_years),
        "min_leave_one_symbol_out_delta_auc": float(min_l1o_delta),
        "leave_top1_symbol_retention": float(l1o_retention),
        "conservative_ci_low": cons_lo,
        "conservative_ci_high": cons_hi,
        "conservative_p_one_sided": cons_p,
        "boot_valid_95pct_ok": valid_95_ok,
        "null_rejected_alpha_0p05": null_rejected,
        "full_g1_promoted": full_g1_promoted,
    }


@dataclass(frozen=True)
class FoldIndexSplit:
    val_year: int
    train_idx: np.ndarray
    val_idx: np.ndarray
    inner_splits: Tuple[Tuple[int, np.ndarray, np.ndarray], ...]  # (inner_val_year, in_tr_sub_idx, in_va_sub_idx) relative to train_idx!


@dataclass(frozen=True)
class PreparedPipelineDataset:
    dataset_id: str
    tf_vocab: Tuple[str, ...]
    has_strategy_controls: bool
    event_ids: np.ndarray
    years: np.ndarray
    symbols: np.ndarray
    tfs: np.ndarray
    wave_ids: np.ndarray
    sym30d_clusters: np.ndarray
    cal30d_clusters: np.ndarray
    weights: np.ndarray
    b: np.ndarray
    q: np.ndarray
    native_sl: Optional[np.ndarray]
    use_floor: Optional[np.ndarray]
    friction_ratio: Optional[np.ndarray]
    X_cand: np.ndarray
    cand_names: Tuple[str, ...]
    outer_folds: Tuple[FoldIndexSplit, ...]


def run_e02_full_replication(
    ds: PreparedPipelineDataset,
    y_all: np.ndarray,
    *,
    boot_draws: int = 20000,
    boot_seed: int = 20261216,
    c_grid: Sequence[float] = LR_C_GRID,
) -> Dict[str, Any]:
    """Execute ONE complete, self-contained E02 outer+inner fold pipeline replication from scratch:
    - Re-computes training-fold `V1` standardization, candidate standardization, batch Ridge residualization
      against `V1`, `|corr_w(r_j, Y - p_V1)|` `Sparse_Top5` selection, `6`-point `C` grid search by minimum
      inner-fold wave-weighted Brier (tie -> smaller `C`), once-only inner-OOF Platt calibration, and outer-fold
      prediction for BOTH `V1` and `V1 + Sparse_Top5`!
    - Evaluates the 4-year equal-weight paired `G1` gate with `boot_draws` dual 30-day cluster bootstrap.
    """
    cand_names = assert_candidate_names_free_of_v1_proxies(ds.cand_names)
    y_vec = assert_all_finite_no_imputation(y_all, "y_all")

    oof_val_indices: List[np.ndarray] = []
    oof_p_v1: List[np.ndarray] = []
    oof_p_cand: List[np.ndarray] = []
    fold_records: List[Dict[str, Any]] = []

    for fsplit in ds.outer_folds:
        tr_idx = fsplit.train_idx
        va_idx = fsplit.val_idx

        # 1. Inner-fold symmetric hyperparameter (`C`) & Platt calibration OOF collection
        # CRITICAL: Inside EVERY inner fold, re-run standardization, V1 fit, Ridge residualization, and Top-5 selection!
        n_tr_outer = len(tr_idx)
        n_c = len(c_grid)
        inner_oof_mask = np.zeros(n_tr_outer, dtype=bool)
        inner_oof_v1_by_c = np.zeros((n_c, n_tr_outer), dtype=np.float64)
        inner_oof_cand_by_c = np.zeros((n_c, n_tr_outer), dtype=np.float64)

        for _, in_tr_rel, in_va_rel in fsplit.inner_splits:
            in_tr = tr_idx[in_tr_rel]
            in_va = tr_idx[in_va_rel]
            y_in_tr = y_vec[in_tr]
            w_in_tr = ds.weights[in_tr]

            spec_in, Z_v1_in_tr = fit_control_design_spec(
                tf_train=ds.tfs[in_tr],
                b_train=ds.b[in_tr],
                q_train=ds.q[in_tr],
                weights_train=w_in_tr,
                arm_kind="V1",
                tf_vocab=ds.tf_vocab,
                native_sl_train=ds.native_sl[in_tr] if ds.has_strategy_controls else None,
                use_floor_train=ds.use_floor[in_tr] if ds.has_strategy_controls else None,
                friction_ratio_train=ds.friction_ratio[in_tr] if ds.has_strategy_controls else None,
            )
            Z_v1_in_va = transform_control_design_spec(
                spec_in,
                tf_arr=ds.tfs[in_va],
                b_arr=ds.b[in_va],
                q_arr=ds.q[in_va],
                native_sl_arr=ds.native_sl[in_va] if ds.has_strategy_controls else None,
                use_floor_arr=ds.use_floor[in_va] if ds.has_strategy_controls else None,
                friction_ratio_arr=ds.friction_ratio[in_va] if ds.has_strategy_controls else None,
            )

            # Reference V1 fit at C=0.1 for residual target (Y - p_V1) in inner fold
            beta_v1_ref, _, _ = fit_weighted_l2_logistic_vec(Z_v1_in_tr, y_in_tr, w_in_tr, c_reg=0.1)
            p_v1_in_tr_ref = predict_logistic_vec(beta_v1_ref, Z_v1_in_tr)

            Z_c_in_tr, Z_c_in_va, _, _ = fit_standardize_candidates_no_imputation(
                ds.X_cand[in_tr], w_in_tr, ds.X_cand[in_va]
            )
            res_in_tr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_in_tr, Z_c_in_tr, w_in_tr)
            sel_in_idxs, _, _ = select_sparse_topk_by_weighted_corr(
                res_in_tr, y_in_tr - p_v1_in_tr_ref, w_in_tr, cand_names, k_max=SPARSE_TOPK_MAX
            )

            X_cand_in_tr = np.column_stack([Z_v1_in_tr, Z_c_in_tr[:, list(sel_in_idxs)]]) if sel_in_idxs else Z_v1_in_tr
            X_cand_in_va = np.column_stack([Z_v1_in_va, Z_c_in_va[:, list(sel_in_idxs)]]) if sel_in_idxs else Z_v1_in_va

            prev_b_v1: Optional[np.ndarray] = None
            prev_b_cd: Optional[np.ndarray] = None
            for ci, cv in enumerate(c_grid):
                prev_b_v1, _, _ = fit_weighted_l2_logistic_vec(Z_v1_in_tr, y_in_tr, w_in_tr, c_reg=cv, init_beta=prev_b_v1)
                inner_oof_v1_by_c[ci, in_va_rel] = predict_logistic_vec(prev_b_v1, Z_v1_in_va)

                prev_b_cd, _, _ = fit_weighted_l2_logistic_vec(X_cand_in_tr, y_in_tr, w_in_tr, c_reg=cv, init_beta=prev_b_cd)
                inner_oof_cand_by_c[ci, in_va_rel] = predict_logistic_vec(prev_b_cd, X_cand_in_va)

            inner_oof_mask[in_va_rel] = True

        # Pick best C by minimum inner-OOF wave-weighted Brier (ties -> smaller C since c_grid is ascending)
        y_oof_in = y_vec[tr_idx[inner_oof_mask]]
        w_oof_in = ds.weights[tr_idx[inner_oof_mask]]

        best_ci_v1 = 0
        best_bs_v1 = math.inf
        best_ci_cd = 0
        best_bs_cd = math.inf
        for ci in range(n_c):
            bs1 = weighted_brier_vec(y_oof_in, inner_oof_v1_by_c[ci, inner_oof_mask], w_oof_in)
            if bs1 < best_bs_v1 - 1e-13:
                best_bs_v1 = bs1
                best_ci_v1 = ci
            bsc = weighted_brier_vec(y_oof_in, inner_oof_cand_by_c[ci, inner_oof_mask], w_oof_in)
            if bsc < best_bs_cd - 1e-13:
                best_bs_cd = bsc
                best_ci_cd = ci

        c_star_v1 = float(c_grid[best_ci_v1])
        c_star_cd = float(c_grid[best_ci_cd])

        cal_v1, cal_v1_ok = fit_logistic_platt_calibrator_1d(inner_oof_v1_by_c[best_ci_v1, inner_oof_mask], y_oof_in, w_oof_in)
        cal_cd, cal_cd_ok = fit_logistic_platt_calibrator_1d(inner_oof_cand_by_c[best_ci_cd, inner_oof_mask], y_oof_in, w_oof_in)

        # 2. Outer training fold refit on full `tr_idx` (strictly blind to `va_idx`!)
        y_tr = y_vec[tr_idx]
        w_tr = ds.weights[tr_idx]
        base_freq_tr = float(np.sum(w_tr * y_tr) / float(w_tr.sum()))

        spec_out, Z_v1_tr = fit_control_design_spec(
            tf_train=ds.tfs[tr_idx],
            b_train=ds.b[tr_idx],
            q_train=ds.q[tr_idx],
            weights_train=w_tr,
            arm_kind="V1",
            tf_vocab=ds.tf_vocab,
            native_sl_train=ds.native_sl[tr_idx] if ds.has_strategy_controls else None,
            use_floor_train=ds.use_floor[tr_idx] if ds.has_strategy_controls else None,
            friction_ratio_train=ds.friction_ratio[tr_idx] if ds.has_strategy_controls else None,
        )
        Z_v1_va = transform_control_design_spec(
            spec_out,
            tf_arr=ds.tfs[va_idx],
            b_arr=ds.b[va_idx],
            q_arr=ds.q[va_idx],
            native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
        )

        beta_v1_ref_out, _, _ = fit_weighted_l2_logistic_vec(Z_v1_tr, y_tr, w_tr, c_reg=0.1)
        p_v1_tr_ref_out = predict_logistic_vec(beta_v1_ref_out, Z_v1_tr)

        Z_c_tr, Z_c_va, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[tr_idx], w_tr, ds.X_cand[va_idx])
        res_tr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_tr, Z_c_tr, w_tr)
        sel_out_idxs, sel_out_names, _ = select_sparse_topk_by_weighted_corr(
            res_tr, y_tr - p_v1_tr_ref_out, w_tr, cand_names, k_max=SPARSE_TOPK_MAX
        )

        X_cand_tr = np.column_stack([Z_v1_tr, Z_c_tr[:, list(sel_out_idxs)]]) if sel_out_idxs else Z_v1_tr
        X_cand_va = np.column_stack([Z_v1_va, Z_c_va[:, list(sel_out_idxs)]]) if sel_out_idxs else Z_v1_va

        beta_v1_out, _, _ = fit_weighted_l2_logistic_vec(Z_v1_tr, y_tr, w_tr, c_reg=c_star_v1)
        raw_p_v1_va = predict_logistic_vec(beta_v1_out, Z_v1_va)
        p_v1_va = apply_platt_calibrator_1d(raw_p_v1_va, cal_v1, base_freq_tr) if cal_v1_ok else raw_p_v1_va

        beta_cd_out, _, _ = fit_weighted_l2_logistic_vec(X_cand_tr, y_tr, w_tr, c_reg=c_star_cd)
        raw_p_cd_va = predict_logistic_vec(beta_cd_out, X_cand_va)
        p_cd_va = apply_platt_calibrator_1d(raw_p_cd_va, cal_cd, base_freq_tr) if cal_cd_ok else raw_p_cd_va

        oof_val_indices.append(va_idx)
        oof_p_v1.append(p_v1_va)
        oof_p_cand.append(p_cd_va)
        fold_records.append(
            {
                "val_year": int(fsplit.val_year),
                "c_star_v1": c_star_v1,
                "c_star_cand": c_star_cd,
                "platt_cal_v1_ok": bool(cal_v1_ok),
                "platt_cal_cand_ok": bool(cal_cd_ok),
                "selected_top5_cols": list(sel_out_names),
            }
        )

    all_va = np.concatenate(oof_val_indices)
    all_p_v1 = np.concatenate(oof_p_v1)
    all_p_cd = np.concatenate(oof_p_cand)

    gate_res = evaluate_4yr_equal_weight_paired_gate(
        years_arr=ds.years[all_va],
        symbols_arr=ds.symbols[all_va],
        y_arr=y_vec[all_va],
        scores_cand=all_p_cd,
        scores_base=all_p_v1,
        weights_arr=ds.weights[all_va],
        sym30d_arr=ds.sym30d_clusters[all_va],
        cal30d_arr=ds.cal30d_clusters[all_va],
        eval_years=tuple(f.val_year for f in ds.outer_folds),
        boot_draws=boot_draws,
        boot_seed=boot_seed,
    )
    return {
        "folds": fold_records,
        "gate": gate_res,
        "oof_p_v1_mean": float(np.mean(all_p_v1)),
        "oof_p_cand_mean": float(np.mean(all_p_cd)),
        "oof_p_cand_head8": [float(x) for x in all_p_cd[:8]],
    }


def generate_formal_scale_synthetic_dataset(
    scenario: str,
    seed: int,
    *,
    waves_per_year: int = 500,
    years: Sequence[int] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023),
    p1_beta_shape: float = 0.25,
    n_pure_cand_cols: int = 24,
) -> Tuple[PreparedPipelineDataset, np.ndarray, np.ndarray, np.ndarray]:
    """Vectorized formal-scale (`500 waves/year × 8 years × 10 symbols`) synthetic dataset generator per LC5-RC2 §4.3.
    Note: Candidate pool excludes homologous volatility proxies (consistent with E02 `feature_parent_graph`),
    keeping 2 true shape variables + `n_pure_cand_cols - 2` pure correlated wave noise morphology variables!
    Returns `(PreparedPipelineDataset, y_true, p_base, p_true)`.
    """
    rng = np.random.Generator(np.random.PCG64(int(seed)))
    if scenario == "N0":
        v_wave, v_block, v_indiv = 0.0, 0.0, 1.0
    elif scenario == "N1":
        v_wave, v_block, v_indiv = 0.4, 0.0, 0.6
    elif scenario == "N3":
        v_wave, v_block, v_indiv = 0.4, 0.2, 0.4
    else:
        v_wave, v_block, v_indiv = 0.25, 0.0, 0.75

    sw, sb, si = math.sqrt(v_wave), math.sqrt(v_block), math.sqrt(v_indiv)

    eids_l: List[np.ndarray] = []
    yrs_l: List[np.ndarray] = []
    syms_l: List[np.ndarray] = []
    tfs_l: List[np.ndarray] = []
    wids_l: List[np.ndarray] = []
    s30_l: List[np.ndarray] = []
    c30_l: List[np.ndarray] = []
    wts_l: List[np.ndarray] = []
    b_l: List[np.ndarray] = []
    q_l: List[np.ndarray] = []
    X_l: List[np.ndarray] = []
    y_l: List[np.ndarray] = []
    pb_l: List[np.ndarray] = []
    pt_l: List[np.ndarray] = []

    n_noise = max(int(n_pure_cand_cols) - 2, 2)
    cand_names = tuple(["cand_shape_0", "cand_shape_1"] + [f"cand_morph_noise_{j:02d}" for j in range(n_noise)])

    for y_idx, yr in enumerate(years):
        wlens = np.asarray(WAVE_LEN_CHOICES_4, dtype=np.int64)[rng.integers(0, 4, size=waves_per_year)]
        n_rows_yr = int(wlens.sum())
        w_rep = np.repeat(np.arange(waves_per_year, dtype=np.int64), wlens)
        # Intra-wave position 0..wlen-1
        starts = np.cumsum(wlens) - wlens
        pos = np.arange(n_rows_yr, dtype=np.int64) - np.repeat(starts, wlens)

        w_syms = np.asarray([VIRTUAL_SYMBOLS_10[(w + y_idx) % 10] for w in range(waves_per_year)], dtype=str)
        w_tfs = np.asarray([SYNTH_TFS_3[w % 3] for w in range(waves_per_year)], dtype=str)
        # Spread 500 waves across 330 days (11 x 30d synchronous blocks per year)
        w_mblk = (np.arange(waves_per_year, dtype=np.int64) * 11) // max(waves_per_year, 1)

        block_shocks = rng.standard_normal(12)
        wave_shocks = rng.standard_normal(waves_per_year)

        if scenario == "N0":
            b_yr = rng.standard_normal(n_rows_yr)
            q_yr = rng.standard_normal(n_rows_yr)
            s0 = rng.standard_normal(n_rows_yr)
            s1 = rng.standard_normal(n_rows_yr)
            ns = rng.standard_normal((n_rows_yr, n_noise))
        else:
            b_wb = rng.normal(0.0, 0.7, size=waves_per_year)
            q_wb = rng.normal(0.0, 0.5 if scenario == "N2_STEP" else 0.7, size=waves_per_year)
            s0_wb = rng.normal(0.0, 0.8, size=waves_per_year)
            s1_wb = rng.normal(0.0, 0.8, size=waves_per_year)
            ns_wb = rng.normal(0.0, 0.6, size=(waves_per_year, n_noise))

            b_yr = b_wb[w_rep] + 0.15 * pos.astype(np.float64) + rng.normal(0.0, 0.25, size=n_rows_yr)
            q_sd = 0.15 if scenario == "N2_STEP" else 0.25
            q_yr = q_wb[w_rep] + rng.normal(0.0, q_sd, size=n_rows_yr)
            s0 = s0_wb[w_rep] + rng.normal(0.0, 0.4, size=n_rows_yr)
            s1 = s1_wb[w_rep] + rng.normal(0.0, 0.4, size=n_rows_yr)
            ns = ns_wb[w_rep] + rng.normal(0.0, 0.5, size=(n_rows_yr, n_noise))

        feat_scale = 5.0 if scenario == "P2" else 1.0
        X_yr = np.column_stack([s0, s1, ns]) * feat_scale

        tf_yr = w_tfs[w_rep]
        if scenario in ("N0", "N1", "N3"):
            p_base = np.full(n_rows_yr, 0.5, dtype=np.float64)
            p_true = p_base.copy()
        elif scenario == "N2":
            logit = -0.3 + 0.5 * b_yr + 0.4 * q_yr + 0.3 * b_yr * q_yr + 0.2 * (q_yr**2)
            p_base = sigmoid_vec(logit)
            p_true = p_base.copy()
        elif scenario == "N2_STEP":
            ind = ((q_yr < -0.65) & (tf_yr == "240m")).astype(np.float64)
            p_base = sigmoid_vec(-0.6 + 1.4 * ind)
            p_true = p_base.copy()
        elif scenario == "N4":
            alpha_t = -0.5 + (float(y_idx) / max(1, len(years) - 1)) * 1.0
            p_base = sigmoid_vec(alpha_t + 0.45 * b_yr + 0.35 * q_yr)
            p_true = p_base.copy()
        elif scenario == "P1":
            base_logit = -0.3 + 0.5 * b_yr + 0.4 * q_yr + 0.3 * b_yr * q_yr + 0.2 * (q_yr**2)
            p_base = sigmoid_vec(base_logit)
            p_true = sigmoid_vec(base_logit + float(p1_beta_shape) * (0.7 * s0 + 0.7 * s1))
        elif scenario == "P2":
            p_base = sigmoid_vec(0.85 + 0.35 * b_yr - 0.25 * q_yr)
            p_true = p_base.copy()
        else:
            raise E02ContractError("UNKNOWN_SCENARIO", f"Unknown scenario {scenario}")

        z_lat = sw * wave_shocks[w_rep] + sb * block_shocks[w_mblk[w_rep]] + si * rng.standard_normal(n_rows_yr)
        y_yr = (normal_cdf_vec(z_lat) < p_true).astype(np.float64)

        sym_yr = w_syms[w_rep]
        mb_yr = w_mblk[w_rep]
        eids_l.append(np.asarray([f"E_{scenario}_{yr}_W{w:04d}_P{p:02d}" for w, p in zip(w_rep.tolist(), pos.tolist())], dtype=str))
        yrs_l.append(np.full(n_rows_yr, int(yr), dtype=np.int64))
        syms_l.append(sym_yr)
        tfs_l.append(tf_yr)
        wids_l.append(np.asarray([f"{scenario}_{yr}_W{w:04d}" for w in w_rep.tolist()], dtype=str))
        s30_l.append(np.asarray([f"{s}_{yr}_B{m:02d}" for s, m in zip(sym_yr.tolist(), mb_yr.tolist())], dtype=str))
        c30_l.append(np.asarray([f"CAL_{yr}_B{m:02d}" for m in mb_yr.tolist()], dtype=str))
        wts_l.append(1.0 / wlens[w_rep].astype(np.float64))
        b_l.append(b_yr)
        q_l.append(q_yr)
        X_l.append(X_yr)
        y_l.append(y_yr)
        pb_l.append(p_base)
        pt_l.append(p_true)

    yrs_all = np.concatenate(yrs_l)
    outer_folds: List[FoldIndexSplit] = []
    for vy in OUTER_EVAL_YEARS:
        tr_idx = np.flatnonzero(yrs_all < vy)
        va_idx = np.flatnonzero(yrs_all == vy)
        yrs_tr = yrs_all[tr_idx]
        in_splits: List[Tuple[int, np.ndarray, np.ndarray]] = []
        for ivy in range(2018, vy):
            in_tr = np.flatnonzero(yrs_tr < ivy)
            in_va = np.flatnonzero(yrs_tr == ivy)
            in_splits.append((ivy, in_tr, in_va))
        outer_folds.append(FoldIndexSplit(val_year=vy, train_idx=tr_idx, val_idx=va_idx, inner_splits=tuple(in_splits)))

    ds = PreparedPipelineDataset(
        dataset_id=f"SYNTH_{scenario}_W{waves_per_year}",
        tf_vocab=SYNTH_TFS_3,
        has_strategy_controls=False,
        event_ids=np.concatenate(eids_l),
        years=yrs_all,
        symbols=np.concatenate(syms_l),
        tfs=np.concatenate(tfs_l),
        wave_ids=np.concatenate(wids_l),
        sym30d_clusters=np.concatenate(s30_l),
        cal30d_clusters=np.concatenate(c30_l),
        weights=np.concatenate(wts_l),
        b=np.concatenate(b_l),
        q=np.concatenate(q_l),
        native_sl=None,
        use_floor=None,
        friction_ratio=None,
        X_cand=np.vstack(X_l),
        cand_names=cand_names,
        outer_folds=tuple(outer_folds),
    )
    return ds, np.concatenate(y_l), np.concatenate(pb_l), np.concatenate(pt_l)


def calibrate_p1_beta_on_disjoint_design_set(
    design_seed: int,
    target_delta_auc: float,
    *,
    waves_per_year: int = 2000,
    tol: float = 0.0005,
) -> Dict[str, Any]:
    """BLUEPRINT_RC2 §4.3: calibrate P1 shape coefficient `beta` on a SEPARATE fixed synthetic design set
    by deterministic bisection so true population wave-weighted `ΔAUC(p_true, p_base)` hits `target_delta_auc`
    within `<= 0.001` (zero test/calibration seed reuse!).
    """
    ds_d, _, p_base, _ = generate_formal_scale_synthetic_dataset(
        "P1", design_seed, waves_per_year=waves_per_year, p1_beta_shape=0.0
    )
    eval_mask = ds_d.years >= 2020
    b_ev = ds_d.b[eval_mask]
    q_ev = ds_d.q[eval_mask]
    s0_ev = ds_d.X_cand[eval_mask, 0]
    s1_ev = ds_d.X_cand[eval_mask, 1]
    w_ev = ds_d.weights[eval_mask]
    yr_ev = ds_d.years[eval_mask]

    base_logit = -0.3 + 0.5 * b_ev + 0.4 * q_ev + 0.3 * b_ev * q_ev + 0.2 * (q_ev**2)
    shape_lin = 0.7 * s0_ev + 0.7 * s1_ev
    rng_y = np.random.Generator(np.random.PCG64(int(design_seed) ^ 0x5A5A5A5A))
    # Fixed large-sample common random numbers u ~ Uniform(0,1) for monotone smooth ΔAUC(beta)
    u_fixed = normal_cdf_vec(
        math.sqrt(0.25) * rng_y.standard_normal(len(b_ev)) + math.sqrt(0.75) * rng_y.standard_normal(len(b_ev))
    )

    def _eval_dauc(beta_val: float) -> float:
        p_t = sigmoid_vec(base_logit + beta_val * shape_lin)
        y_t = (u_fixed < p_t).astype(np.float64)
        ds_yr: List[float] = []
        for yr in OUTER_EVAL_YEARS:
            m = yr_ev == yr
            ac = weighted_roc_auc_vec(y_t[m], p_t[m], w_ev[m])
            ab = weighted_roc_auc_vec(y_t[m], p_base[eval_mask][m], w_ev[m])
            ds_yr.append(float(ac - ab))
        return float(sum(ds_yr) / len(ds_yr))

    lo, hi = 0.0, 1.5
    best_beta = 0.25
    best_err = math.inf
    achieved = 0.0
    for _ in range(32):
        mid = 0.5 * (lo + hi)
        val = _eval_dauc(mid)
        err = abs(val - target_delta_auc)
        if err < best_err:
            best_err = err
            best_beta = mid
            achieved = val
        if err <= tol:
            break
        if val < target_delta_auc:
            lo = mid
        else:
            hi = mid

    return {
        "target_delta_auc": float(target_delta_auc),
        "calibrated_beta_shape": float(best_beta),
        "achieved_design_delta_auc": float(achieved),
        "abs_error": float(best_err),
        "within_0p001_blueprint_bound": bool(best_err <= 0.001),
        "design_waves_per_year": int(waves_per_year),
        "design_eval_rows": int(eval_mask.sum()),
    }


def draw_v3b_conditional_null_labels(
    ds: PreparedPipelineDataset,
    p_hat: np.ndarray,
    seed: int,
    *,
    v_wave: float = 0.25,
    v_block: float = 0.05,
) -> np.ndarray:
    """BLUEPRINT_RC2 §4.3 Control-N3_v3B conditional null `Y* = 1{Phi(Z) < p_hat}` preserving wave & sync-block clustering."""
    v_indiv = 1.0 - float(v_wave) - float(v_block)
    if min(v_wave, v_block, v_indiv) < -1e-12:
        raise E02ContractError("INVALID_V3B_SHARES", f"Invalid shares ({v_wave}, {v_block}, {v_indiv})")
    v_indiv = max(0.0, v_indiv)
    rng = np.random.Generator(np.random.PCG64(int(seed)))

    _, w_inv = np.unique(ds.wave_ids, return_inverse=True)
    _, b_inv = np.unique(ds.cal30d_clusters, return_inverse=True)
    e_w = rng.standard_normal(int(w_inv.max()) + 1)
    e_b = rng.standard_normal(int(b_inv.max()) + 1)
    e_i = rng.standard_normal(len(p_hat))

    z = math.sqrt(v_wave) * e_w[w_inv] + math.sqrt(v_block) * e_b[b_inv] + math.sqrt(v_indiv) * e_i
    return (normal_cdf_vec(z) < np.clip(p_hat, 1e-6, 1.0 - 1e-6)).astype(np.float64)


def cross_fit_v1_baseline_probs_for_v3b(ds: PreparedPipelineDataset, y_source: np.ndarray) -> np.ndarray:
    """BLUEPRINT_RC2 §4.3: For real-matrix v3B, estimate `V1` baseline probabilities using ONLY training-internal
    cross-fitting (and past trained model for outer validation years). Zero future fold leakage!
    """
    n = len(y_source)
    p_out = np.full(n, 0.5, dtype=np.float64)
    # Use the largest training span (`2016..2019`) via expanding years `2017..2023`, and 2-split inside `2016`
    yrs = ds.years
    m16 = np.flatnonzero(yrs == 2016)
    if m16.size >= 20:
        half = m16.size // 2
        for a_idx, b_idx in ((m16[:half], m16[half:]), (m16[half:], m16[:half])):
            if float(y_source[a_idx].sum()) <= 0 or float((1.0 - y_source[a_idx]).sum()) <= 0:
                p_out[b_idx] = float(np.mean(y_source[a_idx]))
                continue
            sp, Z_tr = fit_control_design_spec(
                tf_train=ds.tfs[a_idx],
                b_train=ds.b[a_idx],
                q_train=ds.q[a_idx],
                weights_train=ds.weights[a_idx],
                arm_kind="V1",
                tf_vocab=ds.tf_vocab,
                native_sl_train=ds.native_sl[a_idx] if ds.has_strategy_controls else None,
                use_floor_train=ds.use_floor[a_idx] if ds.has_strategy_controls else None,
                friction_ratio_train=ds.friction_ratio[a_idx] if ds.has_strategy_controls else None,
            )
            Z_va = transform_control_design_spec(
                sp,
                tf_arr=ds.tfs[b_idx],
                b_arr=ds.b[b_idx],
                q_arr=ds.q[b_idx],
                native_sl_arr=ds.native_sl[b_idx] if ds.has_strategy_controls else None,
                use_floor_arr=ds.use_floor[b_idx] if ds.has_strategy_controls else None,
                friction_ratio_arr=ds.friction_ratio[b_idx] if ds.has_strategy_controls else None,
            )
            beta, _, _ = fit_weighted_l2_logistic_vec(Z_tr, y_source[a_idx], ds.weights[a_idx], c_reg=0.1)
            p_out[b_idx] = predict_logistic_vec(beta, Z_va)

    for yr in range(2017, 2024):
        tr = np.flatnonzero(yrs < yr)
        va = np.flatnonzero(yrs == yr)
        if tr.size == 0 or va.size == 0:
            continue
        sp, Z_tr = fit_control_design_spec(
            tf_train=ds.tfs[tr],
            b_train=ds.b[tr],
            q_train=ds.q[tr],
            weights_train=ds.weights[tr],
            arm_kind="V1",
            tf_vocab=ds.tf_vocab,
            native_sl_train=ds.native_sl[tr] if ds.has_strategy_controls else None,
            use_floor_train=ds.use_floor[tr] if ds.has_strategy_controls else None,
            friction_ratio_train=ds.friction_ratio[tr] if ds.has_strategy_controls else None,
        )
        Z_va = transform_control_design_spec(
            sp,
            tf_arr=ds.tfs[va],
            b_arr=ds.b[va],
            q_arr=ds.q[va],
            native_sl_arr=ds.native_sl[va] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[va] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[va] if ds.has_strategy_controls else None,
        )
        beta, _, _ = fit_weighted_l2_logistic_vec(Z_tr, y_source[tr], ds.weights[tr], c_reg=0.1)
        p_out[va] = predict_logistic_vec(beta, Z_va)

    return np.clip(p_out, 1e-5, 1.0 - 1e-5)


def run_v3a_equal_length_wave_permutation_vec(
    ds: PreparedPipelineDataset,
    y_source: np.ndarray,
    seed: int,
    *,
    use_sync_block_in_stratum: bool = False,
    min_exchangeable_weight_share: float = 0.80,
) -> Dict[str, Any]:
    """BLUEPRINT_RC2 §4.3 Control-N3_v3A equal-length whole-wave permutation with OBS-03 sorted donor audit."""
    rng = np.random.Generator(np.random.PCG64(int(seed)))
    n = len(y_source)
    groups: Dict[str, List[int]] = {}
    for idx, wid in enumerate(ds.wave_ids.tolist()):
        groups.setdefault(str(wid), []).append(idx)

    buckets: Dict[Tuple[str, int], List[str]] = {}
    group_weight: Dict[str, float] = {}
    group_stratum: Dict[str, str] = {}
    for gid in sorted(groups.keys()):
        idxs = groups[gid]
        yr0 = int(ds.years[idxs[0]])
        st = f"{yr0}|{ds.cal30d_clusters[idxs[0]]}" if use_sync_block_in_stratum else f"{yr0}"
        group_stratum[gid] = st
        buckets.setdefault((st, len(idxs)), []).append(gid)
        group_weight[gid] = float(np.sum(ds.weights[idxs]))

    donor_map: Dict[str, str] = {}
    total_w = sum(group_weight.values())
    exch_w = 0.0
    singleton_cnt = 0
    swapped_cnt = 0
    for (_, _), gids in sorted(buckets.items()):
        g_sorted = sorted(gids)
        if len(g_sorted) == 1:
            singleton_cnt += 1
            donor_map[g_sorted[0]] = g_sorted[0]
        else:
            perm_idx = rng.permutation(len(g_sorted)).tolist()
            if all(i == p for i, p in enumerate(perm_idx)):
                perm_idx = perm_idx[1:] + perm_idx[:1]
            for rec_g, pi in zip(g_sorted, perm_idx):
                don_g = g_sorted[pi]
                donor_map[rec_g] = don_g
                exch_w += group_weight[rec_g]
                if rec_g != don_g:
                    swapped_cnt += 1

    y_perm = np.empty(n, dtype=np.float64)
    donor_trace: List[Dict[str, Any]] = []
    exp_group_lens = {gid: len(idxs) for gid, idxs in groups.items()}
    for rec_g in sorted(groups.keys()):
        don_g = donor_map[rec_g]
        rec_idxs = groups[rec_g]
        don_idxs = groups[don_g]
        st = group_stratum[rec_g]
        for pos, (ri, di) in enumerate(zip(rec_idxs, don_idxs)):
            y_perm[ri] = float(y_source[di])
            donor_trace.append(
                {
                    "recipient_event_id": str(ds.event_ids[ri]),
                    "recipient_group_id": rec_g,
                    "recipient_stratum": st,
                    "donor_event_id": str(ds.event_ids[di]),
                    "donor_group_id": don_g,
                    "donor_stratum": group_stratum[don_g],
                    "donor_maturity_at_ts": YEAR_START_SHANGHAI_TS[int(ds.years[di])] + 86400,
                    "row_pos_in_group": pos,
                    "donor_row_pos_in_group": pos,
                }
            )

    exch_share = (exch_w / total_w) if total_w > 0.0 else 0.0
    audit = audit_v3a_donor_trace_sorted(
        donor_trace,
        allowed_cutoff_ts=D_CUTOFF_SHANGHAI_SEC,
        expected_event_ids=set(ds.event_ids.tolist()),
        expected_group_lengths=exp_group_lens,
    )
    if not audit["passed"]:
        raise E02ContractError("V3A_DONOR_TRACE_AUDIT_FAILED", str(audit["errors"]))
    status = "OK" if exch_share >= min_exchangeable_weight_share else "HOLD_LOW_EXCHANGEABILITY"
    return {
        "status": status,
        "y_perm": y_perm,
        "singleton_bucket_count": singleton_cnt,
        "exchangeable_weight_share": exch_share,
        "effective_swap_rate": float(swapped_cnt) / float(max(len(groups), 1)),
        "obs03_donor_audit": audit,
        "donor_trace_hash": canonical_hash(donor_trace[:64] + [len(donor_trace), singleton_cnt, swapped_cnt]),
    }
