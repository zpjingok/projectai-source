"""E03 Self-Contained Vectorized NumPy/BLAS Statistical, 32-Bar Coupled Path, Joint 5-Gate Non-Inferiority,
and Control-N3_v3 Calibration Engine (`OMP_NUM_THREADS=1`).

Self-contained inside `work/e03_world_first_passage_v1/src/` (ZERO cross-sandbox or legacy imports!)
and faithfully inherits all verified E02 Rev.2 math fixes (`REV-S1-01 .. REV-S1-04`) while upgrading
for E03 (`E03-G1 .. E03-G5` & `REM-E03-S1-01 .. 05`):
- Supports all 3 baseline design contracts (`REM-E03-S1-01`):
  1) `R2_DECISION_V0_V1` (E02-identical decision-time controls, isolating pure target change);
  2) `V1_R2_STRIPPED_BQ` (`TF` dummies + `b = log(A/C_t), q = log(ATR14/A)` without stop/friction);
  3) `V1_WORLD_HTF_BQ` (`TF` dummies + `b = log(A/ATR240_t), q = log(ATR14/A)` on valid `ATR240_t` subset);
- Implements genuine vectorized `H=32`-bar path simulation (`~40%` `CLEAN_ADVANCE` base rate) producing
  coupled `(y_clean, is_early_breakdown, mfe_atr60_H32, r_H32_wc)` per event (`BLUEPRINT_RC2.md` §4.3 L276),
  including **`SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE`** (toxic volatility-whipsaw feature that passes
  marginal `G1` `ΔAUC >= +0.010` & `p <= 0.05` while worsening Early-Breakdown rate & continuous endpoint);
- Evaluates BOTH **Marginal `G1` rejection/promotion** AND **Joint Non-Inferiority (`G1 + RightTail + EB_NI + RClip_NI [+ P1-05]`)**
  in dual columns (`REM-E03-S1-03`), sharing the exact `20,000`-draw PCG64 dual-cluster (`sym30d` & `cal30d`) bootstrap stream!
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

import numpy as np
from scipy.special import ndtr, ndtri

from e03_contracts import (
    ALERT_BUDGET_FRACTION,
    EARLY_BREAKDOWN_DIFF_UB_MAX,
    E03ContractError,
    EMBARGO_BEFORE_WIN_START_BARS,
    G1_DELTA_AUC_TARGET,
    HomologousProxyLeakError,
    ImputationForbiddenError,
    INPUT_WINDOW_BARS,
    LR_C_GRID,
    OBS_E02_01_PROXY_EXCLUSIONS,
    OUTER_EVAL_YEARS,
    P1_05_PROXY_HOLD_THRESHOLD,
    P1_05_STRONG_RETENTION_MIN,
    R_CLIP_MAX,
    R_CLIP_MEAN_DIFF_LB_MIN,
    R_CLIP_MIN,
    RIDGE_ALPHA_DEFAULT,
    RIGHT_TAIL_RECALL_DIFF_LB_MIN,
    RIGHT_TAIL_RECALL_RETENTION_MIN,
    RIGHT_TAIL_TOP_WAVE_FRACTION,
    SPARSE_TOPK_MAX,
    SPLINE_QUANTILES,
    TF_SECONDS_PURE,
    audit_v3a_donor_trace_sorted,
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
VALID_CONTROL_ARM_KINDS: frozenset[str] = frozenset(
    {"V0", "V1", "V1_SPLINE", "V1_PLUS_PROXY", "V1_SPLINE_PLUS_PROXY"}
)


@dataclass(frozen=True)
class ShallowTreeConfigE03:
    max_depth: int = 3
    max_iter: int = 100
    min_samples_leaf: int = 50
    learning_rate: float = 0.05
    l2_regularization: float = 10.0
    seed: int = 17


@dataclass(frozen=True)
class FoldIndexSplit:
    val_year: int
    train_idx: np.ndarray
    val_idx: np.ndarray
    inner_splits: Tuple[Tuple[int, np.ndarray, np.ndarray], ...]


@dataclass(frozen=True)
class CoupledPathOutcomesE03:
    """Coupled 4-state + continuous H32 path targets per event (`BLUEPRINT_RC2.md` §3.3.5-3.3.6 & §4.3 L276)."""

    y_clean: np.ndarray  # 1{state == CLEAN_ADVANCE} vs 0 for {EARLY_BREAKDOWN, AMBIGUOUS_SAME_BAR, UNRESOLVED_DRIFT}
    is_early_breakdown: np.ndarray  # 1{state == EARLY_BREAKDOWN}
    is_ambiguous: np.ndarray  # 1{state == AMBIGUOUS_SAME_BAR}
    is_unresolved: np.ndarray  # 1{state == UNRESOLVED_DRIFT}
    mfe_atr60_h32: np.ndarray  # Favorable max excursion in ATR60 units (for Top-10% big-wave right-tail truth)
    r_h32: np.ndarray  # Unclipped directed H32 endpoint in ATR60 units


@dataclass(frozen=True)
class FittedDesignSpecE03:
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
class PreparedPipelineDatasetE03:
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
    signal_close_ts: Optional[np.ndarray] = None
    win_start_ts: Optional[np.ndarray] = None
    effective_end_ts: Optional[np.ndarray] = None
    segment_keys: Optional[np.ndarray] = None
    bar_idx_strict: Optional[np.ndarray] = None


def assert_all_finite_no_imputation(arr: np.ndarray, name: str) -> np.ndarray:
    a = np.asarray(arr, dtype=np.float64)
    if not bool(np.all(np.isfinite(a))):
        n_bad = int(np.size(a) - int(np.isfinite(a).sum()))
        raise ImputationForbiddenError(
            "NON_FINITE_ARRAY_IMPUTATION_FORBIDDEN",
            f"Array '{name}' contains {n_bad} NaN/Inf entries; silent imputation is forbidden.",
        )
    return a


def assert_candidate_names_free_of_v1_proxies(cand_names: Sequence[str]) -> Tuple[str, ...]:
    names = tuple(str(c) for c in cand_names)
    forbidden_exact = set(OBS_E02_01_PROXY_EXCLUSIONS.keys()) | {
        "atr_ratio_14_60",
        "range_compression_5_20",
        "gap_abs_mean5",
        "range_atr",
        "native_sl_atr",
        "use_half_atr_floor",
        "cost_2t_over_atr60",
        "log_atr14_close",
    }
    bad = [c for c in names if c in forbidden_exact or c.startswith("R__")]
    if bad:
        raise HomologousProxyLeakError(
            "HOMOLOGOUS_VOL_OR_R_COL_IN_CANDIDATE_POOL",
            f"Candidate pool illegally contains V0/V1 homologous/scale-proxy columns: {bad}",
        )
    return names


def sigmoid_vec(z: np.ndarray) -> np.ndarray:
    zc = np.clip(np.asarray(z, dtype=np.float64), -36.0, 36.0)
    return 1.0 / (1.0 + np.exp(-zc))


def normal_cdf_vec(z: np.ndarray) -> np.ndarray:
    return ndtr(np.asarray(z, dtype=np.float64))


def weighted_quantile_1d(values: np.ndarray, weights: np.ndarray, quantiles: Sequence[float]) -> np.ndarray:
    v = assert_all_finite_no_imputation(values, "wq_values")
    w = assert_all_finite_no_imputation(weights, "wq_weights")
    if v.size == 0 or float(w.sum()) <= 0.0:
        raise E03ContractError("EMPTY_OR_ZERO_WEIGHT_QUANTILE", "Cannot compute weighted quantile.")
    order = np.argsort(v, kind="mergesort")
    v_s = v[order]
    cw = np.cumsum(w[order])
    tot = float(cw[-1])
    out = np.empty(len(quantiles), dtype=np.float64)
    for idx, q in enumerate(quantiles):
        target = float(q) * tot
        pos = int(np.searchsorted(cw, target, side="left"))
        pos = min(max(pos, 0), v_s.size - 1)
        out[idx] = v_s[pos]
    return out


def dedup_sorted_knots(knots: Sequence[float], eps: float = 1e-10) -> Tuple[Tuple[float, ...], int]:
    kept: List[float] = []
    removed = 0
    for k in sorted(float(x) for x in knots):
        if not kept or abs(k - kept[-1]) > eps:
            kept.append(k)
        else:
            removed += 1
    return tuple(kept), removed


def weighted_brier_vec(y: np.ndarray, probs: np.ndarray, weights: np.ndarray) -> float:
    w_sum = float(np.sum(weights))
    if w_sum <= 0.0:
        raise E03ContractError("NONPOSITIVE_WEIGHTS", "weights sum <= 0")
    diff = y - probs
    return float(np.sum(weights * diff * diff) / w_sum)


def weighted_roc_auc_vec(y: np.ndarray, scores: np.ndarray, weights: np.ndarray) -> float:
    pos_mask = y > 0.5
    pos_w = float(np.sum(weights[pos_mask]))
    neg_w = float(np.sum(weights[~pos_mask]))
    if pos_w <= 0.0 or neg_w <= 0.0:
        return math.nan
    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    y_ord = pos_mask[order]
    w_ord = weights[order]

    wp = np.where(y_ord, w_ord, 0.0)
    wn = np.where(y_ord, 0.0, w_ord)
    is_end = np.empty(s_ord.shape[0], dtype=bool)
    if s_ord.size > 1:
        is_end[:-1] = s_ord[:-1] != s_ord[1:]
    is_end[-1] = True
    ends = np.flatnonzero(is_end)

    c_wp = np.cumsum(wp)[ends]
    c_wn = np.cumsum(wn)[ends]
    g_wp = np.diff(np.r_[0.0, c_wp])
    g_wn = np.diff(np.r_[0.0, c_wn])
    cum_wn_before = np.r_[0.0, c_wn[:-1]]
    concordant = float(np.sum(g_wp * (cum_wn_before + 0.5 * g_wn)))
    return concordant / (pos_w * neg_w)


def build_cluster_mult_matrix_pcg64(cluster_ids: np.ndarray, draws: int, seed: int) -> Tuple[np.ndarray, np.ndarray]:
    _, g_ids = np.unique(cluster_ids, return_inverse=True)
    n_g = int(g_ids.max()) + 1
    rng = np.random.Generator(np.random.PCG64(int(seed)))
    mult = np.zeros((int(draws), n_g), dtype=np.float64)
    chunk = 2000
    cols = np.arange(n_g, dtype=np.int64)
    for start in range(0, int(draws), chunk):
        end = min(start + chunk, int(draws))
        m = end - start
        picks = rng.integers(0, n_g, size=(m, n_g), endpoint=False)
        flat_idx = (np.arange(m, dtype=np.int64)[:, None] * n_g + picks).ravel()
        counts = np.bincount(flat_idx, minlength=m * n_g).reshape(m, n_g)
        mult[start:end, cols] = counts.astype(np.float64)
    return g_ids, mult


def fast_quadratic_cluster_boot_auc_1yr(
    y: np.ndarray,
    scores: np.ndarray,
    weights: np.ndarray,
    g_ids: np.ndarray,
    mult: np.ndarray,
) -> np.ndarray:
    """Exact $O(G^2)$ quadratic-form cluster-bootstrap weighted ROC-AUC across all `B` draws at once."""
    n_g = mult.shape[1]
    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    y_ord = y[order] > 0.5
    w_ord = weights[order]
    g_ord = g_ids[order]

    wp = np.where(y_ord, w_ord, 0.0)
    wn = np.where(y_ord, 0.0, w_ord)
    n = s_ord.size
    if n == 0:
        return np.full(mult.shape[0], np.nan, dtype=np.float64)

    is_start = np.empty(n, dtype=bool)
    is_start[0] = True
    if n > 1:
        is_start[1:] = s_ord[1:] != s_ord[:-1]
    tie_grp = np.cumsum(is_start) - 1
    n_ties = int(tie_grp[-1]) + 1

    P = np.zeros((n_ties, n_g), dtype=np.float64)
    N_mat = np.zeros((n_ties, n_g), dtype=np.float64)
    np.add.at(P, (tie_grp, g_ord), wp)
    np.add.at(N_mat, (tie_grp, g_ord), wn)

    cum_N_before = np.vstack([np.zeros((1, n_g), dtype=np.float64), np.cumsum(N_mat[:-1], axis=0)])
    K = P.T @ (cum_N_before + 0.5 * N_mat)

    p_tot = P.sum(axis=0)
    n_tot = N_mat.sum(axis=0)
    pos_b = mult @ p_tot
    neg_b = mult @ n_tot
    num_b = np.sum((mult @ K) * mult, axis=1)
    denom_b = pos_b * neg_b
    valid = (pos_b > 0.0) & (neg_b > 0.0)
    out = np.full(mult.shape[0], np.nan, dtype=np.float64)
    out[valid] = num_b[valid] / denom_b[valid]
    return out


def build_raw_explicit_proxy_columns_e03(
    tf_arr: np.ndarray,
    q_raw: np.ndarray,
    tf_nonref_levels: Sequence[str],
    q_raw_p20: float,
    q_raw_p80: float,
    step_q_threshold: float = -0.65,
) -> Tuple[np.ndarray, List[str]]:
    """REV-S1-04: Explicit volatility proxies computed on UNSTANDARDIZED raw `q_raw = log(ATR14/ATR60)`."""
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


def _build_raw_control_columns_e03(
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
    if arm_kind not in VALID_CONTROL_ARM_KINDS:
        raise E03ContractError("UNKNOWN_CONTROL_ARM_KIND", f"Invalid arm_kind={arm_kind}")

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
        p_mat, p_names = build_raw_explicit_proxy_columns_e03(tf_arr, q_raw, tf_nonref_levels, q_raw_p20, q_raw_p80)
        for j in range(p_mat.shape[1]):
            cols.append(p_mat[:, j])
            names.append(p_names[j])

    mat = np.column_stack(cols) if cols else np.empty((len(b_z), 0), dtype=np.float64)
    return mat, names


def fit_control_design_spec_e03(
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
) -> Tuple[FittedDesignSpecE03, np.ndarray]:
    b_tr = assert_all_finite_no_imputation(b_train, "b_train")
    q_tr = assert_all_finite_no_imputation(q_train, "q_train")
    w_tr = assert_all_finite_no_imputation(weights_train, "weights_train")
    w_sum = float(w_tr.sum())
    if w_sum <= 0.0:
        raise E03ContractError("NONPOSITIVE_WEIGHTS", "Training weights sum <= 0.")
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

    raw_mat, raw_names = _build_raw_control_columns_e03(
        tf_train, q_tr, b_z, q_z, sl_z, fl_z, fr_z, has_strat, arm_kind, tf_nonref, b_knots, q_knots, q_raw_p20, q_raw_p80
    )

    kept_idxs: List[int] = []
    q_basis: List[np.ndarray] = []
    for j, cname in enumerate(raw_names):
        col = raw_mat[:, j]
        v = col - float(np.sum(wn * col))
        norm0 = float(math.sqrt(max(float(np.sum(wn * v * v)), 0.0)))
        if norm0 <= 1e-12:
            dropped_records.append({"column": cname, "reason": "ZERO_WEIGHTED_VARIANCE_IN_TRAIN_FOLD"})
            continue
        for qb in q_basis:
            v = v - float(np.sum(wn * v * qb)) * qb
        for qb in q_basis:
            v = v - float(np.sum(wn * v * qb)) * qb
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

    spec = FittedDesignSpecE03(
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


def transform_control_design_spec_e03(
    spec: FittedDesignSpecE03,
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
    raw_mat, _ = _build_raw_control_columns_e03(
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


def fit_standardize_candidates_no_imputation(
    X_train: np.ndarray,
    weights_train: np.ndarray,
    X_eval: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, Optional[np.ndarray], np.ndarray, np.ndarray]:
    X_tr = assert_all_finite_no_imputation(X_train, "X_cand_train")
    w_tr = assert_all_finite_no_imputation(weights_train, "weights_cand_train")
    wn = w_tr / float(w_tr.sum())
    means = np.sum(wn[:, None] * X_tr, axis=0)
    vars_ = np.sum(wn[:, None] * ((X_tr - means[None, :]) ** 2), axis=0)
    stds = np.where(vars_ > 1e-24, np.sqrt(vars_), 1.0)
    Z_tr = (X_tr - means[None, :]) / stds[None, :]
    Z_ev = None
    if X_eval is not None:
        X_ev = assert_all_finite_no_imputation(X_eval, "X_cand_eval")
        Z_ev = (X_ev - means[None, :]) / stds[None, :]
    return Z_tr, Z_ev, means, stds


def fit_weighted_l2_logistic_vec(
    X: np.ndarray,
    y: np.ndarray,
    sample_weights: np.ndarray,
    c_reg: float,
    *,
    max_iter: int = 28,
    tol: float = 1e-9,
    init_beta: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, bool, int]:
    n, p = X.shape
    w_sum = float(np.sum(sample_weights))
    if n == 0 or w_sum <= 0.0:
        raise E03ContractError("EMPTY_LOGISTIC_TRAIN", "Empty X or non-positive weights.")
    w_norm = sample_weights * (float(n) / w_sum)
    lam = 1.0 / max(float(c_reg), 1e-9)

    X_aug = np.empty((n, p + 1), dtype=np.float64)
    X_aug[:, 0] = 1.0
    if p > 0:
        X_aug[:, 1:] = X

    if init_beta is not None and init_beta.shape == (p + 1,):
        beta = init_beta.copy()
    else:
        beta = np.zeros(p + 1, dtype=np.float64)
        pos_rate = float(np.sum(w_norm * y) / float(n))
        pos_rate = min(max(pos_rate, 1e-6), 1.0 - 1e-6)
        beta[0] = math.log(pos_rate / (1.0 - pos_rate))

    pen_diag = np.empty(p + 1, dtype=np.float64)
    pen_diag[0] = 1e-8
    pen_diag[1:] = lam

    def _loss(b_vec: np.ndarray) -> float:
        z = X_aug @ b_vec
        ll = np.where(z > 0.0, z + np.log1p(np.exp(-np.clip(z, -50.0, 50.0))), np.log1p(np.exp(np.clip(z, -50.0, 50.0)))) - y * z
        reg = 0.5 * lam * float(np.dot(b_vec[1:], b_vec[1:])) if p > 0 else 0.0
        return float(np.dot(w_norm, ll)) + reg

    cur_loss = _loss(beta)
    converged = False
    n_it = 0
    for it in range(1, max_iter + 1):
        n_it = it
        prob = sigmoid_vec(X_aug @ beta)
        grad = X_aug.T @ (w_norm * (prob - y))
        if p > 0:
            grad[1:] += lam * beta[1:]
        h_wt = w_norm * np.maximum(prob * (1.0 - prob), 1e-9)
        H = (X_aug.T * h_wt) @ X_aug
        H[np.diag_indices_from(H)] += pen_diag

        try:
            step = np.linalg.solve(H, -grad)
        except np.linalg.LinAlgError:
            H[np.diag_indices_from(H)] += 1e-6
            step, _, _, _ = np.linalg.lstsq(H, -grad, rcond=None)

        max_step = float(np.max(np.abs(step)))
        alpha = 1.0
        accepted = False
        while alpha >= 1e-4:
            cand = beta + alpha * step
            cand_loss = _loss(cand)
            if cand_loss <= cur_loss + 1e-11:
                beta = cand
                cur_loss = cand_loss
                accepted = True
                break
            alpha *= 0.5
        if (not accepted) or (max_step * alpha < tol):
            converged = True
            break
    return beta, converged, n_it


def predict_logistic_vec(beta: np.ndarray, X: np.ndarray) -> np.ndarray:
    if X.shape[1] == 0:
        return sigmoid_vec(np.full(X.shape[0], float(beta[0]), dtype=np.float64))
    return sigmoid_vec(float(beta[0]) + (X @ beta[1:]))


def fit_logistic_platt_calibrator_1d(
    oof_probs: np.ndarray,
    y_oof: np.ndarray,
    weights_oof: np.ndarray,
) -> Tuple[Tuple[float, float], bool]:
    pos_w = float(np.sum(weights_oof[y_oof > 0.5]))
    neg_w = float(np.sum(weights_oof[y_oof <= 0.5]))
    if pos_w <= 0.0 or neg_w <= 0.0:
        return (0.0, 0.0), False
    p_clip = np.clip(oof_probs, 1e-6, 1.0 - 1e-6)
    logits = np.log(p_clip / (1.0 - p_clip)).reshape(-1, 1)
    if float(np.std(logits)) <= 1e-10:
        return (math.log(pos_w / neg_w), 0.0), True
    beta, conv, _ = fit_weighted_l2_logistic_vec(logits, y_oof, weights_oof, c_reg=10.0)
    if (not conv) or (not bool(np.all(np.isfinite(beta)))):
        return (0.0, 0.0), False
    return (float(beta[0]), float(beta[1])), True


def apply_platt_calibrator_1d(
    raw_probs: np.ndarray,
    cal_ab: Tuple[float, float],
    fallback_freq: float,
) -> np.ndarray:
    a, b = cal_ab
    if a == 0.0 and b == 0.0:
        return np.full(raw_probs.shape[0], float(fallback_freq), dtype=np.float64)
    p_clip = np.clip(raw_probs, 1e-6, 1.0 - 1e-6)
    logits = np.log(p_clip / (1.0 - p_clip))
    return sigmoid_vec(a + b * logits)


def fit_apply_weighted_ridge_batch(
    Z_design: np.ndarray,
    X_targets: np.ndarray,
    sample_weights: np.ndarray,
    ridge_alpha: float = RIDGE_ALPHA_DEFAULT,
    X_eval_design: Optional[np.ndarray] = None,
    X_eval_targets: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, Optional[np.ndarray], np.ndarray]:
    n, d = Z_design.shape
    w_sum = float(np.sum(sample_weights))
    w_norm = sample_weights * (float(n) / w_sum)
    Z_aug = np.empty((n, d + 1), dtype=np.float64)
    Z_aug[:, 0] = 1.0
    if d > 0:
        Z_aug[:, 1:] = Z_design

    ZtW = Z_aug.T * w_norm
    A = ZtW @ Z_aug
    A[0, 0] += 1e-8
    if d > 0:
        A[np.arange(1, d + 1), np.arange(1, d + 1)] += float(ridge_alpha)
    B_coef = np.linalg.solve(A, ZtW @ X_targets)
    pred_tr = Z_aug @ B_coef
    res_tr = X_targets - pred_tr

    wn = sample_weights / w_sum
    ym = np.sum(wn[:, None] * X_targets, axis=0)
    tss = np.sum(wn[:, None] * ((X_targets - ym[None, :]) ** 2), axis=0)
    rss = np.sum(wn[:, None] * (res_tr * res_tr), axis=0)
    r2 = np.where(tss > 1e-18, np.clip(1.0 - rss / np.where(tss > 1e-18, tss, 1.0), 0.0, 1.0), 0.0)

    res_ev = None
    if X_eval_design is not None and X_eval_targets is not None:
        ne = X_eval_design.shape[0]
        Ze_aug = np.empty((ne, d + 1), dtype=np.float64)
        Ze_aug[:, 0] = 1.0
        if d > 0:
            Ze_aug[:, 1:] = X_eval_design
        res_ev = X_eval_targets - (Ze_aug @ B_coef)
    return res_tr, res_ev, r2


def select_sparse_topk_by_weighted_corr(
    residuals_train: np.ndarray,
    target_residual: np.ndarray,
    weights_train: np.ndarray,
    cand_names: Sequence[str],
    k_max: int = SPARSE_TOPK_MAX,
) -> Tuple[Tuple[int, ...], Tuple[str, ...], Dict[str, float]]:
    w_sum = float(np.sum(weights_train))
    wn = weights_train / w_sum
    yr = target_residual - float(np.sum(wn * target_residual))
    vy = float(np.sum(wn * yr * yr))
    if vy <= 1e-24 or residuals_train.shape[1] == 0:
        return (), (), {}

    xm = np.sum(wn[:, None] * residuals_train, axis=0)
    xc = residuals_train - xm[None, :]
    vx = np.sum(wn[:, None] * xc * xc, axis=0)
    cov = np.sum((wn * yr)[:, None] * xc, axis=0)
    denom = np.sqrt(np.maximum(vx * vy, 0.0))
    corrs = np.where(denom > 1e-15, cov / np.where(denom > 1e-15, denom, 1.0), 0.0)

    quant_abs = [round(abs(float(c)), 12) for c in corrs]
    ranked = sorted(range(len(cand_names)), key=lambda j: (-quant_abs[j], str(cand_names[j])))
    sel = tuple(ranked[: min(int(k_max), len(ranked))])
    sel_names = tuple(str(cand_names[j]) for j in sel)
    corr_map = {str(cand_names[j]): float(corrs[j]) for j in sel}
    return sel, sel_names, corr_map


def fit_predict_shallow_tree_control_e03(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    weights_tr: np.ndarray,
    X_ev: np.ndarray,
    cfg: ShallowTreeConfigE03 = ShallowTreeConfigE03(),
    *,
    peer_cfg: Optional[ShallowTreeConfigE03] = None,
) -> np.ndarray:
    if peer_cfg is not None and peer_cfg != cfg:
        raise E03ContractError("SHALLOW_TREE_BUDGET_ASYMMETRY", f"{cfg} != {peer_cfg}")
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


def evaluate_e03_joint_gates_vec(
    *,
    years_arr: np.ndarray,
    symbols_arr: np.ndarray,
    wave_ids_arr: np.ndarray,
    event_ids_arr: np.ndarray,
    sig_ts_arr: np.ndarray,
    y_clean_arr: np.ndarray,
    is_eb_arr: np.ndarray,
    mfe_atr60_arr: np.ndarray,
    r_h32_arr: np.ndarray,
    scores_cand: np.ndarray,
    scores_base: np.ndarray,
    q70_cand_by_fold: Sequence[float],
    q70_base_by_fold: Sequence[float],
    weights_arr: np.ndarray,
    sym30d_arr: np.ndarray,
    cal30d_arr: np.ndarray,
    eval_years: Sequence[int] = OUTER_EVAL_YEARS,
    boot_draws: int = 20000,
    boot_seed: int = 20261216,
    delta_target: float = G1_DELTA_AUC_TARGET,
    family_m: int = 1,
) -> Dict[str, Any]:
    """Simultaneously evaluate Marginal `G1` (`m=1` one-sided `0.05`), Gate 3 (Right-Tail Top 10% wave recall),
    Gate 4 (Equal-Budget Early-Breakdown Rate Non-Inferiority `UB_1s_95 <= +1.0pp`), and Gate 5 (Equal-Budget
    Truncated Endpoint `clip(r_H32, -3.0, +8.0)` Non-Inferiority `LB_1s_95 >= -0.05 ATR60`) sharing the EXACT
    `20,000`-draw PCG64 dual-cluster (`sym30d` & `cal30d`) bootstrap matrices!

    Per `REM-E03-S1-03`, returns explicit dual-column metrics:
    - `marginal_g1_null_rejected_0p05` & `marginal_full_g1_promoted` (primary null calibration metric);
    - `joint_noninferiority_promoted` & `joint_verdict` (`REVIEW_ELIGIBLE` / `STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED` / `HOLD`).
    """
    if int(family_m) < 1:
        raise E03ContractError("INVALID_FAMILY_M", f"family_m={family_m}")
    alpha_bonf = 0.05 / float(family_m)
    n_yrs = float(len(eval_years))
    r_clip_arr = np.clip(r_h32_arr, R_CLIP_MIN, R_CLIP_MAX)

    # G1 accumulators
    yr_deltas: List[float] = []
    yr_brier_c: List[float] = []
    yr_brier_b: List[float] = []
    auc_sym_sum = np.zeros(boot_draws, dtype=np.float64)
    auc_cal_sum = np.zeros(boot_draws, dtype=np.float64)
    auc_sym_ok = np.ones(boot_draws, dtype=bool)
    auc_cal_ok = np.ones(boot_draws, dtype=bool)

    # Per-budget-mode accumulators: mode 0 = causal train q70 threshold, mode 1 = fold equal Top 30%
    mode_names = ("causal_train_q70", "fold_equal_top30")
    tail_rec_c = {m: [] for m in mode_names}
    tail_rec_b = {m: [] for m in mode_names}
    eb_diff_yr = {m: [] for m in mode_names}
    eb_cand_yr = {m: [] for m in mode_names}
    eb_base_yr = {m: [] for m in mode_names}
    rc_diff_yr = {m: [] for m in mode_names}
    rc_cand_yr = {m: [] for m in mode_names}
    rc_base_yr = {m: [] for m in mode_names}

    tail_sym_sum = {m: np.zeros(boot_draws, dtype=np.float64) for m in mode_names}
    tail_cal_sum = {m: np.zeros(boot_draws, dtype=np.float64) for m in mode_names}
    tail_sym_ok = {m: np.ones(boot_draws, dtype=bool) for m in mode_names}
    tail_cal_ok = {m: np.ones(boot_draws, dtype=bool) for m in mode_names}

    eb_sym_sum = {m: np.zeros(boot_draws, dtype=np.float64) for m in mode_names}
    eb_cal_sum = {m: np.zeros(boot_draws, dtype=np.float64) for m in mode_names}
    eb_sym_ok = {m: np.ones(boot_draws, dtype=bool) for m in mode_names}
    eb_cal_ok = {m: np.ones(boot_draws, dtype=bool) for m in mode_names}

    rc_sym_sum = {m: np.zeros(boot_draws, dtype=np.float64) for m in mode_names}
    rc_cal_sum = {m: np.zeros(boot_draws, dtype=np.float64) for m in mode_names}
    rc_sym_ok = {m: np.ones(boot_draws, dtype=bool) for m in mode_names}
    rc_cal_ok = {m: np.ones(boot_draws, dtype=bool) for m in mode_names}

    for yi, yr in enumerate(eval_years):
        m_pos = np.flatnonzero(years_arr == int(yr))
        yv = y_clean_arr[m_pos]
        ebv = is_eb_arr[m_pos]
        mfev = mfe_atr60_arr[m_pos]
        rcv = r_clip_arr[m_pos]
        sc = scores_cand[m_pos]
        sb = scores_base[m_pos]
        wv = weights_arr[m_pos]
        widv = wave_ids_arr[m_pos]
        eidv = event_ids_arr[m_pos]
        tsv = sig_ts_arr[m_pos]

        auc_c = weighted_roc_auc_vec(yv, sc, wv)
        auc_b = weighted_roc_auc_vec(yv, sb, wv)
        yr_deltas.append(float(auc_c - auc_b))
        yr_brier_c.append(weighted_brier_vec(yv, sc, wv))
        yr_brier_b.append(weighted_brier_vec(yv, sb, wv))

        g_sym, mult_sym = build_cluster_mult_matrix_pcg64(sym30d_arr[m_pos], draws=boot_draws, seed=boot_seed + yi * 1009)
        g_cal, mult_cal = build_cluster_mult_matrix_pcg64(cal30d_arr[m_pos], draws=boot_draws, seed=boot_seed + 500009 + yi * 1009)
        ng_sym = mult_sym.shape[1]
        ng_cal = mult_cal.shape[1]

        ds_b = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_sym, mult_sym) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_sym, mult_sym)
        ok_s = np.isfinite(ds_b)
        auc_sym_ok &= ok_s
        auc_sym_sum += np.where(ok_s, ds_b, 0.0)

        dc_b = fast_quadratic_cluster_boot_auc_1yr(yv, sc, wv, g_cal, mult_cal) - fast_quadratic_cluster_boot_auc_1yr(yv, sb, wv, g_cal, mult_cal)
        ok_c = np.isfinite(dc_b)
        auc_cal_ok &= ok_c
        auc_cal_sum += np.where(ok_c, dc_b, 0.0)

        # Frozen ex-post Top-10% natural waves for year `yr` by first eligible endpoint's `mfe_atr60_H32`
        by_w: Dict[str, List[int]] = {}
        for loc_i in range(len(m_pos)):
            by_w.setdefault(str(widv[loc_i]), []).append(loc_i)
        wave_first: List[Tuple[float, str, int]] = []
        for wid, locs in by_w.items():
            loc0 = min(locs, key=lambda idx: (int(tsv[idx]), str(eidv[idx])))
            wave_first.append((float(mfev[loc0]), wid, loc0))
        wave_first.sort(key=lambda t: (-t[0], t[1]))
        k_tail = max(1, int(math.ceil(RIGHT_TAIL_TOP_WAVE_FRACTION * len(wave_first))))
        tail_locs = np.asarray([t[2] for t in wave_first[:k_tail]], dtype=np.int64)

        # Construct alert masks for both budget modes
        ac_q70 = (sc >= float(q70_cand_by_fold[yi])).astype(np.float64)
        ab_q70 = (sb >= float(q70_base_by_fold[yi])).astype(np.float64)

        k30 = max(1, int(math.ceil(ALERT_BUDGET_FRACTION * len(m_pos))))
        ord_c = sorted(range(len(m_pos)), key=lambda i: (-float(sc[i]), str(eidv[i])))
        ord_b = sorted(range(len(m_pos)), key=lambda i: (-float(sb[i]), str(eidv[i])))
        ac_t30 = np.zeros(len(m_pos), dtype=np.float64)
        ab_t30 = np.zeros(len(m_pos), dtype=np.float64)
        ac_t30[ord_c[:k30]] = 1.0
        ab_t30[ord_b[:k30]] = 1.0

        for mname, ac_vec, ab_vec in (("causal_train_q70", ac_q70, ab_q70), ("fold_equal_top30", ac_t30, ab_t30)):
            # 1) Right-tail Top 10% wave recall
            hit_c = ac_vec[tail_locs]
            hit_b = ab_vec[tail_locs]
            tail_rec_c[mname].append(float(np.mean(hit_c)))
            tail_rec_b[mname].append(float(np.mean(hit_b)))

            for g_arr, mult_mat, ng, t_sum, t_ok in (
                (g_sym, mult_sym, ng_sym, tail_sym_sum[mname], tail_sym_ok[mname]),
                (g_cal, mult_cal, ng_cal, tail_cal_sum[mname], tail_cal_ok[mname]),
            ):
                tg = g_arr[tail_locs]
                den_g = np.bincount(tg, minlength=ng).astype(np.float64)
                hc_g = np.bincount(tg, weights=hit_c, minlength=ng).astype(np.float64)
                hb_g = np.bincount(tg, weights=hit_b, minlength=ng).astype(np.float64)
                den_b = mult_mat @ den_g
                ok_d = den_b > 0.0
                df_b = np.where(ok_d, ((mult_mat @ hc_g) - (mult_mat @ hb_g)) / np.where(ok_d, den_b, 1.0), 0.0)
                t_ok &= ok_d
                t_sum += df_b

            # 2) Wave-weighted Early-Breakdown rate & Truncated Endpoint mean on alerted sets
            wc_a = wv * ac_vec
            wb_a = wv * ab_vec
            sum_wc = float(np.sum(wc_a))
            sum_wb = float(np.sum(wb_a))
            eb_c_val = float(np.sum(wc_a * ebv) / sum_wc) if sum_wc > 1e-12 else 0.0
            eb_b_val = float(np.sum(wb_a * ebv) / sum_wb) if sum_wb > 1e-12 else 0.0
            eb_cand_yr[mname].append(eb_c_val)
            eb_base_yr[mname].append(eb_b_val)
            eb_diff_yr[mname].append(eb_c_val - eb_b_val)

            rc_c_val = float(np.sum(wc_a * rcv) / sum_wc) if sum_wc > 1e-12 else 0.0
            rc_b_val = float(np.sum(wb_a * rcv) / sum_wb) if sum_wb > 1e-12 else 0.0
            rc_cand_yr[mname].append(rc_c_val)
            rc_base_yr[mname].append(rc_b_val)
            rc_diff_yr[mname].append(rc_c_val - rc_b_val)

            for g_arr, mult_mat, ng, e_sum, e_ok, r_sum, r_ok in (
                (g_sym, mult_sym, ng_sym, eb_sym_sum[mname], eb_sym_ok[mname], rc_sym_sum[mname], rc_sym_ok[mname]),
                (g_cal, mult_cal, ng_cal, eb_cal_sum[mname], eb_cal_ok[mname], rc_cal_sum[mname], rc_cal_ok[mname]),
            ):
                dc_g = np.bincount(g_arr, weights=wc_a, minlength=ng).astype(np.float64)
                db_g = np.bincount(g_arr, weights=wb_a, minlength=ng).astype(np.float64)
                nc_eb_g = np.bincount(g_arr, weights=wc_a * ebv, minlength=ng).astype(np.float64)
                nb_eb_g = np.bincount(g_arr, weights=wb_a * ebv, minlength=ng).astype(np.float64)
                nc_rc_g = np.bincount(g_arr, weights=wc_a * rcv, minlength=ng).astype(np.float64)
                nb_rc_g = np.bincount(g_arr, weights=wb_a * rcv, minlength=ng).astype(np.float64)

                den_cb = mult_mat @ dc_g
                den_bb = mult_mat @ db_g
                ok_ab = (den_cb > 1e-12) & (den_bb > 1e-12)
                safe_dc = np.where(ok_ab, den_cb, 1.0)
                safe_db = np.where(ok_ab, den_bb, 1.0)

                eb_b_vec = np.where(ok_ab, (mult_mat @ nc_eb_g) / safe_dc - (mult_mat @ nb_eb_g) / safe_db, 0.0)
                rc_b_vec = np.where(ok_ab, (mult_mat @ nc_rc_g) / safe_dc - (mult_mat @ nb_rc_g) / safe_db, 0.0)
                e_ok &= ok_ab
                r_ok &= ok_ab
                e_sum += eb_b_vec
                r_sum += rc_b_vec

    # Summarize G1
    obs_delta = float(sum(yr_deltas) / n_yrs)
    mean_brier_c = float(sum(yr_brier_c) / n_yrs)
    mean_brier_b = float(sum(yr_brier_b) / n_yrs)

    def _summ_auc(rep_sum: np.ndarray, ok_mask: np.ndarray) -> Dict[str, Any]:
        v = rep_sum[ok_mask] / n_yrs
        n_val = int(v.size)
        valid_share = float(n_val) / float(boot_draws)
        if n_val == 0 or not math.isfinite(obs_delta):
            return {
                "two_sided_95_low": math.nan,
                "two_sided_95_high": math.nan,
                "one_sided_bonf95_low": math.nan,
                "one_sided_bonf95_high": math.nan,
                "boot_sd": math.nan,
                "p_one_sided": 1.0,
                "valid_draws": 0,
                "valid_share": 0.0,
            }
        q_2s_lo, q_1s_lo, q_1s_hi, q_2s_hi = [
            float(x) for x in np.quantile(v, [0.025, alpha_bonf, 1.0 - alpha_bonf, 0.975])
        ]
        p_one = float((1 + int(np.sum((v - obs_delta) >= obs_delta))) / (n_val + 1))
        return {
            "two_sided_95_low": q_2s_lo,
            "two_sided_95_high": q_2s_hi,
            "one_sided_bonf95_low": q_1s_lo,
            "one_sided_bonf95_high": q_1s_hi,
            "boot_sd": float(np.std(v, ddof=1)) if n_val > 1 else 0.0,
            "p_one_sided": p_one,
            "valid_draws": n_val,
            "valid_share": valid_share,
        }

    s_sym = _summ_auc(auc_sym_sum, auc_sym_ok)
    s_cal = _summ_auc(auc_cal_sum, auc_cal_ok)
    cons_2s_lo = float(min(s_sym["two_sided_95_low"], s_cal["two_sided_95_low"]))
    cons_2s_hi = float(max(s_sym["two_sided_95_high"], s_cal["two_sided_95_high"]))
    cons_1s_lo = float(min(s_sym["one_sided_bonf95_low"], s_cal["one_sided_bonf95_low"]))
    cons_1s_hi = float(max(s_sym["one_sided_bonf95_high"], s_cal["one_sided_bonf95_high"]))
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
                ac = weighted_roc_auc_vec(y_clean_arr[ms], scores_cand[ms], weights_arr[ms])
                ab = weighted_roc_auc_vec(y_clean_arr[ms], scores_base[ms], weights_arr[ms])
                if math.isfinite(ac) and math.isfinite(ab):
                    d_yrs_s.append(float(ac - ab))
            if len(d_yrs_s) == len(eval_years):
                min_l1o_delta = min(min_l1o_delta, float(sum(d_yrs_s) / len(d_yrs_s)))
    l1o_retention = (min_l1o_delta / obs_delta) if obs_delta > 1e-12 else 0.0

    marginal_null_rejected = bool(valid_95_ok and cons_p <= alpha_bonf and cons_1s_lo > 0.0)
    marginal_full_g1_promoted = bool(
        marginal_null_rejected
        and obs_delta >= delta_target
        and brier_ok
        and n_pos_years >= 3
        and l1o_retention >= 0.60
    )

    # Summarize Gate 3, Gate 4, Gate 5 across both alert-budget modes
    tail_by_mode: Dict[str, Any] = {}
    eb_by_mode: Dict[str, Any] = {}
    rc_by_mode: Dict[str, Any] = {}

    for mname in mode_names:
        # Tail
        mrc = float(sum(tail_rec_c[mname]) / n_yrs)
        mrb = float(sum(tail_rec_b[mname]) / n_yrs)
        mdiff_t = mrc - mrb
        ret_t = (mrc / mrb) if mrb > 1e-12 else (1.0 if mrc >= 0.0 else 0.0)
        tv_s = tail_sym_sum[mname][tail_sym_ok[mname]] / n_yrs
        tv_c = tail_cal_sum[mname][tail_cal_ok[mname]] / n_yrs
        tlb_1s = float(min(np.quantile(tv_s, 0.05), np.quantile(tv_c, 0.05))) if (tv_s.size and tv_c.size) else math.nan
        tail_ok_m = bool(
            math.isfinite(tlb_1s)
            and tlb_1s >= RIGHT_TAIL_RECALL_DIFF_LB_MIN
            and ret_t >= RIGHT_TAIL_RECALL_RETENTION_MIN
        )
        tail_by_mode[mname] = {
            "mean_4yr_recall_cand": mrc,
            "mean_4yr_recall_base": mrb,
            "mean_4yr_recall_diff": mdiff_t,
            "recall_retention_ratio": ret_t,
            "one_sided_95_conservative_lb": tlb_1s,
            "passed": tail_ok_m,
        }

        # Gate 4: Early Breakdown non-inferiority (`UB_1s_95 <= +0.010`)
        m_eb_diff = float(sum(eb_diff_yr[mname]) / n_yrs)
        ev_s = eb_sym_sum[mname][eb_sym_ok[mname]] / n_yrs
        ev_c = eb_cal_sum[mname][eb_cal_ok[mname]] / n_yrs
        if ev_s.size and ev_c.size:
            eb_ub_1s = float(max(np.quantile(ev_s, 0.95), np.quantile(ev_c, 0.95)))
            eb_lb_1s = float(min(np.quantile(ev_s, 0.05), np.quantile(ev_c, 0.05)))
        else:
            eb_ub_1s, eb_lb_1s = math.nan, math.nan
        eb_pass_m = bool(math.isfinite(eb_ub_1s) and eb_ub_1s <= EARLY_BREAKDOWN_DIFF_UB_MAX and m_eb_diff <= EARLY_BREAKDOWN_DIFF_UB_MAX)
        eb_worsened_m = bool((math.isfinite(eb_lb_1s) and eb_lb_1s > 0.0) or (m_eb_diff > EARLY_BREAKDOWN_DIFF_UB_MAX))
        eb_by_mode[mname] = {
            "mean_4yr_eb_rate_cand": float(sum(eb_cand_yr[mname]) / n_yrs),
            "mean_4yr_eb_rate_base": float(sum(eb_base_yr[mname]) / n_yrs),
            "mean_4yr_eb_rate_diff": m_eb_diff,
            "one_sided_95_conservative_ub": eb_ub_1s,
            "one_sided_95_conservative_lb": eb_lb_1s,
            "noninferiority_passed": eb_pass_m,
            "worsened_stop_flag": eb_worsened_m,
        }

        # Gate 5: Truncated Endpoint `clip(r_H32, -3, +8)` non-inferiority (`LB_1s_95 >= -0.05 ATR60`)
        m_rc_diff = float(sum(rc_diff_yr[mname]) / n_yrs)
        rv_s = rc_sym_sum[mname][rc_sym_ok[mname]] / n_yrs
        rv_c = rc_cal_sum[mname][rc_cal_ok[mname]] / n_yrs
        if rv_s.size and rv_c.size:
            rc_lb_1s = float(min(np.quantile(rv_s, 0.05), np.quantile(rv_c, 0.05)))
            rc_ub_1s = float(max(np.quantile(rv_s, 0.95), np.quantile(rv_c, 0.95)))
        else:
            rc_lb_1s, rc_ub_1s = math.nan, math.nan
        rc_pass_m = bool(math.isfinite(rc_lb_1s) and rc_lb_1s >= R_CLIP_MEAN_DIFF_LB_MIN and m_rc_diff >= R_CLIP_MEAN_DIFF_LB_MIN)
        rc_worsened_m = bool((math.isfinite(rc_ub_1s) and rc_ub_1s < 0.0) or (m_rc_diff < R_CLIP_MEAN_DIFF_LB_MIN))
        rc_by_mode[mname] = {
            "mean_4yr_r_clip_cand": float(sum(rc_cand_yr[mname]) / n_yrs),
            "mean_4yr_r_clip_base": float(sum(rc_base_yr[mname]) / n_yrs),
            "mean_4yr_r_clip_diff": m_rc_diff,
            "one_sided_95_conservative_lb": rc_lb_1s,
            "one_sided_95_conservative_ub": rc_ub_1s,
            "noninferiority_passed": rc_pass_m,
            "worsened_stop_flag": rc_worsened_m,
        }

    right_tail_passed = bool(all(tail_by_mode[m]["passed"] for m in mode_names))
    eb_ni_passed = bool(all(eb_by_mode[m]["noninferiority_passed"] for m in mode_names))
    eb_worsened_stop = bool(any(eb_by_mode[m]["worsened_stop_flag"] for m in mode_names))
    rc_ni_passed = bool(all(rc_by_mode[m]["noninferiority_passed"] for m in mode_names))
    rc_worsened_stop = bool(any(rc_by_mode[m]["worsened_stop_flag"] for m in mode_names))

    joint_promoted = bool(marginal_full_g1_promoted and right_tail_passed and eb_ni_passed and rc_ni_passed)
    if eb_worsened_stop or rc_worsened_stop:
        joint_verdict = "STOP_CONFIG_EARLY_BREAK_OR_ENDPOINT_WORSENED"
    elif joint_promoted:
        joint_verdict = "REVIEW_ELIGIBLE_JOINT_NONINFERIOR"
    elif cons_1s_hi < delta_target:
        joint_verdict = "STOP_CONFIG_BELOW_DELTA_WITH_POWER"
    else:
        joint_verdict = "HOLD"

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
        "decision_one_sided_95_bonf_high": cons_1s_hi,
        "conservative_boot_se": cons_boot_sd,
        "conservative_p_one_sided": cons_p,
        "boot_valid_95pct_ok": valid_95_ok,
        "marginal_g1_null_rejected_0p05": marginal_null_rejected,
        "marginal_full_g1_promoted": marginal_full_g1_promoted,
        "right_tail_gate3": {"by_mode": tail_by_mode, "passed": right_tail_passed},
        "early_breakdown_gate4": {"by_mode": eb_by_mode, "passed": eb_ni_passed, "worsened_stop": eb_worsened_stop},
        "r_clip_endpoint_gate5": {"by_mode": rc_by_mode, "passed": rc_ni_passed, "worsened_stop": rc_worsened_stop},
        "joint_noninferiority_promoted": joint_promoted,
        "joint_verdict": joint_verdict,
    }


def _simulate_32bar_paths_from_drift_sigma(
    rng: np.random.Generator,
    drift_early_4b: np.ndarray,
    drift_late_28b: np.ndarray,
    sigma_step: np.ndarray,
    w_rep: np.ndarray,
    w_mblk: np.ndarray,
    v_wave: float,
    v_block: float,
    v_indiv: float,
    n_waves: int,
    up_thr: float = 1.5,
    down_thr: float = 1.0,
) -> CoupledPathOutcomesE03:
    """Vectorized `H=32`-bar genuine path simulator (`(n_rows, 32)` float64) producing exact coupled
    4-state first-passage (`CLEAN_ADVANCE`, `EARLY_BREAKDOWN`, `UNRESOLVED_DRIFT`) + `MFE_H32` + `r_H32`!
    """
    n_rows = len(sigma_step)
    sw, sb, si = math.sqrt(v_wave), math.sqrt(v_block), math.sqrt(v_indiv)
    e_w = rng.standard_normal((n_waves, 32))
    e_b = rng.standard_normal((12, 32))
    e_i = rng.standard_normal((n_rows, 32))
    z_steps = sw * e_w[w_rep] + sb * e_b[w_mblk[w_rep]] + si * e_i

    drifts = np.empty((n_rows, 32), dtype=np.float64)
    drifts[:, :4] = drift_early_4b[:, None]
    drifts[:, 4:] = drift_late_28b[:, None]

    inc = drifts + sigma_step[:, None] * z_steps
    paths = np.cumsum(inc, axis=1)

    hit_u = paths >= up_thr
    hit_d = paths <= -down_thr
    any_u = np.any(hit_u, axis=1)
    any_d = np.any(hit_d, axis=1)
    first_u = np.where(any_u, np.argmax(hit_u, axis=1), 999)
    first_d = np.where(any_d, np.argmax(hit_d, axis=1), 999)

    is_clean = (first_u < first_d).astype(np.float64)
    is_eb = (first_d < first_u).astype(np.float64)
    is_amb = ((first_u == first_d) & (first_u < 999)).astype(np.float64)
    is_unres = ((first_u == 999) & (first_d == 999)).astype(np.float64)

    mfe = np.maximum(0.0, np.max(paths, axis=1))
    r_h32 = paths[:, -1]
    return CoupledPathOutcomesE03(
        y_clean=is_clean,
        is_early_breakdown=is_eb,
        is_ambiguous=is_amb,
        is_unresolved=is_unres,
        mfe_atr60_h32=mfe,
        r_h32=r_h32,
    )


def generate_e03_coupled_path_synthetic_dataset(
    scenario: str,
    seed: int,
    *,
    waves_per_year: int = 500,
    years: Sequence[int] = (2016, 2017, 2018, 2019, 2020, 2021, 2022, 2023),
    p1_beta_drift: float = 0.018,
    n_pure_cand_cols: int = 24,
) -> Tuple[PreparedPipelineDatasetE03, CoupledPathOutcomesE03, np.ndarray]:
    """Target-matched (`~40%` `CLEAN_ADVANCE` base rate) 32-bar path synthetic generator covering:
    - `N0`, `N1`, `N2`, `N2_STEP`, `N3`, `N4`, `P2` (null & confounding scenarios);
    - `P1` (genuine directional drift improvement: increases `CLEAN_ADVANCE`, reduces `EARLY_BREAKDOWN`,
      increases `MFE_H32` and `r_H32`);
    - `FP_EARLY_BREAK_COUNTEREXAMPLE` (`SYNTH_FP_FAR_MFE_EARLY_BREAK_COUNTEREXAMPLE`): candidate feature `s0 > 0`
      triggers early-bar downward whipsaw (`bars 1..4`) + explosive path diffusion volatility (`bars 1..32`),
      lifting `P(CLEAN_ADVANCE)` out of `UNRESOLVED_DRIFT` (so marginal `G1` `ΔAUC >= +0.015` rejects null!)
      AND lifting `MFE_H32`, while simultaneously surging `P(EARLY_BREAKDOWN)` (`+4..6pp > +1.0pp`) and hurting
      `E[clip(r_H32, -3, +8)]` (`< -0.08 < -0.05`), caught 100% by Gate 4 & Gate 5!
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

    eids_l, yrs_l, syms_l, tfs_l, wids_l, s30_l, c30_l, wts_l = [], [], [], [], [], [], [], []
    b_l, q_l, X_l = [], [], []
    yc_l, eb_l, amb_l, unr_l, mfe_l, rh_l, pbase_l = [], [], [], [], [], [], []
    sig_ts_l, ws_ts_l, eff_ts_l = [], [], []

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

            qc = np.clip(q_yr, -3.5, 3.5)
            step_ind = ((q_yr < -0.65) & (tf_yr == "240m")).astype(np.float64)
            nl_q0 = 0.85 * np.tanh(1.1 * qc) + 0.26 * (qc**3) + 0.45 * c_wb[w_rep, 0] + rng.normal(0.0, 0.45, size=n_rows_yr)
            nl_q1 = 0.55 * (b_yr * qc) + 0.35 * (qc**2) + 0.45 * c_wb[w_rep, 1] + rng.normal(0.0, 0.52, size=n_rows_yr)
            step_240 = step_ind + rng.normal(0.0, 0.08, size=n_rows_yr)

        feat_scale = 5.0 if scenario == "P2" else 1.0
        X_yr = np.column_stack([s0, s1, nl_q0, nl_q1, step_240, ns]) * feat_scale

        # Zero-drift 32-step diffusion with sigma_step=0.36 hits +1.5 vs -1.0 at ~39.5% CLEAN_ADVANCE, ~59.0% EARLY_BREAKDOWN, ~1.5% UNRESOLVED!
        # Match E02 §4.3 L277 baseline V1 signal strength (`AUC(V1) ~ 0.65`) while preserving ~40% CLEAN_ADVANCE base rate.
        sigma_base = np.full(n_rows_yr, 0.36, dtype=np.float64)
        if scenario in ("N0", "N1", "N3"):
            mu_base = np.zeros(n_rows_yr, dtype=np.float64)
            mu_early = mu_base
            mu_late = mu_base
            sigma_step = sigma_base
        elif scenario == "N2":
            mu_base = -0.004 + 0.036 * b_yr + 0.028 * q_yr + 0.020 * b_yr * q_yr + 0.014 * (q_yr**2 - 0.55)
            mu_early, mu_late, sigma_step = mu_base, mu_base, sigma_base
        elif scenario == "N2_STEP":
            ind = ((q_yr < -0.65) & (tf_yr == "240m")).astype(np.float64)
            mu_base = -0.012 + 0.088 * ind
            mu_early, mu_late, sigma_step = mu_base, mu_base, sigma_base
        elif scenario == "N4":
            drift_t = -0.028 + (float(y_idx) / max(1, len(years) - 1)) * 0.056
            mu_base = drift_t + 0.032 * b_yr + 0.024 * q_yr
            mu_early, mu_late, sigma_step = mu_base, mu_base, sigma_base
        elif scenario == "P1":
            mu_base = -0.004 + 0.036 * b_yr + 0.028 * q_yr + 0.020 * b_yr * q_yr + 0.014 * (q_yr**2 - 0.55)
            shape_sig = float(p1_beta_drift) * (0.7 * s0 + 0.7 * s1)
            mu_early = mu_base + shape_sig
            mu_late = mu_base + shape_sig
            sigma_step = sigma_base
        elif scenario == "P2":
            mu_base = 0.035 + 0.025 * b_yr - 0.018 * q_yr
            mu_early, mu_late, sigma_step = mu_base, mu_base, sigma_base
        elif scenario == "FP_EARLY_BREAK_COUNTEREXAMPLE":
            # Moderate baseline volatility (`sigma=0.205`, ~26% CLEAN_ADVANCE, ~44% EARLY_BREAKDOWN, ~30% UNRESOLVED);
            # When toxic whipsaw candidate `burst = clip(0.7*s0 + 0.7*s1, -1.5, 2.5)` is high:
            # - Early bars 1..4 get negative whipsaw drift (`-0.028 * burst`), AND diffusion `sigma` explodes (`0.205 * exp(0.46 * burst)`)
            # - Result: BOTH barrier exits jump out of UNRESOLVED_DRIFT -> `CLEAN_ADVANCE` rises strongly (so marginal G1 ΔAUC ~ +0.025,
            #   rejecting null ~100%!) AND `MFE_H32` rises, WHILE `EARLY_BREAKDOWN` jumps by ~+8..11pp (>> +1.0pp!) and `r_clip` drops (< -0.09)!
            mu_base = 0.006 * b_yr + 0.005 * q_yr
            burst = np.clip(0.7 * s0 + 0.7 * s1, -1.5, 2.5)
            mu_early = mu_base - 0.032 * np.maximum(0.0, burst)
            mu_late = mu_base - 0.004 * np.maximum(0.0, burst)
            sigma_step = np.full(n_rows_yr, 0.205, dtype=np.float64) * np.exp(0.46 * burst)
        else:
            raise E03ContractError("UNKNOWN_SCENARIO", f"Unknown scenario={scenario}")

        p_approx_base = sigmoid_vec(-0.42 + 28.0 * mu_base)
        path_yr = _simulate_32bar_paths_from_drift_sigma(
            rng, mu_early, mu_late, sigma_step, w_rep, w_mblk, v_wave, v_block, v_indiv, waves_per_year
        )

        wave_base_sec = yr_start + 5 * 86400 + (w_rep * ((320 * 86400) // max(waves_per_year, 1)))
        sig_ts = wave_base_sec + pos * 3600
        ws_ts = sig_ts - 127 * 3600
        eff_ts = sig_ts + 32 * 3600

        sym_yr = w_syms[w_rep]
        mb_yr = w_mblk[w_rep]
        eids_l.append(np.asarray([f"E03_{scenario}_{yr}_W{w:04d}_P{p:02d}" for w, p in zip(w_rep.tolist(), pos.tolist())], dtype=str))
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
        yc_l.append(path_yr.y_clean)
        eb_l.append(path_yr.is_early_breakdown)
        amb_l.append(path_yr.is_ambiguous)
        unr_l.append(path_yr.is_unresolved)
        mfe_l.append(path_yr.mfe_atr60_h32)
        rh_l.append(path_yr.r_h32)
        pbase_l.append(p_approx_base)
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

    ds = PreparedPipelineDatasetE03(
        dataset_id=f"SYNTH_E03_{scenario}_W{waves_per_year}",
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
    outcomes = CoupledPathOutcomesE03(
        y_clean=np.concatenate(yc_l),
        is_early_breakdown=np.concatenate(eb_l),
        is_ambiguous=np.concatenate(amb_l),
        is_unresolved=np.concatenate(unr_l),
        mfe_atr60_h32=np.concatenate(mfe_l),
        r_h32=np.concatenate(rh_l),
    )
    return ds, outcomes, np.concatenate(pbase_l)


def draw_v3b_coupled_4state_path_null(
    ds: PreparedPipelineDatasetE03,
    p_clean_hat: np.ndarray,
    p_eb_hat: np.ndarray,
    seed: int,
    *,
    v_wave: float = 0.25,
    v_block: float = 0.0,
) -> CoupledPathOutcomesE03:
    """Coupled `Control-N3_v3B` conditional null path generator conditioned ONLY on `V1` baseline probabilities
    `(p_clean_hat, p_eb_hat)` + wave/block/individual latent normal shocks (`0` dependence on `X_cand`!).
    """
    v_indiv = max(0.0, 1.0 - float(v_wave) - float(v_block))
    tot = float(v_wave) + float(v_block) + v_indiv
    sw = math.sqrt(float(v_wave) / tot)
    sb = math.sqrt(float(v_block) / tot)
    si = math.sqrt(v_indiv / tot)

    rng = np.random.Generator(np.random.PCG64(int(seed)))
    _, w_inv = np.unique(ds.wave_ids, return_inverse=True)
    _, b_inv = np.unique(ds.cal30d_clusters, return_inverse=True)
    n_rows = len(p_clean_hat)

    zw = rng.standard_normal(int(w_inv.max()) + 1)
    zb = rng.standard_normal(int(b_inv.max()) + 1)
    zi = rng.standard_normal(n_rows)
    z_lat = sw * zw[w_inv] + sb * zb[b_inv] + si * zi
    u = normal_cdf_vec(z_lat)

    pc = np.clip(p_clean_hat, 1e-5, 1.0 - 1e-5)
    pe = np.clip(p_eb_hat, 0.0, np.maximum(0.0, 1.0 - pc))

    y_clean = (u < pc).astype(np.float64)
    # Larger `z_lat` (`u >= 1 - pe`) corresponds to adverse path shock -> `EARLY_BREAKDOWN`
    is_eb = (u >= (1.0 - pe)).astype(np.float64) * (1.0 - y_clean)
    is_unres = np.maximum(0.0, 1.0 - y_clean - is_eb)
    is_amb = np.zeros(n_rows, dtype=np.float64)

    # Conditional continuous excursions driven strictly by `z_lat` & independent noise (zero `X_cand` dependence!)
    eps_mfe = np.abs(rng.normal(0.0, 0.45, size=n_rows))
    eps_r = rng.normal(0.0, 0.40, size=n_rows)
    mfe = np.where(y_clean > 0.5, 1.55 + 0.65 * np.maximum(0.0, -z_lat) + eps_mfe, 0.45 * np.maximum(0.0, 1.2 - z_lat) + 0.25 * eps_mfe)
    r_h32 = np.where(
        y_clean > 0.5,
        1.35 + 0.55 * np.maximum(0.0, -z_lat) + eps_r,
        np.where(is_eb > 0.5, -1.15 - 0.35 * np.maximum(0.0, z_lat) + eps_r, 0.15 + 0.35 * eps_r),
    )
    return CoupledPathOutcomesE03(
        y_clean=y_clean,
        is_early_breakdown=is_eb,
        is_ambiguous=is_amb,
        is_unresolved=is_unres,
        mfe_atr60_h32=mfe,
        r_h32=r_h32,
    )


def run_v3a_equal_length_wave_permutation_path_e03(
    ds: PreparedPipelineDatasetE03,
    outcomes: CoupledPathOutcomesE03,
    seed: int,
    *,
    use_sync_block_in_stratum: bool = False,
) -> Dict[str, Any]:
    """`Control-N3_v3A` strict equal-length wave bijection permuting the ENTIRE coupled path tuple
    `(y_clean, is_early_breakdown, is_ambiguous, is_unresolved, mfe_atr60_h32, r_h32)` together so
    within-wave temporal & cross-metric coupling is 100% preserved (`OBS-03` sorted deterministic donor map).
    """
    n = len(outcomes.y_clean)
    yc_p = outcomes.y_clean.copy()
    eb_p = outcomes.is_early_breakdown.copy()
    am_p = outcomes.is_ambiguous.copy()
    un_p = outcomes.is_unresolved.copy()
    mf_p = outcomes.mfe_atr60_h32.copy()
    rh_p = outcomes.r_h32.copy()

    wave_rows: Dict[str, List[int]] = {}
    for idx, wid in enumerate(ds.wave_ids.tolist()):
        wave_rows.setdefault(str(wid), []).append(idx)

    buckets: Dict[str, List[Tuple[str, List[int], List[float]]]] = {}
    for wid in sorted(wave_rows.keys()):
        r_idxs = wave_rows[wid]
        yr = int(ds.years[r_idxs[0]])
        dom = "TRAIN" if yr <= 2019 else f"VAL_{yr}"
        wlen = len(r_idxs)
        if use_sync_block_in_stratum:
            bkey = f"{dom}|Y{yr}|{ds.cal30d_clusters[r_idxs[0]]}|L{wlen}"
        else:
            bkey = f"{dom}|Y{yr}|L{wlen}"
        buckets.setdefault(bkey, []).append((wid, r_idxs, [float(outcomes.y_clean[i]) for i in r_idxs]))

    rng = np.random.Generator(np.random.PCG64(int(seed)))
    perm_map: Dict[str, List[str]] = {}
    total_w = float(np.sum(ds.weights))
    exch_w = 0.0
    swapped_groups = 0
    total_groups = 0
    singleton_buckets = 0

    for bkey in sorted(buckets.keys()):
        grps = sorted(buckets[bkey], key=lambda x: x[0])
        m = len(grps)
        total_groups += m
        gids = [g[0] for g in grps]
        if m == 1:
            singleton_buckets += 1
            perm_map[bkey] = gids
            continue
        for _, r_idxs, _ in grps:
            exch_w += float(np.sum(ds.weights[r_idxs]))
        p_idx = rng.permutation(m)
        if bool(np.all(p_idx == np.arange(m))):
            p_idx = np.roll(p_idx, 1)
        donors = [gids[int(k)] for k in p_idx]
        perm_map[bkey] = donors
        for rec_pos, don_pos in enumerate(p_idx.tolist()):
            if rec_pos != don_pos:
                swapped_groups += 1
            rec_rows = grps[rec_pos][1]
            don_rows = grps[don_pos][1]
            yc_p[rec_rows] = outcomes.y_clean[don_rows]
            eb_p[rec_rows] = outcomes.is_early_breakdown[don_rows]
            am_p[rec_rows] = outcomes.is_ambiguous[don_rows]
            un_p[rec_rows] = outcomes.is_unresolved[don_rows]
            mf_p[rec_rows] = outcomes.mfe_atr60_h32[don_rows]
            rh_p[rec_rows] = outcomes.r_h32[don_rows]

    aud = audit_v3a_donor_trace_sorted(buckets, perm_map)
    exch_share = exch_w / max(total_w, 1e-12)
    return {
        "outcomes_perm": CoupledPathOutcomesE03(
            y_clean=yc_p,
            is_early_breakdown=eb_p,
            is_ambiguous=am_p,
            is_unresolved=un_p,
            mfe_atr60_h32=mf_p,
            r_h32=rh_p,
        ),
        "status": "OK" if exch_share >= 0.80 else "HOLD_LOW_EXCHANGEABILITY",
        "exchangeable_weight_share": exch_share,
        "singleton_bucket_count": singleton_buckets,
        "effective_swap_rate": float(swapped_groups) / max(1, total_groups),
        "obs03_donor_audit": aud,
        "donor_trace_hash": aud["trace_sha256"],
    }


def calibrate_e03_p1_beta_and_oracle_ceiling(
    design_seed: int,
    target_delta_auc: float,
    *,
    waves_per_year: int = 2000,
    n_design_shards: int = 4,
    real_a2_30m_waves_per_year: float = 294.0,
    tol: float = 0.0003,
) -> Dict[str, Any]:
    """Calibrate `P1` 32-bar path drift `beta` on a large disjoint multi-shard design set (`4 × 2,000 = 8,000`
    waves/year, `~40%` `CLEAN_ADVANCE` base rate, eliminating single-seed discrete crossing jitter) AND evaluate
    finite-sample Oracle power ceiling at `500 waves/year`, `1,500 waves/year`, and real `A2 30m` `294.0 waves/year`.
    """
    shard_seeds = [(int(design_seed) + 7919 * s) & 0xFFFFFFFFFFFFFFFF for s in range(n_design_shards)]
    ds0_list = [
        generate_e03_coupled_path_synthetic_dataset("P1", sd_s, waves_per_year=waves_per_year, p1_beta_drift=0.0)[0]
        for sd_s in shard_seeds
    ]

    def _eval_beta(beta_v: float) -> Tuple[float, float, float]:
        d_shards, br_shards, eb_shards = [], [], []
        for sd_s, ds_s0 in zip(shard_seeds, ds0_list):
            _, out_b, _ = generate_e03_coupled_path_synthetic_dataset(
                "P1", sd_s, waves_per_year=waves_per_year, p1_beta_drift=beta_v
            )
            em = ds_s0.years >= 2020
            b_ev, q_ev = ds_s0.b[em], ds_s0.q[em]
            s0_ev, s1_ev = ds_s0.X_cand[em, 0], ds_s0.X_cand[em, 1]
            mu_b = -0.004 + 0.036 * b_ev + 0.028 * q_ev + 0.020 * b_ev * q_ev + 0.014 * (q_ev**2 - 0.55)
            mu_c = mu_b + beta_v * (0.7 * s0_ev + 0.7 * s1_ev)
            w_ev, yr_ev, yv = ds_s0.weights[em], ds_s0.years[em], out_b.y_clean[em]
            ds_yr = [
                float(weighted_roc_auc_vec(yv[yr_ev == yr], mu_c[yr_ev == yr], w_ev[yr_ev == yr]) - weighted_roc_auc_vec(yv[yr_ev == yr], mu_b[yr_ev == yr], w_ev[yr_ev == yr]))
                for yr in OUTER_EVAL_YEARS
            ]
            d_shards.append(float(sum(ds_yr) / len(ds_yr)))
            br_shards.append(float(np.mean(yv)))
            eb_shards.append(float(np.mean(out_b.is_early_breakdown[em])))
        return float(np.mean(d_shards)), float(np.mean(br_shards)), float(np.mean(eb_shards))

    lo, hi = 0.0, 0.120
    best_beta = 0.025
    best_err = math.inf
    achieved = 0.0
    achieved_br = 0.40
    achieved_eb = 0.58
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        val, br_v, eb_v = _eval_beta(mid)
        err = abs(val - target_delta_auc)
        if err < best_err:
            best_err = err
            best_beta = mid
            achieved = val
            achieved_br = br_v
            achieved_eb = eb_v
        if err <= tol:
            break
        if val < target_delta_auc:
            lo = mid
        else:
            hi = mid

    # Empirical Oracle 4-year mean ΔAUC SD at 500 waves/year across 24 independent realizations
    sub_daucs: List[float] = []
    for k in range(24):
        ds_k, out_k, _ = generate_e03_coupled_path_synthetic_dataset(
            "P1", (int(design_seed) + 104729 * (k + 1)) & 0xFFFFFFFFFFFFFFFF, waves_per_year=500, p1_beta_drift=best_beta
        )
        em = ds_k.years >= 2020
        mu_b = -0.004 + 0.036 * ds_k.b[em] + 0.028 * ds_k.q[em] + 0.020 * ds_k.b[em] * ds_k.q[em] + 0.014 * (ds_k.q[em] ** 2 - 0.55)
        mu_c = mu_b + best_beta * (0.7 * ds_k.X_cand[em, 0] + 0.7 * ds_k.X_cand[em, 1])
        dy = [
            float(
                weighted_roc_auc_vec(out_k.y_clean[em][ds_k.years[em] == yr], mu_c[ds_k.years[em] == yr], ds_k.weights[em][ds_k.years[em] == yr])
                - weighted_roc_auc_vec(out_k.y_clean[em][ds_k.years[em] == yr], mu_b[ds_k.years[em] == yr], ds_k.weights[em][ds_k.years[em] == yr])
            )
            for yr in OUTER_EVAL_YEARS
        ]
        sub_daucs.append(float(sum(dy) / len(dy)))

    sd_500w = float(np.std(np.asarray(sub_daucs), ddof=1))
    sd_1500w = sd_500w * math.sqrt(500.0 / 1500.0)
    sd_294w = sd_500w * math.sqrt(500.0 / float(real_a2_30m_waves_per_year))
    z_05 = 1.6448536269514722

    oracle_pwr_500w = float(ndtr(target_delta_auc / max(sd_500w, 1e-9) - z_05))
    oracle_pwr_1500w = float(ndtr(target_delta_auc / max(sd_1500w, 1e-9) - z_05))
    oracle_pwr_294w = float(ndtr(target_delta_auc / max(sd_294w, 1e-9) - z_05))

    return {
        "target_delta_auc": float(target_delta_auc),
        "calibrated_beta_drift": round(float(best_beta), 8),
        "achieved_design_delta_auc": round(float(achieved), 6),
        "abs_error": round(float(best_err), 6),
        "within_0p001_blueprint_bound": bool(best_err <= 0.001),
        "achieved_clean_advance_base_rate": round(achieved_br, 4),
        "achieved_early_breakdown_base_rate": round(achieved_eb, 4),
        "design_waves_per_year": int(waves_per_year),
        "power_ceiling_assessment": {
            "oracle_4yr_sd_at_500w": round(sd_500w, 6),
            "oracle_1s_0p05_power_at_500w": round(oracle_pwr_500w, 4),
            "oracle_1s_0p05_power_at_1500w": round(oracle_pwr_1500w, 4),
            "real_a2_30m_waves_per_year": float(real_a2_30m_waves_per_year),
            "oracle_4yr_sd_at_294w": round(sd_294w, 6),
            "oracle_1s_0p05_power_ceiling_at_294w": round(oracle_pwr_294w, 4),
            "s2_g1_underpowered_hold_rule_required_at_294w": bool(oracle_pwr_294w < 0.80),
            "delta_threshold_untouched": True,
        },
    }


def run_e03_full_replication(
    ds: PreparedPipelineDatasetE03,
    outcomes: CoupledPathOutcomesE03,
    *,
    boot_draws: int = 20000,
    boot_seed: int = 20261216,
    c_grid: Sequence[float] = LR_C_GRID,
    family_m: int = 1,
) -> Dict[str, Any]:
    """Execute ONE complete, self-contained E03 outer+inner fold replication from scratch:
    - Independent inner-fold & outer-fold Ridge residualization + Top-5 selection from full candidate pool
      against `y_clean = 1{CLEAN_ADVANCE}` (ZERO cherry-picking from E02!);
    - Inner-CV `C` selection + Platt calibration + causal training-fold 70th-percentile alert threshold `q70_train`;
    - Joint evaluation of Marginal `G1` (`m=1`), Gate 3 (Right-Tail Top 10% wave recall), Gate 4 (Early-Breakdown
      non-inferiority `<= +1.0pp`), and Gate 5 (Truncated Endpoint `clip(r_H32, -3, +8)` non-inferiority `>= -0.05 A`).
    """
    cand_names = assert_candidate_names_free_of_v1_proxies(ds.cand_names)
    y_vec = assert_all_finite_no_imputation(outcomes.y_clean, "y_clean")

    oof_val_indices: List[np.ndarray] = []
    oof_p_v1: List[np.ndarray] = []
    oof_p_cand: List[np.ndarray] = []
    q70_v1_folds: List[float] = []
    q70_cd_folds: List[float] = []
    fold_records: List[Dict[str, Any]] = []

    for fsplit in ds.outer_folds:
        tr_idx = fsplit.train_idx
        va_idx = fsplit.val_idx
        n_tr_outer = len(tr_idx)
        n_c = len(c_grid)
        inner_oof_mask = np.zeros(n_tr_outer, dtype=bool)
        inner_oof_v1 = np.zeros((n_c, n_tr_outer), dtype=np.float64)
        inner_oof_cd = np.zeros((n_c, n_tr_outer), dtype=np.float64)

        for _, in_tr_rel, in_va_rel in fsplit.inner_splits:
            in_tr = tr_idx[in_tr_rel]
            in_va = tr_idx[in_va_rel]
            y_itr = y_vec[in_tr]
            w_itr = ds.weights[in_tr]

            sp_in, Z_v1_itr = fit_control_design_spec_e03(
                tf_train=ds.tfs[in_tr],
                b_train=ds.b[in_tr],
                q_train=ds.q[in_tr],
                weights_train=w_itr,
                arm_kind="V1",
                tf_vocab=ds.tf_vocab,
                native_sl_train=ds.native_sl[in_tr] if ds.has_strategy_controls else None,
                use_floor_train=ds.use_floor[in_tr] if ds.has_strategy_controls else None,
                friction_ratio_train=ds.friction_ratio[in_tr] if ds.has_strategy_controls else None,
            )
            Z_v1_iva = transform_control_design_spec_e03(
                sp_in,
                tf_arr=ds.tfs[in_va],
                b_arr=ds.b[in_va],
                q_arr=ds.q[in_va],
                native_sl_arr=ds.native_sl[in_va] if ds.has_strategy_controls else None,
                use_floor_arr=ds.use_floor[in_va] if ds.has_strategy_controls else None,
                friction_ratio_arr=ds.friction_ratio[in_va] if ds.has_strategy_controls else None,
            )

            beta_ref, _, _ = fit_weighted_l2_logistic_vec(Z_v1_itr, y_itr, w_itr, c_reg=0.1)
            p_ref = predict_logistic_vec(beta_ref, Z_v1_itr)

            Zc_itr, Zc_iva, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[in_tr], w_itr, ds.X_cand[in_va])
            res_itr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_itr, Zc_itr, w_itr)
            sel_in, _, _ = select_sparse_topk_by_weighted_corr(
                res_itr, y_itr - p_ref, w_itr, cand_names, k_max=SPARSE_TOPK_MAX
            )

            Xcd_itr = np.column_stack([Z_v1_itr, Zc_itr[:, list(sel_in)]]) if sel_in else Z_v1_itr
            Xcd_iva = np.column_stack([Z_v1_iva, Zc_iva[:, list(sel_in)]]) if sel_in else Z_v1_iva

            pb_v1: Optional[np.ndarray] = None
            pb_cd: Optional[np.ndarray] = None
            for ci, cv in enumerate(c_grid):
                pb_v1, _, _ = fit_weighted_l2_logistic_vec(Z_v1_itr, y_itr, w_itr, c_reg=cv, init_beta=pb_v1)
                inner_oof_v1[ci, in_va_rel] = predict_logistic_vec(pb_v1, Z_v1_iva)

                pb_cd, _, _ = fit_weighted_l2_logistic_vec(Xcd_itr, y_itr, w_itr, c_reg=cv, init_beta=pb_cd)
                inner_oof_cd[ci, in_va_rel] = predict_logistic_vec(pb_cd, Xcd_iva)

            inner_oof_mask[in_va_rel] = True

        y_in = y_vec[tr_idx[inner_oof_mask]]
        w_in = ds.weights[tr_idx[inner_oof_mask]]
        bf_in = float(np.sum(w_in * y_in) / float(w_in.sum()))

        best_ci_v1, best_bs_v1 = 0, math.inf
        best_ci_cd, best_bs_cd = 0, math.inf
        for ci in range(n_c):
            bs1 = weighted_brier_vec(y_in, inner_oof_v1[ci, inner_oof_mask], w_in)
            if bs1 < best_bs_v1 - 1e-13:
                best_bs_v1, best_ci_v1 = bs1, ci
            bsc = weighted_brier_vec(y_in, inner_oof_cd[ci, inner_oof_mask], w_in)
            if bsc < best_bs_cd - 1e-13:
                best_bs_cd, best_ci_cd = bsc, ci

        c_star_v1 = float(c_grid[best_ci_v1])
        c_star_cd = float(c_grid[best_ci_cd])
        raw_in_v1 = inner_oof_v1[best_ci_v1, inner_oof_mask]
        raw_in_cd = inner_oof_cd[best_ci_cd, inner_oof_mask]
        cal_v1, cal_v1_ok = fit_logistic_platt_calibrator_1d(raw_in_v1, y_in, w_in)
        cal_cd, cal_cd_ok = fit_logistic_platt_calibrator_1d(raw_in_cd, y_in, w_in)

        cal_in_v1 = apply_platt_calibrator_1d(raw_in_v1, cal_v1, bf_in) if cal_v1_ok else raw_in_v1
        cal_in_cd = apply_platt_calibrator_1d(raw_in_cd, cal_cd, bf_in) if cal_cd_ok else raw_in_cd
        q70_v1_folds.append(float(weighted_quantile_1d(cal_in_v1, w_in, (1.0 - ALERT_BUDGET_FRACTION,))[0]))
        q70_cd_folds.append(float(weighted_quantile_1d(cal_in_cd, w_in, (1.0 - ALERT_BUDGET_FRACTION,))[0]))

        # Outer-fold fit strictly on `tr_idx`
        y_tr = y_vec[tr_idx]
        w_tr = ds.weights[tr_idx]
        bf_tr = float(np.sum(w_tr * y_tr) / float(w_tr.sum()))

        sp_out, Z_v1_tr = fit_control_design_spec_e03(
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
        Z_v1_va = transform_control_design_spec_e03(
            sp_out,
            tf_arr=ds.tfs[va_idx],
            b_arr=ds.b[va_idx],
            q_arr=ds.q[va_idx],
            native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
        )

        beta_ref_o, _, _ = fit_weighted_l2_logistic_vec(Z_v1_tr, y_tr, w_tr, c_reg=0.1)
        p_ref_o = predict_logistic_vec(beta_ref_o, Z_v1_tr)
        Zc_tr, Zc_va, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[tr_idx], w_tr, ds.X_cand[va_idx])
        res_tr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_tr, Zc_tr, w_tr)
        sel_out, sel_out_names, _ = select_sparse_topk_by_weighted_corr(
            res_tr, y_tr - p_ref_o, w_tr, cand_names, k_max=SPARSE_TOPK_MAX
        )

        Xcd_tr = np.column_stack([Z_v1_tr, Zc_tr[:, list(sel_out)]]) if sel_out else Z_v1_tr
        Xcd_va = np.column_stack([Z_v1_va, Zc_va[:, list(sel_out)]]) if sel_out else Z_v1_va

        b_v1_o, _, _ = fit_weighted_l2_logistic_vec(Z_v1_tr, y_tr, w_tr, c_reg=c_star_v1)
        raw_v1_va = predict_logistic_vec(b_v1_o, Z_v1_va)
        p_v1_va = apply_platt_calibrator_1d(raw_v1_va, cal_v1, bf_tr) if cal_v1_ok else raw_v1_va

        b_cd_o, _, _ = fit_weighted_l2_logistic_vec(Xcd_tr, y_tr, w_tr, c_reg=c_star_cd)
        raw_cd_va = predict_logistic_vec(b_cd_o, Xcd_va)
        p_cd_va = apply_platt_calibrator_1d(raw_cd_va, cal_cd, bf_tr) if cal_cd_ok else raw_cd_va

        oof_val_indices.append(va_idx)
        oof_p_v1.append(p_v1_va)
        oof_p_cand.append(p_cd_va)
        fold_records.append(
            {
                "val_year": int(fsplit.val_year),
                "c_star_v1": c_star_v1,
                "c_star_cand": c_star_cd,
                "q70_v1": q70_v1_folds[-1],
                "q70_cand": q70_cd_folds[-1],
                "selected_top5_cols": list(sel_out_names),
                "selected_top5_idxs": list(sel_out),
            }
        )

    all_va = np.concatenate(oof_val_indices)
    all_p_v1 = np.concatenate(oof_p_v1)
    all_p_cd = np.concatenate(oof_p_cand)
    sig_ts_va = ds.signal_close_ts[all_va] if ds.signal_close_ts is not None else np.arange(len(all_va), dtype=np.int64)

    gate_res = evaluate_e03_joint_gates_vec(
        years_arr=ds.years[all_va],
        symbols_arr=ds.symbols[all_va],
        wave_ids_arr=ds.wave_ids[all_va],
        event_ids_arr=ds.event_ids[all_va],
        sig_ts_arr=sig_ts_va,
        y_clean_arr=y_vec[all_va],
        is_eb_arr=outcomes.is_early_breakdown[all_va],
        mfe_atr60_arr=outcomes.mfe_atr60_h32[all_va],
        r_h32_arr=outcomes.r_h32[all_va],
        scores_cand=all_p_cd,
        scores_base=all_p_v1,
        q70_cand_by_fold=q70_cd_folds,
        q70_base_by_fold=q70_v1_folds,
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


def _fit_arm_with_inner_cv_c_e03(
    ds: PreparedPipelineDatasetE03,
    y_vec: np.ndarray,
    fsplit: FoldIndexSplit,
    arm_kind: str,
    *,
    use_inner_reselected_top5: bool = False,
    outer_sel_idxs: Optional[Sequence[int]] = None,
    c_grid: Sequence[float] = LR_C_GRID,
) -> np.ndarray:
    """Leak-free inner-CV `C` + Platt fit: when `use_inner_reselected_top5=True`, reselects Top-5 inside
    each `in_tr` (zero outer `sel_out_idxs` leakage into inner CV!).
    """
    cand_names = assert_candidate_names_free_of_v1_proxies(ds.cand_names)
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
        y_itr = y_vec[in_tr]
        sp, Z_tr = fit_control_design_spec_e03(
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
        Z_va = transform_control_design_spec_e03(
            sp,
            tf_arr=ds.tfs[in_va],
            b_arr=ds.b[in_va],
            q_arr=ds.q[in_va],
            native_sl_arr=ds.native_sl[in_va] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[in_va] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[in_va] if ds.has_strategy_controls else None,
        )
        if use_inner_reselected_top5:
            sp_v1, Z_v1_itr = fit_control_design_spec_e03(
                tf_train=ds.tfs[in_tr],
                b_train=ds.b[in_tr],
                q_train=ds.q[in_tr],
                weights_train=w_itr,
                arm_kind="V1",
                tf_vocab=ds.tf_vocab,
                native_sl_train=ds.native_sl[in_tr] if ds.has_strategy_controls else None,
                use_floor_train=ds.use_floor[in_tr] if ds.has_strategy_controls else None,
                friction_ratio_train=ds.friction_ratio[in_tr] if ds.has_strategy_controls else None,
            )
            b_ref, _, _ = fit_weighted_l2_logistic_vec(Z_v1_itr, y_itr, w_itr, c_reg=0.1)
            p_ref = predict_logistic_vec(b_ref, Z_v1_itr)
            Zc_tr_all, Zc_va_all, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[in_tr], w_itr, ds.X_cand[in_va])
            res_itr, _, _ = fit_apply_weighted_ridge_batch(Z_v1_itr, Zc_tr_all, w_itr)
            sel_in, _, _ = select_sparse_topk_by_weighted_corr(res_itr, y_itr - p_ref, w_itr, cand_names, k_max=SPARSE_TOPK_MAX)
            if sel_in:
                Z_tr = np.column_stack([Z_tr, Zc_tr_all[:, list(sel_in)]])
                Z_va = np.column_stack([Z_va, Zc_va_all[:, list(sel_in)]])

        prev_b: Optional[np.ndarray] = None
        for ci, cv in enumerate(c_grid):
            prev_b, _, _ = fit_weighted_l2_logistic_vec(Z_tr, y_itr, w_itr, c_reg=cv, init_beta=prev_b)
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
    bf_tr = float(np.sum(w_tr * y_tr) / float(w_tr.sum()))
    sp_o, Z_o_tr = fit_control_design_spec_e03(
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
    Z_o_va = transform_control_design_spec_e03(
        sp_o,
        tf_arr=ds.tfs[va_idx],
        b_arr=ds.b[va_idx],
        q_arr=ds.q[va_idx],
        native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
        use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
        friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
    )
    if outer_sel_idxs:
        Zc_o_tr, Zc_o_va, _, _ = fit_standardize_candidates_no_imputation(
            ds.X_cand[tr_idx][:, list(outer_sel_idxs)], w_tr, ds.X_cand[va_idx][:, list(outer_sel_idxs)]
        )
        Z_o_tr = np.column_stack([Z_o_tr, Zc_o_tr])
        Z_o_va = np.column_stack([Z_o_va, Zc_o_va])

    beta_o, _, _ = fit_weighted_l2_logistic_vec(Z_o_tr, y_tr, w_tr, c_reg=c_star)
    raw_va = predict_logistic_vec(beta_o, Z_o_va)
    return apply_platt_calibrator_1d(raw_va, cal, bf_tr) if cal_ok else raw_va


def run_p1_05_attribution_audit_e03(
    ds: PreparedPipelineDatasetE03,
    outcomes: CoupledPathOutcomesE03,
    *,
    boot_draws: int = 4000,
    boot_seed: int = 20261216,
    tree_cfg: ShallowTreeConfigE03 = ShallowTreeConfigE03(),
) -> Dict[str, Any]:
    """Leak-free `P1-05` strong volatility attribution audit (`V1_SPLINE` with inner-fold `sel_in`,
    `V_vol_tree` fixed `ShallowTreeConfigE03`, explicit raw-`q` proxy negative controls, and `(year × TF × q_quintile)`).
    """
    y_vec = assert_all_finite_no_imputation(outcomes.y_clean, "y_p1_05")
    prim = run_e03_full_replication(ds, outcomes, boot_draws=boot_draws, boot_seed=boot_seed)

    va_l, pv1_l, pv1_cd_l, pv1_px_l = [], [], [], []
    psp_l, psp_cd_l, psp_px_l = [], [], []
    ptr_l, ptr_cd_l, ptr_px_l = [], [], []
    q_st_l = []

    for f_i, fsplit in enumerate(ds.outer_folds):
        tr_idx = fsplit.train_idx
        va_idx = fsplit.val_idx
        sel_out = prim["folds"][f_i]["selected_top5_idxs"]

        pv1 = _fit_arm_with_inner_cv_c_e03(ds, y_vec, fsplit, "V1")
        pv1_cd = _fit_arm_with_inner_cv_c_e03(ds, y_vec, fsplit, "V1", use_inner_reselected_top5=True, outer_sel_idxs=sel_out)
        pv1_px = _fit_arm_with_inner_cv_c_e03(ds, y_vec, fsplit, "V1_PLUS_PROXY")

        psp = _fit_arm_with_inner_cv_c_e03(ds, y_vec, fsplit, "V1_SPLINE")
        psp_cd = _fit_arm_with_inner_cv_c_e03(ds, y_vec, fsplit, "V1_SPLINE", use_inner_reselected_top5=True, outer_sel_idxs=sel_out)
        psp_px = _fit_arm_with_inner_cv_c_e03(ds, y_vec, fsplit, "V1_SPLINE_PLUS_PROXY")

        w_tr = ds.weights[tr_idx]
        sp0, Z0_tr = fit_control_design_spec_e03(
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
        Z0_va = transform_control_design_spec_e03(
            sp0,
            tf_arr=ds.tfs[va_idx],
            b_arr=ds.b[va_idx],
            q_arr=ds.q[va_idx],
            native_sl_arr=ds.native_sl[va_idx] if ds.has_strategy_controls else None,
            use_floor_arr=ds.use_floor[va_idx] if ds.has_strategy_controls else None,
            friction_ratio_arr=ds.friction_ratio[va_idx] if ds.has_strategy_controls else None,
        )
        qp = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.80))
        px_tr, _ = build_raw_explicit_proxy_columns_e03(ds.tfs[tr_idx], ds.q[tr_idx], sp0.tf_nonref_levels, float(qp[0]), float(qp[1]))
        px_va, _ = build_raw_explicit_proxy_columns_e03(ds.tfs[va_idx], ds.q[va_idx], sp0.tf_nonref_levels, float(qp[0]), float(qp[1]))

        ptr = fit_predict_shallow_tree_control_e03(Z0_tr, y_vec[tr_idx], w_tr, Z0_va, tree_cfg, peer_cfg=tree_cfg)
        ptr_px = fit_predict_shallow_tree_control_e03(
            np.column_stack([Z0_tr, px_tr]), y_vec[tr_idx], w_tr, np.column_stack([Z0_va, px_va]), tree_cfg, peer_cfg=tree_cfg
        )
        if sel_out:
            Zc_tr, Zc_va, _, _ = fit_standardize_candidates_no_imputation(ds.X_cand[tr_idx][:, sel_out], w_tr, ds.X_cand[va_idx][:, sel_out])
            X_tr_cd, X_va_cd = np.column_stack([Z0_tr, Zc_tr]), np.column_stack([Z0_va, Zc_va])
        else:
            X_tr_cd, X_va_cd = Z0_tr, Z0_va
        ptr_cd = fit_predict_shallow_tree_control_e03(X_tr_cd, y_vec[tr_idx], w_tr, X_va_cd, tree_cfg, peer_cfg=tree_cfg)

        q_cuts = weighted_quantile_1d(ds.q[tr_idx], w_tr, (0.20, 0.40, 0.60, 0.80))
        q_bins = np.searchsorted(q_cuts, ds.q[va_idx], side="right")
        q_st_l.append(np.asarray([f"{fsplit.val_year}|{t}|Q{b}" for t, b in zip(ds.tfs[va_idx].tolist(), q_bins.tolist())], dtype=str))

        va_l.append(va_idx)
        pv1_l.append(pv1)
        pv1_cd_l.append(pv1_cd)
        pv1_px_l.append(pv1_px)
        psp_l.append(psp)
        psp_cd_l.append(psp_cd)
        psp_px_l.append(psp_px)
        ptr_l.append(ptr)
        ptr_cd_l.append(ptr_cd)
        ptr_px_l.append(ptr_px)

    all_va = np.concatenate(va_l)
    sig_va = ds.signal_close_ts[all_va] if ds.signal_close_ts is not None else np.arange(len(all_va), dtype=np.int64)
    zeros_q70 = [0.5] * len(ds.outer_folds)

    def _auc_gate(sc: np.ndarray, sb: np.ndarray) -> Dict[str, Any]:
        return evaluate_e03_joint_gates_vec(
            years_arr=ds.years[all_va],
            symbols_arr=ds.symbols[all_va],
            wave_ids_arr=ds.wave_ids[all_va],
            event_ids_arr=ds.event_ids[all_va],
            sig_ts_arr=sig_va,
            y_clean_arr=y_vec[all_va],
            is_eb_arr=outcomes.is_early_breakdown[all_va],
            mfe_atr60_arr=outcomes.mfe_atr60_h32[all_va],
            r_h32_arr=outcomes.r_h32[all_va],
            scores_cand=sc,
            scores_base=sb,
            q70_cand_by_fold=zeros_q70,
            q70_base_by_fold=zeros_q70,
            weights_arr=ds.weights[all_va],
            sym30d_arr=ds.sym30d_clusters[all_va],
            cal30d_arr=ds.cal30d_clusters[all_va],
            boot_draws=boot_draws,
            boot_seed=boot_seed,
        )

    pv1_a, pv1_cd_a, pv1_px_a = np.concatenate(pv1_l), np.concatenate(pv1_cd_l), np.concatenate(pv1_px_l)
    psp_a, psp_cd_a, psp_px_a = np.concatenate(psp_l), np.concatenate(psp_cd_l), np.concatenate(psp_px_l)
    ptr_a, ptr_cd_a, ptr_px_a = np.concatenate(ptr_l), np.concatenate(ptr_cd_l), np.concatenate(ptr_px_l)

    g_v1_sh = _auc_gate(pv1_cd_a, pv1_a)
    g_sp_sh = _auc_gate(psp_cd_a, psp_a)
    g_tr_sh = _auc_gate(ptr_cd_a, ptr_a)
    g_v1_px = _auc_gate(pv1_px_a, pv1_a)
    g_sp_px = _auc_gate(psp_px_a, psp_a)
    g_tr_px = _auc_gate(ptr_px_a, ptr_a)

    yv = y_vec[all_va]
    wv = ds.weights[all_va]
    q_st_all = np.concatenate(q_st_l)
    pw_tot, pd_sum, n_st = 0.0, 0.0, 0
    for st in sorted(set(q_st_all.tolist())):
        ms = q_st_all == st
        wp_s = float(np.sum(wv[ms] * yv[ms]))
        wn_s = float(np.sum(wv[ms] * (1.0 - yv[ms])))
        if wp_s > 0.0 and wn_s > 0.0:
            pw = wp_s * wn_s
            pw_tot += pw
            pd_sum += pw * float(weighted_roc_auc_vec(yv[ms], pv1_cd_a[ms], wv[ms]) - weighted_roc_auc_vec(yv[ms], pv1_a[ms], wv[ms]))
            n_st += 1
    within_q5_dauc = (pd_sum / pw_tot) if pw_tot > 0.0 else math.nan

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
    q5_ok = bool(math.isfinite(within_q5_dauc) and within_q5_dauc > 0.0)

    if strong_proxy_hold:
        verdict = "HOLD_STRONG_CONTROL_PROXY_GE_0P005"
    elif not prim["gate"]["marginal_full_g1_promoted"]:
        verdict = "HOLD_V1_UNDERFIT_PROXY_GE_0P005_AND_BELOW_G1" if v1_underfit else "PRIMARY_V1_BELOW_G1_NO_PROMOTION"
    elif not (sp_ok and tr_ok and q5_ok):
        verdict = "HOLD_VOL_UNDERFIT_OR_INSUFFICIENT_STRONG_CONTROL_RETENTION"
    else:
        verdict = "PASS_P1_05_TRUE_MORPHOLOGY_ATTRIBUTION"

    return {
        "v1_shape_delta_auc": d_v1,
        "v1_shape_full_g1_promoted": bool(prim["gate"]["marginal_full_g1_promoted"]),
        "v1_shape_joint_noninferiority_promoted": bool(prim["gate"]["joint_noninferiority_promoted"]),
        "v1_spline_shape_delta_auc": d_sp,
        "v1_spline_retention_ratio": ret_sp,
        "v1_spline_retains_60pct_and_lb_pos": sp_ok,
        "v_vol_tree_shape_delta_auc": d_tr,
        "v_vol_tree_retention_ratio": ret_tr,
        "v_vol_tree_retains_60pct_and_lb_pos": tr_ok,
        "proxy_vs_v1_delta_auc": float(g_v1_px["mean_4yr_delta_auc"]),
        "proxy_vs_v1_spline_delta_auc": float(g_sp_px["mean_4yr_delta_auc"]),
        "proxy_vs_v_vol_tree_delta_auc": float(g_tr_px["mean_4yr_delta_auc"]),
        "v1_underfit_flag_ge_0p005": v1_underfit,
        "strong_control_proxy_hold_flag_ge_0p005": strong_proxy_hold,
        "within_tf_q5_pair_weighted_delta_auc": float(within_q5_dauc),
        "n_comparable_tf_q5_strata": n_st,
        "within_tf_q5_positive": q5_ok,
        "p1_05_attribution_verdict": verdict,
    }


def _compute_pairwise_standardized_residual_corrs(
    y_tr: np.ndarray,
    p_tr: np.ndarray,
    wave_ids_tr: np.ndarray,
    cal30d_tr: np.ndarray,
    max_block_pairs_per_cluster: int = 800,
) -> Tuple[float, int, np.ndarray, np.ndarray, float, int, np.ndarray, np.ndarray]:
    p_c = np.clip(np.asarray(p_tr, dtype=np.float64), 1e-5, 1.0 - 1e-5)
    e = (np.asarray(y_tr, dtype=np.float64) - p_c) / np.sqrt(p_c * (1.0 - p_c))

    w_groups: Dict[str, List[int]] = {}
    for idx, wid in enumerate(wave_ids_tr.tolist()):
        w_groups.setdefault(str(wid), []).append(idx)

    wi_list, wj_list = [], []
    for wid in sorted(w_groups.keys()):
        g = w_groups[wid]
        if len(g) >= 2:
            for a in range(len(g)):
                for b_pos in range(a + 1, len(g)):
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

    b_groups: Dict[str, List[int]] = {}
    for idx, bid in enumerate(cal30d_tr.tolist()):
        b_groups.setdefault(str(bid), []).append(idx)

    bi_list, bj_list = [], []
    for bid in sorted(b_groups.keys()):
        g = b_groups[bid]
        m = len(g)
        if m < 2:
            continue
        cand_a, cand_b = [], []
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

    return rho_wave_obs, int(wi_arr.size), p_c[wi_arr], p_c[wj_arr], rho_block_obs, int(bi_arr.size), p_c[bi_arr], p_c[bj_arr]


def _mehler_hermite_coeffs(p_a: np.ndarray, p_b: np.ndarray, max_order: int = 12) -> np.ndarray:
    if p_a.size == 0:
        return np.zeros(max_order, dtype=np.float64)
    za = ndtri(np.clip(p_a, 1e-6, 1.0 - 1e-6))
    zb = ndtri(np.clip(p_b, 1e-6, 1.0 - 1e-6))
    phi_a = np.exp(-0.5 * za * za) / math.sqrt(2.0 * math.pi)
    phi_b = np.exp(-0.5 * zb * zb) / math.sqrt(2.0 * math.pi)
    denom = np.sqrt(p_a * (1.0 - p_a) * p_b * (1.0 - p_b))
    pref = (phi_a * phi_b) / np.maximum(denom, 1e-12)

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


def cross_fit_v1_baseline_probs_for_v3b_e03(
    ds: PreparedPipelineDatasetE03,
    y_source: np.ndarray,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """Wave-disjoint (`natural_wave_id` overlap == 0) + maturity/time-buffer purged `V1` cross-fitting."""
    n = len(y_source)
    p_out = np.full(n, 0.40, dtype=np.float64)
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
            raise E03ContractError("V3B_CROSSFIT_WAVE_OVERLAP", "Shared natural_wave_id detected in v3B cross-fit!")
        if tr_idx.size < 20 or float(y_source[tr_idx].sum()) <= 0 or float((1.0 - y_source[tr_idx]).sum()) <= 0:
            p_out[va_idx] = float(np.mean(y_source[tr_idx])) if tr_idx.size > 0 else 0.40
            return
        sp, Z_tr = fit_control_design_spec_e03(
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
        Z_va = transform_control_design_spec_e03(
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
            tr_for_16b, tr_for_16a = va_16a, va_16b

        if va_16b.size > 0:
            _fit_score_subset(tr_for_16b, va_16b)
        if va_16a.size > 0:
            _fit_score_subset(tr_for_16a, va_16a)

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

    return np.clip(p_out, 1e-5, 1.0 - 1e-5), {
        "n_splits_executed": n_splits_executed,
        "total_boundary_rows_purged": total_purged_rows,
        "zero_shared_natural_wave_id": zero_wave_overlap,
        "zero_maturity_or_embargo_breach": zero_time_breach,
    }


def calibrate_v3b_latent_shares_from_binary_residuals_e03(
    ds: PreparedPipelineDatasetE03,
    y_source: np.ndarray,
    p_hat: np.ndarray,
    *,
    max_train_year: int = 2019,
) -> Dict[str, Any]:
    tr_m = ds.years <= int(max_train_year)
    if int(tr_m.sum()) < 40:
        raise E03ContractError("INSUFFICIENT_TRAIN_ROWS_FOR_V3B_ICC", f"Only {int(tr_m.sum())} train rows")

    rho_w_obs, n_w_pairs, pw_a, pw_b, rho_b_obs, n_b_pairs, pb_a, pb_b = _compute_pairwise_standardized_residual_corrs(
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
        "mehler_predicted_binary_corr_wave": round(fit_rho_w, 6),
        "mehler_predicted_binary_corr_block": round(fit_rho_b, 6),
        "shares_sum_to_1": abs((v_wave + v_block + v_indiv) - 1.0) <= 1e-12,
    }


def verify_v3b_dependency_reproduction_e03(
    ds: PreparedPipelineDatasetE03,
    p_clean_hat: np.ndarray,
    p_eb_hat: np.ndarray,
    icc_cal: Mapping[str, Any],
    *,
    n_check_draws: int = 25,
    seed: int = 20261216,
    max_train_year: int = 2019,
    corr_tol: float = 0.06,
    baserate_tol: float = 0.04,
) -> Dict[str, Any]:
    vw = float(icc_cal["calibrated_latent_v_wave"])
    vb = float(icc_cal["calibrated_latent_v_block"])
    tr_m = ds.years <= int(max_train_year)

    sim_w_corrs, sim_b_corrs, sim_brs, sim_ebs = [], [], [], []
    for d_i in range(n_check_draws):
        out_s = draw_v3b_coupled_4state_path_null(
            ds, p_clean_hat, p_eb_hat, int(seed) + 104729 * (d_i + 1), v_wave=vw, v_block=vb
        )
        rw, _, _, _, rb, _, _, _ = _compute_pairwise_standardized_residual_corrs(
            out_s.y_clean[tr_m], p_clean_hat[tr_m], ds.wave_ids[tr_m], ds.cal30d_clusters[tr_m]
        )
        sim_w_corrs.append(rw)
        sim_b_corrs.append(rb)
        sim_brs.append(float(np.mean(out_s.y_clean[tr_m])))
        sim_ebs.append(float(np.mean(out_s.is_early_breakdown[tr_m])))

    target_w = max(0.0, float(icc_cal["observed_binary_residual_corr_wave"]))
    target_b = max(0.0, float(icc_cal["observed_binary_residual_corr_block"]))
    target_br = float(np.mean(p_clean_hat[tr_m]))

    mean_w = float(np.mean(sim_w_corrs))
    mean_b = float(np.mean(sim_b_corrs))
    mean_br = float(np.mean(sim_brs))
    mean_eb = float(np.mean(sim_ebs))

    w_err = abs(mean_w - target_w)
    b_err = abs(mean_b - target_b)
    br_err = abs(mean_br - target_br)
    ok = bool(w_err <= corr_tol and b_err <= corr_tol and br_err <= baserate_tol)

    return {
        "n_check_draws": int(n_check_draws),
        "target_train_clean_advance_rate": round(target_br, 6),
        "reproduced_mean_clean_advance_rate": round(mean_br, 6),
        "reproduced_mean_early_breakdown_rate": round(mean_eb, 6),
        "base_rate_abs_err": round(br_err, 6),
        "target_nonneg_wave_binary_corr": round(target_w, 6),
        "reproduced_mean_wave_binary_corr": round(mean_w, 6),
        "wave_corr_abs_err": round(w_err, 6),
        "target_nonneg_block_binary_corr": round(target_b, 6),
        "reproduced_mean_block_binary_corr": round(mean_b, 6),
        "block_corr_abs_err": round(b_err, 6),
        "dependency_reproduced_ok": ok,
        "status": "OK" if ok else "HOLD_DEPENDENCY_NOT_REPRODUCED",
    }
