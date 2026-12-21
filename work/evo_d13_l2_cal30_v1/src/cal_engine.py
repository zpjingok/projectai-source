"""Fast vectorized Prefix-Cached Newton-Cholesky L2 Logistic Regression, DeLong influence,
B=20,000 shared paired cluster resampling, complete G1 waterfall, L1 equal-weight & L4 arm replay.

All numpy/scipy imports are strictly lazy inside functions so pure-stdlib offline verification never loads them.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    ALARM_BUDGET_Q,
    ALL_VAL_YEARS,
    BONF_SIM_ALPHA,
    C_GRID,
    CLUSTER_TRIPLETS,
    DELTA,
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
)

# Arm column slices into X_67 (0..7 = M0, 0..58 = M1_unordered, 59..62 = L2-01, 63..66 = L2-02)
ARM_COL_INDICES: Dict[str, Tuple[int, ...]] = {
    "M0": tuple(range(0, 8)),
    "M1_unordered": tuple(range(0, 59)),
    "M1_L2_01": tuple(range(0, 59)) + tuple(range(59, 63)),
    "M1_L2_02": tuple(range(0, 59)) + tuple(range(63, 67)),
}
ARM_NAMES: Tuple[str, ...] = ("M0", "M1_unordered", "M1_L2_01", "M1_L2_02")


def build_prefix_cache(dataset_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Precompute and cache standardized design matrices for all 6 expanding prefixes x 4 arms (fixed across all 2,000 reps!)."""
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

            # Wave-weighted mean & std strictly from clean training prefix
            mu = np.sum(w_tr_norm[:, None] * x_tr_raw, axis=0)
            var = np.sum(w_tr_norm[:, None] * (x_tr_raw - mu[None, :]) ** 2, axis=0)
            sd = np.sqrt(np.maximum(0.0, var))
            keep = sd > 1e-12

            x_tr_std = (x_tr_raw[:, keep] - mu[keep][None, :]) / sd[keep][None, :]
            x_va_std = (x_va_raw[:, keep] - mu[keep][None, :]) / sd[keep][None, :]

            # Augment with unpenalized intercept column 0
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

    # Pre-sort L4_ARM per-symbol order for fast O(n) cooldown replay per outer year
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
            # Sort chronologically by (bar_idx, close_ts)
            order = np.lexsort((l1_cts[yr_pos[loc]], l1_bars[yr_pos[loc]]))
            loc_sorted = loc[order]
            sym_groups[s_id] = (
                loc_sorted,
                l1_bars[yr_pos[loc_sorted]],
                l1_sub_inv[yr_pos[loc_sorted]],
            )
        arm_order_by_year[val_yr] = sym_groups

    # Precompute outer year slices inside outer concatenated array (length 3,776)
    outer_slices: Dict[int, Tuple[int, int]] = {}
    cursor = 0
    for yr in OUTER_VAL_YEARS:
        cnt = len(folds[yr]["val_idx"])
        outer_slices[yr] = (cursor, cursor + cnt)
        cursor += cnt

    # Precompute (symbol, year) strata indices and LOSO masks on outer concatenated array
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
    """Exact Newton-Cholesky IRLS for weighted L2 logistic regression (unpenalized intercept col 0).

    Minimizes: sum_i w_i [log(1 + exp(eta_i)) - y_i * eta_i] + (1 / (2*C)) * sum_{j>=1} beta_j^2.
    """
    import numpy as np
    import scipy.linalg as sla

    p = X.shape[1]
    inv_c = 1.0 / float(c_val)
    if beta_init is None:
        beta = np.zeros(p, dtype=np.float64)
        pbar = float(np.sum(w * y) / np.sum(w))
        pbar = min(max(pbar, 1e-6), 1.0 - 1e-6)
        beta[0] = math.log(pbar / (1.0 - pbar))
    else:
        beta = beta_init.copy()

    def _loss(b: Any, eta_v: Any) -> float:
        # Stable log(1 + exp(eta)) = np.logaddexp(0, eta)
        ll = float(np.sum(w * (np.logaddexp(0.0, eta_v) - y * eta_v)))
        reg = 0.5 * inv_c * float(np.dot(b[1:], b[1:]))
        return ll + reg

    eta = X @ beta
    cur_loss = _loss(beta, eta)
    eye_pen = np.zeros(p, dtype=np.float64)
    eye_pen[1:] = inv_c
    diag_idx = np.arange(p)

    for _ in range(max_iters):
        # Stable sigmoid
        prob = np.where(eta >= 0.0, 1.0 / (1.0 + np.exp(-eta)), np.exp(eta) / (1.0 + np.exp(eta)))
        grad = X.T @ (w * (prob - y))
        grad[1:] += inv_c * beta[1:]
        if float(np.max(np.abs(grad))) < tol:
            break

        wt = w * np.maximum(prob * (1.0 - prob), 1e-12)
        H = (X * wt[:, None]).T @ X
        H[diag_idx, diag_idx] += eye_pen
        H[0, 0] += 1e-12  # tiny numerical stabilizer on intercept

        try:
            cho = sla.cho_factor(H, lower=True, check_finite=False)
            step = sla.cho_solve(cho, grad, check_finite=False)
        except sla.LinAlgError:
            H[diag_idx, diag_idx] += 1e-6
            step = np.linalg.solve(H, grad)

        # Backtracking line search (Armijo)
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
    """Exact L2 logistic regression for R replicates simultaneously via batch-DGEMM Newton-Cholesky.

    Uses shared batch-mean Hessian as preconditioner with per-replicate gradient stopping `< tol`
    and exact individual Newton-Cholesky polish on any remaining replicate, guaranteeing the
    exact unique global optimum (`< 1e-9` parity with cold-start Newton) independent of batch grouping.
    """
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
        Prob = np.where(Eta >= 0.0, 1.0 / (1.0 + np.exp(-np.clip(Eta, -40.0, 40.0))), np.exp(np.clip(Eta, -40.0, 40.0)) / (1.0 + np.exp(np.clip(Eta, -40.0, 40.0))))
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
            if cho is None and H_unpen is not None:
                pass
            else:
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
        # Guard against any rare extreme step: drop diverging cols to individual exact Newton polish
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


def _weighted_auc_from_presorted(
    s_ord: Any,
    y_pos_ord: Any,
    w_ord: Any,
) -> float:
    """Exact O(n) weighted AUC on pre-sorted scores (zero argsort!). Used to speed up 10-LOSO by 10x."""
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


def run_batch_replicates_fit_and_scores(
    *,
    Y_l4_batch: Any,               # shape (n_l4, R)
    Y_l1_batch: Optional[Any],     # shape (n_l1_outer, R) or None
    cache: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    eval_l1_and_arm: bool = True,
    eval_g1_subgates: bool = True,
) -> Dict[str, Any]:
    """Run R replicates in one vectorized batch-DGEMM pass (exact parity with single-rep Newton!)."""
    import numpy as np

    R = Y_l4_batch.shape[1]
    prefixes = cache["prefixes"]
    outer_slices = cache["outer_slices"]
    outer_n = cache["outer_n"]
    outer_w = dataset_bundle["outer_w"]
    outer_sym = dataset_bundle["outer_sym_id"]
    Y_outer_batch = Y_l4_batch[dataset_bundle["outer_idx"]]  # (outer_n, R)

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

    # 2. Vectorized batch-DGEMM Newton-Cholesky across 6 prefixes x 4 arms x 6 C values!
    val_logits: Dict[Tuple[int, str], Any] = {}           # (6, n_va, R)
    fitted_betas_outer: Dict[Tuple[int, str], List[Any]] = {}

    for val_yr in ALL_VAL_YEARS:
        pr = prefixes[val_yr]
        Y_tr = Y_l4_batch[pr["train_idx"]]
        w_tr = pr["w_tr"]
        n_va = len(pr["val_idx"])
        unord_B_list: List[Any] = []

        for arm in ARM_NAMES:
            ad = pr["arms"][arm]
            X_tr = ad["X_tr"]
            Xt_tr = ad["X_tr_T"]
            X_va = ad["X_va"]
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

    # 3. Inner OOF Brier selection, 1D Platt calibration & outer predictions per replicate
    comp_pairs = (("M1_L2_01", "M0"), ("M1_L2_01", "M1_unordered"), ("M1_L2_02", "M0"), ("M1_L2_02", "M1_unordered"))
    delta_batch = np.empty((R, 4), dtype=np.float64)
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

    # Pre-concatenate inner OOF arrays per outer year
    inner_meta: Dict[int, Tuple[Any, Any, float, Any]] = {}
    for yr in OUTER_VAL_YEARS:
        iyrs = [iy for iy in ALL_VAL_YEARS if iy < yr]
        Y_oof = np.vstack([Y_l4_batch[prefixes[iy]["val_idx"]] for iy in iyrs])  # (n_oof, R)
        w_oof = np.concatenate([prefixes[iy]["w_va"] for iy in iyrs])
        w_oof_sum = float(np.sum(w_oof))
        w_tr = prefixes[yr]["w_tr"]
        tbr_vec = (w_tr @ Y_l4_batch[prefixes[yr]["train_idx"]]) / float(np.sum(w_tr))
        inner_meta[yr] = (Y_oof, w_oof, w_oof_sum, tbr_vec)

    # Precompute best_ci per (yr, arm, rep) vectorized across all R reps!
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
                P_o = np.where(Z_o >= 0.0, 1.0 / (1.0 + np.exp(-np.clip(Z_o, -40.0, 40.0))), np.exp(np.clip(Z_o, -40.0, 40.0)) / (1.0 + np.exp(np.clip(Z_o, -40.0, 40.0))))
                brier_mat[ci] = (w_oof @ ((P_o - Y_oof) ** 2)) / w_oof_sum
            # Ties -> smaller C (match strict < best_brier - 1e-15)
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

        y_out_r = Y_outer_batch[:, r]
        auc_by_yr: Dict[str, Any] = {arm: np.empty(4, dtype=np.float64) for arm in ARM_NAMES}
        brier_by_yr: Dict[str, Any] = {arm: np.empty(4, dtype=np.float64) for arm in ARM_NAMES}
        u_outer: Dict[str, Any] = {arm: np.empty(outer_n, dtype=np.float64) for arm in ARM_NAMES}

        # Pre-sort once per (yr, arm) for BOTH main AUC AND fast 10-LOSO!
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

        for ci, (cand, base) in enumerate(comp_pairs):
            d_yrs = auc_by_yr[cand] - auc_by_yr[base]
            delta_batch[r, ci] = float(np.mean(d_yrs))
            z_batch[r, :, ci] = 0.25 * (u_outer[cand] - u_outer[base])
            delta_ok[r, ci] = delta_batch[r, ci] >= DELTA
            brier_ok[r, ci] = float(np.mean(brier_by_yr[cand])) <= float(np.mean(brier_by_yr[base])) + G1_BRIER_TOL
            yearly_ok[r, ci] = int(np.sum(d_yrs > 0.0)) >= G1_MIN_POS_YEARS

        if eval_g1_subgates:
            # G5 Within-stratum anti-Simpson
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
                for ci, (cand, base) in enumerate(comp_pairs):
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

            # G6 Fast pre-sorted 10-LOSO (zero argsorts!)
            loso_min_delta = np.full(4, float("inf"), dtype=np.float64)
            for drop_s in range(10):
                d_acc = np.zeros(4, dtype=np.float64)
                valid_loso = True
                for yi in range(4):
                    # Check class support without drop_s
                    s_ord0, yp_ord0, w_ord0, sym_ord0 = presorted_yr_arm[(yi, "M0")]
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
                    for ci, (cand, base) in enumerate(comp_pairs):
                        d_acc[ci] += 0.25 * (aucs_loc[cand] - aucs_loc[base])
                if valid_loso:
                    loso_min_delta = np.minimum(loso_min_delta, d_acc)
                else:
                    loso_min_delta[:] = -1.0
            for ci in range(4):
                loso_ok[r, ci] = (delta_batch[r, ci] > 0.0) and (loso_min_delta[ci] >= G1_LOSO_RETENTION_MIN * delta_batch[r, ci])

        if eval_l1_and_arm and Y_l1_batch is not None:
            y_l1_r = Y_l1_batch[:, r]
            d1_l1 = 0.0
            d2_l1 = 0.0
            for yr in OUTER_VAL_YEARS:
                idx_l1 = prefixes[yr]["l1_yr_idx"]
                yy1 = y_l1_r[idx_l1]
                ww1 = l1_eq_w[idx_l1]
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
                    for s_id, (loc_s, bars_s, subs_s) in arm_order[yr].items():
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

            fb_un = _first_act("M1_unordered")
            fb_s1 = _first_act("M1_L2_01")
            fb_s2 = _first_act("M1_L2_02")

            b1 = (fb_s1 >= 0) & (fb_un >= 0)
            c_b1 = int(np.sum(b1))
            c_m1 = int(np.sum((fb_s1 >= 0) & (fb_un < 0)))
            c_u1 = int(np.sum((fb_s1 < 0) & (fb_un >= 0)))
            arm_both_s1 += c_b1
            arm_m1_only_s1 += c_m1
            arm_base_only_s1 += c_u1
            arm_neither_s1 += int(n_sub - c_b1 - c_m1 - c_u1)
            if c_b1 > 0:
                arm_lead1_vals.append(float(np.mean(fb_un[b1] - fb_s1[b1])))

            b2 = (fb_s2 >= 0) & (fb_un >= 0)
            c_b2 = int(np.sum(b2))
            c_m2 = int(np.sum((fb_s2 >= 0) & (fb_un < 0)))
            c_u2 = int(np.sum((fb_s2 < 0) & (fb_un >= 0)))
            arm_both_s2 += c_b2
            arm_m1_only_s2 += c_m2
            arm_base_only_s2 += c_u2
            arm_neither_s2 += int(n_sub - c_b2 - c_m2 - c_u2)
            if c_b2 > 0:
                arm_lead2_vals.append(float(np.mean(fb_un[b2] - fb_s2[b2])))

    return {
        "support_ok": support_ok,
        "delta_batch": delta_batch,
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
        "arm_both_s1": arm_both_s1,
        "arm_m1_only_s1": arm_m1_only_s1,
        "arm_base_only_s1": arm_base_only_s1,
        "arm_neither_s1": arm_neither_s1,
        "arm_both_s2": arm_both_s2,
        "arm_m1_only_s2": arm_m1_only_s2,
        "arm_base_only_s2": arm_base_only_s2,
        "arm_neither_s2": arm_neither_s2,
    }


def fit_platt_1d(z_oof: Any, y_oof: Any, w_oof: Any) -> Tuple[float, float, bool]:
    """Fit 1D Platt logistic calibration p = sigmoid(a * z + b). Returns (a, b, valid_monotonic)."""
    import numpy as np

    # Use tiny L2 penalty 1e-6 for numerical stability on rare separable synthetic OOF splits
    X2 = np.column_stack([np.ones(len(z_oof), dtype=np.float64), z_oof])
    beta = fit_logreg_l2_newton_cholesky(X2, y_oof, w_oof, c_val=1e6, tol=1e-9, max_iters=30)
    b_val = float(beta[0])
    a_val = float(beta[1])
    if (not math.isfinite(a_val)) or (not math.isfinite(b_val)) or a_val <= 0.0:
        return 0.0, 0.0, False
    return a_val, b_val, True


def weighted_delong_auc_and_influence(
    y: Any,
    scores: Any,
    w: Any,
) -> Tuple[float, Any]:
    """Exact O(n log n) weighted DeLong AUC and zero-sum first-order influence vector u_i.

    Handles ties with exact mid-ranks. Guarantees sum(u_pos) == 0 and sum(u_neg) == 0.
    """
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

    # Fast vectorized tie-group boundaries
    diff_mask = np.empty(n, dtype=bool)
    diff_mask[0] = True
    if n > 1:
        diff_mask[1:] = s_ord[1:] != s_ord[:-1]
    starts = np.flatnonzero(diff_mask)
    ends = np.empty_like(starts)
    ends[:-1] = starts[1:]
    ends[-1] = n

    # Group sums of positive and negative weights
    grp_wp = np.add.reduceat(wp_ord, starts)
    grp_wn = np.add.reduceat(wn_ord, starts)

    # Cumulative weights strictly below each group (for V10) and strictly above each group (for V01)
    cum_wn_below = np.cumsum(grp_wn) - grp_wn
    v10_grp = (cum_wn_below + 0.5 * grp_wn) / W0

    cum_wp_at_or_below = np.cumsum(grp_wp)
    cum_wp_above = W1 - cum_wp_at_or_below
    v01_grp = (cum_wp_above + 0.5 * grp_wp) / W1

    # Map group values back to sorted positions then original positions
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


def run_single_replicate_fit_and_scores(
    *,
    y_l4: Any,
    y_l1_outer: Optional[Any],
    cache: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    eval_l1_and_arm: bool = True,
    return_outer_probs: bool = False,
) -> Dict[str, Any]:
    """Run one complete replicate of prefix-cached 4-arm training, inner OOF Brier selection,
    1D Platt calibration, outer evaluation, G1 structural subgates, L1 equal-weight & L4 arm replay.
    """
    import numpy as np

    prefixes = cache["prefixes"]
    outer_slices = cache["outer_slices"]
    outer_n = cache["outer_n"]
    outer_w = dataset_bundle["outer_w"]
    y_outer = y_l4[dataset_bundle["outer_idx"]]

    # 1. Check G0 sample support gate on every train prefix (2020..2023) and every outer fold (2020..2023)
    support_ok = True
    for yr in OUTER_VAL_YEARS:
        pr = prefixes[yr]
        y_tr = y_l4[pr["train_idx"]]
        y_va = y_l4[pr["val_idx"]]
        pos_tr = int(np.sum(y_tr > 0.5))
        neg_tr = len(y_tr) - pos_tr
        pos_va = int(np.sum(y_va > 0.5))
        neg_va = len(y_va) - pos_va
        if (
            len(y_tr) < G1_MIN_EVENTS_PER_FOLD or pos_tr < G1_MIN_CLASS_COUNT_PER_FOLD or neg_tr < G1_MIN_CLASS_COUNT_PER_FOLD
            or len(y_va) < G1_MIN_EVENTS_PER_FOLD or pos_va < G1_MIN_CLASS_COUNT_PER_FOLD or neg_va < G1_MIN_CLASS_COUNT_PER_FOLD
        ):
            support_ok = False
            break

    # 2. Prefix-cached warm-start Newton-Cholesky across all 6 prefixes x 4 arms x 6 C values (only 36 solves/arm!)
    # Store raw validation logits per (val_yr, arm, c_idx) and fitted betas for outer years
    val_logits: Dict[Tuple[int, str], Any] = {}
    fitted_betas_outer: Dict[Tuple[int, str], List[Any]] = {}

    for val_yr in ALL_VAL_YEARS:
        pr = prefixes[val_yr]
        y_tr = y_l4[pr["train_idx"]]
        w_tr = pr["w_tr"]
        n_va = len(pr["val_idx"])
        for arm in ARM_NAMES:
            ad = pr["arms"][arm]
            X_tr = ad["X_tr"]
            X_va = ad["X_va"]
            z_mat = np.empty((len(C_GRID), n_va), dtype=np.float64)
            betas_yr: List[Any] = []
            beta_prev = None
            for ci, c_val in enumerate(C_GRID):
                beta = fit_logreg_l2_newton_cholesky(X_tr, y_tr, w_tr, c_val, beta_init=beta_prev)
                beta_prev = beta
                z_mat[ci] = X_va @ beta
                if val_yr >= 2020:
                    betas_yr.append(beta)
            val_logits[(val_yr, arm)] = z_mat
            if val_yr >= 2020:
                fitted_betas_outer[(val_yr, arm)] = betas_yr

    # 3. For each outer fold y in 2020..2023 & each arm: select C* by min wave-weighted inner OOF Brier,
    #    fit 1D Platt on selected inner OOF logits, predict calibrated outer probabilities
    outer_probs: Dict[str, Any] = {arm: np.empty(outer_n, dtype=np.float64) for arm in ARM_NAMES}
    platt_fallbacks = 0
    platt_total = 0
    selected_c: Dict[Tuple[int, str], float] = {}
    oof_thresholds_q20: Dict[Tuple[int, str], float] = {}
    outer_l1_probs: Dict[str, Any] = {}
    if eval_l1_and_arm:
        n_l1_out = len(dataset_bundle["l1_out_years"])
        outer_l1_probs = {arm: np.empty(n_l1_out, dtype=np.float64) for arm in ARM_NAMES}

    for yr in OUTER_VAL_YEARS:
        inner_yrs = [iy for iy in ALL_VAL_YEARS if iy < yr]
        y_oof = np.concatenate([y_l4[prefixes[iy]["val_idx"]] for iy in inner_yrs])
        w_oof = np.concatenate([prefixes[iy]["w_va"] for iy in inner_yrs])
        w_oof_sum = float(np.sum(w_oof))
        lo, hi = outer_slices[yr]
        y_tr_yr = y_l4[prefixes[yr]["train_idx"]]
        w_tr_yr = prefixes[yr]["w_tr"]
        train_base_rate = float(np.sum(w_tr_yr * y_tr_yr) / np.sum(w_tr_yr))

        l1_yr_idx = prefixes[yr]["l1_yr_idx"]

        for arm in ARM_NAMES:
            # Find C* minimizing inner OOF wave-weighted Brier (ties -> smaller C via strict <)
            best_ci = 0
            best_brier = float("inf")
            best_z_oof = None
            for ci in range(len(C_GRID)):
                z_oof = np.concatenate([val_logits[(iy, arm)][ci] for iy in inner_yrs])
                p_oof = np.where(z_oof >= 0.0, 1.0 / (1.0 + np.exp(-z_oof)), np.exp(z_oof) / (1.0 + np.exp(z_oof)))
                brier = float(np.sum(w_oof * (p_oof - y_oof) ** 2)) / w_oof_sum
                if brier < best_brier - 1e-15:
                    best_brier = brier
                    best_ci = ci
                    best_z_oof = z_oof
            assert best_z_oof is not None
            selected_c[(yr, arm)] = C_GRID[best_ci]

            # 1D Platt calibration on selected inner OOF logits
            platt_total += 1
            a_p, b_p, platt_ok = fit_platt_1d(best_z_oof, y_oof, w_oof)
            z_va = val_logits[(yr, arm)][best_ci]
            if platt_ok:
                eta_va = a_p * z_va + b_p
                p_va = np.where(eta_va >= 0.0, 1.0 / (1.0 + np.exp(-eta_va)), np.exp(eta_va) / (1.0 + np.exp(eta_va)))
                eta_oof = a_p * best_z_oof + b_p
                p_oof_cal = np.where(eta_oof >= 0.0, 1.0 / (1.0 + np.exp(-eta_oof)), np.exp(eta_oof) / (1.0 + np.exp(eta_oof)))
            else:
                platt_fallbacks += 1
                p_va = np.full(len(z_va), train_base_rate, dtype=np.float64)
                p_oof_cal = np.full(len(best_z_oof), train_base_rate, dtype=np.float64)

            outer_probs[arm][lo:hi] = p_va

            if eval_l1_and_arm and len(l1_yr_idx) > 0:
                oof_thresholds_q20[(yr, arm)] = float(np.quantile(p_oof_cal, 1.0 - ALARM_BUDGET_Q))
                if platt_ok:
                    beta_sel = fitted_betas_outer[(yr, arm)][best_ci]
                    z_l1 = prefixes[yr]["arms"][arm]["X_l1"] @ beta_sel
                    eta_l1 = a_p * z_l1 + b_p
                    p_l1 = np.where(eta_l1 >= 0.0, 1.0 / (1.0 + np.exp(-eta_l1)), np.exp(eta_l1) / (1.0 + np.exp(eta_l1)))
                else:
                    p_l1 = np.full(len(l1_yr_idx), train_base_rate, dtype=np.float64)
                outer_l1_probs[arm][l1_yr_idx] = p_l1

    # 4. Exact per-year weighted DeLong AUCs, Brier scores, and paired influence vectors z_i (outer_n x 4)
    # 4 paired comparisons: 0=(L2-01, M0), 1=(L2-01, M1_unord), 2=(L2-02, M0), 3=(L2-02, M1_unord)
    comp_pairs = (("M1_L2_01", "M0"), ("M1_L2_01", "M1_unordered"), ("M1_L2_02", "M0"), ("M1_L2_02", "M1_unordered"))
    auc_by_yr: Dict[str, Any] = {arm: np.empty(4, dtype=np.float64) for arm in ARM_NAMES}
    brier_by_yr: Dict[str, Any] = {arm: np.empty(4, dtype=np.float64) for arm in ARM_NAMES}
    u_outer: Dict[str, Any] = {arm: np.empty(outer_n, dtype=np.float64) for arm in ARM_NAMES}

    for yi, yr in enumerate(OUTER_VAL_YEARS):
        lo, hi = outer_slices[yr]
        yy = y_outer[lo:hi]
        ww = outer_w[lo:hi]
        w_sum = float(np.sum(ww))
        for arm in ARM_NAMES:
            pp = outer_probs[arm][lo:hi]
            auc_y, u_y = weighted_delong_auc_and_influence(yy, pp, ww)
            auc_by_yr[arm][yi] = auc_y
            u_outer[arm][lo:hi] = u_y
            brier_by_yr[arm][yi] = float(np.sum(ww * (pp - yy) ** 2)) / w_sum

    # 4-year equal-weighted point estimates delta_hat (length 4) and paired influence z_mat (outer_n x 4)
    delta_hat = np.empty(4, dtype=np.float64)
    z_mat = np.empty((outer_n, 4), dtype=np.float64)
    brier_ok = np.empty(4, dtype=bool)
    yearly_ok = np.empty(4, dtype=bool)
    delta_ok = np.empty(4, dtype=bool)

    for ci, (cand, base) in enumerate(comp_pairs):
        d_yrs = auc_by_yr[cand] - auc_by_yr[base]
        delta_hat[ci] = float(np.mean(d_yrs))
        z_mat[:, ci] = 0.25 * (u_outer[cand] - u_outer[base])
        delta_ok[ci] = delta_hat[ci] >= DELTA
        brier_ok[ci] = float(np.mean(brier_by_yr[cand])) <= float(np.mean(brier_by_yr[base])) + G1_BRIER_TOL
        yearly_ok[ci] = int(np.sum(d_yrs > 0.0)) >= G1_MIN_POS_YEARS

    # 5. Within-stratum anti-Simpson gate (G5) & 10-LOSO retention gate (G6)
    within_ok = np.empty(4, dtype=bool)
    loso_ok = np.empty(4, dtype=bool)

    # Compute per-(symbol, year) AUCs for all 4 arms once
    strata_indices = cache["strata_indices"]
    sym_yr_deltas = np.full((10, 4, 4), np.nan, dtype=np.float64)  # (sym, yr_idx, comp)
    sym_yr_weights = np.zeros((10, 4), dtype=np.float64)
    yr_to_yi = {yr: idx for idx, yr in enumerate(OUTER_VAL_YEARS)}

    for s_id, yr, idx in strata_indices:
        yy = y_outer[idx]
        pos_c = int(np.sum(yy > 0.5))
        neg_c = len(yy) - pos_c
        if pos_c < G1_WITHIN_STRATUM_MIN_CLASS or neg_c < G1_WITHIN_STRATUM_MIN_CLASS:
            continue
        ww = outer_w[idx]
        yi = yr_to_yi[yr]
        sym_yr_weights[s_id, yi] = float(np.sum(ww))
        arm_aucs = {arm: weighted_auc_only(yy, outer_probs[arm][idx], ww) for arm in ARM_NAMES}
        for ci, (cand, base) in enumerate(comp_pairs):
            sym_yr_deltas[s_id, yi, ci] = arm_aucs[cand] - arm_aucs[base]

    tot_eval_w = float(np.sum(sym_yr_weights))
    for ci in range(4):
        if tot_eval_w <= 0.0 or delta_hat[ci] <= 0.0:
            within_ok[ci] = False
        else:
            valid_m = sym_yr_weights > 0.0
            w_avg = float(np.sum(sym_yr_weights[valid_m] * sym_yr_deltas[:, :, ci][valid_m])) / tot_eval_w
            pos_syms = 0
            for s_id in range(10):
                sv = valid_m[s_id]
                if np.any(sv) and float(np.mean(sym_yr_deltas[s_id, sv, ci])) > 0.0:
                    pos_syms += 1
            within_ok[ci] = (w_avg >= G1_WITHIN_RETENTION_MIN * delta_hat[ci]) and (w_avg > 0.0) and (pos_syms >= G1_MIN_POS_SYMBOLS)

    # 10-LOSO retention
    loso_year_indices = cache["loso_year_indices"]
    loso_min_delta = np.full(4, float("inf"), dtype=np.float64)
    for drop_s in range(10):
        yr_lists = loso_year_indices[drop_s]
        d_acc = np.zeros(4, dtype=np.float64)
        valid_loso = True
        for yi in range(4):
            loc = yr_lists[yi]
            yy = y_outer[loc]
            if int(np.sum(yy > 0.5)) == 0 or int(np.sum(yy <= 0.5)) == 0:
                valid_loso = False
                break
            ww = outer_w[loc]
            aucs_loc = {arm: weighted_auc_only(yy, outer_probs[arm][loc], ww) for arm in ARM_NAMES}
            for ci, (cand, base) in enumerate(comp_pairs):
                d_acc[ci] += 0.25 * (aucs_loc[cand] - aucs_loc[base])
        if valid_loso:
            loso_min_delta = np.minimum(loso_min_delta, d_acc)
        else:
            loso_min_delta[:] = -1.0

    for ci in range(4):
        loso_ok[ci] = (delta_hat[ci] > 0.0) and (loso_min_delta[ci] >= G1_LOSO_RETENTION_MIN * delta_hat[ci])

    # 6. Zero-retrain L1_SUBOPP_EQUAL_WEIGHT & L4_ARM replay diagnostics
    l1_dauc_s1_unord = 0.0
    l1_dauc_s2_unord = 0.0
    arm_lead_s1_unord: Optional[float] = None
    arm_lead_s2_unord: Optional[float] = None
    arm_both_s1 = 0
    arm_m1_only_s1 = 0
    arm_base_only_s1 = 0
    arm_neither_s1 = 0
    arm_both_s2 = 0
    arm_m1_only_s2 = 0
    arm_base_only_s2 = 0
    arm_neither_s2 = 0

    if eval_l1_and_arm and y_l1_outer is not None:
        l1_eq_w = dataset_bundle["l1_out_eq_weights"]
        d1_l1 = 0.0
        d2_l1 = 0.0
        for yr in OUTER_VAL_YEARS:
            idx_l1 = prefixes[yr]["l1_yr_idx"]
            yy1 = y_l1_outer[idx_l1]
            ww1 = l1_eq_w[idx_l1]
            a_un = weighted_auc_only(yy1, outer_l1_probs["M1_unordered"][idx_l1], ww1)
            a_s1 = weighted_auc_only(yy1, outer_l1_probs["M1_L2_01"][idx_l1], ww1)
            a_s2 = weighted_auc_only(yy1, outer_l1_probs["M1_L2_02"][idx_l1], ww1)
            d1_l1 += 0.25 * (a_s1 - a_un)
            d2_l1 += 0.25 * (a_s2 - a_un)
        l1_dauc_s1_unord = d1_l1
        l1_dauc_s2_unord = d2_l1

        # Fast L4_ARM per-symbol H8 cooldown replay for M1_unordered, M1_L2_01, M1_L2_02
        n_sub = dataset_bundle["l1_out_n_subopps"]
        arm_order = cache["arm_order_by_year"]

        def _first_actionable_per_sub(arm_name: str) -> Any:
            first_bar = np.full(n_sub, -1, dtype=np.int64)
            for yr in OUTER_VAL_YEARS:
                yr_pos = prefixes[yr]["l1_yr_idx"]
                thr = oof_thresholds_q20[(yr, arm_name)]
                probs_yr = outer_l1_probs[arm_name][yr_pos]
                for s_id, (loc_s, bars_s, subs_s) in arm_order[yr].items():
                    ps = probs_yr[loc_s]
                    hit_pos = np.flatnonzero(ps >= thr)
                    last_acc = -999999999
                    for hp in hit_pos:
                        b_cur = int(bars_s[hp])
                        if b_cur >= last_acc + PRIMARY_HORIZON:
                            last_acc = b_cur
                            sb = int(subs_s[hp])
                            if first_bar[sb] < 0:
                                first_bar[sb] = b_cur
            return first_bar

        fb_un = _first_actionable_per_sub("M1_unordered")
        fb_s1 = _first_actionable_per_sub("M1_L2_01")
        fb_s2 = _first_actionable_per_sub("M1_L2_02")

        both1 = (fb_s1 >= 0) & (fb_un >= 0)
        arm_both_s1 = int(np.sum(both1))
        arm_m1_only_s1 = int(np.sum((fb_s1 >= 0) & (fb_un < 0)))
        arm_base_only_s1 = int(np.sum((fb_s1 < 0) & (fb_un >= 0)))
        arm_neither_s1 = int(n_sub - arm_both_s1 - arm_m1_only_s1 - arm_base_only_s1)
        if arm_both_s1 > 0:
            arm_lead_s1_unord = float(np.mean(fb_un[both1] - fb_s1[both1]))
        both2 = (fb_s2 >= 0) & (fb_un >= 0)
        arm_both_s2 = int(np.sum(both2))
        arm_m1_only_s2 = int(np.sum((fb_s2 >= 0) & (fb_un < 0)))
        arm_base_only_s2 = int(np.sum((fb_s2 < 0) & (fb_un >= 0)))
        arm_neither_s2 = int(n_sub - arm_both_s2 - arm_m1_only_s2 - arm_base_only_s2)
        if arm_both_s2 > 0:
            arm_lead_s2_unord = float(np.mean(fb_un[both2] - fb_s2[both2]))

    res_out = {
        "support_ok": support_ok,
        "delta_hat": delta_hat,     # shape (4,)
        "z_mat": z_mat,             # shape (outer_n, 4)
        "delta_ok": delta_ok,       # shape (4,)
        "brier_ok": brier_ok,       # shape (4,)
        "yearly_ok": yearly_ok,     # shape (4,)
        "within_ok": within_ok,     # shape (4,)
        "loso_ok": loso_ok,         # shape (4,)
        "platt_fallbacks": platt_fallbacks,
        "platt_total": platt_total,
        "l1_dauc_s1_unord": l1_dauc_s1_unord,
        "l1_dauc_s2_unord": l1_dauc_s2_unord,
        "arm_lead_s1_unord": arm_lead_s1_unord,
        "arm_lead_s2_unord": arm_lead_s2_unord,
        "arm_both_s1": arm_both_s1,
        "arm_m1_only_s1": arm_m1_only_s1,
        "arm_base_only_s1": arm_base_only_s1,
        "arm_neither_s1": arm_neither_s1,
        "arm_both_s2": arm_both_s2,
        "arm_m1_only_s2": arm_m1_only_s2,
        "arm_base_only_s2": arm_base_only_s2,
        "arm_neither_s2": arm_neither_s2,
    }
    if return_outer_probs:
        res_out["outer_probs"] = outer_probs
    return res_out


def generate_multinomial_multiplier_matrix(G: int, B: int, seed_u64: int) -> Any:
    """Generate exact CR1-scaled centered Multinomial(G; 1/G..1/G) cluster multiplier matrix M (B x G)."""
    import numpy as np

    rng = np.random.default_rng(int(seed_u64))
    idx = rng.integers(0, G, size=(B, G), dtype=np.int32)
    row_offsets = (np.arange(B, dtype=np.int64) * G)[:, None]
    flat = (row_offsets + idx).ravel()
    counts = np.bincount(flat, minlength=B * G).reshape(B, G).astype(np.float64)
    scale = math.sqrt(float(G) / float(max(1, G - 1)))
    counts -= 1.0
    counts *= scale
    return counts


def cluster_resample_batch_all_schemes(
    *,
    delta_batch: Any,              # shape (R, 4)
    z_batch: Any,                  # shape (R, outer_n, 4)
    cluster_ids_map: Dict[str, Tuple[Any, int]],
    seed_fn: Any,                  # callable(scheme_name) -> seed_u64
    B: int = RESAMPLE_B,
) -> Dict[str, Any]:
    """Compute exact B=20,000 shared paired cluster resampling p-values, Bonferroni LCB, two-sided 95% CI,
    and CR1 Student-t dual-track across all 7 clusterings for a batch of R replicates using fast BLAS DGEMM.
    """
    import numpy as np
    import scipy.stats as stats

    R = delta_batch.shape[0]
    per_scheme_p: Dict[str, Any] = {}
    per_scheme_lcb: Dict[str, Any] = {}
    per_scheme_ci_lo: Dict[str, Any] = {}
    per_scheme_ci_hi: Dict[str, Any] = {}
    per_scheme_se: Dict[str, Any] = {}
    per_scheme_t_p: Dict[str, Any] = {}

    q_sim_idx = int(math.ceil((1.0 - BONF_SIM_ALPHA) * B)) - 1
    q_975_idx = int(math.ceil(0.975 * B)) - 1
    q_025_idx = max(0, int(math.floor(0.025 * B)) - 1)

    for scheme_name, (cid_arr, G) in cluster_ids_map.items():
        # Aggregate z_batch into cluster score matrix S_all of shape (G, R*4)
        S_all = np.zeros((G, R, 4), dtype=np.float64)
        # Fast vectorized scatter-add per cluster using bincount / add.at over outer_n
        # Reshape z_batch to (outer_n, R*4)
        z_flat = np.transpose(z_batch, (1, 0, 2)).reshape(z_batch.shape[1], R * 4)
        S_flat = np.zeros((G, R * 4), dtype=np.float64)
        np.add.at(S_flat, cid_arr, z_flat)

        # CR1 analytic SE & Student-t(G-1) p-values (dual-track)
        scale_var = float(G) / float(max(1, G - 1))
        se_arr = np.sqrt(scale_var * np.sum(S_flat * S_flat, axis=0)).reshape(R, 4)
        safe_se = np.where(se_arr > 1e-15, se_arr, 1.0)
        t_stat = np.where(se_arr > 1e-15, delta_batch / safe_se, 0.0)
        t_p = stats.t.sf(t_stat, df=max(1, G - 1))

        # Exact B=20,000 multinomial cluster resampling via BLAS DGEMM: E_star = M @ S_flat -> (B, R*4)
        M = generate_multinomial_multiplier_matrix(G, B, int(seed_fn(scheme_name)))
        E_star = M @ S_flat  # (B, R*4)
        del M

        d_flat = delta_batch.reshape(1, R * 4)
        # One-sided centered p-value: (1 + #{b: E_star >= delta_hat}) / (1 + B)
        ge_cnt = np.sum(E_star >= d_flat, axis=0)
        p_vals = ((1.0 + ge_cnt) / float(1 + B)).reshape(R, 4)

        # Exact empirical quantiles via partition (O(B) instead of full sort O(B log B)!)
        part_sim = np.partition(E_star, (q_025_idx, q_975_idx, q_sim_idx), axis=0)
        q_025 = part_sim[q_025_idx].reshape(R, 4)
        q_975 = part_sim[q_975_idx].reshape(R, 4)
        q_sim = part_sim[q_sim_idx].reshape(R, 4)
        del E_star, part_sim

        lcb_vals = delta_batch - q_sim
        ci_lo = delta_batch - q_975
        ci_hi = delta_batch - q_025

        per_scheme_p[scheme_name] = p_vals
        per_scheme_lcb[scheme_name] = lcb_vals
        per_scheme_ci_lo[scheme_name] = ci_lo
        per_scheme_ci_hi[scheme_name] = ci_hi
        per_scheme_se[scheme_name] = se_arr
        per_scheme_t_p[scheme_name] = t_p

    # Combine strictly within each triplet (5d, 10d, 30d) — ZERO sync_30d inside 5d!
    triplet_results: Dict[str, Any] = {}
    for sync_key, trip in CLUSTER_TRIPLETS.items():
        if not all(k in per_scheme_p for k in trip):
            continue
        p_stack = np.stack([per_scheme_p[k] for k in trip], axis=0)        # (3, R, 4)
        lcb_stack = np.stack([per_scheme_lcb[k] for k in trip], axis=0)    # (3, R, 4)
        lo_stack = np.stack([per_scheme_ci_lo[k] for k in trip], axis=0)
        hi_stack = np.stack([per_scheme_ci_hi[k] for k in trip], axis=0)

        p_rob = np.max(p_stack, axis=0)        # (R, 4)
        lcb_rob = np.min(lcb_stack, axis=0)    # (R, 4)
        ci_lo_rob = np.min(lo_stack, axis=0)
        ci_hi_rob = np.max(hi_stack, axis=0)
        binding_idx = np.argmax(p_stack, axis=0)  # (R, 4) in {0, 1, 2}

        # IUT p-value per slot (slot 1: comps 0,1; slot 2: comps 2,3) & Holm(m=2)
        p_iut_s1 = np.maximum(p_rob[:, 0], p_rob[:, 1])
        p_iut_s2 = np.maximum(p_rob[:, 2], p_rob[:, 3])
        lcb_s1 = np.minimum(lcb_rob[:, 0], lcb_rob[:, 1])
        lcb_s2 = np.minimum(lcb_rob[:, 2], lcb_rob[:, 3])
        eff_s1 = np.minimum(delta_batch[:, 0], delta_batch[:, 1])
        eff_s2 = np.minimum(delta_batch[:, 2], delta_batch[:, 3])

        # Holm m=2 step-down: min(p1, p2) <= 0.025, and if so the other <= 0.050
        p_min = np.minimum(p_iut_s1, p_iut_s2)
        p_max = np.maximum(p_iut_s1, p_iut_s2)
        first_pass = p_min <= (HOLM_ALPHA / 2.0)
        both_pass = first_pass & (p_max <= HOLM_ALPHA)
        holm_s1 = np.where(p_iut_s1 <= p_iut_s2, first_pass, both_pass)
        holm_s2 = np.where(p_iut_s2 < p_iut_s1, first_pass, both_pass)

        nom_s1 = (eff_s1 > 0.0) & holm_s1 & (lcb_s1 > 0.0)
        nom_s2 = (eff_s2 > 0.0) & holm_s2 & (lcb_s2 > 0.0)

        triplet_results[sync_key] = {
            "p_robust": p_rob,
            "lcb_robust": lcb_rob,
            "ci_lo_robust": ci_lo_rob,
            "ci_hi_robust": ci_hi_rob,
            "binding_max_p_idx": binding_idx,
            "nom_s1": nom_s1,
            "nom_s2": nom_s2,
        }

    return {
        "triplets": triplet_results,
        "per_scheme_se": per_scheme_se,
        "per_scheme_t_p": per_scheme_t_p,
        "per_scheme_p": per_scheme_p,
        "per_scheme_lcb": per_scheme_lcb,
    }


def brute_force_cluster_bootstrap_one_rep(
    *,
    y_outer: Any,
    outer_probs: Dict[str, Any],
    outer_w: Any,
    outer_slices: Dict[int, Tuple[int, int]],
    cid_arr: Any,
    G: int,
    B_bf: int,
    seed_u64: int,
) -> Tuple[Any, Any]:
    """Exact brute-force cluster bootstrap (resampling whole clusters and fully re-sorting weighted AUC)
    for Stage B parity verification (§2 Stage B). Returns (p_vals[4], lcb_vals[4]).
    """
    import numpy as np

    comp_pairs = (("M1_L2_01", "M0"), ("M1_L2_01", "M1_unordered"), ("M1_L2_02", "M0"), ("M1_L2_02", "M1_unordered"))
    # Point estimate
    delta_hat = np.zeros(4, dtype=np.float64)
    for yr in OUTER_VAL_YEARS:
        lo, hi = outer_slices[yr]
        yy = y_outer[lo:hi]
        ww = outer_w[lo:hi]
        aucs = {a: weighted_auc_only(yy, outer_probs[a][lo:hi], ww) for a in ARM_NAMES}
        for ci, (ca, ba) in enumerate(comp_pairs):
            delta_hat[ci] += 0.25 * (aucs[ca] - aucs[ba])

    rng = np.random.default_rng(int(seed_u64))
    boot_deltas = np.empty((B_bf, 4), dtype=np.float64)
    scale = math.sqrt(float(G) / float(max(1, G - 1)))

    for b in range(B_bf):
        draw = rng.integers(0, G, size=G, dtype=np.int32)
        mult_g = np.bincount(draw, minlength=G).astype(np.float64)
        w_mult = outer_w * mult_g[cid_arr]
        d_b = np.zeros(4, dtype=np.float64)
        for yr in OUTER_VAL_YEARS:
            lo, hi = outer_slices[yr]
            ww = w_mult[lo:hi]
            nz = ww > 0.0
            yy = y_outer[lo:hi][nz]
            ww_nz = ww[nz]
            aucs = {a: weighted_auc_only(yy, outer_probs[a][lo:hi][nz], ww_nz) for a in ARM_NAMES}
            for ci, (ca, ba) in enumerate(comp_pairs):
                d_b[ci] += 0.25 * (aucs[ca] - aucs[ba])
        boot_deltas[b] = d_b

    e_star = scale * (boot_deltas - delta_hat[None, :])
    p_vals = (1.0 + np.sum(e_star >= delta_hat[None, :], axis=0)) / float(1 + B_bf)
    q_sim = np.quantile(e_star, 1.0 - BONF_SIM_ALPHA, axis=0)
    lcb_vals = delta_hat - q_sim
    return p_vals, lcb_vals
