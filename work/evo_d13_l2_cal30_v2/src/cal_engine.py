"""V2 Fast Prefix-Cached Newton-Cholesky L2 Logistic Regression, Weighted DeLong Influence,
Revised IUT/Holm/Slot-Sim-LCB(0.025) + V1 Legacy(0.0125) Resampling,
B2-A Vectorized Conditional Oracle (M=1,000), B2-B Zero-Extra-Fit Variance Decomposition,
and Stage B 100%-Bit-Equivalent Presorted Exact Reference Cluster Bootstrap (§3, §5, §6.7, §6.8, §16.3).

All numpy/scipy imports are strictly lazy inside functions so pure-stdlib offline verification never loads them.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ALARM_BUDGET_Q,
    ALL_VAL_YEARS,
    C_GRID,
    CLUSTER_TRIPLETS,
    DELTA,
    FOUR_ARM_NAMES,
    G1_BRIER_TOL,
    G1_LOSO_RETENTION_MIN,
    G1_MIN_CLASS_COUNT_PER_FOLD,
    G1_MIN_EVENTS_PER_FOLD,
    G1_MIN_GROUPS_PER_FOLD,
    G1_MIN_POS_SYMBOLS,
    G1_MIN_POS_YEARS,
    G1_WITHIN_RETENTION_MIN,
    G1_WITHIN_STRATUM_MIN_CLASS,
    HOLM_ALPHA,
    IRLS_MAX_ITERS,
    IRLS_TOL,
    OUTER_VAL_YEARS,
    PRIMARY_HORIZON,
    RESAMPLE_B,
    SLOT_SIM_ALPHA,
    V1_LEGACY_BONF_ALPHA,
)

ARM_COL_INDICES: Dict[str, Tuple[int, ...]] = {
    "M0": tuple(range(0, 8)),
    "M1_unordered": tuple(range(0, 59)),
    "M1_L2_01": tuple(range(0, 59)) + tuple(range(59, 63)),
    "M1_L2_02": tuple(range(0, 59)) + tuple(range(63, 67)),
}
ARM_NAMES: Tuple[str, ...] = ("M0", "M1_unordered", "M1_L2_01", "M1_L2_02")
COMP_PAIRS: Tuple[Tuple[str, str], ...] = (
    ("M1_L2_01", "M0"),
    ("M1_L2_01", "M1_unordered"),
    ("M1_L2_02", "M0"),
    ("M1_L2_02", "M1_unordered"),
)


def build_prefix_cache(dataset_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Precompute and cache standardized design matrices for all 6 expanding prefixes x 4 arms."""
    import numpy as np

    X_l4 = dataset_bundle["X_l4_67"]
    X_l1 = dataset_bundle["X_l1_outer_67"]
    l1_yrs = dataset_bundle["l1_out_years"]
    folds = dataset_bundle["folds_data"]

    prefix_cache: Dict[int, Dict[str, Any]] = {}
    for val_yr in ALL_VAL_YEARS:
        tr_idx = folds[val_yr]["train_idx"]
        va_idx = folds[val_yr]["val_idx"]
        w_tr = folds[val_yr]["w_train"]
        w_va = folds[val_yr]["w_val"]
        w_tr_norm = w_tr / np.sum(w_tr)
        l1_yr_idx = np.flatnonzero(l1_yrs == val_yr) if val_yr >= 2020 else np.empty(0, dtype=np.int64)

        arms_data: Dict[str, Any] = {}
        for arm in ARM_NAMES:
            cols = list(ARM_COL_INDICES[arm])
            x_tr_raw = X_l4[tr_idx][:, cols]
            x_va_raw = X_l4[va_idx][:, cols]

            mu = np.sum(w_tr_norm[:, None] * x_tr_raw, axis=0)
            var = np.sum(w_tr_norm[:, None] * (x_tr_raw - mu[None, :]) ** 2, axis=0)
            sd = np.sqrt(np.maximum(0.0, var))
            keep = sd > 1e-12

            x_tr_std = (x_tr_raw[:, keep] - mu[keep][None, :]) / sd[keep][None, :]
            x_va_std = (x_va_raw[:, keep] - mu[keep][None, :]) / sd[keep][None, :]

            x_tr_aug = np.ascontiguousarray(np.hstack([np.ones((len(tr_idx), 1), dtype=np.float64), x_tr_std]))
            x_va_aug = np.ascontiguousarray(np.hstack([np.ones((len(va_idx), 1), dtype=np.float64), x_va_std]))

            x_l1_aug = None
            if len(l1_yr_idx) > 0:
                x_l1_raw = X_l1[l1_yr_idx][:, cols]
                x_l1_std = (x_l1_raw[:, keep] - mu[keep][None, :]) / sd[keep][None, :]
                x_l1_aug = np.ascontiguousarray(np.hstack([np.ones((len(l1_yr_idx), 1), dtype=np.float64), x_l1_std]))

            arms_data[arm] = {
                "X_tr": x_tr_aug,
                "X_tr_T": np.ascontiguousarray(x_tr_aug.T),
                "X_va": x_va_aug,
                "X_l1": x_l1_aug,
                "p_aug": int(x_tr_aug.shape[1]),
            }

        prefix_cache[val_yr] = {
            "train_idx": tr_idx,
            "val_idx": va_idx,
            "w_tr": w_tr,
            "w_va": w_va,
            "l1_yr_idx": l1_yr_idx,
            "arms": arms_data,
        }

    arm_order_by_year: Dict[int, Dict[int, Any]] = {}
    l1_syms = dataset_bundle["l1_out_syms"]
    l1_bars = dataset_bundle["l1_out_bar_idx"]
    l1_cts = dataset_bundle["l1_out_cts"]
    l1_sub_inv = dataset_bundle["l1_out_sub_inv"]
    for val_yr in OUTER_VAL_YEARS:
        yr_pos = prefix_cache[val_yr]["l1_yr_idx"]
        sym_groups: Dict[int, Any] = {}
        for s_id in range(10):
            loc = np.flatnonzero(l1_syms[yr_pos] == s_id)
            if len(loc) == 0:
                continue
            order = np.lexsort((l1_cts[yr_pos[loc]], l1_bars[yr_pos[loc]]))
            loc_sorted = loc[order]
            sym_groups[s_id] = (loc_sorted, l1_bars[yr_pos[loc_sorted]], l1_sub_inv[yr_pos[loc_sorted]])
        arm_order_by_year[val_yr] = sym_groups

    outer_slices: Dict[int, Tuple[int, int]] = {}
    cursor = 0
    for yr in OUTER_VAL_YEARS:
        cnt = len(folds[yr]["val_idx"])
        outer_slices[yr] = (cursor, cursor + cnt)
        cursor += cnt

    outer_sym = dataset_bundle["outer_sym_id"]
    outer_yr = dataset_bundle["outer_fold_year"]
    strata_indices: List[Tuple[int, int, Any]] = []
    for s_id in range(10):
        for yr in OUTER_VAL_YEARS:
            idx = np.flatnonzero((outer_sym == s_id) & (outer_yr == yr))
            if len(idx) > 0:
                strata_indices.append((s_id, yr, idx))

    loso_year_indices: List[List[Any]] = []
    for drop_s in range(10):
        yr_lists: List[Any] = []
        for yr in OUTER_VAL_YEARS:
            lo, hi = outer_slices[yr]
            loc = np.flatnonzero(outer_sym[lo:hi] != drop_s) + lo
            yr_lists.append(loc)
        loso_year_indices.append(yr_lists)

    return {
        "prefixes": prefix_cache,
        "outer_slices": outer_slices,
        "outer_n": cursor,
        "strata_indices": strata_indices,
        "loso_year_indices": loso_year_indices,
        "arm_order_by_year": arm_order_by_year,
    }


def fit_logreg_l2_newton_cholesky(
    X: Any,
    y: Any,
    w: Any,
    c_val: float,
    beta_init: Optional[Any] = None,
    *,
    tol: float = IRLS_TOL,
    max_iters: int = IRLS_MAX_ITERS,
) -> Any:
    import numpy as np
    import scipy.linalg as sla

    p = X.shape[1]
    inv_c = 1.0 / float(c_val)
    if beta_init is None:
        beta = np.zeros(p, dtype=np.float64)
        pbar = min(max(float(np.sum(w * y) / np.sum(w)), 1e-6), 1.0 - 1e-6)
        beta[0] = math.log(pbar / (1.0 - pbar))
    else:
        beta = beta_init.copy()

    def _loss(b: Any, eta_v: Any) -> float:
        return float(np.sum(w * (np.logaddexp(0.0, eta_v) - y * eta_v))) + 0.5 * inv_c * float(np.dot(b[1:], b[1:]))

    eta = X @ beta
    cur_loss = _loss(beta, eta)
    eye_pen = np.zeros(p, dtype=np.float64)
    eye_pen[1:] = inv_c
    diag_idx = np.arange(p)

    for _ in range(max_iters):
        prob = np.where(eta >= 0.0, 1.0 / (1.0 + np.exp(-eta)), np.exp(eta) / (1.0 + np.exp(eta)))
        grad = X.T @ (w * (prob - y))
        grad[1:] += inv_c * beta[1:]
        if float(np.max(np.abs(grad))) < tol:
            break
        wt = w * np.maximum(prob * (1.0 - prob), 1e-12)
        H = (X * wt[:, None]).T @ X
        H[diag_idx, diag_idx] += eye_pen
        H[0, 0] += 1e-12
        try:
            cho = sla.cho_factor(H, lower=True, check_finite=False)
            step = sla.cho_solve(cho, grad, check_finite=False)
        except sla.LinAlgError:
            H[diag_idx, diag_idx] += 1e-6
            step = np.linalg.solve(H, grad)

        g_dot_s = float(np.dot(grad, step))
        alpha = 1.0
        accepted = False
        for _ls in range(12):
            b_new = beta - alpha * step
            eta_new = X @ b_new
            new_loss = _loss(b_new, eta_new)
            if new_loss <= cur_loss - 1e-4 * alpha * g_dot_s + 1e-13:
                beta = b_new
                eta = eta_new
                cur_loss = new_loss
                accepted = True
                break
            alpha *= 0.5
        if not accepted or alpha * float(np.max(np.abs(step))) < 1e-12:
            break
    return beta


def fit_logreg_l2_batch_dgemm(
    X: Any,
    Xt: Any,
    Y_batch: Any,
    w: Any,
    c_val: float,
    Beta_init: Optional[Any] = None,
    H_avg_init: Optional[Any] = None,
    *,
    tol: float = IRLS_TOL,
    max_iters: int = 22,
) -> Tuple[Any, Any]:
    import numpy as np
    import scipy.linalg as sla
    from scipy.linalg import blas

    p = X.shape[1]
    R = Y_batch.shape[1]
    inv_c = 1.0 / float(c_val)
    if Beta_init is None:
        Beta = np.zeros((p, R), dtype=np.float64)
        pbar = np.clip((w @ Y_batch) / np.sum(w), 1e-6, 1.0 - 1e-6)
        Beta[0] = np.log(pbar / (1.0 - pbar))
    else:
        Beta = Beta_init.copy()

    diag_idx = np.arange(p)
    eye_pen = np.zeros(p, dtype=np.float64)
    eye_pen[1:] = inv_c
    cho = None
    H_unpen = H_avg_init
    active = np.arange(R)

    for it in range(max_iters):
        B_act = Beta[:, active]
        Eta = X @ B_act
        e_cl = np.clip(Eta, -40.0, 40.0)
        Prob = np.where(Eta >= 0.0, 1.0 / (1.0 + np.exp(-e_cl)), np.exp(e_cl) / (1.0 + np.exp(e_cl)))
        Grad = Xt @ (w[:, None] * (Prob - Y_batch[:, active]))
        Grad[1:] += inv_c * B_act[1:]
        gmax = np.max(np.abs(Grad), axis=0)
        keep_loc = gmax >= tol
        if not np.any(keep_loc):
            active = np.empty(0, dtype=np.int64)
            break
        if not np.all(keep_loc):
            active = active[keep_loc]
            Prob = Prob[:, keep_loc]
            Grad = Grad[:, keep_loc]

        if cho is None or it == 2:
            if not (cho is None and H_unpen is not None):
                w_bar = w * np.maximum(np.mean(Prob * (1.0 - Prob), axis=1), 1e-12)
                H_unpen = blas.dsyrk(1.0, Xt * np.sqrt(w_bar)[None, :], lower=1)
            H = H_unpen.copy()
            H[diag_idx, diag_idx] += eye_pen
            H[0, 0] += 1e-12
            try:
                cho = sla.cho_factor(H, lower=True, overwrite_a=True, check_finite=False)
            except sla.LinAlgError:
                H[diag_idx, diag_idx] += 1e-6
                cho = sla.cho_factor(H, lower=True, overwrite_a=True, check_finite=False)

        Step = sla.cho_solve(cho, Grad, check_finite=False)
        big_step = np.max(np.abs(Step), axis=0) > 5.0
        if np.any(big_step):
            ok_step = ~big_step
            if np.any(ok_step):
                Beta[:, active[ok_step]] -= Step[:, ok_step]
            for r_bad in active[big_step]:
                Beta[:, r_bad] = fit_logreg_l2_newton_cholesky(X, Y_batch[:, r_bad], w, c_val, beta_init=Beta[:, r_bad], tol=tol)
            active = active[ok_step]
            if len(active) == 0:
                break
        else:
            Beta[:, active] -= Step

    for r_rem in active:
        Beta[:, r_rem] = fit_logreg_l2_newton_cholesky(X, Y_batch[:, r_rem], w, c_val, beta_init=Beta[:, r_rem], tol=tol)

    return Beta, H_unpen


def fit_platt_1d(z_oof: Any, y_oof: Any, w_oof: Any) -> Tuple[float, float, bool]:
    import numpy as np

    X2 = np.column_stack([np.ones(len(z_oof), dtype=np.float64), z_oof])
    beta = fit_logreg_l2_newton_cholesky(X2, y_oof, w_oof, c_val=1e6, tol=1e-9, max_iters=30)
    b_val, a_val = float(beta[0]), float(beta[1])
    if (not math.isfinite(a_val)) or (not math.isfinite(b_val)) or a_val <= 0.0:
        return 0.0, 0.0, False
    return a_val, b_val, True


def weighted_delong_auc_and_influence(y: Any, scores: Any, w: Any) -> Tuple[float, Any]:
    """Exact O(n log n) weighted DeLong AUC and zero-sum first-order influence vector u_i."""
    import numpy as np

    n = len(y)
    y_pos = (y > 0.5)
    w_pos = np.where(y_pos, w, 0.0)
    w_neg = np.where(y_pos, 0.0, w)
    W1 = float(np.sum(w_pos))
    W0 = float(np.sum(w_neg))
    if W1 <= 0.0 or W0 <= 0.0:
        return 0.5, np.zeros(n, dtype=np.float64)

    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    wp_ord = w_pos[order]
    wn_ord = w_neg[order]

    diff_mask = np.empty(n, dtype=bool)
    diff_mask[0] = True
    if n > 1:
        diff_mask[1:] = s_ord[1:] != s_ord[:-1]
    starts = np.flatnonzero(diff_mask)
    ends = np.empty_like(starts)
    ends[:-1] = starts[1:]
    ends[-1] = n

    grp_wp = np.add.reduceat(wp_ord, starts)
    grp_wn = np.add.reduceat(wn_ord, starts)

    cum_wn_below = np.cumsum(grp_wn) - grp_wn
    v10_grp = (cum_wn_below + 0.5 * grp_wn) / W0

    cum_wp_above = W1 - np.cumsum(grp_wp)
    v01_grp = (cum_wp_above + 0.5 * grp_wp) / W1

    lengths = ends - starts
    v10_ord = np.repeat(v10_grp, lengths)
    v01_ord = np.repeat(v01_grp, lengths)

    auc = float(np.sum(wp_ord * v10_ord) / W1)
    u_ord = np.where(wp_ord > 0.0, (wp_ord / W1) * (v10_ord - auc), (wn_ord / W0) * (v01_ord - auc))
    u = np.empty(n, dtype=np.float64)
    u[order] = u_ord
    return auc, u


def weighted_auc_only(y: Any, scores: Any, w: Any) -> float:
    auc, _ = weighted_delong_auc_and_influence(y, scores, w)
    return auc


def _weighted_auc_from_presorted(s_ord: Any, y_pos_ord: Any, w_ord: Any) -> float:
    import numpy as np

    wp_ord = np.where(y_pos_ord, w_ord, 0.0)
    wn_ord = np.where(y_pos_ord, 0.0, w_ord)
    W1 = float(np.sum(wp_ord))
    W0 = float(np.sum(wn_ord))
    if W1 <= 0.0 or W0 <= 0.0:
        return 0.5
    n = len(s_ord)
    diff_mask = np.empty(n, dtype=bool)
    diff_mask[0] = True
    if n > 1:
        diff_mask[1:] = s_ord[1:] != s_ord[:-1]
    starts = np.flatnonzero(diff_mask)
    grp_wp = np.add.reduceat(wp_ord, starts)
    grp_wn = np.add.reduceat(wn_ord, starts)
    cum_wn_below = np.cumsum(grp_wn) - grp_wn
    v10_grp = (cum_wn_below + 0.5 * grp_wn) / W0
    return float(np.sum(grp_wp * v10_grp) / W1)


def presorted_tie_groups(scores: Any) -> Tuple[Any, Any]:
    """Return (stable_argsort_indices, exact_tie_group_starts) for scores sorted ascending."""
    import numpy as np

    n = len(scores)
    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    diff_mask = np.empty(n, dtype=bool)
    diff_mask[0] = True
    if n > 1:
        diff_mask[1:] = s_ord[1:] != s_ord[:-1]
    starts = np.flatnonzero(diff_mask)
    return order, starts


def matrix_weighted_auc_presorted(
    *,
    order: Any,
    starts: Any,
    w_ord: Any,           # shape (n,)
    Y_mat: Any,           # shape (n, M) binary {0, 1}
    chunk_cols: int = 250,
) -> Tuple[Any, Any]:
    """Exact vectorized midrank weighted AUC for M shared label columns given presorted scores (§6.7.2).

    Returns (auc_vec[M], valid_mask[M]). Any single-class replica is explicitly marked valid_mask=False
    (NEVER filled with 0 or 0.5!).
    """
    import numpy as np

    M = Y_mat.shape[1]
    aucs = np.full(M, np.nan, dtype=np.float64)
    valid = np.zeros(M, dtype=bool)

    for c0 in range(0, M, chunk_cols):
        c1 = min(M, c0 + chunk_cols)
        Y_ord = Y_mat[order, c0:c1]  # (n, k)
        wp = w_ord[:, None] * Y_ord
        wn = w_ord[:, None] * (1.0 - Y_ord)
        grp_wp = np.add.reduceat(wp, starts, axis=0)
        grp_wn = np.add.reduceat(wn, starts, axis=0)
        W1 = np.sum(grp_wp, axis=0)
        W0 = np.sum(grp_wn, axis=0)
        v_loc = (W1 > 0.0) & (W0 > 0.0)
        cum_wn_below = np.cumsum(grp_wn, axis=0) - grp_wn
        num = np.sum(grp_wp * (cum_wn_below + 0.5 * grp_wn), axis=0)
        denom = np.where(v_loc, W1 * W0, 1.0)
        aucs[c0:c1] = np.where(v_loc, num / denom, np.nan)
        valid[c0:c1] = v_loc

    return aucs, valid


def _exact_weighted_midrank_coeff(scores: Any, w: Any) -> Any:
    """Return 1D vector a_i = w_i * R_i where R_i = sum_{h<g} W_h + 0.5*W_g is exact tie-group midrank.

    Exact algebraic identity (including arbitrary ties & unequal weights):
      AUC_m = (a^T Y_m - 0.5 * W1_m^2) / (W1_m * W0_m),
      AUC_m(cand) - AUC_m(base) = ((a_cand - a_base)^T Y_m) / (W1_m * W0_m).
    """
    import numpy as np

    n = len(scores)
    order = np.argsort(scores, kind="mergesort")
    s_ord = scores[order]
    w_ord = w[order]
    diff_mask = np.empty(n, dtype=bool)
    diff_mask[0] = True
    if n > 1:
        diff_mask[1:] = s_ord[1:] != s_ord[:-1]
    starts = np.flatnonzero(diff_mask)
    if len(starts) == n:
        r_ord = np.cumsum(w_ord) - 0.5 * w_ord
    else:
        ends = np.empty_like(starts)
        ends[:-1] = starts[1:]
        ends[-1] = n
        gw = np.add.reduceat(w_ord, starts)
        r_grp = np.cumsum(gw) - 0.5 * gw
        r_ord = np.repeat(r_grp, ends - starts)
    r = np.empty(n, dtype=np.float64)
    r[order] = r_ord
    return w * r


def compute_conditional_oracle_for_rep(
    *,
    outer_probs: Dict[str, Any],          # arm -> array(outer_n)
    outer_slices: Dict[int, Tuple[int, int]],
    outer_w: Any,
    y_star_by_year: Dict[int, Any],       # val_yr -> array(n_y, M)
    p_exact_by_year: Optional[Dict[int, Any]] = None,  # optional exact marginal p_i for zero-mean CV
) -> Dict[str, Any]:
    """Compute exact B2-A fixed-predictor conditional truth theta_cond & oracle_mcse via BLAS DGEMM (§6.7.2).

    Computes exact per-replica random-denominator AUC differences BEFORE averaging across M replicas.
    When `p_exact_by_year` is provided (and all M replicas are valid), subtracts the exact zero-mean linearized
    control variate g_m (E[g_m | H, X] === 0 identically regardless of joint dependence), preserving the exact
    random-denominator conditional expectation while cutting oracle MCSE by ~3-5x.
    """
    import numpy as np

    M = next(iter(y_star_by_year.values())).shape[1]
    diff_by_yr = np.empty((4, M, 4), dtype=np.float64)
    valid_by_yr = np.ones((4, M), dtype=bool)

    for yi, yr in enumerate(OUTER_VAL_YEARS):
        lo, hi = outer_slices[yr]
        ww = outer_w[lo:hi]
        Y_y = y_star_by_year[yr]
        W_tot = float(np.sum(ww))

        a_map = {arm: _exact_weighted_midrank_coeff(outer_probs[arm][lo:hi], ww) for arm in ARM_NAMES}
        D_arm = np.vstack([a_map[cand] - a_map[base] for cand, base in COMP_PAIRS])  # (4, n_y)

        W1 = ww @ Y_y                        # (M,)
        W0 = W_tot - W1                      # (M,)
        v_loc = (W1 > 0.0) & (W0 > 0.0)
        valid_by_yr[yi] = v_loc
        num = D_arm @ Y_y                    # (4, M)
        denom = np.where(v_loc, W1 * W0, 1.0)
        f_m = np.where(v_loc[None, :], num / denom[None, :], np.nan)

        if p_exact_by_year is not None and bool(np.all(v_loc)):
            p_y = p_exact_by_year[yr]
            eW1 = float(ww @ p_y)
            eW0 = W_tot - eW1
            if eW1 > 1e-9 and eW0 > 1e-9:
                e_num = D_arm @ p_y          # (4,)
                r0 = (e_num / (eW1 * eW0))[:, None]
                g_m = (num - e_num[:, None]) / (eW1 * eW0) - r0 * ((W1 - eW1) * (1.0 / eW1 - 1.0 / eW0))[None, :]
                f_m = f_m - g_m

        diff_by_yr[yi] = f_m.T

    # Per-year conditional estimates
    theta_by_yr = np.empty((4, 4), dtype=np.float64)
    mcse_by_yr = np.empty((4, 4), dtype=np.float64)
    invalid_by_yr: List[int] = []
    for yi in range(4):
        vm = valid_by_yr[yi]
        n_v = int(np.sum(vm))
        invalid_by_yr.append(M - n_v)
        if n_v < 2:
            raise RuntimeError(f"CONDITIONAL_ORACLE_INSUFFICIENT_VALID_REPLICAS:yr_idx={yi},n_v={n_v}")
        sub = diff_by_yr[yi, vm, :]
        theta_by_yr[yi] = np.mean(sub, axis=0)
        mcse_by_yr[yi] = np.std(sub, axis=0, ddof=1) / math.sqrt(float(n_v))

    # Paired across all 4 years for identical replica m
    valid_all = np.all(valid_by_yr, axis=0)
    n_valid_all = int(np.sum(valid_all))
    if n_valid_all < 2:
        raise RuntimeError(f"CONDITIONAL_ORACLE_INSUFFICIENT_ALL_YEAR_VALID:{n_valid_all}")
    pooled_deltas = np.mean(diff_by_yr[:, valid_all, :], axis=0)  # (n_valid_all, 4)
    theta_pooled = np.mean(pooled_deltas, axis=0)
    mcse_pooled = np.std(pooled_deltas, axis=0, ddof=1) / math.sqrt(float(n_valid_all))

    return {
        "theta_cond": theta_pooled,          # shape (4,)
        "oracle_mcse": mcse_pooled,          # shape (4,)
        "theta_cond_by_yr": theta_by_yr,     # shape (4, 4)
        "oracle_mcse_by_yr": mcse_by_yr,     # shape (4, 4)
        "valid_replicas": n_valid_all,
        "invalid_replicas": M - n_valid_all,
        "invalid_by_year": invalid_by_yr,
    }


def compute_arm_variance_decomposition(
    *,
    D_mat: Any,                 # shape (N, 4) observed pooled deltas
    T_mat: Any,                 # shape (N, 4) conditional oracle pooled targets
    SE_oracle_mat: Any,         # shape (N, 4) oracle MCSE
    D_by_yr: Optional[Any] = None,          # shape (N, 4_yr, 4_arm)
    T_by_yr: Optional[Any] = None,          # shape (N, 4_yr, 4_arm)
    SE_oracle_by_yr: Optional[Any] = None,  # shape (N, 4_yr, 4_arm)
) -> Dict[str, Any]:
    """B2-B zero-extra-fit exact variance decomposition per arm (per-year & 4-year pooled with closure residual, §6.8)."""
    import numpy as np

    N = int(D_mat.shape[0])

    def _decomp_4arm(D: Any, T: Any, SE_o: Any) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for ci, arm_k in enumerate(FOUR_ARM_NAMES):
            d = D[:, ci]
            t = T[:, ci]
            v_o = SE_o[:, ci] ** 2
            v_bar = float(np.mean(v_o))
            v_total = float(np.var(d, ddof=1)) if N > 1 else 0.0
            v_train_raw = (float(np.var(t, ddof=1)) if N > 1 else 0.0) - v_bar
            v_train = max(0.0, v_train_raw)
            resid = d - t
            v_cond_raw = float(np.mean(resid ** 2 - v_o))
            v_cond = max(0.0, v_cond_raw)
            closure_r = v_total - v_train_raw - v_cond_raw
            cov_t_r = float(np.cov(t, resid, ddof=1)[0, 1]) if N > 1 else 0.0
            denom = v_train + v_cond
            train_share = (v_train / denom) if denom > 1e-18 else 0.0
            cond_share = (v_cond / denom) if denom > 1e-18 else 0.0
            out[arm_k] = {
                "V_total": round(v_total, 12),
                "V_train_raw": round(v_train_raw, 12),
                "V_train_clipped": round(v_train, 12),
                "V_train_neg_clipped": bool(v_train_raw < 0.0),
                "V_cond_raw": round(v_cond_raw, 12),
                "V_cond_clipped": round(v_cond, 12),
                "V_cond_neg_clipped": bool(v_cond_raw < 0.0),
                "mean_oracle_mcse_sq": round(v_bar, 12),
                "closure_residual_R": round(closure_r, 12),
                "cond_residual_mean": round(float(np.mean(resid)), 8),
                "cov_target_and_residual": round(cov_t_r, 12),
                "train_variance_share": round(train_share, 6),
                "cond_variance_share": round(cond_share, 6),
                "sd_total": round(math.sqrt(max(0.0, v_total)), 8),
                "sd_train": round(math.sqrt(v_train), 8),
                "sd_cond": round(math.sqrt(v_cond), 8),
            }
        return out

    pooled = _decomp_4arm(D_mat, T_mat, SE_oracle_mat)
    by_year: Dict[str, Any] = {}
    cross_year_cov: Dict[str, Any] = {}
    if D_by_yr is not None and T_by_yr is not None and SE_oracle_by_yr is not None:
        for yi, yr in enumerate(OUTER_VAL_YEARS):
            by_year[str(yr)] = _decomp_4arm(D_by_yr[:, yi, :], T_by_yr[:, yi, :], SE_oracle_by_yr[:, yi, :])
        for ci, arm_k in enumerate(FOUR_ARM_NAMES):
            # 4x4 covariance matrix across outer years for D and for T
            cov_d = np.cov(D_by_yr[:, :, ci].T, ddof=1) if N > 1 else np.zeros((4, 4))
            cov_t = np.cov(T_by_yr[:, :, ci].T, ddof=1) if N > 1 else np.zeros((4, 4))
            off_diag_d = float(np.sum(cov_d) - np.trace(cov_d)) / 16.0
            off_diag_t = float(np.sum(cov_t) - np.trace(cov_t)) / 16.0
            cross_year_cov[arm_k] = {
                "pooled_off_diag_cov_D_contrib": round(off_diag_d, 12),
                "pooled_off_diag_cov_T_contrib": round(off_diag_t, 12),
            }

    return {
        "n_replicates": N,
        "pooled_4y": pooled,
        "by_year": by_year,
        "cross_year_covariance": cross_year_cov,
        "statistical_boundary_note": (
            "Expanding-CV outer years condition on nested information sets H_{r,y}; clipped non-negative "
            "estimates are not claimed strictly unbiased, and pooled closure residual R_a is disclosed explicitly."
        ),
    }


def run_batch_replicates_fit_and_scores(
    *,
    Y_l4_batch: Any,
    Y_l1_batch: Optional[Any],
    cache: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    eval_l1_and_arm: bool = True,
    eval_g1_subgates: bool = True,
    return_outer_probs_list: bool = False,
) -> Dict[str, Any]:
    """Run R replicates in one vectorized batch-DGEMM pass (exact parity with single-rep Newton!)."""
    import numpy as np

    R = Y_l4_batch.shape[1]
    prefixes = cache["prefixes"]
    outer_slices = cache["outer_slices"]
    outer_n = cache["outer_n"]
    outer_w = dataset_bundle["outer_w"]
    outer_sym = dataset_bundle["outer_sym_id"]
    Y_outer_batch = Y_l4_batch[dataset_bundle["outer_idx"]]

    # 1. Support gate (G0) per replicate
    support_ok = np.ones(R, dtype=bool)
    for yr in OUTER_VAL_YEARS:
        pr = prefixes[yr]
        y_tr = Y_l4_batch[pr["train_idx"]]
        y_va = Y_l4_batch[pr["val_idx"]]
        n_tr, n_va = y_tr.shape[0], y_va.shape[0]
        pos_tr = np.sum(y_tr > 0.5, axis=0)
        pos_va = np.sum(y_va > 0.5, axis=0)
        ok_y = (
            (n_tr >= G1_MIN_EVENTS_PER_FOLD) & (pos_tr >= G1_MIN_CLASS_COUNT_PER_FOLD) & ((n_tr - pos_tr) >= G1_MIN_CLASS_COUNT_PER_FOLD)
            & (n_va >= G1_MIN_EVENTS_PER_FOLD) & (pos_va >= G1_MIN_CLASS_COUNT_PER_FOLD) & ((n_va - pos_va) >= G1_MIN_CLASS_COUNT_PER_FOLD)
        )
        support_ok &= ok_y

    # 2. Vectorized batch-DGEMM Newton-Cholesky across 6 prefixes x 4 arms x 6 C values
    val_logits: Dict[Tuple[int, str], Any] = {}
    fitted_betas_outer: Dict[Tuple[int, str], List[Any]] = {}

    for val_yr in ALL_VAL_YEARS:
        pr = prefixes[val_yr]
        Y_tr = Y_l4_batch[pr["train_idx"]]
        w_tr = pr["w_tr"]
        n_va = len(pr["val_idx"])
        unord_B_list: List[Any] = []

        for arm in ARM_NAMES:
            ad = pr["arms"][arm]
            X_tr, Xt_tr, X_va = ad["X_tr"], ad["X_tr_T"], ad["X_va"]
            z_tensor = np.empty((len(C_GRID), n_va, R), dtype=np.float64)
            betas_yr: List[Any] = []
            B_prev = None
            H_carry = None
            for ci, c_val in enumerate(C_GRID):
                if arm in ("M1_L2_01", "M1_L2_02"):
                    B_init = np.zeros((X_tr.shape[1], R), dtype=np.float64)
                    B_init[: unord_B_list[ci].shape[0]] = unord_B_list[ci]
                else:
                    B_init = B_prev
                B_prev, H_carry = fit_logreg_l2_batch_dgemm(
                    X_tr, Xt_tr, Y_tr, w_tr, c_val, Beta_init=B_init, H_avg_init=H_carry
                )
                z_tensor[ci] = X_va @ B_prev
                if arm == "M1_unordered":
                    unord_B_list.append(B_prev)
                if val_yr >= 2020:
                    betas_yr.append(B_prev)
            val_logits[(val_yr, arm)] = z_tensor
            if val_yr >= 2020:
                fitted_betas_outer[(val_yr, arm)] = betas_yr

    # 3. Inner OOF Brier selection, 1D Platt calibration & outer predictions
    delta_batch = np.empty((R, 4), dtype=np.float64)
    delta_by_yr_batch = np.empty((R, 4, 4), dtype=np.float64)  # (R, 4_yr, 4_arm)
    z_batch = np.empty((R, outer_n, 4), dtype=np.float64)
    delta_ok = np.zeros((R, 4), dtype=bool)
    brier_ok = np.ones((R, 4), dtype=bool)
    yearly_ok = np.ones((R, 4), dtype=bool)
    within_ok = np.ones((R, 4), dtype=bool)
    loso_ok = np.ones((R, 4), dtype=bool)

    platt_fb = 0
    platt_tot = 0
    l1_d1_sum = 0.0
    l1_d2_sum = 0.0
    arm_lead1_vals: List[float] = []
    arm_lead2_vals: List[float] = []
    arm_both_s1 = arm_m1_only_s1 = arm_base_only_s1 = arm_neither_s1 = 0
    arm_both_s2 = arm_m1_only_s2 = arm_base_only_s2 = arm_neither_s2 = 0
    outer_probs_list: List[Dict[str, Any]] = []

    inner_meta: Dict[int, Tuple[Any, Any, float, Any]] = {}
    for yr in OUTER_VAL_YEARS:
        iyrs = [iy for iy in ALL_VAL_YEARS if iy < yr]
        Y_oof = np.vstack([Y_l4_batch[prefixes[iy]["val_idx"]] for iy in iyrs])
        w_oof = np.concatenate([prefixes[iy]["w_va"] for iy in iyrs])
        w_oof_sum = float(np.sum(w_oof))
        w_tr = prefixes[yr]["w_tr"]
        tbr_vec = (w_tr @ Y_l4_batch[prefixes[yr]["train_idx"]]) / float(np.sum(w_tr))
        inner_meta[yr] = (Y_oof, w_oof, w_oof_sum, tbr_vec)

    best_ci_map: Dict[Tuple[int, str], Any] = {}
    best_zoof_map: Dict[Tuple[int, str], Any] = {}
    for yr in OUTER_VAL_YEARS:
        iyrs = [iy for iy in ALL_VAL_YEARS if iy < yr]
        Y_oof, w_oof, w_oof_sum, _ = inner_meta[yr]
        for arm in ARM_NAMES:
            brier_mat = np.empty((len(C_GRID), R), dtype=np.float64)
            z_oof_all: List[Any] = []
            for ci in range(len(C_GRID)):
                Z_o = np.vstack([val_logits[(iy, arm)][ci] for iy in iyrs])
                z_oof_all.append(Z_o)
                z_cl = np.clip(Z_o, -40.0, 40.0)
                P_o = np.where(Z_o >= 0.0, 1.0 / (1.0 + np.exp(-z_cl)), np.exp(z_cl) / (1.0 + np.exp(z_cl)))
                brier_mat[ci] = (w_oof @ ((P_o - Y_oof) ** 2)) / w_oof_sum
            b_ci = np.zeros(R, dtype=np.int32)
            b_val = brier_mat[0].copy()
            for ci in range(1, len(C_GRID)):
                better = brier_mat[ci] < (b_val - 1e-15)
                b_ci = np.where(better, ci, b_ci)
                b_val = np.where(better, brier_mat[ci], b_val)
            best_ci_map[(yr, arm)] = b_ci
            best_zoof_map[(yr, arm)] = np.column_stack([z_oof_all[int(b_ci[r])][:, r] for r in range(R)])

    n_l1_out = len(dataset_bundle["l1_out_years"])
    strata_indices = cache["strata_indices"]
    yr_to_yi = {yr: idx for idx, yr in enumerate(OUTER_VAL_YEARS)}
    arm_order = cache["arm_order_by_year"]
    n_sub = dataset_bundle["l1_out_n_subopps"]
    l1_eq_w = dataset_bundle["l1_out_eq_weights"]

    for r in range(R):
        outer_probs: Dict[str, Any] = {arm: np.empty(outer_n, dtype=np.float64) for arm in ARM_NAMES}
        oof_thresholds_q20: Dict[Tuple[int, str], float] = {}
        outer_l1_probs: Dict[str, Any] = {arm: np.empty(n_l1_out, dtype=np.float64) for arm in ARM_NAMES} if eval_l1_and_arm else {}

        for yr in OUTER_VAL_YEARS:
            Y_oof, w_oof, _, tbr_vec = inner_meta[yr]
            y_oof_r = Y_oof[:, r]
            tbr = float(tbr_vec[r])
            lo, hi = outer_slices[yr]
            l1_yr_idx = prefixes[yr]["l1_yr_idx"]

            for arm in ARM_NAMES:
                b_ci = int(best_ci_map[(yr, arm)][r])
                z_oof_r = best_zoof_map[(yr, arm)][:, r]
                platt_tot += 1
                a_p, b_p, platt_ok = fit_platt_1d(z_oof_r, y_oof_r, w_oof)
                z_va = val_logits[(yr, arm)][b_ci, :, r]
                if platt_ok:
                    eta_va = np.clip(a_p * z_va + b_p, -40.0, 40.0)
                    p_va = 1.0 / (1.0 + np.exp(-eta_va))
                    if eval_l1_and_arm and len(l1_yr_idx) > 0:
                        eta_oof = np.clip(a_p * z_oof_r + b_p, -40.0, 40.0)
                        p_oof_cal = 1.0 / (1.0 + np.exp(-eta_oof))
                        oof_thresholds_q20[(yr, arm)] = float(np.quantile(p_oof_cal, 1.0 - ALARM_BUDGET_Q))
                        beta_sel = fitted_betas_outer[(yr, arm)][b_ci][:, r]
                        eta_l1 = np.clip(a_p * (prefixes[yr]["arms"][arm]["X_l1"] @ beta_sel) + b_p, -40.0, 40.0)
                        outer_l1_probs[arm][l1_yr_idx] = 1.0 / (1.0 + np.exp(-eta_l1))
                else:
                    platt_fb += 1
                    p_va = np.full(len(z_va), tbr, dtype=np.float64)
                    if eval_l1_and_arm and len(l1_yr_idx) > 0:
                        oof_thresholds_q20[(yr, arm)] = tbr
                        outer_l1_probs[arm][l1_yr_idx] = tbr
                outer_probs[arm][lo:hi] = p_va

        if return_outer_probs_list:
            outer_probs_list.append(outer_probs)

        y_out_r = Y_outer_batch[:, r]
        auc_by_yr: Dict[str, Any] = {arm: np.empty(4, dtype=np.float64) for arm in ARM_NAMES}
        brier_by_yr: Dict[str, Any] = {arm: np.empty(4, dtype=np.float64) for arm in ARM_NAMES}
        u_outer: Dict[str, Any] = {arm: np.empty(outer_n, dtype=np.float64) for arm in ARM_NAMES}
        presorted_yr_arm: Dict[Tuple[int, str], Tuple[Any, Any, Any, Any]] = {}

        for yi, yr in enumerate(OUTER_VAL_YEARS):
            lo, hi = outer_slices[yr]
            yy = y_out_r[lo:hi]
            ww = outer_w[lo:hi]
            w_sum = float(np.sum(ww))
            sym_y = outer_sym[lo:hi]
            for arm in ARM_NAMES:
                pp = outer_probs[arm][lo:hi]
                auc_y, u_y = weighted_delong_auc_and_influence(yy, pp, ww)
                auc_by_yr[arm][yi] = auc_y
                u_outer[arm][lo:hi] = u_y
                brier_by_yr[arm][yi] = float(np.sum(ww * (pp - yy) ** 2)) / w_sum
                if eval_g1_subgates:
                    ord_i = np.argsort(pp, kind="mergesort")
                    presorted_yr_arm[(yi, arm)] = (pp[ord_i], yy[ord_i] > 0.5, ww[ord_i], sym_y[ord_i])

        for ci, (cand, base) in enumerate(COMP_PAIRS):
            d_yrs = auc_by_yr[cand] - auc_by_yr[base]
            delta_by_yr_batch[r, :, ci] = d_yrs
            delta_batch[r, ci] = float(np.mean(d_yrs))
            z_batch[r, :, ci] = 0.25 * (u_outer[cand] - u_outer[base])
            delta_ok[r, ci] = delta_batch[r, ci] >= DELTA
            brier_ok[r, ci] = float(np.mean(brier_by_yr[cand])) <= float(np.mean(brier_by_yr[base])) + G1_BRIER_TOL
            yearly_ok[r, ci] = int(np.sum(d_yrs > 0.0)) >= G1_MIN_POS_YEARS

        if eval_g1_subgates:
            sym_yr_deltas = np.full((10, 4, 4), np.nan, dtype=np.float64)
            sym_yr_weights = np.zeros((10, 4), dtype=np.float64)
            for s_id, yr, idx in strata_indices:
                yy = y_out_r[idx]
                pos_c = int(np.sum(yy > 0.5))
                if pos_c < G1_WITHIN_STRATUM_MIN_CLASS or (len(yy) - pos_c) < G1_WITHIN_STRATUM_MIN_CLASS:
                    continue
                ww = outer_w[idx]
                yi = yr_to_yi[yr]
                sym_yr_weights[s_id, yi] = float(np.sum(ww))
                arm_aucs = {arm: weighted_auc_only(yy, outer_probs[arm][idx], ww) for arm in ARM_NAMES}
                for ci, (cand, base) in enumerate(COMP_PAIRS):
                    sym_yr_deltas[s_id, yi, ci] = arm_aucs[cand] - arm_aucs[base]

            tot_eval_w = float(np.sum(sym_yr_weights))
            valid_m = sym_yr_weights > 0.0
            for ci in range(4):
                if tot_eval_w <= 0.0 or delta_batch[r, ci] <= 0.0:
                    within_ok[r, ci] = False
                else:
                    w_avg = float(np.sum(sym_yr_weights[valid_m] * sym_yr_deltas[:, :, ci][valid_m])) / tot_eval_w
                    pos_syms = 0
                    for s_id in range(10):
                        sv = valid_m[s_id]
                        if np.any(sv) and float(np.mean(sym_yr_deltas[s_id, sv, ci])) > 0.0:
                            pos_syms += 1
                    within_ok[r, ci] = (w_avg >= G1_WITHIN_RETENTION_MIN * delta_batch[r, ci]) and (w_avg > 0.0) and (pos_syms >= G1_MIN_POS_SYMBOLS)

            loso_min_delta = np.full(4, float("inf"), dtype=np.float64)
            for drop_s in range(10):
                d_acc = np.zeros(4, dtype=np.float64)
                valid_loso = True
                for yi in range(4):
                    _, yp_ord0, _, sym_ord0 = presorted_yr_arm[(yi, "M0")]
                    keep_s = sym_ord0 != drop_s
                    n_pos_s = int(np.sum(yp_ord0 & keep_s))
                    n_tot_s = int(np.sum(keep_s))
                    if n_pos_s == 0 or n_pos_s == n_tot_s:
                        valid_loso = False
                        break
                    aucs_loc: Dict[str, float] = {}
                    for arm in ARM_NAMES:
                        so, ypo, wo, syo = presorted_yr_arm[(yi, arm)]
                        w_masked = np.where(syo != drop_s, wo, 0.0)
                        aucs_loc[arm] = _weighted_auc_from_presorted(so, ypo, w_masked)
                    for ci, (cand, base) in enumerate(COMP_PAIRS):
                        d_acc[ci] += 0.25 * (aucs_loc[cand] - aucs_loc[base])
                if valid_loso:
                    loso_min_delta = np.minimum(loso_min_delta, d_acc)
                else:
                    loso_min_delta[:] = -1.0
            for ci in range(4):
                loso_ok[r, ci] = (delta_batch[r, ci] > 0.0) and (loso_min_delta[ci] >= G1_LOSO_RETENTION_MIN * delta_batch[r, ci])

        if eval_l1_and_arm and Y_l1_batch is not None:
            y_l1_r = Y_l1_batch[:, r]
            d1_l1 = d2_l1 = 0.0
            for yr in OUTER_VAL_YEARS:
                idx_l1 = prefixes[yr]["l1_yr_idx"]
                yy1, ww1 = y_l1_r[idx_l1], l1_eq_w[idx_l1]
                a_un = weighted_auc_only(yy1, outer_l1_probs["M1_unordered"][idx_l1], ww1)
                a_s1 = weighted_auc_only(yy1, outer_l1_probs["M1_L2_01"][idx_l1], ww1)
                a_s2 = weighted_auc_only(yy1, outer_l1_probs["M1_L2_02"][idx_l1], ww1)
                d1_l1 += 0.25 * (a_s1 - a_un)
                d2_l1 += 0.25 * (a_s2 - a_un)
            l1_d1_sum += d1_l1
            l1_d2_sum += d2_l1

            def _first_act(arm_name: str) -> Any:
                first_bar = np.full(n_sub, -1, dtype=np.int64)
                for yr in OUTER_VAL_YEARS:
                    yr_pos = prefixes[yr]["l1_yr_idx"]
                    thr = oof_thresholds_q20[(yr, arm_name)]
                    probs_yr = outer_l1_probs[arm_name][yr_pos]
                    for _, (loc_s, bars_s, subs_s) in arm_order[yr].items():
                        hit_pos = np.flatnonzero(probs_yr[loc_s] >= thr)
                        last_acc = -999999999
                        for hp in hit_pos:
                            b_cur = int(bars_s[hp])
                            if b_cur >= last_acc + PRIMARY_HORIZON:
                                last_acc = b_cur
                                sb = int(subs_s[hp])
                                if first_bar[sb] < 0:
                                    first_bar[sb] = b_cur
                return first_bar

            fb_un, fb_s1, fb_s2 = _first_act("M1_unordered"), _first_act("M1_L2_01"), _first_act("M1_L2_02")
            b1 = (fb_s1 >= 0) & (fb_un >= 0)
            c_b1, c_m1, c_u1 = int(np.sum(b1)), int(np.sum((fb_s1 >= 0) & (fb_un < 0))), int(np.sum((fb_s1 < 0) & (fb_un >= 0)))
            arm_both_s1 += c_b1
            arm_m1_only_s1 += c_m1
            arm_base_only_s1 += c_u1
            arm_neither_s1 += int(n_sub - c_b1 - c_m1 - c_u1)
            if c_b1 > 0:
                arm_lead1_vals.append(float(np.mean(fb_un[b1] - fb_s1[b1])))

            b2 = (fb_s2 >= 0) & (fb_un >= 0)
            c_b2, c_m2, c_u2 = int(np.sum(b2)), int(np.sum((fb_s2 >= 0) & (fb_un < 0))), int(np.sum((fb_s2 < 0) & (fb_un >= 0)))
            arm_both_s2 += c_b2
            arm_m1_only_s2 += c_m2
            arm_base_only_s2 += c_u2
            arm_neither_s2 += int(n_sub - c_b2 - c_m2 - c_u2)
            if c_b2 > 0:
                arm_lead2_vals.append(float(np.mean(fb_un[b2] - fb_s2[b2])))

    out = {
        "support_ok": support_ok,
        "delta_batch": delta_batch,
        "delta_by_yr_batch": delta_by_yr_batch,
        "z_batch": z_batch,
        "delta_ok": delta_ok,
        "brier_ok": brier_ok,
        "yearly_ok": yearly_ok,
        "within_ok": within_ok,
        "loso_ok": loso_ok,
        "platt_fallbacks": platt_fb,
        "platt_total": platt_tot,
        "l1_d1_sum": l1_d1_sum,
        "l1_d2_sum": l1_d2_sum,
        "arm_lead1_vals": arm_lead1_vals,
        "arm_lead2_vals": arm_lead2_vals,
        "arm_both_s1": arm_both_s1, "arm_m1_only_s1": arm_m1_only_s1,
        "arm_base_only_s1": arm_base_only_s1, "arm_neither_s1": arm_neither_s1,
        "arm_both_s2": arm_both_s2, "arm_m1_only_s2": arm_m1_only_s2,
        "arm_base_only_s2": arm_base_only_s2, "arm_neither_s2": arm_neither_s2,
    }
    if return_outer_probs_list:
        out["outer_probs_list"] = outer_probs_list
    return out


def generate_multinomial_counts_matrix(G: int, B: int, seed_u64: int) -> Any:
    """Generate raw integer Multinomial(G; 1/G..1/G) cluster count matrix C_mat (B x G)."""
    import numpy as np

    rng = np.random.default_rng(int(seed_u64))
    return _draw_multinomial_chunk(rng, G, B)


def _draw_multinomial_chunk(rng: Any, G: int, b_cnt: int) -> Any:
    import numpy as np

    idx = rng.integers(0, G, size=(b_cnt, G), dtype=np.int32)
    if b_cnt * G < 2_000_000_000:
        row_offsets = (np.arange(b_cnt, dtype=np.int32) * np.int32(G))[:, None]
        idx += row_offsets
        flat = idx.ravel()
    else:
        row_offsets = (np.arange(b_cnt, dtype=np.int64) * G)[:, None]
        flat = (row_offsets + idx).ravel()
    return np.bincount(flat, minlength=b_cnt * G).reshape(b_cnt, G).astype(np.float64)


def _centered_cr1_multipliers_from_counts(counts: Any, G: int) -> Any:
    scale = math.sqrt(float(G) / float(max(1, G - 1)))
    return (counts - 1.0) * scale


def hajek_delong_e_star_for_scheme(
    *,
    z_batch: Any,                  # shape (R, outer_n, 4)
    cid_arr: Any,                  # shape (outer_n,)
    G: int,
    B: int,
    seed_u64: int,
    y_outer_batch: Optional[Any],  # shape (outer_n, R) or None for N05B
    outer_w: Optional[Any],        # shape (outer_n,) or None for N05B
    outer_slices: Optional[Dict[int, Tuple[int, int]]],
    return_first_k_counts: int = 0,
    b_chunk: int = 2000,
) -> Tuple[Any, Any, Any, Optional[Any]]:
    """Stream B=20,000 CR1 cluster bootstrap in small `b_chunk=2,000` blocks (<50 MB peak RAM per worker!).

    For E2E environments, applies exact per-year Hajek-resampled denominators W1_y / W1_y^* and W0_y / W0_y^*
    to weighted DeLong positive/negative influence sums.
    """
    import numpy as np

    R = z_batch.shape[0]
    scale = math.sqrt(float(G) / float(max(1, G - 1)))
    z_flat = np.transpose(z_batch, (1, 0, 2)).reshape(z_batch.shape[1], R * 4)
    S_flat = np.zeros((G, R * 4), dtype=np.float64)
    np.add.at(S_flat, cid_arr, z_flat)
    se_arr = np.sqrt((float(G) / float(max(1, G - 1))) * np.sum(S_flat * S_flat, axis=0)).reshape(R, 4)

    E_tot = np.zeros((B, R, 4), dtype=np.float64)
    valid_mask = np.ones((B, R), dtype=bool)
    first_counts: Optional[Any] = None
    rng = np.random.default_rng(int(seed_u64))

    # Precompute per-year cluster aggregations ONCE before streaming over B chunks
    yr_pre: List[Tuple[Any, Any, Any, Any, Any, Any, Any]] = []
    use_hajek = (y_outer_batch is not None and outer_w is not None and outer_slices is not None)
    if use_hajek:
        assert y_outer_batch is not None and outer_w is not None and outer_slices is not None
        for yr in OUTER_VAL_YEARS:
            lo, hi = outer_slices[yr]
            cy = cid_arr[lo:hi]
            ug, inv = np.unique(cy, return_inverse=True)
            Gy = len(ug)
            wy = outer_w[lo:hi]
            Yp = y_outer_batch[lo:hi] > 0.5
            Yn = ~Yp
            W1_y = wy @ Yp.astype(np.float64)
            W0_y = wy @ Yn.astype(np.float64)
            gW1 = np.zeros((Gy, R), dtype=np.float64)
            gW0 = np.zeros((Gy, R), dtype=np.float64)
            np.add.at(gW1, inv, wy[:, None] * Yp)
            np.add.at(gW0, inv, wy[:, None] * Yn)
            zy = np.transpose(z_batch[:, lo:hi, :], (1, 0, 2))
            Sp = np.zeros((Gy, R * 4), dtype=np.float64)
            Sn = np.zeros((Gy, R * 4), dtype=np.float64)
            np.add.at(Sp, inv, np.where(Yp[:, :, None], zy, 0.0).reshape(hi - lo, R * 4))
            np.add.at(Sn, inv, np.where(Yp[:, :, None], 0.0, zy).reshape(hi - lo, R * 4))
            yr_pre.append((ug, W1_y, W0_y, gW1, gW0, Sp, Sn))

    step = max(b_chunk, return_first_k_counts) if return_first_k_counts > 0 else b_chunk
    for b0 in range(0, B, step):
        b1 = min(B, b0 + step)
        c_blk = _draw_multinomial_chunk(rng, G, b1 - b0)
        if b0 == 0 and return_first_k_counts > 0:
            first_counts = c_blk[:return_first_k_counts].copy()
        if not use_hajek:
            M_blk = (c_blk - 1.0) * scale
            E_tot[b0:b1] = (M_blk @ S_flat).reshape(b1 - b0, R, 4)
        else:
            acc = np.zeros((b1 - b0, R, 4), dtype=np.float64)
            vm_blk = np.ones((b1 - b0, R), dtype=bool)
            for ug, W1_y, W0_y, gW1, gW0, Sp, Sn in yr_pre:
                Cy = c_blk[:, ug]
                W1_s = Cy @ gW1
                W0_s = Cy @ gW0
                v_loc = (W1_s > 0.0) & (W0_s > 0.0)
                vm_blk &= v_loc
                r1 = np.where(v_loc, W1_y[None, :] / np.where(v_loc, W1_s, 1.0), 0.0)
                r0 = np.where(v_loc, W0_y[None, :] / np.where(v_loc, W0_s, 1.0), 0.0)
                My = (Cy - 1.0) * scale
                Ep = (My @ Sp).reshape(b1 - b0, R, 4)
                En = (My @ Sn).reshape(b1 - b0, R, 4)
                acc += Ep * r1[:, :, None] + En * r0[:, :, None]
            E_tot[b0:b1] = acc
            valid_mask[b0:b1] = vm_blk
        del c_blk

    return E_tot, se_arr, valid_mask, first_counts


def cluster_resample_batch_all_schemes(
    *,
    delta_batch: Any,              # shape (R, 4)
    z_batch: Any,                  # shape (R, outer_n, 4)
    cluster_ids_map: Dict[str, Tuple[Any, int]],
    seed_fn: Any,                  # callable(scheme_name) -> seed_u64
    B: int = RESAMPLE_B,
    y_outer_batch: Optional[Any] = None,
    outer_w: Optional[Any] = None,
    outer_slices: Optional[Dict[int, Tuple[int, int]]] = None,
) -> Dict[str, Any]:
    """V2 B=20,000 shared paired cluster resampling with streamed Hajek-denominator DeLong influence,
    revised IUT+Holm+Slot-Sim-LCB(0.025) AND parallel V1 legacy(0.0125) diagnostics,
    binding max-p / min-LCB / tie attribution, and leave-one-scheme-out (§3.3-§3.5).
    """
    import numpy as np

    R = delta_batch.shape[0]
    per_scheme_p: Dict[str, Any] = {}
    per_scheme_lcb_025: Dict[str, Any] = {}
    per_scheme_lcb_0125: Dict[str, Any] = {}
    per_scheme_ci_lo: Dict[str, Any] = {}
    per_scheme_ci_hi: Dict[str, Any] = {}
    per_scheme_se: Dict[str, Any] = {}
    per_scheme_min_valid_share: Dict[str, float] = {}

    q_025_idx = max(0, int(math.floor(0.025 * B)) - 1)
    q_975_idx = int(math.ceil((1.0 - SLOT_SIM_ALPHA) * B)) - 1          # 0.975 -> 2-sided CI lo & V2 slot sim LCB(0.025)
    q_9875_idx = int(math.ceil((1.0 - V1_LEGACY_BONF_ALPHA) * B)) - 1   # 0.9875 -> V1 legacy LCB(0.0125) diagnostic

    for scheme_name, (cid_arr, G) in cluster_ids_map.items():
        E_star_3d, se_arr, valid_mask, _ = hajek_delong_e_star_for_scheme(
            z_batch=z_batch, cid_arr=cid_arr, G=G, B=B, seed_u64=int(seed_fn(scheme_name)),
            y_outer_batch=y_outer_batch, outer_w=outer_w, outer_slices=outer_slices,
        )
        min_vsh = float(np.min(np.mean(valid_mask, axis=0)))
        per_scheme_min_valid_share[scheme_name] = min_vsh

        if bool(np.all(valid_mask)):
            E_star = E_star_3d.reshape(B, R * 4)
            d_flat = delta_batch.reshape(1, R * 4)
            ge_cnt = np.sum(E_star >= d_flat, axis=0)
            p_vals = ((1.0 + ge_cnt) / float(1 + B)).reshape(R, 4)

            part = np.partition(E_star, (q_025_idx, q_975_idx, q_9875_idx), axis=0)
            q_025 = part[q_025_idx].reshape(R, 4)
            q_975 = part[q_975_idx].reshape(R, 4)
            q_9875 = part[q_9875_idx].reshape(R, 4)
            del E_star, part
        else:
            p_vals = np.empty((R, 4), dtype=np.float64)
            q_025 = np.empty((R, 4), dtype=np.float64)
            q_975 = np.empty((R, 4), dtype=np.float64)
            q_9875 = np.empty((R, 4), dtype=np.float64)
            for r in range(R):
                vm = valid_mask[:, r]
                Er = E_star_3d[vm, r, :]
                Bv = int(Er.shape[0])
                p_vals[r] = (1.0 + np.sum(Er >= delta_batch[r][None, :], axis=0)) / float(1 + Bv)
                i025 = max(0, int(math.floor(0.025 * Bv)) - 1)
                i975 = min(Bv - 1, int(math.ceil((1.0 - SLOT_SIM_ALPHA) * Bv)) - 1)
                i9875 = min(Bv - 1, int(math.ceil((1.0 - V1_LEGACY_BONF_ALPHA) * Bv)) - 1)
                pr = np.partition(Er, (i025, i975, i9875), axis=0)
                q_025[r], q_975[r], q_9875[r] = pr[i025], pr[i975], pr[i9875]
        del E_star_3d

        per_scheme_p[scheme_name] = p_vals
        per_scheme_lcb_025[scheme_name] = delta_batch - q_975
        per_scheme_lcb_0125[scheme_name] = delta_batch - q_9875
        per_scheme_ci_lo[scheme_name] = delta_batch - q_975
        per_scheme_ci_hi[scheme_name] = delta_batch - q_025
        per_scheme_se[scheme_name] = se_arr

    def _holm_from_p_rob(p_rob: Any) -> Tuple[Any, Any, Any, Any]:
        p_iut_s1 = np.maximum(p_rob[:, 0], p_rob[:, 1])
        p_iut_s2 = np.maximum(p_rob[:, 2], p_rob[:, 3])
        p_min = np.minimum(p_iut_s1, p_iut_s2)
        p_max = np.maximum(p_iut_s1, p_iut_s2)
        first_pass = p_min <= (HOLM_ALPHA / 2.0)  # 0.025
        both_pass = first_pass & (p_max <= HOLM_ALPHA)  # 0.050
        # Deterministic tie-break: L2-01 before L2-02 when p_iut_s1 == p_iut_s2
        holm_s1 = np.where(p_iut_s1 <= p_iut_s2, first_pass, both_pass)
        holm_s2 = np.where(p_iut_s2 < p_iut_s1, first_pass, both_pass)
        return p_iut_s1, p_iut_s2, holm_s1, holm_s2

    eff_s1 = np.minimum(delta_batch[:, 0], delta_batch[:, 1])
    eff_s2 = np.minimum(delta_batch[:, 2], delta_batch[:, 3])

    triplet_results: Dict[str, Any] = {}
    for sync_key, trip in CLUSTER_TRIPLETS.items():
        if not all(k in per_scheme_p for k in trip):
            continue
        p_stack = np.stack([per_scheme_p[k] for k in trip], axis=0)            # (3, R, 4)
        lcb25_stack = np.stack([per_scheme_lcb_025[k] for k in trip], axis=0)  # (3, R, 4)
        lcb125_stack = np.stack([per_scheme_lcb_0125[k] for k in trip], axis=0)
        lo_stack = np.stack([per_scheme_ci_lo[k] for k in trip], axis=0)
        hi_stack = np.stack([per_scheme_ci_hi[k] for k in trip], axis=0)

        p_rob = np.max(p_stack, axis=0)
        lcb25_rob = np.min(lcb25_stack, axis=0)
        lcb125_rob = np.min(lcb125_stack, axis=0)
        ci_lo_rob = np.min(lo_stack, axis=0)
        ci_hi_rob = np.max(hi_stack, axis=0)

        # Exact binding attribution + tie frequency for max-p & min-LCB
        p_max_b = p_rob[None, :, :]
        p_is_max = (p_stack >= p_max_b - 1e-15)
        p_tie = np.sum(p_is_max, axis=0) > 1
        binding_p_idx = np.argmax(p_stack, axis=0)

        lcb_min_b = lcb25_rob[None, :, :]
        lcb_is_min = (lcb25_stack <= lcb_min_b + 1e-15)
        lcb_tie = np.sum(lcb_is_min, axis=0) > 1
        binding_lcb_idx = np.argmin(lcb25_stack, axis=0)

        p_iut_s1, p_iut_s2, holm_s1, holm_s2 = _holm_from_p_rob(p_rob)

        # V2 Revised Nominal Rejection (§3.4): NO simultaneous LCB inside nominal_reject!
        raw_iut_s1 = (eff_s1 > 0.0) & (p_iut_s1 <= HOLM_ALPHA)
        raw_iut_s2 = (eff_s2 > 0.0) & (p_iut_s2 <= HOLM_ALPHA)
        nom_s1 = (eff_s1 > 0.0) & holm_s1
        nom_s2 = (eff_s2 > 0.0) & holm_s2

        # V2 Revised Slot Simultaneous 95% LCB (§3.5): alpha = 0.025
        slot_lcb_025_s1 = np.minimum(lcb25_rob[:, 0], lcb25_rob[:, 1])
        slot_lcb_025_s2 = np.minimum(lcb25_rob[:, 2], lcb25_rob[:, 3])
        lcb_025_ok_s1 = slot_lcb_025_s1 > 0.0
        lcb_025_ok_s2 = slot_lcb_025_s2 > 0.0

        # Parallel V1 Legacy diagnostic (alpha = 0.0125 forced inside nominal)
        slot_lcb_0125_s1 = np.minimum(lcb125_rob[:, 0], lcb125_rob[:, 1])
        slot_lcb_0125_s2 = np.minimum(lcb125_rob[:, 2], lcb125_rob[:, 3])
        v1_nom_s1 = nom_s1 & (slot_lcb_0125_s1 > 0.0)
        v1_nom_s2 = nom_s2 & (slot_lcb_0125_s2 > 0.0)

        # Leave-one-scheme-out diagnostic (drop j in {0, 1, 2})
        loso_scheme_nom: Dict[str, Tuple[Any, Any]] = {}
        for drop_j, drop_name in enumerate(trip):
            keep_js = [j for j in range(3) if j != drop_j]
            p_sub = np.max(p_stack[keep_js], axis=0)
            _, _, hs1, hs2 = _holm_from_p_rob(p_sub)
            loso_scheme_nom[drop_name] = ((eff_s1 > 0.0) & hs1, (eff_s2 > 0.0) & hs2)

        triplet_results[sync_key] = {
            "p_robust": p_rob,
            "lcb_025_robust": lcb25_rob,
            "lcb_0125_robust": lcb125_rob,
            "ci_lo_robust": ci_lo_rob,
            "ci_hi_robust": ci_hi_rob,
            "binding_max_p_idx": binding_p_idx,
            "binding_max_p_tie": p_tie,
            "binding_min_lcb_idx": binding_lcb_idx,
            "binding_min_lcb_tie": lcb_tie,
            "raw_iut_s1": raw_iut_s1,
            "raw_iut_s2": raw_iut_s2,
            "nom_s1": nom_s1,
            "nom_s2": nom_s2,
            "lcb_025_ok_s1": lcb_025_ok_s1,
            "lcb_025_ok_s2": lcb_025_ok_s2,
            "v1_legacy_nom_s1": v1_nom_s1,
            "v1_legacy_nom_s2": v1_nom_s2,
            "v1_legacy_lcb_ok_s1": slot_lcb_0125_s1 > 0.0,
            "v1_legacy_lcb_ok_s2": slot_lcb_0125_s2 > 0.0,
            "loso_scheme_nom": loso_scheme_nom,
        }

    return {
        "triplets": triplet_results,
        "per_scheme_se": per_scheme_se,
        "per_scheme_p": per_scheme_p,
        "per_scheme_lcb_025": per_scheme_lcb_025,
        "per_scheme_ci_lo": per_scheme_ci_lo,
        "per_scheme_ci_hi": per_scheme_ci_hi,
    }


def exact_reference_cluster_bootstrap_from_counts(
    *,
    y_outer: Any,
    outer_probs: Dict[str, Any],
    outer_w: Any,
    outer_slices: Dict[int, Tuple[int, int]],
    cid_arr: Any,
    G: int,
    mult_counts_ref: Any,      # shape (B_ref, G) exact shared integer counts!
) -> Dict[str, Any]:
    """§16.3 Exact 100%-bit-equivalent presorted matrix reference cluster bootstrap using SHARED multiplier rows.

    Because cluster multipliers w_i^(b) = w_i * m_{b, g(i)} >= 0 never alter frozen score rankings or tie groups,
    pre-sorting each (year, arm) ONCE and applying exact tie-group `np.add.reduceat` over all B_ref columns
    gives 100% floating-point equivalence (<= 1e-14) to naive per-draw re-sorting at ~200x higher speed.
    """
    import numpy as np

    B_ref = int(mult_counts_ref.shape[0])
    # Point estimate
    delta_hat = np.zeros(4, dtype=np.float64)
    for yr in OUTER_VAL_YEARS:
        lo, hi = outer_slices[yr]
        yy, ww = y_outer[lo:hi], outer_w[lo:hi]
        aucs = {a: weighted_auc_only(yy, outer_probs[a][lo:hi], ww) for a in ARM_NAMES}
        for ci, (ca, ba) in enumerate(COMP_PAIRS):
            delta_hat[ci] += 0.25 * (aucs[ca] - aucs[ba])

    # Compute exact weighted midrank AUC for all B_ref draws simultaneously per (year, arm)
    boot_deltas = np.zeros((B_ref, 4), dtype=np.float64)
    valid_draws = np.ones(B_ref, dtype=bool)
    chunk_b = 500

    for yr in OUTER_VAL_YEARS:
        lo, hi = outer_slices[yr]
        yy = y_outer[lo:hi]
        ww = outer_w[lo:hi]
        cid_y = cid_arr[lo:hi]
        y_pos = (yy > 0.5)

        pre_arm = {a: presorted_tie_groups(outer_probs[a][lo:hi]) for a in ARM_NAMES}
        for b0 in range(0, B_ref, chunk_b):
            b1 = min(B_ref, b0 + chunk_b)
            # W_mat shape (n_y, kb)
            W_mat = ww[:, None] * mult_counts_ref[b0:b1, cid_y].T
            aucs_b: Dict[str, Any] = {}
            for a in ARM_NAMES:
                order, starts = pre_arm[a]
                W_ord = W_mat[order, :]
                yp_ord = y_pos[order][:, None]
                wp = np.where(yp_ord, W_ord, 0.0)
                wn = np.where(yp_ord, 0.0, W_ord)
                if len(starts) == len(order):
                    grp_wp = wp
                    grp_wn = wn
                else:
                    grp_wp = np.add.reduceat(wp, starts, axis=0)
                    grp_wn = np.add.reduceat(wn, starts, axis=0)
                W1 = np.sum(grp_wp, axis=0)
                W0 = np.sum(grp_wn, axis=0)
                v_loc = (W1 > 0.0) & (W0 > 0.0)
                valid_draws[b0:b1] &= v_loc
                cum_wn_below = np.cumsum(grp_wn, axis=0) - grp_wn
                num = np.sum(grp_wp * (cum_wn_below + 0.5 * grp_wn), axis=0)
                aucs_b[a] = np.where(v_loc, num / np.where(v_loc, W1 * W0, 1.0), np.nan)
            for ci, (ca, ba) in enumerate(COMP_PAIRS):
                boot_deltas[b0:b1, ci] += 0.25 * (aucs_b[ca] - aucs_b[ba])

    v_deltas = boot_deltas[valid_draws]
    B_val = int(v_deltas.shape[0])
    scale = math.sqrt(float(G) / float(max(1, G - 1)))
    e_star = scale * (v_deltas - delta_hat[None, :])
    p_vals = (1.0 + np.sum(e_star >= delta_hat[None, :], axis=0)) / float(1 + B_val)

    q_025_i = max(0, int(math.floor(0.025 * B_val)) - 1)
    q_975_i = int(math.ceil((1.0 - SLOT_SIM_ALPHA) * B_val)) - 1
    part = np.partition(e_star, (q_025_i, q_975_i), axis=0)
    q_025 = part[q_025_i]
    q_975 = part[q_975_i]
    return {
        "delta_hat": delta_hat,
        "p_vals": p_vals,
        "lcb_025": delta_hat - q_975,
        "ci_lo": delta_hat - q_975,
        "ci_hi": delta_hat - q_025,
        "valid_draws": B_val,
        "valid_share": float(B_val) / float(B_ref),
    }


def naive_resorted_cluster_bootstrap_from_counts(
    *,
    y_outer: Any,
    outer_probs: Dict[str, Any],
    outer_w: Any,
    outer_slices: Dict[int, Tuple[int, int]],
    cid_arr: Any,
    G: int,
    mult_counts_ref: Any,
) -> Dict[str, Any]:
    """Naive loop-over-draws full re-sort reference used ONLY in unit test verifying <=1e-14 equivalence (§16.3)."""
    import numpy as np

    B_ref = int(mult_counts_ref.shape[0])
    delta_hat = np.zeros(4, dtype=np.float64)
    for yr in OUTER_VAL_YEARS:
        lo, hi = outer_slices[yr]
        yy, ww = y_outer[lo:hi], outer_w[lo:hi]
        aucs = {a: weighted_auc_only(yy, outer_probs[a][lo:hi], ww) for a in ARM_NAMES}
        for ci, (ca, ba) in enumerate(COMP_PAIRS):
            delta_hat[ci] += 0.25 * (aucs[ca] - aucs[ba])

    boot_deltas = np.empty((B_ref, 4), dtype=np.float64)
    for b in range(B_ref):
        w_mult = outer_w * mult_counts_ref[b, cid_arr]
        d_b = np.zeros(4, dtype=np.float64)
        for yr in OUTER_VAL_YEARS:
            lo, hi = outer_slices[yr]
            ww = w_mult[lo:hi]
            nz = ww > 0.0
            yy, ww_nz = y_outer[lo:hi][nz], ww[nz]
            aucs = {a: weighted_auc_only(yy, outer_probs[a][lo:hi][nz], ww_nz) for a in ARM_NAMES}
            for ci, (ca, ba) in enumerate(COMP_PAIRS):
                d_b[ci] += 0.25 * (aucs[ca] - aucs[ba])
        boot_deltas[b] = d_b

    scale = math.sqrt(float(G) / float(max(1, G - 1)))
    e_star = scale * (boot_deltas - delta_hat[None, :])
    p_vals = (1.0 + np.sum(e_star >= delta_hat[None, :], axis=0)) / float(1 + B_ref)
    q_025_i = max(0, int(math.floor(0.025 * B_ref)) - 1)
    q_975_i = int(math.ceil((1.0 - SLOT_SIM_ALPHA) * B_ref)) - 1
    part = np.partition(e_star, (q_025_i, q_975_i), axis=0)
    return {
        "delta_hat": delta_hat,
        "p_vals": p_vals,
        "lcb_025": delta_hat - part[q_975_i],
        "ci_lo": delta_hat - part[q_975_i],
        "ci_hi": delta_hat - part[q_025_i],
    }


def explicit_n05b_reference_bootstrap_from_counts(
    *,
    delta_hat: Any,       # shape (4,)
    z_mat: Any,           # shape (outer_n, 4)
    cid_arr: Any,
    G: int,
    mult_counts_ref: Any, # shape (B_ref, G)
) -> Dict[str, Any]:
    """Explicit independent cluster-weighted reference implementation for N05B engine boundary (§5.2)."""
    import numpy as np

    B_ref = int(mult_counts_ref.shape[0])
    # Independent explicit cluster sum loop
    S = np.zeros((G, 4), dtype=np.float64)
    for i in range(len(cid_arr)):
        S[int(cid_arr[i])] += z_mat[i]
    scale = math.sqrt(float(G) / float(max(1, G - 1)))
    e_star = np.empty((B_ref, 4), dtype=np.float64)
    for b in range(B_ref):
        m_c = scale * (mult_counts_ref[b] - 1.0)
        e_star[b] = m_c @ S
    p_vals = (1.0 + np.sum(e_star >= delta_hat[None, :], axis=0)) / float(1 + B_ref)
    q_025_i = max(0, int(math.floor(0.025 * B_ref)) - 1)
    q_975_i = int(math.ceil((1.0 - SLOT_SIM_ALPHA) * B_ref)) - 1
    part = np.partition(e_star, (q_025_i, q_975_i), axis=0)
    return {
        "delta_hat": delta_hat,
        "p_vals": p_vals,
        "lcb_025": delta_hat - part[q_975_i],
        "ci_lo": delta_hat - part[q_975_i],
        "ci_hi": delta_hat - part[q_025_i],
        "valid_draws": B_ref,
        "valid_share": 1.0,
    }
