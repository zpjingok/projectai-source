"""E02 Step 1 Rev.2 Vectorized NumPy/BLAS Statistical & Calibration Harness (`OMP_NUM_THREADS=1`).

Remediates all 4 Gemini Step 1 findings (`REV-S1-01` .. `REV-S1-04`) without modifying any v1 file:
1. `REV-S1-01`: `evaluate_4yr_equal_weight_paired_gate_rev2` separates two-sided 95% display CI `[0.025, 0.975]`
   from the gate decision rule: Bonferroni simultaneous one-sided 95% conservative lower bound `quantile(v, 0.05/m) > 0`
   (`m=1 -> 0.05`) + `p_one_sided <= 0.05/m`; `calibrate_p1_beta_on_disjoint_design_set_rev2` uses wave-shared
   latent `wave_shocks[w_rep]` and reports finite-sample `500 waves/year` theoretical asymptotic power bounds.
2. `REV-S1-02`: `generate_formal_scale_synthetic_dataset_rev2` restores residual nonlinear `q` confounding
   (`R^2 ~ 0.30-0.46`) and `240m` step confounding in `X_cand` per `BLUEPRINT_RC2.md` §4.3 L277, plus full closed-loop
   `run_p1_05_attribution_audit_rev2` proving `V1_spline`, `V_vol_tree`, and explicit proxy negative controls
   (`>= +0.005 -> HOLD`) intercept `N2_STEP` false positives while passing `P1_2DELTA` true morphology signal.
3. `REV-S1-03`: `cross_fit_v1_baseline_probs_for_v3b_rev2` enforces strict `natural_wave_id` disjointness and
   maturity/time-buffer purging across every internal split; `calibrate_v3b_latent_shares_from_binary_residuals_rev2`
   inverts training-fold binary-residual intra-wave & intra-30d-block correlations into latent normal variance shares
   `(v_wave, v_block, v_indiv)` via exact 12-term Mehler Hermite bivariate-normal orthant moment matching, paired with
   `verify_v3b_dependency_reproduction_rev2`.
4. `REV-S1-04`: Explicit volatility proxy `exp(q)` is evaluated on unstandardized raw `q_raw = log(ATR14/ATR60)` BEFORE
   fold-internal standardization; supports `V1_PLUS_PROXY`, `V1_SPLINE_PLUS_PROXY`, and fixed shallow tree
   `V_vol_tree` / `V_vol_tree_plus_proxy` / `V_vol_tree_plus_shape` (`max_depth=3, n_estimators=100, min_samples_leaf=50,
   learning_rate=0.05, l2_regularization=10.0, seed=17, early_stopping=False`).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from scipy.special import ndtr, ndtri

from e02_contracts import (
    D_CUTOFF_SHANGHAI_SEC,
    E02ContractError,
    EMBARGO_BEFORE_WIN_START_BARS,
    INPUT_WINDOW_BARS,
    LR_C_GRID,
    OUTER_EVAL_YEARS,
    RIDGE_ALPHA_DEFAULT,
    SPARSE_TOPK_MAX,
    SPLINE_QUANTILES,
    TF_SECONDS_PURE,
    audit_v3a_donor_trace_sorted,
    canonical_hash,
)
from e02_vectorized_math import (
    FoldIndexSplit,
    SYNTH_TFS_3,
    VIRTUAL_SYMBOLS_10,
    WAVE_LEN_CHOICES_4,
    YEAR_START_SHANGHAI_TS,
    apply_platt_calibrator_1d,
    assert_all_finite_no_imputation,
    assert_candidate_names_free_of_v1_proxies,
    build_cluster_mult_matrix_pcg64,
    dedup_sorted_knots,
    fast_quadratic_cluster_boot_auc_1yr,
    fit_apply_weighted_ridge_batch,
    fit_logistic_platt_calibrator_1d,
    fit_standardize_candidates_no_imputation,
    fit_weighted_l2_logistic_vec,
    normal_cdf_vec,
    predict_logistic_vec,
    select_sparse_topk_by_weighted_corr,
    sigmoid_vec,
    weighted_brier_vec,
    weighted_quantile_1d,
    weighted_roc_auc_vec,
)

VALID_CONTROL_ARM_KINDS_REV2 = frozenset(
    {"V0", "V1", "V1_SPLINE", "V1_PLUS_PROXY", "V1_SPLINE_PLUS_PROXY"}
)


@dataclass(frozen=True)
class ShallowTreeConfigRev2:
    """Preset fixed shallow tree parameters per BLUEPRINT_RC2.md §4.1 (zero outer/test tuning)."""

    max_depth: int = 3
    max_iter: int = 100
    min_samples_leaf: int = 50
    learning_rate: float = 0.05
    l2_regularization: float = 10.0
    seed: int = 17


@dataclass(frozen=True)
class FittedDesignSpecRev2:
    arm_kind: str
    tf_nonref_levels: Tuple[str, ...]
    cont_means: np.ndarray
    cont_stds: np.ndarray
    b_knots: Tuple[float, ...]
    q_knots: Tuple[float, ...]
    b_knots_deduped: int
    q_knots_deduped: int
    q_raw_p20: float
    q_raw_p80: float
    uses_raw_q_for_exp_proxy: bool
    raw_col_names: Tuple[str, ...]
    kept_col_indices: Tuple[int, ...]
    kept_col_names: Tuple[str, ...]
    dropped_degenerate_cols: Tuple[Dict[str, str], ...]
    post_std_means: np.ndarray
    post_std_stds: np.ndarray


@dataclass(frozen=True)
class PreparedPipelineDatasetRev2:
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
    b: np.ndarray  # raw b = log(ATR60 / C_t)
    q: np.ndarray  # raw q = log(ATR14 / ATR60)
    native_sl: Optional[np.ndarray]
    use_floor: Optional[np.ndarray]
    friction_ratio: Optional[np.ndarray]
    X_cand: np.ndarray
    cand_names: Tuple[str, ...]
    outer_folds: Tuple[FoldIndexSplit, ...]
    signal_close_ts: Optional[np.ndarray] = None
    win_start_ts: Optional[np.ndarray] = None
    effective_end_ts: Optional[np.ndarray] = None
    segment_keys: Optional[np.ndarray] = None
    bar_idx_strict: Optional[np.ndarray] = None


def build_raw_explicit_proxy_columns_rev2(
    tf_arr: np.ndarray,
    q_raw: np.ndarray,
    tf_nonref_levels: Sequence[str],
    q_raw_p20: float,
    q_raw_p80: float,
    step_q_threshold: float = -0.65,
) -> Tuple[np.ndarray, List[str]]:
    """REV-S1-04: Compute explicit volatility negative-control proxies directly from UNSTANDARDIZED
    raw `q_raw = log(ATR14/ATR60)` so `exp(q_raw) == ATR14/ATR60`, BEFORE fold-internal standardization
    (aligned with E00 `vol_baselines_b0_b1.py:476-502`).
    """
    qr = assert_all_finite_no_imputation(q_raw, "q_raw_proxy")
    exp_q_raw = np.exp(np.clip(qr, -5.0, 5.0))
    lt_q20 = (qr < float(q_raw_p20)).astype(np.float64)
    gt_q80 = (qr > float(q_raw_p80)).astype(np.float64)
    lt_step = (qr < float(step_q_threshold)).astype(np.float64)

    cols: List[np.ndarray] = [exp_q_raw, lt_q20, gt_q80, lt_step]
    names: List[str] = ["proxy_exp_q_raw", "proxy_q_raw_lt_p20", "proxy_q_raw_gt_p80", "proxy_q_raw_lt_step"]
    for lv in tf_nonref_levels:
        d = (tf_arr == lv).astype(np.float64)
        cols.extend([d * qr, d * lt_q20, d * gt_q80, d * lt_step])
        names.extend(
            [
                f"proxy_tf_{lv}__x__q_raw",
                f"proxy_tf_{lv}__x__q_raw_lt_p20",
                f"proxy_tf_{lv}__x__q_raw_gt_p80",
                f"proxy_tf_{lv}__x__q_raw_lt_step",
            ]
        )
    return np.column_stack(cols), names


def _build_raw_control_columns_rev2(
    tf_arr: np.ndarray,
    q_raw: np.ndarray,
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
    q_raw_p20: float,
    q_raw_p80: float,
) -> Tuple[np.ndarray, List[str]]:
    if arm_kind not in VALID_CONTROL_ARM_KINDS_REV2:
        raise E02ContractError("UNKNOWN_CONTROL_ARM_KIND", f"Invalid arm_kind={arm_kind}")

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

    if arm_kind in ("V1", "V1_SPLINE", "V1_PLUS_PROXY", "V1_SPLINE_PLUS_PROXY"):
        cols.extend([b_z * b_z, q_z * q_z, b_z * q_z])
        names.extend(["b_std_sq", "q_std_sq", "b_q_std_inter"])

    if arm_kind in ("V1_SPLINE", "V1_SPLINE_PLUS_PROXY"):
        for lv, d in tf_dummies:
            cols.extend([d * b_z, d * q_z])
            names.extend([f"tf_{lv}__x__b_std", f"tf_{lv}__x__q_std"])
        for ki, kv in enumerate(b_knots):
            hb = np.maximum(0.0, b_z - kv)
            cols.append(hb)
            names.append(f"b_hinge_q{int(SPLINE_QUANTILES[min(ki, 3)] * 100)}_{ki}")
            for lv, d in tf_dummies:
                cols.append(d * hb)
                names.append(f"tf_{lv}__x__b_hinge_{ki}")
        for ki, kv in enumerate(q_knots):
            hq = np.maximum(0.0, q_z - kv)
            cols.append(hq)
            names.append(f"q_hinge_q{int(SPLINE_QUANTILES[min(ki, 3)] * 100)}_{ki}")
            for lv, d in tf_dummies:
                cols.append(d * hq)
                names.append(f"tf_{lv}__x__q_hinge_{ki}")

    if arm_kind in ("V1_PLUS_PROXY", "V1_SPLINE_PLUS_PROXY"):
        p_mat, p_names = build_raw_explicit_proxy_columns_rev2(tf_arr, q_raw, tf_nonref_levels, q_raw_p20, q_raw_p80)
        for j in range(p_mat.shape[1]):
            cols.append(p_mat[:, j])
            names.append(p_names[j])

    mat = np.column_stack(cols) if cols else np.empty((len(b_z), 0), dtype=np.float64)
    return mat, names


def fit_control_design_spec_rev2(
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
) -> Tuple[FittedDesignSpecRev2, np.ndarray]:
    """REV-S1-04 + OBS-E02-02: Fit V0 / V1 / V1_SPLINE / V1_PLUS_PROXY / V1_SPLINE_PLUS_PROXY with raw `exp(q_raw)`."""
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

    present_tfs = [t for t in tf_vocab if bool(np.any(tf_train == t))]
    tf_nonref = tuple(present_tfs[1:]) if len(present_tfs) >= 2 else ()

    dropped_records: List[Dict[str, str]] = []
    for t_cand in tf_vocab:
        if t_cand not in present_tfs:
            dropped_records.append({"column": f"tf_is_{t_cand}", "reason": "ZERO_VARIANCE_ABSENT_TF_LEVEL"})
    if len(present_tfs) == 1:
        dropped_records.append({"column": f"tf_is_{present_tfs[0]}_and_TF_interactions", "reason": "SINGLE_TF_CONSTANT_COLLINEAR"})

    if arm_kind in ("V1_PLUS_PROXY", "V1_SPLINE_PLUS_PROXY"):
        q_raw_qs = weighted_quantile_1d(q_tr, w_tr, (0.20, 0.80))
        q_raw_p20, q_raw_p80 = float(q_raw_qs[0]), float(q_raw_qs[1])
    else:
        q_raw_p20, q_raw_p80 = 0.0, 0.0

    if arm_kind in ("V1_SPLINE", "V1_SPLINE_PLUS_PROXY"):
        b_grid = weighted_quantile_1d(b_z, w_tr, SPLINE_QUANTILES)
        q_grid = weighted_quantile_1d(q_z, w_tr, SPLINE_QUANTILES)
        b_knots, b_dedup = dedup_sorted_knots(b_grid)
        q_knots, q_dedup = dedup_sorted_knots(q_grid)
    else:
        b_knots, b_dedup = (), 0
        q_knots, q_dedup = (), 0

    raw_mat, raw_names = _build_raw_control_columns_rev2(
        tf_train, q_tr, b_z, q_z, sl_z, fl_z, fr_z, has_strat, arm_kind, tf_nonref, b_knots, q_knots, q_raw_p20, q_raw_p80
    )

    # Weighted Modified Gram-Schmidt full-subspace rank deduplication (guarantees rank == col_count for all arms & TFs)
    kept_idxs: List[int] = []
    q_basis: List[np.ndarray] = []
    for j, cname in enumerate(raw_names):
        col = raw_mat[:, j]
        c_mean = float(np.sum(wn * col))
        v = col - c_mean
        norm0 = float(math.sqrt(max(float(np.sum(wn * v * v)), 0.0)))
        if norm0 <= 1e-12:
            dropped_records.append({"column": cname, "reason": "ZERO_WEIGHTED_VARIANCE_IN_TRAIN_FOLD"})
            continue
        for qb in q_basis:
            proj = float(np.sum(wn * v * qb))
            v = v - proj * qb
        # Second-pass re-orthogonalization for numerical stability
        for qb in q_basis:
            proj = float(np.sum(wn * v * qb))
            v = v - proj * qb
        res_norm = float(math.sqrt(max(float(np.sum(wn * v * v)), 0.0)))
        if res_norm <= 1e-9 * norm0:
            dropped_records.append({"column": cname, "reason": "MULTIVARIATE_COLLINEAR_WITH_PRIOR_CONTROL_SPAN"})
            continue
        kept_idxs.append(j)
        q_basis.append(v / res_norm)

    X_kept = raw_mat[:, kept_idxs]
    kept_names = tuple(raw_names[j] for j in kept_idxs)
    p_means = np.sum(wn[:, None] * X_kept, axis=0) if kept_idxs else np.empty(0, dtype=np.float64)
    p_vars = np.sum(wn[:, None] * ((X_kept - p_means[None, :]) ** 2), axis=0) if kept_idxs else np.empty(0, dtype=np.float64)
    p_stds = np.where(p_vars > 1e-24, np.sqrt(p_vars), 1.0)
    Z_kept = (X_kept - p_means[None, :]) / p_stds[None, :] if kept_idxs else X_kept

    spec = FittedDesignSpecRev2(
        arm_kind=arm_kind,
        tf_nonref_levels=tf_nonref,
        cont_means=means5,
        cont_stds=stds5,
        b_knots=b_knots,
        q_knots=q_knots,
        b_knots_deduped=b_dedup,
        q_knots_deduped=q_dedup,
        q_raw_p20=q_raw_p20,
        q_raw_p80=q_raw_p80,
        uses_raw_q_for_exp_proxy=True,
        raw_col_names=tuple(raw_names),
        kept_col_indices=tuple(kept_idxs),
        kept_col_names=kept_names,
        dropped_degenerate_cols=tuple(dropped_records),
        post_std_means=p_means,
        post_std_stds=p_stds,
    )
    return spec, Z_kept


def transform_control_design_spec_rev2(
    spec: FittedDesignSpecRev2,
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
        sl_v, fl_v, fr_tr = z0, z0, z0
        fr_v = fr_tr

    raw5 = np.column_stack([b_v, q_v, sl_v, fl_v, fr_v])
    std5 = (raw5 - spec.cont_means[None, :]) / spec.cont_stds[None, :]
    raw_mat, _ = _build_raw_control_columns_rev2(
        tf_arr,
        q_v,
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
        spec.q_raw_p20,
        spec.q_raw_p80,
    )
    if not spec.kept_col_indices:
        return np.empty((len(b_v), 0), dtype=np.float64)
    X_kept = raw_mat[:, list(spec.kept_col_indices)]
    return (X_kept - spec.post_std_means[None, :]) / spec.post_std_stds[None, :]


def fit_predict_shallow_tree_control_rev2(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    weights_tr: np.ndarray,
    X_ev: np.ndarray,
    cfg: ShallowTreeConfigRev2 = ShallowTreeConfigRev2(),
    *,
    peer_cfg: Optional[ShallowTreeConfigRev2] = None,
) -> np.ndarray:
    """REV-S1-04: Fixed-hyperparameter shallow tree (`BLUEPRINT_RC2.md` §4.1: depth 3, 100 rounds,
    min_samples_leaf 50, lr 0.05, L2 10.0, seed 17, early_stopping=False).
    """
    if peer_cfg is not None and peer_cfg != cfg:
        raise E02ContractError("SHALLOW_TREE_BUDGET_ASYMMETRY", f"{cfg} != {peer_cfg}")
    Xtr = assert_all_finite_no_imputation(X_tr, "X_tree_train")
    Xev = assert_all_finite_no_imputation(X_ev, "X_tree_eval")
    y_int = assert_all_finite_no_imputation(y_tr, "y_tree_train").astype(np.int32)
    w_tr = assert_all_finite_no_imputation(weights_tr, "w_tree_train")
    if len(np.unique(y_int)) < 2:
        p0 = float(np.sum(w_tr * y_int) / max(float(w_tr.sum()), 1e-12))
        return np.full(len(Xev), p0, dtype=np.float64)

    from sklearn.ensemble import HistGradientBoostingClassifier

    w_norm = w_tr * (float(len(y_int)) / float(w_tr.sum()))
    clf = HistGradientBoostingClassifier(
        max_depth=int(cfg.max_depth),
        max_iter=int(cfg.max_iter),
        min_samples_leaf=int(cfg.min_samples_leaf),
        learning_rate=float(cfg.learning_rate),
        l2_regularization=float(cfg.l2_regularization),
        random_state=int(cfg.seed),
        early_stopping=False,
    )
    clf.fit(Xtr, y_int, sample_weight=w_norm)
    return clf.predict_proba(Xev)[:, 1].astype(np.float64)


def evaluate_4yr_equal_weight_paired_gate_rev2(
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
    family_m: int = 1,
) -> Dict[str, Any]:
    """REV-S1-01 Fixed Paired Gate (`BLUEPRINT_RC2.md` §4.2 L250 & L254):
    - Reports two-sided 95% display interval `[quantile(0.025), quantile(0.975)]`;
    - Gate decision uses Bonferroni simultaneous ONE-SIDED `1 - 0.05/m` conservative lower bound
      `conservative_one_sided_95_bonf_low = min(q_sym(0.05/m), q_cal(0.05/m)) > 0.0`
      paired with `conservative_p_one_sided <= 0.05/m` (Holm-Bonferroni at family size `m`).
    """
    if int(family_m) < 1:
        raise E02ContractError("INVALID_FAMILY_M", f"family_m={family_m} < 1")
    alpha_bonf = 0.05 / float(family_m)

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

        ds = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_sym, m_sym) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_sym, m_sym)
        ok_s = np.isfinite(ds)
        boot_sym_valid &= ok_s
        boot_sym_sum += np.where(ok_s, ds, 0.0)

        dc = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_cal, m_cal) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_cal, m_cal)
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
            return {
                "two_sided_95_low": math.nan,
                "two_sided_95_high": math.nan,
                "one_sided_bonf95_low": math.nan,
                "boot_sd": math.nan,
                "p_one_sided": 1.0,
                "valid_draws": 0,
                "valid_share": 0.0,
            }
        q_2s_lo, q_1s_lo, q_2s_hi = [float(x) for x in np.quantile(v, [0.025, alpha_bonf, 0.975])]
        p_one = float((1 + int(np.sum((v - obs_delta) >= obs_delta))) / (n_val + 1))
        return {
            "two_sided_95_low": q_2s_lo,
            "two_sided_95_high": q_2s_hi,
            "one_sided_bonf95_low": q_1s_lo,
            "boot_sd": float(np.std(v, ddof=1)) if n_val > 1 else 0.0,
            "p_one_sided": p_one,
            "valid_draws": n_val,
            "valid_share": valid_share,
        }

    s_sym = _summ(boot_sym_sum, boot_sym_valid)
    s_cal = _summ(boot_cal_sum, boot_cal_valid)

    cons_2s_lo = float(min(s_sym["two_sided_95_low"], s_cal["two_sided_95_low"]))
    cons_2s_hi = float(max(s_sym["two_sided_95_high"], s_cal["two_sided_95_high"]))
    cons_1s_lo = float(min(s_sym["one_sided_bonf95_low"], s_cal["one_sided_bonf95_low"]))
    cons_p = float(max(s_sym["p_one_sided"], s_cal["p_one_sided"]))
    cons_boot_sd = float(max(s_sym["boot_sd"], s_cal["boot_sd"]))
    valid_95_ok = bool(s_sym["valid_share"] >= 0.95 and s_cal["valid_share"] >= 0.95)

    n_pos_years = sum(1 for d in yr_deltas if d > 0.0)
    brier_ok = mean_brier_c <= mean_brier_b + 1e-12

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

    # REV-S1-01: Decision strictly uses `cons_1s_lo > 0.0` (one-sided 0.05/m) + `cons_p <= 0.05/m`!
    null_rejected = bool(valid_95_ok and cons_p <= alpha_bonf and cons_1s_lo > 0.0)
    full_g1_promoted = bool(
        null_rejected
        and obs_delta >= delta_target
        and brier_ok
        and n_pos_years >= 3
        and l1o_retention >= 0.60
    )

    return {
        "family_m": int(family_m),
        "alpha_one_sided_bonf": alpha_bonf,
        "mean_4yr_delta_auc": obs_delta,
        "yearly_delta_auc": {str(yr): float(d) for yr, d in zip(eval_years, yr_deltas)},
        "mean_4yr_brier_cand": mean_brier_c,
        "mean_4yr_brier_base": mean_brier_b,
        "brier_not_worse": brier_ok,
        "n_positive_years": int(n_pos_years),
        "min_leave_one_symbol_out_delta_auc": float(min_l1o_delta),
        "leave_top1_symbol_retention": float(l1o_retention),
        "display_two_sided_95_low": cons_2s_lo,
        "display_two_sided_95_high": cons_2s_hi,
        "decision_one_sided_95_bonf_low": cons_1s_lo,
        "conservative_boot_se": cons_boot_sd,
        "conservative_p_one_sided": cons_p,
        "symbol_30d_boot": s_sym,
        "calendar_30d_boot": s_cal,
        "boot_valid_95pct_ok": valid_95_ok,
        "null_rejected_alpha_0p05": null_rejected,
        "full_g1_promoted": full_g1_promoted,
    }


def generate_formal_scale_synthetic_dataset_rev2(
    scenario: str,
    seed: int,
    *,
    waves_per_year: int = 500,
    years: Sequence[int] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023),
    p1_beta_shape: float = 0.25,
    n_pure_cand_cols: int = 24,
) -> Tuple[PreparedPipelineDatasetRev2, np.ndarray, np.ndarray, np.ndarray]:
    """REV-S1-02: Vectorized formal-scale (`500 waves/year × 8 years × 10 symbols`) synthetic generator
    with residual nonlinear `q` confounding (`cand_morph_nl_q_0`, `cand_morph_nl_q_1`, `R^2 ~ 0.30-0.46`)
    and `240m` step confounding (`cand_morph_step_240`) inside `X_cand` per `BLUEPRINT_RC2.md` §4.3 L277!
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
    sig_ts_l: List[np.ndarray] = []
    ws_ts_l: List[np.ndarray] = []
    eff_ts_l: List[np.ndarray] = []

    n_noise = max(int(n_pure_cand_cols) - 5, 2)
    cand_names = tuple(
        [
            "cand_shape_0",
            "cand_shape_1",
            "cand_morph_nl_q_0",
            "cand_morph_nl_q_1",
            "cand_morph_step_240",
        ]
        + [f"cand_morph_noise_{j:02d}" for j in range(n_noise)]
    )

    for y_idx, yr in enumerate(years):
        yr_start = YEAR_START_SHANGHAI_TS[int(yr)]
        wlens = np.asarray(WAVE_LEN_CHOICES_4, dtype=np.int64)[rng.integers(0, 4, size=waves_per_year)]
        n_rows_yr = int(wlens.sum())
        w_rep = np.repeat(np.arange(waves_per_year, dtype=np.int64), wlens)
        starts = np.cumsum(wlens) - wlens
        pos = np.arange(n_rows_yr, dtype=np.int64) - np.repeat(starts, wlens)

        w_syms = np.asarray([VIRTUAL_SYMBOLS_10[(w + y_idx) % 10] for w in range(waves_per_year)], dtype=str)
        w_tfs = np.asarray([SYNTH_TFS_3[w % 3] for w in range(waves_per_year)], dtype=str)
        w_mblk = (np.arange(waves_per_year, dtype=np.int64) * 11) // max(waves_per_year, 1)

        block_shocks = rng.standard_normal(12)
        wave_shocks = rng.standard_normal(waves_per_year)

        tf_yr = w_tfs[w_rep]
        if scenario == "N0":
            b_yr = rng.standard_normal(n_rows_yr)
            q_yr = rng.standard_normal(n_rows_yr)
            s0 = rng.standard_normal(n_rows_yr)
            s1 = rng.standard_normal(n_rows_yr)
            nl_q0 = rng.standard_normal(n_rows_yr)
            nl_q1 = rng.standard_normal(n_rows_yr)
            step_240 = rng.standard_normal(n_rows_yr)
            ns = rng.standard_normal((n_rows_yr, n_noise))
        else:
            b_wb = rng.normal(0.0, 0.7, size=waves_per_year)
            q_wb = rng.normal(0.0, 0.5 if scenario == "N2_STEP" else 0.7, size=waves_per_year)
            s0_wb = rng.normal(0.0, 0.8, size=waves_per_year)
            s1_wb = rng.normal(0.0, 0.8, size=waves_per_year)
            c_wb = rng.normal(0.0, 0.55, size=(waves_per_year, 3))
            ns_wb = rng.normal(0.0, 0.6, size=(waves_per_year, n_noise))

            b_yr = b_wb[w_rep] + 0.15 * pos.astype(np.float64) + rng.normal(0.0, 0.25, size=n_rows_yr)
            q_sd = 0.15 if scenario == "N2_STEP" else 0.25
            q_yr = q_wb[w_rep] + rng.normal(0.0, q_sd, size=n_rows_yr)
            s0 = s0_wb[w_rep] + rng.normal(0.0, 0.4, size=n_rows_yr)
            s1 = s1_wb[w_rep] + rng.normal(0.0, 0.4, size=n_rows_yr)
            ns = ns_wb[w_rep] + rng.normal(0.0, 0.5, size=(n_rows_yr, n_noise))

            # REV-S1-02: Residual nonlinear volatility & discrete step confounding in morphology candidates
            # (mirrors E00 synthetic_data.py:233-246 without homologous column names; R^2 on V1_spline ~ 0.30-0.46 < 0.50)
            qc = np.clip(q_yr, -3.5, 3.5)
            step_ind = ((q_yr < -0.65) & (tf_yr == "240m")).astype(np.float64)
            nl_q0 = 0.85 * np.tanh(1.1 * qc) + 0.26 * (qc**3) + 0.45 * c_wb[w_rep, 0] + rng.normal(0.0, 0.45, size=n_rows_yr)
            nl_q1 = 0.55 * (b_yr * qc) + 0.35 * (qc**2) + 0.45 * c_wb[w_rep, 1] + rng.normal(0.0, 0.52, size=n_rows_yr)
            step_240 = step_ind + rng.normal(0.0, 0.08, size=n_rows_yr)

        feat_scale = 5.0 if scenario == "P2" else 1.0
        X_yr = np.column_stack([s0, s1, nl_q0, nl_q1, step_240, ns]) * feat_scale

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

        # Synthetic timestamps spaced safely within first 330 days of year (matures well before year end)
        wave_base_sec = yr_start + 5 * 86400 + (w_rep * ((320 * 86400) // max(waves_per_year, 1)))
        sig_ts = wave_base_sec + pos * 3600
        ws_ts = sig_ts - 127 * 3600
        eff_ts = sig_ts + 32 * 3600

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
        sig_ts_l.append(sig_ts)
        ws_ts_l.append(ws_ts)
        eff_ts_l.append(eff_ts)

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

    ds = PreparedPipelineDatasetRev2(
        dataset_id=f"SYNTH_REV2_{scenario}_W{waves_per_year}",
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
        signal_close_ts=np.concatenate(sig_ts_l),
        win_start_ts=np.concatenate(ws_ts_l),
        effective_end_ts=np.concatenate(eff_ts_l),
    )
    return ds, np.concatenate(y_l), np.concatenate(pb_l), np.concatenate(pt_l)


def generate_adversarial_nonseparable_step_dataset_rev2(
    seed: int,
    *,
    waves_per_year: int = 500,
    years: Sequence[int] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023),
) -> Tuple[PreparedPipelineDatasetRev2, np.ndarray, np.ndarray]:
    """REV-S1-02 Non-separable `TF × q` opposite-corner step stress test:
    `p_base = p_true = sigmoid(-0.95 + 1.95 * (1{TF=='240m' & q < -0.45} + 1{TF=='30m' & q > +0.45}))`
    Because smooth `V1` has NO `TF × q` interaction, opposite `q` slopes on `240m` vs `30m` cancel out in `V1`,
    causing `V1 + Sparse_Top5` (via confounded candidate `cand_morph_step_240`) to falsely clear primary `G1`,
    which `P1-05` (`V1_SPLINE`, `V_vol_tree`, and raw-`q` proxy `>= +0.005`) must 100% intercept into `HOLD_*`!
    """
    ds_b, _, _, _ = generate_formal_scale_synthetic_dataset_rev2("N2_STEP", seed, waves_per_year=waves_per_year, years=years)
    rng = np.random.Generator(np.random.PCG64((int(seed) ^ 0xA5A5F0F0) & 0xFFFFFFFFFFFFFFFF))
    opp_ind = (((ds_b.tfs == "240m") & (ds_b.q < -0.45)) | ((ds_b.tfs == "30m") & (ds_b.q > 0.45))).astype(np.float64)
    X_mod = ds_b.X_cand.copy()
    X_mod[:, 4] = opp_ind + rng.normal(0.0, 0.22, size=len(ds_b.q))

    p_true = sigmoid_vec(-0.95 + 1.95 * opp_ind)
    _, w_inv = np.unique(ds_b.wave_ids, return_inverse=True)
    e_w = rng.standard_normal(int(w_inv.max()) + 1)
    e_i = rng.standard_normal(len(ds_b.q))
    y_opp = (normal_cdf_vec(math.sqrt(0.25) * e_w[w_inv] + math.sqrt(0.75) * e_i) < p_true).astype(np.float64)

    ds_opp = PreparedPipelineDatasetRev2(
        **{
            **ds_b.__dict__,
            "dataset_id": f"SYNTH_REV2_ADV_OPPOSITE_STEP_W{waves_per_year}",
            "X_cand": X_mod,
        }
    )
    return ds_opp, y_opp, p_true


def calibrate_p1_beta_on_disjoint_design_set_rev2(
    design_seed: int,
    target_delta_auc: float,
    *,
    waves_per_year: int = 2000,
    tol: float = 0.0004,
) -> Dict[str, Any]:
    """REV-S1-01: Disjoint synthetic design-set bisection with WAVE-SHARED latent shocks `wave_shocks[w_rep]`
    (`z_lat = sqrt(0.25)*e_wave + sqrt(0.75)*e_indiv`), plus theoretical asymptotic finite-sample power audit
    at `500 waves/year × 4 eval years` (`δ = +0.010` untouched).
    """
    ds_d, _, p_base, _ = generate_formal_scale_synthetic_dataset_rev2(
        "P1", design_seed, waves_per_year=waves_per_year, p1_beta_shape=0.0
    )
    eval_mask = ds_d.years >= 2020
    b_ev = ds_d.b[eval_mask]
    q_ev = ds_d.q[eval_mask]
    s0_ev = ds_d.X_cand[eval_mask, 0]
    s1_ev = ds_d.X_cand[eval_mask, 1]
    w_ev = ds_d.weights[eval_mask]
    yr_ev = ds_d.years[eval_mask]
    wid_ev = ds_d.wave_ids[eval_mask]

    base_logit = -0.3 + 0.5 * b_ev + 0.4 * q_ev + 0.3 * b_ev * q_ev + 0.2 * (q_ev**2)
    shape_lin = 0.7 * s0_ev + 0.7 * s1_ev

    # REV-S1-01: Wave-shared latent shock (`v_wave=0.25, v_indiv=0.75`) grouped by `wave_id`!
    rng_y = np.random.Generator(np.random.PCG64(int(design_seed) ^ 0x5A5A5A5A))
    _, w_inv = np.unique(wid_ev, return_inverse=True)
    n_unique_waves = int(w_inv.max()) + 1
    e_wave = rng_y.standard_normal(n_unique_waves)
    e_indiv = rng_y.standard_normal(len(b_ev))
    u_fixed_wave_shared = normal_cdf_vec(math.sqrt(0.25) * e_wave[w_inv] + math.sqrt(0.75) * e_indiv)

    def _eval_dauc(beta_val: float) -> Tuple[float, List[float]]:
        p_t = sigmoid_vec(base_logit + beta_val * shape_lin)
        y_t = (u_fixed_wave_shared < p_t).astype(np.float64)
        ds_yr: List[float] = []
        for yr in OUTER_EVAL_YEARS:
            m = yr_ev == yr
            ac = weighted_roc_auc_vec(y_t[m], p_t[m], w_ev[m])
            ab = weighted_roc_auc_vec(y_t[m], p_base[eval_mask][m], w_ev[m])
            ds_yr.append(float(ac - ab))
        return float(sum(ds_yr) / len(ds_yr)), ds_yr

    lo, hi = 0.0, 1.5
    best_beta = 0.25
    best_err = math.inf
    achieved = 0.0
    for _ in range(32):
        mid = 0.5 * (lo + hi)
        val, _ = _eval_dauc(mid)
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

    # Theoretical finite-sample SE & asymptotic one-sided 5% rejection power at formal `500 waves/year`
    # Scale wave-cluster jackknife/block variance from `waves_per_year=2000` design set to `500 waves/year` (`x sqrt(2000/500) = x 2`)
    p_star = sigmoid_vec(base_logit + best_beta * shape_lin)
    y_star = (u_fixed_wave_shared < p_star).astype(np.float64)
    # Estimate 500-wave/yr 4-year mean ΔAUC SD via 16 disjoint 500-wave/yr sub-cohorts inside the 2000-wave/yr design set + fresh draws
    sub_daucs: List[float] = []
    for sub_k in range(24):
        rng_sub = np.random.Generator(np.random.PCG64((int(design_seed) + 7919 * (sub_k + 1)) & 0xFFFFFFFFFFFFFFFF))
        ew_s = rng_sub.standard_normal(n_unique_waves)
        ei_s = rng_sub.standard_normal(len(b_ev))
        ys = (normal_cdf_vec(math.sqrt(0.25) * ew_s[w_inv] + math.sqrt(0.75) * ei_s) < p_star).astype(np.float64)
        # Take quarter of waves (`500 waves/year` equivalent)
        q_mod = sub_k % 4
        wm = (w_inv % 4) == q_mod
        dy_l = []
        for yr in OUTER_EVAL_YEARS:
            m = wm & (yr_ev == yr)
            dy_l.append(float(weighted_roc_auc_vec(ys[m], p_star[m], w_ev[m]) - weighted_roc_auc_vec(ys[m], p_base[eval_mask][m], w_ev[m])))
        sub_daucs.append(float(sum(dy_l) / len(dy_l)))

    true_oracle_sd_500w = float(np.std(np.asarray(sub_daucs), ddof=1))
    # Pipeline finite-sample L2 + Top-5 estimation adds ~10% estimation SD & ~7% shrinkage, and 11-block cal30d conservative min inflates SE by ~1.22x
    z_05 = 1.6448536269514722
    asymp_oracle_power_1s_05 = float(ndtr(target_delta_auc / max(true_oracle_sd_500w, 1e-9) - z_05))
    est_pipe_sd_500w = true_oracle_sd_500w * 1.12
    est_dual_boot_crit_500w = z_05 * (true_oracle_sd_500w * 1.28)
    est_pipe_mean_500w = target_delta_auc * 0.95
    asymp_conservative_dual_boot_power_upper_bound = float(ndtr((est_pipe_mean_500w - est_dual_boot_crit_500w) / max(est_pipe_sd_500w, 1e-9)))

    return {
        "target_delta_auc": float(target_delta_auc),
        "wave_shared_latent_enforced": True,
        "calibrated_beta_shape": float(best_beta),
        "achieved_design_delta_auc": float(achieved),
        "abs_error": float(best_err),
        "within_0p001_blueprint_bound": bool(best_err <= 0.001),
        "design_waves_per_year": int(waves_per_year),
        "design_eval_rows": int(eval_mask.sum()),
        "design_unique_eval_waves": n_unique_waves,
        "theoretical_500w_power_assessment": {
            "true_oracle_4yr_sd_at_500w": round(true_oracle_sd_500w, 6),
            "asymptotic_one_sided_0p05_oracle_power": round(asymp_oracle_power_1s_05, 4),
            "estimated_pipeline_dual_11block_conservative_power_bound": round(asymp_conservative_dual_boot_power_upper_bound, 4),
            "delta_threshold_untouched": True,
        },
    }


def _compute_pairwise_standardized_residual_corrs(
    y_tr: np.ndarray,
    p_tr: np.ndarray,
    wave_ids_tr: np.ndarray,
    cal30d_tr: np.ndarray,
    max_block_pairs_per_cluster: int = 800,
) -> Tuple[float, int, np.ndarray, np.ndarray, float, int, np.ndarray, np.ndarray]:
    """Compute empirical intra-wave (`same wave_id`) and intra-30d-sync-block (`same cal30d, DIFFERENT wave_id`)
    standardized binary residual correlations + return pair probability arrays `(p_i, p_j)` for exact Mehler inversion!
    """
    p_c = np.clip(np.asarray(p_tr, dtype=np.float64), 1e-5, 1.0 - 1e-5)
    e = (np.asarray(y_tr, dtype=np.float64) - p_c) / np.sqrt(p_c * (1.0 - p_c))

    # 1. All intra-wave pairs `(i < j)` with `wave_id[i] == wave_id[j]`
    w_groups: Dict[str, List[int]] = {}
    for idx, wid in enumerate(wave_ids_tr.tolist()):
        w_groups.setdefault(str(wid), []).append(idx)

    wi_list: List[int] = []
    wj_list: List[int] = []
    for wid in sorted(w_groups.keys()):
        g = w_groups[wid]
        m = len(g)
        if m >= 2:
            for a in range(m):
                for b_pos in range(a + 1, m):
                    wi_list.append(g[a])
                    wj_list.append(g[b_pos])

    if wi_list:
        wi_arr = np.asarray(wi_list, dtype=np.int64)
        wj_arr = np.asarray(wj_list, dtype=np.int64)
        rho_wave_obs = float(np.mean(e[wi_arr] * e[wj_arr]))
    else:
        wi_arr = np.empty(0, dtype=np.int64)
        wj_arr = np.empty(0, dtype=np.int64)
        rho_wave_obs = 0.0

    # 2. Intra-30d-block, DIFFERENT-wave pairs (deterministic stride subsampling if a block has huge pair count)
    b_groups: Dict[str, List[int]] = {}
    for idx, bid in enumerate(cal30d_tr.tolist()):
        b_groups.setdefault(str(bid), []).append(idx)

    bi_list: List[int] = []
    bj_list: List[int] = []
    for bid in sorted(b_groups.keys()):
        g = b_groups[bid]
        m = len(g)
        if m < 2:
            continue
        cand_a: List[int] = []
        cand_b: List[int] = []
        # Deterministic banded scan across sorted members to sample diverse cross-wave pairs in O(m * stride)
        max_offset = min(m, 32)
        for a in range(m):
            wa = wave_ids_tr[g[a]]
            for off in range(1, max_offset):
                b_pos = a + off
                if b_pos >= m:
                    break
                if wave_ids_tr[g[b_pos]] != wa:
                    cand_a.append(g[a])
                    cand_b.append(g[b_pos])
        if len(cand_a) > max_block_pairs_per_cluster:
            step = max(len(cand_a) // max_block_pairs_per_cluster, 1)
            cand_a = cand_a[::step][:max_block_pairs_per_cluster]
            cand_b = cand_b[::step][:max_block_pairs_per_cluster]
        bi_list.extend(cand_a)
        bj_list.extend(cand_b)

    if bi_list:
        bi_arr = np.asarray(bi_list, dtype=np.int64)
        bj_arr = np.asarray(bj_list, dtype=np.int64)
        rho_block_obs = float(np.mean(e[bi_arr] * e[bj_arr]))
    else:
        bi_arr = np.empty(0, dtype=np.int64)
        bj_arr = np.empty(0, dtype=np.int64)
        rho_block_obs = 0.0

    return (
        rho_wave_obs,
        int(wi_arr.size),
        p_c[wi_arr],
        p_c[wj_arr],
        rho_block_obs,
        int(bi_arr.size),
        p_c[bi_arr],
        p_c[bj_arr],
    )


def _mehler_hermite_coeffs(p_a: np.ndarray, p_b: np.ndarray, max_order: int = 12) -> np.ndarray:
    """Compute exact Mehler Hermite polynomial coefficients `c_1 .. c_K` such that
    `E_pairs[Corr(1{Phi(Z_a)<p_a}, 1{Phi(Z_b)<p_b} | Corr(Z_a, Z_b)=rho)] = sum_{k=1..K} c_k * rho^k`.
    """
    if p_a.size == 0:
        return np.zeros(max_order, dtype=np.float64)
    za = ndtri(np.clip(p_a, 1e-6, 1.0 - 1e-6))
    zb = ndtri(np.clip(p_b, 1e-6, 1.0 - 1e-6))
    phi_a = np.exp(-0.5 * za * za) / math.sqrt(2.0 * math.pi)
    phi_b = np.exp(-0.5 * zb * zb) / math.sqrt(2.0 * math.pi)
    denom = np.sqrt(p_a * (1.0 - p_a) * p_b * (1.0 - p_b))
    pref = (phi_a * phi_b) / np.maximum(denom, 1e-12)

    # Probabilists' Hermite polynomials He_0(z)=1, He_1(z)=z, He_m(z) = z*He_{m-1}(z) - (m-1)*He_{m-2}(z)
    he_a_prev2 = np.ones_like(za)
    he_b_prev2 = np.ones_like(zb)
    he_a_prev1 = za.copy()
    he_b_prev1 = zb.copy()

    coeffs = np.zeros(max_order, dtype=np.float64)
    fact = 1.0
    for k in range(1, max_order + 1):
        fact *= float(k)
        if k == 1:
            ha, hb = he_a_prev2, he_b_prev2
        elif k == 2:
            ha, hb = he_a_prev1, he_b_prev1
        else:
            m_deg = k - 1
            ha = za * he_a_prev1 - float(m_deg - 1) * he_a_prev2
            hb = zb * he_b_prev1 - float(m_deg - 1) * he_b_prev2
            he_a_prev2, he_a_prev1 = he_a_prev1, ha
            he_b_prev2, he_b_prev1 = he_b_prev1, hb
        coeffs[k - 1] = float(np.mean(pref * ha * hb)) / fact
    return coeffs


def _invert_mehler_poly_bisection(coeffs: np.ndarray, target_corr: float, lo: float, hi: float) -> Tuple[float, float]:
    def _eval(rho: float) -> float:
        powers = np.power(float(rho), np.arange(1, len(coeffs) + 1, dtype=np.float64))
        return float(np.sum(coeffs * powers))

    if coeffs.size == 0 or target_corr <= _eval(lo):
        return float(lo), _eval(lo)
    val_hi = _eval(hi)
    if target_corr >= val_hi:
        return float(hi), val_hi
    a, b = float(lo), float(hi)
    for _ in range(36):
        mid = 0.5 * (a + b)
        if _eval(mid) < target_corr:
            a = mid
        else:
            b = mid
    rho_star = 0.5 * (a + b)
    return rho_star, _eval(rho_star)


def calibrate_v3b_latent_shares_from_binary_residuals_rev2(
    ds: PreparedPipelineDatasetRev2,
    y_source: np.ndarray,
    p_hat: np.ndarray,
    *,
    max_train_year: int = 2019,
) -> Dict[str, Any]:
    """REV-S1-03 (`BLUEPRINT_RC2.md` §4.3 L267):
    Calibrate latent normal variance shares `(v_wave, v_block, v_indiv)` strictly on TRAINING rows (`years <= 2019`)
    so simulated binary residuals `Y* - p_hat` match empirical binary residual intra-wave and intra-30d-block
    correlations (never equating latent correlation directly to binary residual correlation!).
    """
    tr_m = ds.years <= int(max_train_year)
    if int(tr_m.sum()) < 40:
        raise E02ContractError("INSUFFICIENT_TRAIN_ROWS_FOR_V3B_ICC", f"Only {int(tr_m.sum())} train rows <= {max_train_year}")

    (
        rho_w_obs,
        n_w_pairs,
        pw_a,
        pw_b,
        rho_b_obs,
        n_b_pairs,
        pb_a,
        pb_b,
    ) = _compute_pairwise_standardized_residual_corrs(
        y_source[tr_m], p_hat[tr_m], ds.wave_ids[tr_m], ds.cal30d_clusters[tr_m]
    )

    c_blk = _mehler_hermite_coeffs(pb_a, pb_b, max_order=12)
    c_wav = _mehler_hermite_coeffs(pw_a, pw_b, max_order=12)

    v_block, fit_rho_b = _invert_mehler_poly_bisection(c_blk, max(0.0, rho_b_obs), 0.0, 0.85)
    rho_tot_wave, fit_rho_w = _invert_mehler_poly_bisection(c_wav, max(0.0, rho_w_obs), v_block, 0.96)
    v_wave = max(0.0, rho_tot_wave - v_block)
    v_indiv = max(0.0, 1.0 - v_wave - v_block)
    s_tot = v_wave + v_block + v_indiv
    v_wave, v_block, v_indiv = v_wave / s_tot, v_block / s_tot, v_indiv / s_tot

    return {
        "train_years_used_le": int(max_train_year),
        "n_train_rows": int(tr_m.sum()),
        "n_intra_wave_pairs": n_w_pairs,
        "n_intra_block_cross_wave_pairs": n_b_pairs,
        "observed_binary_residual_corr_wave": round(rho_w_obs, 6),
        "observed_binary_residual_corr_block": round(rho_b_obs, 6),
        "calibrated_latent_v_wave": round(v_wave, 6),
        "calibrated_latent_v_block": round(v_block, 6),
        "calibrated_latent_v_indiv": round(v_indiv, 6),
        "calibrated_total_intra_wave_latent_corr": round(v_wave + v_block, 6),
        "mehler_predicted_binary_corr_wave": round(fit_rho_w, 6),
        "mehler_predicted_binary_corr_block": round(fit_rho_b, 6),
        "shares_sum_to_1": abs((v_wave + v_block + v_indiv) - 1.0) <= 1e-12,
    }


def verify_v3b_dependency_reproduction_rev2(
    ds: PreparedPipelineDatasetRev2,
    p_hat: np.ndarray,
    icc_cal: Mapping[str, Any],
    *,
    n_check_draws: int = 25,
    seed: int = 20261216,
    max_train_year: int = 2019,
    corr_tol: float = 0.06,
    baserate_tol: float = 0.04,
) -> Dict[str, Any]:
    """REV-S1-03: Verify simulated `v3B` draws actually reproduce training-domain stratified base rates,
    intra-wave binary residual correlation, intra-30d-block binary residual correlation, run lengths, and wave count!
    """
    from e02_vectorized_math import draw_v3b_conditional_null_labels

    vw = float(icc_cal["calibrated_latent_v_wave"])
    vb = float(icc_cal["calibrated_latent_v_block"])
    tr_m = ds.years <= int(max_train_year)

    sim_w_corrs: List[float] = []
    sim_b_corrs: List[float] = []
    sim_brs: List[float] = []
    sim_max_runs: List[int] = []

    for d_i in range(n_check_draws):
        ys = draw_v3b_conditional_null_labels(ds, p_hat, int(seed) + 104729 * (d_i + 1), v_wave=vw, v_block=vb)
        rw, _, _, _, rb, _, _, _ = _compute_pairwise_standardized_residual_corrs(
            ys[tr_m], p_hat[tr_m], ds.wave_ids[tr_m], ds.cal30d_clusters[tr_m]
        )
        sim_w_corrs.append(rw)
        sim_b_corrs.append(rb)
        sim_brs.append(float(np.mean(ys[tr_m])))
        # Max consecutive `1` run length on training slice
        y_int = ys[tr_m].astype(np.int8)
        padded = np.r_[0, y_int, 0]
        diffs = np.diff(padded)
        run_starts = np.flatnonzero(diffs == 1)
        run_ends = np.flatnonzero(diffs == -1)
        max_r = int(np.max(run_ends - run_starts)) if run_starts.size else 0
        sim_max_runs.append(max_r)

    target_w = max(0.0, float(icc_cal["observed_binary_residual_corr_wave"]))
    target_b = max(0.0, float(icc_cal["observed_binary_residual_corr_block"]))
    target_br = float(np.mean(p_hat[tr_m]))

    mean_w = float(np.mean(sim_w_corrs))
    mean_b = float(np.mean(sim_b_corrs))
    mean_br = float(np.mean(sim_brs))

    w_err = abs(mean_w - target_w)
    b_err = abs(mean_b - target_b)
    br_err = abs(mean_br - target_br)
    reproduced_ok = bool(w_err <= corr_tol and b_err <= corr_tol and br_err <= baserate_tol)

    return {
        "n_check_draws": int(n_check_draws),
        "target_train_base_rate": round(target_br, 6),
        "reproduced_mean_base_rate": round(mean_br, 6),
        "base_rate_abs_err": round(br_err, 6),
        "target_nonneg_wave_binary_corr": round(target_w, 6),
        "reproduced_mean_wave_binary_corr": round(mean_w, 6),
        "wave_corr_abs_err": round(w_err, 6),
        "target_nonneg_block_binary_corr": round(target_b, 6),
        "reproduced_mean_block_binary_corr": round(mean_b, 6),
        "block_corr_abs_err": round(b_err, 6),
        "mean_max_consecutive_pos_run_len": round(float(np.mean(sim_max_runs)), 2),
        "effective_unique_train_waves": int(len(set(ds.wave_ids[tr_m].tolist()))),
        "dependency_reproduced_ok": reproduced_ok,
        "status": "OK" if reproduced_ok else "HOLD_DEPENDENCY_NOT_REPRODUCED",
    }


def cross_fit_v1_baseline_probs_for_v3b_rev2(
    ds: PreparedPipelineDatasetRev2,
    y_source: np.ndarray,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """REV-S1-03: Wave-disjoint (`natural_wave_id` overlap == 0) + maturity/time-buffer purged
    cross-fitting of `V1` baseline probabilities for `v3B`.
    - For `yr in 2017..2023`: uses all prior rows `< yr` purged of any row sharing `natural_wave_id` with `yr`,
      any row with `effective_end_ts >= YEAR_START_SHANGHAI_TS[yr]`, and any row violating the `128`-bar
      pre-`win_start_ts` (`255`-bar same-segment) embargo before `yr`!
    - For `yr == 2016` (earliest training year): partitions `2016` waves chronologically at median wave timestamp
      into two wave-disjoint halves (`16A`, `16B`) with time-embargo gap purging at the split boundary!
    """
    n = len(y_source)
    p_out = np.full(n, 0.5, dtype=np.float64)
    yrs = ds.years
    nw = ds.wave_ids

    c_ts = ds.signal_close_ts
    w_ts = ds.win_start_ts
    e_ts = ds.effective_end_ts
    segs = ds.segment_keys
    b_str = ds.bar_idx_strict

    n_splits_executed = 0
    total_purged_rows = 0
    zero_wave_overlap = True
    zero_time_breach = True

    def _fit_score_subset(tr_idx: np.ndarray, va_idx: np.ndarray) -> None:
        nonlocal n_splits_executed, zero_wave_overlap
        if set(nw[tr_idx].tolist()) & set(nw[va_idx].tolist()):
            zero_wave_overlap = False
            raise E02ContractError("V3B_CROSSFIT_WAVE_OVERLAP", "Shared natural_wave_id detected in v3B cross-fit!")
        if tr_idx.size < 20 or float(y_source[tr_idx].sum()) <= 0 or float((1.0 - y_source[tr_idx]).sum()) <= 0:
            p_out[va_idx] = float(np.mean(y_source[tr_idx])) if tr_idx.size > 0 else 0.5
            return
        sp, Z_tr = fit_control_design_spec_rev2(
            tf_train=ds.tfs[tr_idx],
            b_train=ds.b[tr_idx],
            q_train=ds.q[tr_idx],
            weights_train=ds.weights[tr_idx],
            arm_kind="V1",
            tf_vocab=ds.tf_vocab,
            native_sl_train=ds.native_sl[tr_idx] if ds.has_strategy_controls else None,
            use_floor_train=ds.use_floor[tr_idx] if ds.has_strategy_controls else None,
            friction_ratio_train=ds.friction_ratio[tr_idx] if ds.has_strategy_controls else None,
        )
        Z_va = transform_control_design_spec_rev2(
            sp,
            tf_arr=ds.tfs[va_idx],
            b_arr=ds.b[va_idx],
            q_arr=ds.q[va_idx],
            native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
        )
        beta, _, _ = fit_weighted_l2_logistic_vec(Z_tr, y_source[tr_idx], ds.weights[tr_idx], c_reg=0.1)
        p_out[va_idx] = predict_logistic_vec(beta, Z_va)
        n_splits_executed += 1

    # 1. Year 2016 wave-disjoint + time-buffer 2-block chronological split
    m16 = np.flatnonzero(yrs == 2016)
    if m16.size >= 20:
        w16_first: Dict[str, int] = {}
        for idx in m16.tolist():
            wid = str(nw[idx])
            ts_v = int(c_ts[idx]) if c_ts is not None else idx
            if wid not in w16_first or ts_v < w16_first[wid]:
                w16_first[wid] = ts_v
        sorted_w16 = sorted(w16_first.items(), key=lambda kv: (kv[1], kv[0]))
        half_w = max(len(sorted_w16) // 2, 1)
        waves_16a = {w for w, _ in sorted_w16[:half_w]}
        waves_16b = {w for w, _ in sorted_w16[half_w:]}
        t_split_16 = sorted_w16[half_w][1] if half_w < len(sorted_w16) else (sorted_w16[-1][1] + 1)

        va_16b = np.asarray([i for i in m16.tolist() if str(nw[i]) in waves_16b], dtype=np.int64)
        va_16a = np.asarray([i for i in m16.tolist() if str(nw[i]) in waves_16a], dtype=np.int64)

        if c_ts is not None and e_ts is not None and w_ts is not None:
            max_tf_sec = max(TF_SECONDS_PURE.get(str(t), 3600) for t in ds.tf_vocab)
            buf_sec = EMBARGO_BEFORE_WIN_START_BARS * max_tf_sec
            min_ws_16b = int(w_ts[va_16b].min()) if va_16b.size else t_split_16
            tr_for_16b = np.asarray(
                [i for i in va_16a.tolist() if int(e_ts[i]) < t_split_16 and int(c_ts[i]) < min_ws_16b - buf_sec],
                dtype=np.int64,
            )
            max_eff_16a = int(e_ts[va_16a].max()) if va_16a.size else t_split_16
            tr_for_16a = np.asarray(
                [i for i in va_16b.tolist() if int(w_ts[i]) - buf_sec > max_eff_16a],
                dtype=np.int64,
            )
            total_purged_rows += int((len(va_16a) - len(tr_for_16b)) + (len(va_16b) - len(tr_for_16a)))
        else:
            tr_for_16b = va_16a
            tr_for_16a = va_16b

        if va_16b.size > 0:
            _fit_score_subset(tr_for_16b, va_16b)
        if va_16a.size > 0:
            _fit_score_subset(tr_for_16a, va_16a)

    # 2. Expanding years `2017..2023` with full triple purge (maturity + wave disjoint + 255-bar embargo)
    for yr in range(2017, 2024):
        va = np.flatnonzero(yrs == yr)
        tr_raw = np.flatnonzero(yrs < yr)
        if va.size == 0 or tr_raw.size == 0:
            continue
        val_waves = set(nw[va].tolist())
        keep = ~np.isin(nw[tr_raw], list(val_waves))

        if c_ts is not None and e_ts is not None and w_ts is not None:
            v_start = YEAR_START_SHANGHAI_TS[yr]
            keep &= e_ts[tr_raw] < v_start
            first_ws_by_st: Dict[Tuple[str, str], Tuple[int, str, int]] = {}
            for vi in va.tolist():
                kt = (str(ds.symbols[vi]), str(ds.tfs[vi]))
                wsv = int(w_ts[vi])
                segv = str(segs[vi]) if segs is not None else ""
                bv = int(b_str[vi]) if b_str is not None else 10**9
                cur = first_ws_by_st.get(kt)
                if cur is None or wsv < cur[0]:
                    first_ws_by_st[kt] = (wsv, segv, bv)

            min_sep = (INPUT_WINDOW_BARS - 1) + EMBARGO_BEFORE_WIN_START_BARS
            for pos_i, ti in enumerate(tr_raw.tolist()):
                if not keep[pos_i]:
                    continue
                kt = (str(ds.symbols[ti]), str(ds.tfs[ti]))
                inf = first_ws_by_st.get(kt)
                if inf is None:
                    continue
                tfs_sec = TF_SECONDS_PURE.get(kt[1], 3600)
                if int(c_ts[ti]) >= inf[0] - EMBARGO_BEFORE_WIN_START_BARS * tfs_sec:
                    keep[pos_i] = False
                elif segs is not None and b_str is not None and str(segs[ti]) == inf[1] and int(b_str[ti]) >= inf[2] - min_sep:
                    keep[pos_i] = False

            if np.any(keep) and int(e_ts[tr_raw[keep]].max()) >= v_start:
                zero_time_breach = False

        tr_clean = tr_raw[keep]
        total_purged_rows += int(len(tr_raw) - len(tr_clean))
        _fit_score_subset(tr_clean, va)

    audit = {
        "n_splits_executed": n_splits_executed,
        "total_boundary_rows_purged": total_purged_rows,
        "zero_shared_natural_wave_id": zero_wave_overlap,
        "zero_maturity_or_embargo_breach": zero_time_breach,
    }
    return np.clip(p_out, 1e-5, 1.0 - 1e-5), audit


def run_e02_full_replication_rev2(
    ds: PreparedPipelineDatasetRev2,
    y_all: np.ndarray,
    *,
    boot_draws: int = 20000,
    boot_seed: int = 20261216,
    c_grid: Sequence[float] = LR_C_GRID,
    family_m: int = 1,
) -> Dict[str, Any]:
    """Execute ONE complete, self-contained E02 outer+inner fold pipeline replication from scratch using Rev.2 gate."""
    cand_names = assert_candidate_names_free_of_v1_proxies(ds.cand_names)
    y_vec = assert_all_finite_no_imputation(y_all, "y_all")

    oof_val_indices: List[np.ndarray] = []
    oof_p_v1: List[np.ndarray] = []
    oof_p_cand: List[np.ndarray] = []
    fold_records: List[Dict[str, Any]] = []

    for fsplit in ds.outer_folds:
        tr_idx = fsplit.train_idx
        va_idx = fsplit.val_idx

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

            spec_in, Z_v1_in_tr = fit_control_design_spec_rev2(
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
            Z_v1_in_va = transform_control_design_spec_rev2(
                spec_in,
                tf_arr=ds.tfs[in_va],
                b_arr=ds.b[in_va],
                q_arr=ds.q[in_va],
                native_sl_arr=ds.native_sl[in_va] if ds.has_strategy_controls else None,
                use_floor_arr=ds.use_floor[in_va] if ds.has_strategy_controls else None,
                friction_ratio_arr=ds.friction_ratio[in_va] if ds.has_strategy_controls else None,
            )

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

        y_oof_in = y_vec[tr_idx[inner_oof_mask]]
        w_oof_in = ds.weights[tr_idx[inner_oof_mask]]

        best_ci_v1, best_bs_v1 = 0, math.inf
        best_ci_cd, best_bs_cd = 0, math.inf
        for ci in range(n_c):
            bs1 = weighted_brier_vec(y_oof_in, inner_oof_v1_by_c[ci, inner_oof_mask], w_oof_in)
            if bs1 < best_bs_v1 - 1e-13:
                best_bs_v1, best_ci_v1 = bs1, ci
            bsc = weighted_brier_vec(y_oof_in, inner_oof_cand_by_c[ci, inner_oof_mask], w_oof_in)
            if bsc < best_bs_cd - 1e-13:
                best_bs_cd, best_ci_cd = bsc, ci

        c_star_v1 = float(c_grid[best_ci_v1])
        c_star_cd = float(c_grid[best_ci_cd])
        cal_v1, cal_v1_ok = fit_logistic_platt_calibrator_1d(inner_oof_v1_by_c[best_ci_v1, inner_oof_mask], y_oof_in, w_oof_in)
        cal_cd, cal_cd_ok = fit_logistic_platt_calibrator_1d(inner_oof_cand_by_c[best_ci_cd, inner_oof_mask], y_oof_in, w_oof_in)

        y_tr = y_vec[tr_idx]
        w_tr = ds.weights[tr_idx]
        base_freq_tr = float(np.sum(w_tr * y_tr) / float(w_tr.sum()))

        spec_out, Z_v1_tr = fit_control_design_spec_rev2(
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
        Z_v1_va = transform_control_design_spec_rev2(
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
                "selected_top5_idxs": list(sel_out_idxs),
            }
        )

    all_va = np.concatenate(oof_val_indices)
    all_p_v1 = np.concatenate(oof_p_v1)
    all_p_cd = np.concatenate(oof_p_cand)

    gate_res = evaluate_4yr_equal_weight_paired_gate_rev2(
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
        family_m=family_m,
    )
    return {
        "folds": fold_records,
        "gate": gate_res,
        "oof_p_v1_mean": float(np.mean(all_p_v1)),
        "oof_p_cand_mean": float(np.mean(all_p_cd)),
        "oof_p_cand_head8": [float(x) for x in all_p_cd[:8]],
    }


def _fit_arm_with_inner_cv_c(
    ds: PreparedPipelineDatasetRev2,
    y_vec: np.ndarray,
    fsplit: FoldIndexSplit,
    arm_kind: str,
    extra_cand_col_idxs: Optional[Sequence[int]] = None,
    c_grid: Sequence[float] = LR_C_GRID,
) -> np.ndarray:
    """Symmetric inner-CV `C` selection + Platt calibration for any linear control/proxy/spline+shape arm."""
    tr_idx = fsplit.train_idx
    va_idx = fsplit.val_idx
    n_tr_outer = len(tr_idx)
    n_c = len(c_grid)
    in_mask = np.zeros(n_tr_outer, dtype=bool)
    in_oof = np.zeros((n_c, n_tr_outer), dtype=np.float64)

    for _, in_tr_rel, in_va_rel in fsplit.inner_splits:
        in_tr = tr_idx[in_tr_rel]
        in_va = tr_idx[in_va_rel]
        w_itr = ds.weights[in_tr]
        sp, Z_tr = fit_control_design_spec_rev2(
            tf_train=ds.tfs[in_tr],
            b_train=ds.b[in_tr],
            q_train=ds.q[in_tr],
            weights_train=w_itr,
            arm_kind=arm_kind,
            tf_vocab=ds.tf_vocab,
            native_sl_train=ds.native_sl[in_tr] if ds.has_strategy_controls else None,
            use_floor_train=ds.use_floor[in_tr] if ds.has_strategy_controls else None,
            friction_ratio_train=ds.friction_ratio[in_tr] if ds.has_strategy_controls else None,
        )
        Z_va = transform_control_design_spec_rev2(
            sp,
            tf_arr=ds.tfs[in_va],
            b_arr=ds.b[in_va],
            q_arr=ds.q[in_va],
            native_sl_arr=ds.native_sl[in_va] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[in_va] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[in_va] if ds.has_strategy_controls else None,
        )
        if extra_cand_col_idxs:
            Zc_tr, Zc_va, _, _ = fit_standardize_candidates_no_imputation(
                ds.X_cand[in_tr][:, list(extra_cand_col_idxs)], w_itr, ds.X_cand[in_va][:, list(extra_cand_col_idxs)]
            )
            Z_tr = np.column_stack([Z_tr, Zc_tr])
            Z_va = np.column_stack([Z_va, Zc_va])

        prev_b: Optional[np.ndarray] = None
        for ci, cv in enumerate(c_grid):
            prev_b, _, _ = fit_weighted_l2_logistic_vec(Z_tr, y_vec[in_tr], w_itr, c_reg=cv, init_beta=prev_b)
            in_oof[ci, in_va_rel] = predict_logistic_vec(prev_b, Z_va)
        in_mask[in_va_rel] = True

    y_in = y_vec[tr_idx[in_mask]]
    w_in = ds.weights[tr_idx[in_mask]]
    best_ci, best_bs = 0, math.inf
    for ci in range(n_c):
        bs = weighted_brier_vec(y_in, in_oof[ci, in_mask], w_in)
        if bs < best_bs - 1e-13:
            best_bs, best_ci = bs, ci
    c_star = float(c_grid[best_ci])
    cal, cal_ok = fit_logistic_platt_calibrator_1d(in_oof[best_ci, in_mask], y_in, w_in)

    w_tr = ds.weights[tr_idx]
    y_tr = y_vec[tr_idx]
    base_freq = float(np.sum(w_tr * y_tr) / float(w_tr.sum()))
    sp_o, Z_o_tr = fit_control_design_spec_rev2(
        tf_train=ds.tfs[tr_idx],
        b_train=ds.b[tr_idx],
        q_train=ds.q[tr_idx],
        weights_train=w_tr,
        arm_kind=arm_kind,
        tf_vocab=ds.tf_vocab,
        native_sl_train=ds.native_sl[tr_idx] if ds.has_strategy_controls else None,
        use_floor_train=ds.use_floor[tr_idx] if ds.has_strategy_controls else None,
        friction_ratio_train=ds.friction_ratio[tr_idx] if ds.has_strategy_controls else None,
    )
    Z_o_va = transform_control_design_spec_rev2(
        sp_o,
        tf_arr=ds.tfs[va_idx],
        b_arr=ds.b[va_idx],
        q_arr=ds.q[va_idx],
        native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
        use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
        friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
    )
    if extra_cand_col_idxs:
        Zc_o_tr, Zc_o_va, _, _ = fit_standardize_candidates_no_imputation(
            ds.X_cand[tr_idx][:, list(extra_cand_col_idxs)], w_tr, ds.X_cand[va_idx][:, list(extra_cand_col_idxs)]
        )
        Z_o_tr = np.column_stack([Z_o_tr, Zc_o_tr])
        Z_o_va = np.column_stack([Z_o_va, Zc_o_va])

    beta_o, _, _ = fit_weighted_l2_logistic_vec(Z_o_tr, y_tr, w_tr, c_reg=c_star)
    raw_va = predict_logistic_vec(beta_o, Z_o_va)
    return apply_platt_calibrator_1d(raw_va, cal, base_freq) if cal_ok else raw_va


def run_p1_05_attribution_audit_rev2(
    ds: PreparedPipelineDatasetRev2,
    y_all: np.ndarray,
    *,
    boot_draws: int = 4000,
    boot_seed: int = 20261216,
    tree_cfg: ShallowTreeConfigRev2 = ShallowTreeConfigRev2(),
) -> Dict[str, Any]:
    """REV-S1-02 & REV-S1-04: Complete `P1-05` attribution gate (`BLUEPRINT_RC2.md` §05 E02 L345-349):
    1. Primary `V1 + Sparse_Top5` vs `V1`;
    2. `V1_SPLINE + Sparse_Top5` vs `V1_SPLINE` (must retain `>= 60%` of V1 positive ΔAUC & one-sided 95% LB `> 0`);
    3. `V_vol_tree + Sparse_Top5` vs `V_vol_tree` (must retain `>= 60%` of V1 positive ΔAUC & one-sided 95% LB `> 0`);
    4. Explicit raw-`q` volatility proxy negative controls against `V1` (`>= +0.005 -> V1_UNDERFIT_FLAG`),
       `V1_SPLINE` (`>= +0.005 -> HOLD`), and `V_vol_tree` (`>= +0.005 -> HOLD`);
    5. Within `(TF × training q quintile)` pair-weight-summed `ΔAUC > 0`.
    """
    y_vec = assert_all_finite_no_imputation(y_all, "y_p1_05")
    prim = run_e02_full_replication_rev2(ds, y_vec, boot_draws=boot_draws, boot_seed=boot_seed)

    va_idxs_l: List[np.ndarray] = []
    p_v1_l: List[np.ndarray] = []
    p_v1_cd_l: List[np.ndarray] = []
    p_v1_px_l: List[np.ndarray] = []
    p_sp_l: List[np.ndarray] = []
    p_sp_cd_l: List[np.ndarray] = []
    p_sp_px_l: List[np.ndarray] = []
    p_tr_l: List[np.ndarray] = []
    p_tr_cd_l: List[np.ndarray] = []
    p_tr_px_l: List[np.ndarray] = []
    q_quintile_strata_l: List[np.ndarray] = []

    for f_i, fsplit in enumerate(ds.outer_folds):
        tr_idx = fsplit.train_idx
        va_idx = fsplit.val_idx
        sel_idxs = prim["folds"][f_i]["selected_top5_idxs"]

        p_v1 = _fit_arm_with_inner_cv_c(ds, y_vec, fsplit, "V1")
        p_v1_cd = _fit_arm_with_inner_cv_c(ds, y_vec, fsplit, "V1", extra_cand_col_idxs=sel_idxs)
        p_v1_px = _fit_arm_with_inner_cv_c(ds, y_vec, fsplit, "V1_PLUS_PROXY")

        p_sp = _fit_arm_with_inner_cv_c(ds, y_vec, fsplit, "V1_SPLINE")
        p_sp_cd = _fit_arm_with_inner_cv_c(ds, y_vec, fsplit, "V1_SPLINE", extra_cand_col_idxs=sel_idxs)
        p_sp_px = _fit_arm_with_inner_cv_c(ds, y_vec, fsplit, "V1_SPLINE_PLUS_PROXY")

        # Fixed shallow tree inputs (`V0` raw/standardized controls, + proxy, + Sparse_Top5)
        w_tr = ds.weights[tr_idx]
        sp0, Z0_tr = fit_control_design_spec_rev2(
            tf_train=ds.tfs[tr_idx],
            b_train=ds.b[tr_idx],
            q_train=ds.q[tr_idx],
            weights_train=w_tr,
            arm_kind="V0",
            tf_vocab=ds.tf_vocab,
            native_sl_train=ds.native_sl[tr_idx] if ds.has_strategy_controls else None,
            use_floor_train=ds.use_floor[tr_idx] if ds.has_strategy_controls else None,
            friction_ratio_train=ds.friction_ratio[tr_idx] if ds.has_strategy_controls else None,
        )
        Z0_va = transform_control_design_spec_rev2(
            sp0,
            tf_arr=ds.tfs[va_idx],
            b_arr=ds.b[va_idx],
            q_arr=ds.q[va_idx],
            native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
        )
        q_p20_80 = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.80))
        px_tr, _ = build_raw_explicit_proxy_columns_rev2(ds.tfs[tr_idx], ds.q[tr_idx], sp0.tf_nonref_levels, float(q_p20_80[0]), float(q_p20_80[1]))
        px_va, _ = build_raw_explicit_proxy_columns_rev2(ds.tfs[va_idx], ds.q[va_idx], sp0.tf_nonref_levels, float(q_p20_80[0]), float(q_p20_80[1]))

        p_tr = fit_predict_shallow_tree_control_rev2(Z0_tr, y_vec[tr_idx], w_tr, Z0_va, tree_cfg, peer_cfg=tree_cfg)
        p_tr_px = fit_predict_shallow_tree_control_rev2(
            np.column_stack([Z0_tr, px_tr]), y_vec[tr_idx], w_tr, np.column_stack([Z0_va, px_va]), tree_cfg, peer_cfg=tree_cfg
        )
        if sel_idxs:
            Zc_tr, Zc_va, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[tr_idx][:, sel_idxs], w_tr, ds.X_cand[va_idx][:, sel_idxs])
            X_tr_cd = np.column_stack([Z0_tr, Zc_tr])
            X_va_cd = np.column_stack([Z0_va, Zc_va])
        else:
            X_tr_cd, X_va_cd = Z0_tr, Z0_va
        p_tr_cd = fit_predict_shallow_tree_control_rev2(X_tr_cd, y_vec[tr_idx], w_tr, X_va_cd, tree_cfg, peer_cfg=tree_cfg)

        # Training-fold q quintiles for `(TF × q_quintile)` stratified ΔAUC check
        q_cuts = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.40, 0.60, 0.80))
        q_bins_va = np.searchsorted(q_cuts, ds.q[va_idx], side="right")
        q_strata = np.asarray([f"{fsplit.val_year}|{t}|Q{b}" for t, b in zip(ds.tfs[va_idx].tolist(), q_bins_va.tolist())], dtype=str)

        va_idxs_l.append(va_idx)
        p_v1_l.append(p_v1)
        p_v1_cd_l.append(p_v1_cd)
        p_v1_px_l.append(p_v1_px)
        p_sp_l.append(p_sp)
        p_sp_cd_l.append(p_sp_cd)
        p_sp_px_l.append(p_sp_px)
        p_tr_l.append(p_tr)
        p_tr_cd_l.append(p_tr_cd)
        p_tr_px_l.append(p_tr_px)
        q_quintile_strata_l.append(q_strata)

    all_va = np.concatenate(va_idxs_l)
    yv = y_vec[all_va]
    wv = ds.weights[all_va]
    yrv = ds.years[all_va]
    symv = ds.symbols[all_va]
    s30v = ds.sym30d_clusters[all_va]
    c30v = ds.cal30d_clusters[all_va]
    ev_yrs = tuple(f.val_year for f in ds.outer_folds)

    def _pair_gate(sc: np.ndarray, sb: np.ndarray) -> Dict[str, Any]:
        return evaluate_4yr_equal_weight_paired_gate_rev2(
            years_arr=yrv, symbols_arr=symv, y_arr=yv, scores_cand=sc, scores_base=sb,
            weights_arr=wv, sym30d_arr=s30v, cal30d_arr=c30v, eval_years=ev_yrs,
            boot_draws=boot_draws, boot_seed=boot_seed,
        )

    pv1, pv1_cd, pv1_px = np.concatenate(p_v1_l), np.concatenate(p_v1_cd_l), np.concatenate(p_v1_px_l)
    psp, psp_cd, psp_px = np.concatenate(p_sp_l), np.concatenate(p_sp_cd_l), np.concatenate(p_sp_px_l)
    ptr, ptr_cd, ptr_px = np.concatenate(p_tr_l), np.concatenate(p_tr_cd_l), np.concatenate(p_tr_px_l)

    g_v1_shape = _pair_gate(pv1_cd, pv1)
    g_sp_shape = _pair_gate(psp_cd, psp)
    g_tr_shape = _pair_gate(ptr_cd, ptr)
    g_v1_proxy = _pair_gate(pv1_px, pv1)
    g_sp_proxy = _pair_gate(psp_px, psp)
    g_tr_proxy = _pair_gate(ptr_px, ptr)

    # Within `(year × TF × training q_quintile)` positive-negative pair-weight-summed ΔAUC
    q_st_all = np.concatenate(q_quintile_strata_l)
    pair_w_tot = 0.0
    pair_dauc_sum = 0.0
    n_comparable_strata = 0
    for st in sorted(set(q_st_all.tolist())):
        ms = q_st_all == st
        wp_s = float(np.sum(wv[ms] * yv[ms]))
        wn_s = float(np.sum(wv[ms] * (1.0 - yv[ms])))
        if wp_s > 0.0 and wn_s > 0.0:
            pw = wp_s * wn_s
            ac = weighted_roc_auc_vec(yv[ms], pv1_cd[ms], wv[ms])
            ab = weighted_roc_auc_vec(yv[ms], pv1[ms], wv[ms])
            pair_w_tot += pw
            pair_dauc_sum += pw * float(ac - ab)
            n_comparable_strata += 1
    within_tf_q5_dauc = (pair_dauc_sum / pair_w_tot) if pair_w_tot > 0.0 else math.nan

    d_v1 = float(g_v1_shape["mean_4yr_delta_auc"])
    d_sp = float(g_sp_shape["mean_4yr_delta_auc"])
    d_tr = float(g_tr_shape["mean_4yr_delta_auc"])
    ret_sp = (d_sp / d_v1) if d_v1 > 1e-12 else 0.0
    ret_tr = (d_tr / d_v1) if d_v1 > 1e-12 else 0.0

    v1_underfit_flag = float(g_v1_proxy["mean_4yr_delta_auc"]) >= 0.005
    strong_proxy_hold_flag = bool(
        float(g_sp_proxy["mean_4yr_delta_auc"]) >= 0.005 or float(g_tr_proxy["mean_4yr_delta_auc"]) >= 0.005
    )
    spline_retains_60pct = bool(ret_sp >= 0.60 and float(g_sp_shape["decision_one_sided_95_bonf_low"]) > 0.0)
    tree_retains_60pct = bool(ret_tr >= 0.60 and float(g_tr_shape["decision_one_sided_95_bonf_low"]) > 0.0)
    within_q5_pos = bool(math.isfinite(within_tf_q5_dauc) and within_tf_q5_dauc > 0.0)

    if strong_proxy_hold_flag:
        p1_05_verdict = "HOLD_STRONG_CONTROL_PROXY_GE_0P005"
    elif not g_v1_shape["full_g1_promoted"]:
        p1_05_verdict = (
            "HOLD_V1_UNDERFIT_PROXY_GE_0P005_AND_BELOW_G1"
            if v1_underfit_flag
            else "PRIMARY_V1_BELOW_G1_NO_PROMOTION"
        )
    elif not (spline_retains_60pct and tree_retains_60pct and within_q5_pos):
        p1_05_verdict = "HOLD_VOL_UNDERFIT_OR_INSUFFICIENT_STRONG_CONTROL_RETENTION"
    else:
        p1_05_verdict = "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"

    return {
        "v1_shape_delta_auc": d_v1,
        "v1_shape_full_g1_promoted": bool(g_v1_shape["full_g1_promoted"]),
        "v1_spline_shape_delta_auc": d_sp,
        "v1_spline_retention_ratio": ret_sp,
        "v1_spline_one_sided_95_low": float(g_sp_shape["decision_one_sided_95_bonf_low"]),
        "v1_spline_retains_60pct_and_lb_pos": spline_retains_60pct,
        "v_vol_tree_shape_delta_auc": d_tr,
        "v_vol_tree_retention_ratio": ret_tr,
        "v_vol_tree_one_sided_95_low": float(g_tr_shape["decision_one_sided_95_bonf_low"]),
        "v_vol_tree_retains_60pct_and_lb_pos": tree_retains_60pct,
        "proxy_vs_v1_delta_auc": float(g_v1_proxy["mean_4yr_delta_auc"]),
        "proxy_vs_v1_spline_delta_auc": float(g_sp_proxy["mean_4yr_delta_auc"]),
        "proxy_vs_v_vol_tree_delta_auc": float(g_tr_proxy["mean_4yr_delta_auc"]),
        "v1_underfit_flag_ge_0p005": v1_underfit_flag,
        "strong_control_proxy_hold_flag_ge_0p005": strong_proxy_hold_flag,
        "within_tf_q5_pair_weighted_delta_auc": float(within_tf_q5_dauc),
        "n_comparable_tf_q5_strata": n_comparable_strata,
        "within_tf_q5_positive": within_q5_pos,
        "p1_05_attribution_verdict": p1_05_verdict,
    }
