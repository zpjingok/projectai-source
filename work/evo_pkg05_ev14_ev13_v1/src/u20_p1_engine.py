"""Control-N3_v3 Calibration Engine (`P1`) for LC5-EVO-D1.2 / CP-3 / Container 3A (`U20`).

Implements ALL required G1 (`v3A`, `v3B`, `N0`, `N1`, `N2`, `N2_step`, `N3`, `N4`,
`P1_delta`, `P1_2delta`, `P2_neg_ctrl`) and G2 coherent OHLC path generator (`N0`, `N1`, `N2`,
`N2_step`, `N3`, `N4`, `P1_delta`, `P1_2delta`, `P2_neg_ctrl`) environments at full
`N = 2,000` independent full-reselection rounds with `seed_root = 20261216`.

STRICT BLINDNESS:
  - Reads ONLY `d_only_local/u20_features_and_train_y.parquet` (ZERO `>= 1577836800` Y).
  - Runs across `max_workers <= 4` with `OMP_NUM_THREADS=1`, `OPENBLAS_NUM_THREADS=1`.
"""
from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor
import math
import multiprocessing as mp
import os
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from scipy import stats as sp_stats

from u20_core import (
    ALPHA_BONF_U,
    ALPHA_FAMILY,
    C_GRID,
    D10_SYMBOL_TO_IDX,
    FAMILY_M_U,
    FP_AMBIGUOUS_SAME_BAR,
    FP_CLEAN_ADVANCE,
    FP_EARLY_BREAKDOWN,
    FP_UNRESOLVED_DRIFT,
    P1_N_ROUNDS,
    P_TRAIN_END_SHANGHAI_EXCLUSIVE,
    SEED_ROOT,
    SESSION_BUCKETS,
    evaluate_fp_gate_2000,
    evaluate_power_gate_2000,
)
from u20_models_np import (
    CausalDesignBuilder,
    _sigmoid,
    _softmax,
    fit_l2_logistic_irls,
    fit_l2_multinomial_irls,
    fit_oof_logistic_calibrator,
    fit_oof_temperature_scaler,
    stratified_4yr_delta_auc_test,
    stratified_4yr_g2_test,
    weighted_auc_np,
    weighted_brier_binary_np,
    weighted_brier_multiclass_np,
)

SESS_TO_IDX = {s: i for i, s in enumerate(SESSION_BUCKETS)}

G1_DELTA = 0.015
G1_2DELTA = 0.030
G2_DELTA_AUC = 0.020
G2_DELTA_BS = 0.020
G2_MIN_CLS_FLOOR = -0.010

# Deterministic environment seed offsets derived from seed_root = 20261216
ENV_SEED_OFFSETS: Dict[str, int] = {
    "G1_v3A": 100000,
    "G1_v3B": 200000,
    "G1_N0": 300000,
    "G1_N1": 400000,
    "G1_N2": 500000,
    "G1_N2_step": 600000,
    "G1_N3": 700000,
    "G1_N4": 800000,
    "G1_P1_delta": 900000,
    "G1_P1_2delta": 1000000,
    "G1_P2_neg_ctrl": 1100000,
    "G2_N0": 2100000,
    "G2_N1": 2200000,
    "G2_N2": 2300000,
    "G2_N2_step": 2400000,
    "G2_N3": 2500000,
    "G2_N4": 2600000,
    "G2_P1_delta": 2700000,
    "G2_P1_2delta": 2800000,
    "G2_P2_neg_ctrl": 2900000,
}

# Process-local shared context for fast zero-copy fork/worker evaluation of v3A & v3B
_WORKER_REAL_CTX: Optional[Dict[str, Any]] = None


def dataframe_to_model_arrays(df: Any) -> Dict[str, np.ndarray]:
    """Convert mother pool / blinded train-Y DataFrame to compact typed NumPy arrays."""
    sym_idx = np.array([D10_SYMBOL_TO_IDX[s] for s in df["symbol"].tolist()], dtype=np.int64)
    sess_idx = np.array([SESS_TO_IDX[s] for s in df["session_bucket"].tolist()], dtype=np.int64)
    # Encode symbol_30d_block_key to compact integer IDs
    _, sym30_id = np.unique(df["symbol_30d_block_key"].to_numpy(), return_inverse=True)

    return {
        "row_uid": df["row_uid"].to_numpy(dtype=np.int64),
        "sym_idx": sym_idx,
        "sess_idx": sess_idx,
        "year": df["year"].to_numpy(dtype=np.int64),
        "open_ts": df["open_ts"].to_numpy(dtype=np.int64),
        "close_ts": df["close_ts"].to_numpy(dtype=np.int64),
        "side": df["side"].to_numpy(dtype=np.int64),
        "d10_block_32_uid": df["d10_block_32_uid"].to_numpy(dtype=np.int64),
        "sync_30d_block_id": df["sync_30d_block_id"].to_numpy(dtype=np.int64),
        "symbol_30d_block_id": sym30_id.astype(np.int64),
        "h32_complete_window": df["h32_complete_window"].to_numpy(dtype=bool),
        "h32_fold_purged_plus4": df["h32_fold_purged_plus4"].to_numpy(dtype=bool),
        "block_32_straddles_fold": df["block_32_straddles_fold"].to_numpy(dtype=bool),
        "purge_end_ts_h32_plus4": df["purge_end_ts_h32_plus4"].to_numpy(dtype=np.int64),
        "b_log_atr60_atr240": df["b_log_atr60_atr240"].to_numpy(dtype=np.float64),
        "mask_missing_atr240": df["mask_missing_atr240"].to_numpy(dtype=np.float64),
        "q_log_atr14_atr60": df["q_log_atr14_atr60"].to_numpy(dtype=np.float64),
        "log_atr24_atr60": df["log_atr24_atr60"].to_numpy(dtype=np.float64),
        "disp_1": df["disp_1"].to_numpy(dtype=np.float64),
        "disp_4": df["disp_4"].to_numpy(dtype=np.float64),
        "disp_16": df["disp_16"].to_numpy(dtype=np.float64),
        "abs_disp_16": df["abs_disp_16"].to_numpy(dtype=np.float64),
        "signed_body": df["signed_body"].to_numpy(dtype=np.float64),
        "signed_open_gap": df["signed_open_gap"].to_numpy(dtype=np.float64),
        "signed_wick_asym": df["signed_wick_asym"].to_numpy(dtype=np.float64),
        "bar_range_atr": df["bar_range_atr"].to_numpy(dtype=np.float64),
        "signed_pos20": df["signed_pos20"].to_numpy(dtype=np.float64),
        "path_eff_16": df["path_eff_16"].to_numpy(dtype=np.float64),
        "mean_range_16_atr": df["mean_range_16_atr"].to_numpy(dtype=np.float64),
        "mask_zero_range20": df["mask_zero_range20"].to_numpy(dtype=np.float64),
        "mask_zero_path16": df["mask_zero_path16"].to_numpy(dtype=np.float64),
        "bar_shock_d8": df["bar_shock_d8"].to_numpy(dtype=np.float64),
        "y_fp_4state": df["y_fp_4state"].to_numpy(dtype=np.int64),
        "y_clean_adv": df["y_clean_adv"].to_numpy(dtype=np.int64),
        "y_clean_adv_ambig_up": df["y_clean_adv_ambig_up"].to_numpy(dtype=np.int64),
        "y_term_3state": df["y_term_3state"].to_numpy(dtype=np.int64),
    }


def _fit_select_g1_prestandardized(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    w_tr: np.ndarray,
    X_iv_tr: np.ndarray,
    y_iv_tr: np.ndarray,
    w_iv_tr: np.ndarray,
    X_iv_va: np.ndarray,
    y_iv_va: np.ndarray,
    w_iv_va: np.ndarray,
    X_va: np.ndarray,
    c_grid: Sequence[float] = C_GRID,
) -> Tuple[np.ndarray, float]:
    """Full inner C-grid reselection (warm-started along C_GRID, exact global optimum, tie -> smaller C)
    + OOF logistic calibration + outer refit for G1.
    """
    best_c = c_grid[0]
    best_bs = float("inf")
    best_oof_z: Optional[np.ndarray] = None
    best_theta: Optional[np.ndarray] = None
    prev_theta: Optional[np.ndarray] = None
    for c_val in c_grid:
        b0, beta = fit_l2_logistic_irls(X_iv_tr, y_iv_tr, w_iv_tr, c_val, max_iter=25, tol=1e-7, init_theta=prev_theta)
        prev_theta = np.concatenate(([b0], beta))
        z_iv = b0 + X_iv_va @ beta
        p_iv = _sigmoid(z_iv)
        bs = weighted_brier_binary_np(y_iv_va, p_iv, w_iv_va)
        if bs < best_bs - 1e-12:
            best_bs = bs
            best_c = c_val
            best_oof_z = z_iv
            best_theta = prev_theta.copy()
    assert best_oof_z is not None
    cal = fit_oof_logistic_calibrator(best_oof_z, y_iv_va, w_iv_va)
    b0_f, beta_f = fit_l2_logistic_irls(X_tr, y_tr, w_tr, best_c, max_iter=25, tol=1e-7, init_theta=best_theta)
    z_va = b0_f + X_va @ beta_f
    p_va = _sigmoid(cal["a"] * z_va + cal["b"])
    return p_va, float(best_c)


def _fit_select_g2_prestandardized(
    X_tr: np.ndarray,
    y_tr: np.ndarray,
    w_tr: np.ndarray,
    X_iv_tr: np.ndarray,
    y_iv_tr: np.ndarray,
    w_iv_tr: np.ndarray,
    X_iv_va: np.ndarray,
    y_iv_va: np.ndarray,
    w_iv_va: np.ndarray,
    X_va: np.ndarray,
    c_grid: Sequence[float] = C_GRID,
) -> Tuple[np.ndarray, float]:
    """Full inner C-grid reselection (warm-started along C_GRID, exact global optimum, tie -> smaller C)
    + OOF temperature scaling + outer refit for G2 (4-state).
    """
    best_c = c_grid[0]
    best_bs = float("inf")
    best_oof_z: Optional[np.ndarray] = None
    best_Theta: Optional[np.ndarray] = None
    prev_Theta: Optional[np.ndarray] = None
    for c_val in c_grid:
        b0, Beta = fit_l2_multinomial_irls(
            X_iv_tr, y_iv_tr, w_iv_tr, c_val, n_classes=4, max_iter=25, tol=1e-7, init_Theta=prev_Theta
        )
        prev_Theta = np.column_stack([b0, Beta])
        Z_iv = b0[None, :] + X_iv_va @ Beta.T
        P_iv = _softmax(Z_iv)
        bs = weighted_brier_multiclass_np(y_iv_va, P_iv, w_iv_va, n_classes=4)
        if bs < best_bs - 1e-12:
            best_bs = bs
            best_c = c_val
            best_oof_z = Z_iv
            best_Theta = prev_Theta.copy()
    assert best_oof_z is not None
    cal = fit_oof_temperature_scaler(best_oof_z, y_iv_va, w_iv_va)
    b0_f, Beta_f = fit_l2_multinomial_irls(
        X_tr, y_tr, w_tr, best_c, n_classes=4, max_iter=25, tol=1e-7, init_Theta=best_Theta
    )
    Z_va = b0_f[None, :] + X_va @ Beta_f.T
    P_va = _softmax(Z_va / float(cal["T"]))
    return P_va, float(best_c)


# =============================================================================
# 1. Real <= 2019 Training-Domain Context for v3A & v3B (ZERO >= 2020 Y!)
# =============================================================================

def prepare_real_train_v3_context(data_blind: Dict[str, np.ndarray], rho_b32: float, rho_s30: float) -> Dict[str, Any]:
    """Prepare pre-standardized 2016..2019 folds and exact block-length buckets for v3A & v3B.

    Physically asserts ZERO outer (>= 1577836800) Y values are present!
    """
    outer_m = data_blind["close_ts"] >= P_TRAIN_END_SHANGHAI_EXCLUSIVE
    if np.any(data_blind["y_clean_adv"][outer_m] != -999):
        raise AssertionError("BLINDNESS VIOLATION: outer fold Y not masked in train-Y file!")

    m_tr_dom = (
        (data_blind["close_ts"] < P_TRAIN_END_SHANGHAI_EXCLUSIVE)
        & data_blind["h32_complete_window"]
        & (~data_blind["block_32_straddles_fold"])
        & (data_blind["y_clean_adv"] >= 0)
    )
    sub = {k: v[m_tr_dom] for k, v in data_blind.items()}
    n = len(sub["year"])

    # Wave weights within each block_32
    uniq_b, inv_b = np.unique(sub["d10_block_32_uid"], return_inverse=True)
    b_cnt = np.bincount(inv_b)
    w = 1.0 / np.maximum(b_cnt[inv_b].astype(np.float64), 1.0)

    # Exact equal-length block buckets stratified by (year, block_row_count) for v3A
    b_indices_by_uid: Dict[int, np.ndarray] = {}
    order_b = np.argsort(inv_b, kind="mergesort")
    starts = np.searchsorted(inv_b[order_b], np.arange(len(uniq_b)), side="left")
    ends = np.searchsorted(inv_b[order_b], np.arange(len(uniq_b)), side="right")
    buckets: Dict[Tuple[int, int], List[np.ndarray]] = {}
    total_w = float(np.sum(w))
    swappable_w = 0.0
    singleton_blocks = 0
    for bi in range(len(uniq_b)):
        idxs = order_b[starts[bi] : ends[bi]]
        yr_b = int(sub["year"][idxs[0]])
        blen = int(len(idxs))
        buckets.setdefault((yr_b, blen), []).append(idxs)

    swap_buckets: List[List[np.ndarray]] = []
    for key, blist in sorted(buckets.items()):
        if len(blist) >= 2:
            swap_buckets.append(blist)
            swappable_w += float(len(blist))  # each block has total weight 1.0
        else:
            singleton_blocks += 1
    valid_weight_ratio = swappable_w / max(total_w, 1e-15)

    # Precompute purged fold splits inside 2016..2019: val in (2018, 2019)
    # (Using 2016->2017 inner for val=2018; 2016..2017->2018 inner for val=2019)
    def _yr_ts(yr: int) -> int:
        import datetime as _dt
        return int(_dt.datetime(yr, 1, 1, 0, 0, 0, tzinfo=_dt.timezone.utc).timestamp())

    b_max_ts = np.full(len(uniq_b), -1, dtype=np.int64)
    np.maximum.at(b_max_ts, inv_b, sub["close_ts"])
    row_b_max_ts = b_max_ts[inv_b]
    purge_ts = sub["purge_end_ts_h32_plus4"]

    folds_pre: Dict[int, Dict[str, Any]] = {}
    for v_yr in (2018, 2019):
        v_ts = _yr_ts(v_yr)
        iv_yr = v_yr - 1
        iv_ts = _yr_ts(iv_yr)
        tr_m = (sub["close_ts"] < v_ts) & (purge_ts > 0) & (purge_ts < v_ts) & (row_b_max_ts < v_ts)
        va_m = (sub["year"] == v_yr)
        itr_m = (sub["close_ts"] < iv_ts) & (purge_ts > 0) & (purge_ts < iv_ts) & (row_b_max_ts < iv_ts)
        iva_m = (sub["year"] == iv_yr)

        def _sl(mask: np.ndarray) -> Dict[str, np.ndarray]:
            return {k: v[mask] for k, v in sub.items()}

        db_v1_o = CausalDesignBuilder("V1")
        X_v1_tr = db_v1_o.fit_transform(_sl(tr_m), w[tr_m])
        X_v1_va = db_v1_o.transform(_sl(va_m))
        db_v1_i = CausalDesignBuilder("V1")
        X_v1_itr = db_v1_i.fit_transform(_sl(itr_m), w[itr_m])
        X_v1_iva = db_v1_i.transform(_sl(iva_m))

        db_u1_o = CausalDesignBuilder("U1")
        X_u1_tr = db_u1_o.fit_transform(_sl(tr_m), w[tr_m])
        X_u1_va = db_u1_o.transform(_sl(va_m))
        db_u1_i = CausalDesignBuilder("U1")
        X_u1_itr = db_u1_i.fit_transform(_sl(itr_m), w[itr_m])
        X_u1_iva = db_u1_i.transform(_sl(iva_m))

        folds_pre[v_yr] = {
            "tr_idx": np.flatnonzero(tr_m),
            "va_idx": np.flatnonzero(va_m),
            "itr_idx": np.flatnonzero(itr_m),
            "iva_idx": np.flatnonzero(iva_m),
            "X_v1_tr": X_v1_tr,
            "X_v1_va": X_v1_va,
            "X_v1_itr": X_v1_itr,
            "X_v1_iva": X_v1_iva,
            "X_u1_tr": X_u1_tr,
            "X_u1_va": X_u1_va,
            "X_u1_itr": X_u1_itr,
            "X_u1_iva": X_u1_iva,
        }

    # Cross-fitted V1 probability p_V1(i) on 2016..2019 for v3B conditional null
    p_v1_cf = np.full(n, float(np.dot(w, sub["y_clean_adv"]) / np.sum(w)), dtype=np.float64)
    # 2018 & 2019 strictly causal out-of-fold V1 probabilities; 2016 & 2017 via 2-fold year cross-fit
    for v_yr in (2018, 2019):
        fp = folds_pre[v_yr]
        p_va, _ = _fit_select_g1_prestandardized(
            fp["X_v1_tr"], sub["y_clean_adv"][fp["tr_idx"]], w[fp["tr_idx"]],
            fp["X_v1_itr"], sub["y_clean_adv"][fp["itr_idx"]], w[fp["itr_idx"]],
            fp["X_v1_iva"], sub["y_clean_adv"][fp["iva_idx"]], w[fp["iva_idx"]],
            fp["X_v1_va"],
        )
        p_v1_cf[fp["va_idx"]] = p_va
    for hold_yr, fit_yr in ((2016, 2017), (2017, 2016)):
        m_h = (sub["year"] == hold_yr)
        m_f = (sub["year"] == fit_yr)
        db = CausalDesignBuilder("V1")
        Xf = db.fit_transform({k: v[m_f] for k, v in sub.items()}, w[m_f])
        Xh = db.transform({k: v[m_h] for k, v in sub.items()})
        b0, beta = fit_l2_logistic_irls(Xf, sub["y_clean_adv"][m_f], w[m_f], 0.1)
        p_v1_cf[m_h] = _sigmoid(b0 + Xh @ beta)
    p_v1_cf = np.clip(p_v1_cf, 0.02, 0.98)

    # Compact cluster IDs for v3B latent Gaussian generation
    _, sync_inv = np.unique(sub["sync_30d_block_id"], return_inverse=True)
    # Calibrate latent Gaussian variance shares (bounded safely so sum <= 0.95)
    rb = min(max(float(rho_b32), 0.0), 0.70)
    rs = min(max(float(rho_s30), 0.0), 0.25)
    if rb + rs > 0.90:
        scale = 0.90 / (rb + rs)
        rb *= scale
        rs *= scale
    ri = max(0.05, 1.0 - rb - rs)

    return {
        "n": n,
        "y_real": sub["y_clean_adv"].copy(),
        "side": sub["side"].astype(np.float64),
        "w": w,
        "year": sub["year"].copy(),
        "block_32_uid": sub["d10_block_32_uid"].copy(),
        "symbol_30d_id": sub["symbol_30d_block_id"].copy(),
        "sync_30d_id": sub["sync_30d_block_id"].copy(),
        "inv_b": inv_b,
        "n_b": len(uniq_b),
        "sync_inv": sync_inv,
        "n_sync": int(sync_inv.max()) + 1,
        "swap_buckets": swap_buckets,
        "valid_weight_ratio": valid_weight_ratio,
        "singleton_blocks": singleton_blocks,
        "folds_pre": folds_pre,
        "p_v1_cf": p_v1_cf,
        "z_thresh_v3b": sp_stats.norm.ppf(p_v1_cf),
        "rho_b32": rb,
        "rho_s30": rs,
        "rho_indiv": ri,
    }


def _eval_real_v3_round(mode: str, round_idx: int, seed: int) -> Tuple[float, bool, bool]:
    """Run one full-reselection round of v3A or v3B on real <= 2019 D10."""
    ctx = _WORKER_REAL_CTX
    assert ctx is not None
    rng = np.random.default_rng(seed)

    if mode == "G1_v3A":
        y_sim = ctx["y_real"].copy()
        for blist in ctx["swap_buckets"]:
            k = len(blist)
            perm = rng.permutation(k)
            # Copy source block Y values before overwriting
            src_vals = [ctx["y_real"][blist[j]] for j in perm]
            for i in range(k):
                y_sim[blist[i]] = src_vals[i]
    elif mode == "G1_v3B":
        eb = rng.standard_normal(ctx["n_b"])
        es = rng.standard_normal(ctx["n_sync"])
        ei = rng.standard_normal(ctx["n"])
        # Directional sign s matches real bidirectional futures physics (+rho within same side, -rho opposite side)
        s_vec = ctx["side"]
        Z = (
            math.sqrt(ctx["rho_b32"]) * s_vec * eb[ctx["inv_b"]]
            + math.sqrt(ctx["rho_s30"]) * s_vec * es[ctx["sync_inv"]]
            + math.sqrt(ctx["rho_indiv"]) * ei
        )
        y_sim = (Z < ctx["z_thresh_v3b"]).astype(np.int64)
    else:
        raise ValueError(mode)

    w = ctx["w"]
    va_indices = []
    p_v1_list = []
    p_u1_list = []
    for v_yr in (2018, 2019):
        fp = ctx["folds_pre"][v_yr]
        p_v1, _ = _fit_select_g1_prestandardized(
            fp["X_v1_tr"], y_sim[fp["tr_idx"]], w[fp["tr_idx"]],
            fp["X_v1_itr"], y_sim[fp["itr_idx"]], w[fp["itr_idx"]],
            fp["X_v1_iva"], y_sim[fp["iva_idx"]], w[fp["iva_idx"]],
            fp["X_v1_va"],
        )
        p_u1, _ = _fit_select_g1_prestandardized(
            fp["X_u1_tr"], y_sim[fp["tr_idx"]], w[fp["tr_idx"]],
            fp["X_u1_itr"], y_sim[fp["itr_idx"]], w[fp["itr_idx"]],
            fp["X_u1_iva"], y_sim[fp["iva_idx"]], w[fp["iva_idx"]],
            fp["X_u1_va"],
        )
        va_indices.append(fp["va_idx"])
        p_v1_list.append(p_v1)
        p_u1_list.append(p_u1)

    va_all = np.concatenate(va_indices)
    p_v1_all = np.concatenate(p_v1_list)
    p_u1_all = np.concatenate(p_u1_list)
    schemes = {
        "block_32": ctx["block_32_uid"][va_all],
        "symbol_x_30d": ctx["symbol_30d_id"][va_all],
        "sync_30d": ctx["sync_30d_id"][va_all],
    }
    res = stratified_4yr_delta_auc_test(
        ctx["year"][va_all],
        y_sim[va_all],
        p_u1_all,
        p_v1_all,
        w[va_all],
        schemes,
        val_years=(2018, 2019),
        m_bonf=FAMILY_M_U,
    )
    d_auc = float(res["mean_4yr_delta_auc"])
    rej_nom = bool(res["max_p_one_sided"] <= ALPHA_FAMILY)
    rej_promo = bool(d_auc >= G1_DELTA and res["min_lb_1s_95_bonf"] > 0.0)
    return d_auc, rej_nom, rej_promo


# =============================================================================
# 2. Synthetic G1 Generator & Full-Reselection Runner (N0..N4, P1, P2)
# =============================================================================

def _generate_synthetic_g1_dataset(
    env_name: str,
    rng: np.random.Generator,
    gamma_signal: float = 0.0,
    *,
    waves_per_year: int = 440,
) -> Dict[str, np.ndarray]:
    """Generate 8-year (2016..2023) synthetic G1 dataset matching RC2.1 §4.3 & D10 structure."""
    years_all = np.arange(2016, 2024, dtype=np.int64)
    n_years = len(years_all)
    n_syms = 10
    total_waves = n_years * waves_per_year

    w_year = np.repeat(years_all, waves_per_year)
    w_sym = rng.integers(0, n_syms, size=total_waves)
    # 12 sync 30d blocks per year -> 96 sync blocks over 8 years (matching D10 98)
    w_month = rng.integers(0, 12, size=total_waves)
    w_sync30 = (w_year - 2016) * 12 + w_month
    w_sym30 = w_sym * 100 + w_sync30
    w_lens = rng.choice(np.array([1, 2, 4, 8], dtype=np.int64), size=total_waves)
    n_obs = int(np.sum(w_lens))

    wave_id = np.repeat(np.arange(total_waves, dtype=np.int64), w_lens)
    year = np.repeat(w_year, w_lens)
    sym = np.repeat(w_sym, w_lens)
    sync30 = np.repeat(w_sync30, w_lens)
    sym30 = np.repeat(w_sym30, w_lens)
    w_obs = 1.0 / np.repeat(w_lens.astype(np.float64), w_lens)

    # Volatility features b, q and causal displacements (V1 base)
    if env_name == "G1_N2_step":
        b = rng.standard_normal(n_obs) * 0.5
        q = rng.standard_normal(n_obs) * 0.5
        tf_bucket = rng.integers(0, 3, size=n_obs)  # 0=30m, 1=60m, 2=240m
    else:
        b = rng.standard_normal(n_obs) * 0.6
        q = rng.standard_normal(n_obs) * 0.5
        tf_bucket = np.ones(n_obs, dtype=np.int64)

    disp = rng.standard_normal((n_obs, 4))

    # U1 extra 7 causal price features
    u_extra = rng.standard_normal((n_obs, 7))
    if env_name == "G1_N2":
        # Nonlinear proxy of q injected into U1 features (must NOT fool V1 quadratic control!)
        u_extra[:, 0] = np.exp(0.35 * q) + 0.5 * rng.standard_normal(n_obs)
        u_extra[:, 1] = np.abs(q) + 0.5 * rng.standard_normal(n_obs)
    elif env_name == "G1_N2_step":
        # Range features correlated with exp(q), no oracle step leak
        u_extra[:, 0] = np.exp(0.3 * q) + 0.6 * rng.standard_normal(n_obs)
        u_extra[:, 1] = q * q + 0.6 * rng.standard_normal(n_obs)
    elif env_name == "G1_P2_neg_ctrl":
        # Feature scaling shift ONLY (no signal!)
        u_extra = u_extra * 2.5 + 0.7
        disp = disp * 1.8

    # Construct V1 and U1 design matrices
    X_v1 = np.column_stack([b, q, b * b, q * q, b * q, disp])
    if env_name == "G1_N2_step":
        X_v1 = np.column_stack([X_v1, (tf_bucket == 2).astype(np.float64), (tf_bucket == 2) * q])
    X_u1 = np.column_stack([X_v1, u_extra])

    # Latent logistic probability + cluster dependence
    if env_name == "G1_N0":
        logit_p = np.zeros(n_obs, dtype=np.float64)
        rho_w, rho_s = 0.0, 0.0
    elif env_name == "G1_N1":
        logit_p = -0.3 + 0.3 * b + 0.2 * q
        rho_w, rho_s = 0.4, 0.0
    elif env_name == "G1_N2":
        logit_p = -0.3 + 0.5 * b + 0.4 * q + 0.3 * b * q + 0.2 * (q * q)
        rho_w, rho_s = 0.25, 0.0
    elif env_name == "G1_N2_step":
        step = ((q < -0.65) & (tf_bucket == 2)).astype(np.float64)
        logit_p = -0.6 + 1.4 * step
        rho_w, rho_s = 0.25, 0.0
    elif env_name == "G1_N3":
        logit_p = -0.3 + 0.4 * b + 0.3 * q
        rho_w, rho_s = 0.30, 0.20
    elif env_name == "G1_N4":
        yr_drift = -0.5 + ((year - 2016).astype(np.float64) / 7.0) * 1.0
        logit_p = yr_drift + 0.35 * b + 0.3 * q
        rho_w, rho_s = 0.25, 0.0
    elif env_name in ("G1_P1_delta", "G1_P1_2delta"):
        u_sig = (0.7 * u_extra[:, 0] - 0.5 * u_extra[:, 1] + 0.5 * u_extra[:, 2]) / math.sqrt(0.7**2 + 0.5**2 + 0.5**2)
        logit_p = -0.3 + 0.5 * b + 0.4 * q + 0.3 * b * q + 0.2 * (q * q) + float(gamma_signal) * u_sig
        rho_w, rho_s = 0.25, 0.05
    elif env_name == "G1_P2_neg_ctrl":
        yr_shift = -0.8 + ((year - 2016).astype(np.float64) / 7.0) * 1.0
        logit_p = yr_shift + 0.4 * b + 0.3 * q
        rho_w, rho_s = 0.25, 0.0
    else:
        raise ValueError("Unknown G1 env: " + env_name)

    p_true = np.clip(_sigmoid(logit_p), 1e-4, 1.0 - 1e-4)
    if rho_w == 0.0 and rho_s == 0.0:
        y = (rng.random(n_obs) < p_true).astype(np.int64)
    else:
        ew = rng.standard_normal(total_waves)
        es = rng.standard_normal(n_years * 12)
        ei = rng.standard_normal(n_obs)
        Z = (
            math.sqrt(rho_w) * ew[wave_id]
            + math.sqrt(rho_s) * es[sync30]
            + math.sqrt(max(1e-6, 1.0 - rho_w - rho_s)) * ei
        )
        y = (Z < sp_stats.norm.ppf(p_true)).astype(np.int64)

    return {
        "year": year,
        "wave_id": wave_id,
        "sym30": sym30,
        "sync30": sync30,
        "w": w_obs,
        "X_v1": X_v1,
        "X_u1": X_u1,
        "y": y,
    }


def _run_synthetic_g1_round(env_name: str, seed: int, gamma_signal: float = 0.0) -> Tuple[float, bool, bool]:
    rng = np.random.default_rng(seed)
    ds = _generate_synthetic_g1_dataset(env_name, rng, gamma_signal=gamma_signal)
    year = ds["year"]
    w = ds["w"]
    y = ds["y"]
    Xv = ds["X_v1"]
    Xu = ds["X_u1"]

    va_idxs = []
    pv_list = []
    pu_list = []

    for v_yr in (2020, 2021, 2022, 2023):
        tr_m = year < v_yr
        va_m = year == v_yr
        itr_m = year < (v_yr - 1)
        iva_m = year == (v_yr - 1)

        # Standardize strictly inside training fold
        def _std(X: np.ndarray, m_fit: np.ndarray, m_ap1: np.ndarray, m_ap2: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
            wf = w[m_fit]
            ws = max(float(np.sum(wf)), 1e-15)
            mu = (wf @ X[m_fit]) / ws
            sd = np.sqrt(np.maximum((wf @ ((X[m_fit] - mu) ** 2)) / ws, 1e-24))
            return (X[m_fit] - mu) / sd, (X[m_ap1] - mu) / sd, (X[m_ap2] - mu) / sd

        Xv_tr, Xv_va, _ = _std(Xv, tr_m, va_m, va_m)
        Xv_itr, Xv_iva, _ = _std(Xv, itr_m, iva_m, iva_m)
        Xu_tr, Xu_va, _ = _std(Xu, tr_m, va_m, va_m)
        Xu_itr, Xu_iva, _ = _std(Xu, itr_m, iva_m, iva_m)

        pv, _ = _fit_select_g1_prestandardized(
            Xv_tr, y[tr_m], w[tr_m], Xv_itr, y[itr_m], w[itr_m], Xv_iva, y[iva_m], w[iva_m], Xv_va
        )
        pu, _ = _fit_select_g1_prestandardized(
            Xu_tr, y[tr_m], w[tr_m], Xu_itr, y[itr_m], w[itr_m], Xu_iva, y[iva_m], w[iva_m], Xu_va
        )
        va_idxs.append(np.flatnonzero(va_m))
        pv_list.append(pv)
        pu_list.append(pu)

    va_all = np.concatenate(va_idxs)
    pv_all = np.concatenate(pv_list)
    pu_all = np.concatenate(pu_list)
    schemes = {
        "block_32": ds["wave_id"][va_all],
        "symbol_x_30d": ds["sym30"][va_all],
        "sync_30d": ds["sync30"][va_all],
    }
    res = stratified_4yr_delta_auc_test(
        year[va_all], y[va_all], pu_all, pv_all, w[va_all], schemes, val_years=(2020, 2021, 2022, 2023), m_bonf=FAMILY_M_U
    )
    d_auc = float(res["mean_4yr_delta_auc"])
    rej_nom = bool(res["max_p_one_sided"] <= ALPHA_FAMILY)
    rej_promo = bool(d_auc >= G1_DELTA and res["min_lb_1s_95_bonf"] > 0.0)
    return d_auc, rej_nom, rej_promo


def calibrate_g1_gamma(target_delta: float, design_seed: int, max_workers: int = 4) -> Dict[str, Any]:
    """Calibrate G1 P1 signal strength gamma via bisection on an independent fixed synthetic design set."""
    lo, hi = 0.05, 1.50
    best_g = 0.35
    best_d = 0.0
    spawn_ctx = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=min(4, max_workers), mp_context=spawn_ctx) as ex:
        for _ in range(12):
            mid = 0.5 * (lo + hi)
            tasks = [("G1_P1_delta", k * 4, (k + 1) * 4, design_seed, mid) for k in range(4)]
            batches = list(ex.map(_worker_batch_g1, tasks))
            vals = [x[0] for b in batches for x in b]
            mean_d = float(np.mean(vals))
            best_g, best_d = mid, mean_d
            if abs(mean_d - target_delta) <= 0.0008:
                break
            if mean_d < target_delta:
                lo = mid
            else:
                hi = mid
    return {"target_delta": target_delta, "calibrated_gamma": best_g, "design_mean_delta_auc": best_d}


# =============================================================================
# 3. Coherent Synthetic OHLC Path Generator for G2 (D1.2 §3.4, 4-state FP)
# =============================================================================

def _generate_coherent_ohlc_g2_dataset(
    env_name: str,
    rng: np.random.Generator,
    gamma_drift: float = 0.0,
    *,
    waves_per_year: int = 440,
) -> Dict[str, np.ndarray]:
    """Coherent fine-grained OHLC path generator (`D1.2 §3.4`):
    Generates actual past-20 + future-32 OHLC bars from fine sub-step increments, discrete gaps,
    and known latent volatility/trend state, computes causal V1/U1 features directly from past OHLC,
    and computes exact 4-state WORLD_CLOSE first-passage labels (+1.5A vs -1.0A, sub-step tie-break,
    same-substep -> AMBIGUOUS_SAME_BAR, unhit -> UNRESOLVED_DRIFT) directly from future OHLC!
    """
    years_all = np.arange(2016, 2024, dtype=np.int64)
    n_years = len(years_all)
    n_syms = 10
    total_waves = n_years * waves_per_year

    w_year = np.repeat(years_all, waves_per_year)
    w_sym = rng.integers(0, n_syms, size=total_waves)
    w_month = rng.integers(0, 12, size=total_waves)
    w_sync30 = (w_year - 2016) * 12 + w_month
    w_sym30 = w_sym * 100 + w_sync30
    # 1..2 anchored paths per wave (3,520..5,280 coherent 52-bar OHLC paths per round)
    w_lens = rng.choice(np.array([1, 2], dtype=np.int64), size=total_waves)
    n_obs = int(np.sum(w_lens))

    wave_id = np.repeat(np.arange(total_waves, dtype=np.int64), w_lens)
    year = np.repeat(w_year, w_lens)
    sym30 = np.repeat(w_sym30, w_lens)
    sync30 = np.repeat(w_sync30, w_lens)
    w_obs = 1.0 / np.repeat(w_lens.astype(np.float64), w_lens)

    # Latent baseline volatility states (b, q) at decision bar t (ATR60 normalized = 1.0)
    b = rng.standard_normal(n_obs) * 0.5
    q = rng.standard_normal(n_obs) * 0.45
    tf_bucket = rng.integers(0, 3, size=n_obs) if env_name == "G2_N2_step" else np.ones(n_obs, dtype=np.int64)

    # Past 20 bars OHLC (2 sub-steps/bar) -> exact causal V1 & U1 features
    n_past = 20
    n_fut = 32
    n_sub = 4  # 4 fine sub-steps per bar for genuine intrabar high/low & sub-bar tie-breaking

    # Latent trend/shape state ONLY active in P1_delta / P1_2delta
    # Shapes past bar intrabar body-vs-gap & wick asymmetry AT FIXED net close-to-close displacement
    # so V1 (disp_1/4/16, b, q) cannot see latent_state while U1 (signed_body, signed_open_gap, signed_wick_asym) sees it cleanly!
    if env_name in ("G2_P1_delta", "G2_P1_2delta"):
        latent_state = rng.standard_normal(n_obs)
        fut_drift = float(gamma_drift) * latent_state
        fut_vol_mod = np.exp(0.12 * np.clip(latent_state, -2.5, 2.5))
    else:
        latent_state = np.zeros(n_obs, dtype=np.float64)
        fut_drift = np.zeros(n_obs, dtype=np.float64)
        fut_vol_mod = np.ones(n_obs, dtype=np.float64)

    # Cluster shocks on future path (preserving exact null conditional on V1!)
    if env_name == "G2_N0":
        rho_w, rho_s = 0.0, 0.0
    elif env_name == "G2_N1":
        rho_w, rho_s = 0.40, 0.0
    elif env_name == "G2_N3":
        rho_w, rho_s = 0.30, 0.20
    else:
        rho_w, rho_s = 0.25, 0.05

    # Generate past 20-bar OHLC (normalized by A=1.0, starting from C_{-20}=100.0)
    past_sig = np.exp(0.35 * q)[:, None]  # causal local vol
    past_gaps = rng.standard_normal((n_obs, n_past)) * 0.12 * past_sig
    past_sub_inc = rng.standard_normal((n_obs, n_past, n_sub)) * (0.35 * past_sig[:, :, None] / math.sqrt(n_sub))
    if env_name in ("G2_P1_delta", "G2_P1_2delta"):
        # Shift latest bar open gap vs intrabar body equally & oppositely -> net close displacement 100% unchanged!
        body_shift = 0.45 * latent_state
        past_gaps[:, -1] -= body_shift
        past_sub_inc[:, -1, :] += (body_shift / float(n_sub))[:, None]
    past_bar_net = past_gaps + np.sum(past_sub_inc, axis=2)
    C_past = 100.0 + np.cumsum(past_bar_net, axis=1)
    C_prev_past = np.empty_like(C_past)
    C_prev_past[:, 0] = 100.0
    C_prev_past[:, 1:] = C_past[:, :-1]
    O_past = C_prev_past + past_gaps
    # Sub-step cumulative paths inside each past bar
    sub_cum_p = O_past[:, :, None] + np.cumsum(past_sub_inc, axis=2)
    H_past = np.maximum(O_past, np.max(sub_cum_p, axis=2))
    L_past = np.minimum(O_past, np.min(sub_cum_p, axis=2))
    if env_name in ("G2_P1_delta", "G2_P1_2delta"):
        # Coherent intrabar lower/upper wick asymmetry controlled by latent_state (valid OHLC: L <= min(O,C), H >= max(O,C))
        L_past[:, -1] -= np.maximum(0.0, 0.30 * latent_state)
        H_past[:, -1] += np.maximum(0.0, -0.30 * latent_state)

    # Extract EXACT causal V1 & U1 features from past OHLC (with A = 1.0)
    c_t = C_past[:, -1]
    o_t = O_past[:, -1]
    h_t = H_past[:, -1]
    l_t = L_past[:, -1]
    c_m1 = C_past[:, -2]
    c_m4 = C_past[:, -5]
    c_m16 = C_past[:, -17]

    disp_1 = c_t - c_m1
    disp_4 = c_t - c_m4
    disp_16 = c_t - c_m16
    abs_disp_16 = np.abs(disp_16)

    signed_body = c_t - o_t
    signed_open_gap = o_t - c_m1
    lower_w = np.minimum(o_t, c_t) - l_t
    upper_w = h_t - np.maximum(o_t, c_t)
    signed_wick_asym = lower_w - upper_w
    bar_range = h_t - l_t
    min20 = np.min(L_past, axis=1)
    max20 = np.max(H_past, axis=1)
    span20 = np.maximum(max20 - min20, 1e-12)
    signed_pos20 = 2.0 * (c_t - min20) / span20 - 1.0
    path_len_16 = np.sum(np.abs(np.diff(C_past[:, -17:], axis=1)), axis=1)
    path_eff_16 = np.where(path_len_16 > 1e-12, (c_t - c_m16) / np.maximum(path_len_16, 1e-12), 0.0)
    mean_range_16 = np.mean(H_past[:, -16:] - L_past[:, -16:], axis=1)

    if env_name == "G2_P2_neg_ctrl":
        # Pure scale shift on U1 features (no signal!)
        signed_body *= 2.2
        signed_pos20 *= 1.9
        path_eff_16 *= 2.4

    X_v1 = np.column_stack([b, q, b * b, q * q, b * q, disp_1, disp_4, disp_16, abs_disp_16])
    if env_name == "G2_N2_step":
        X_v1 = np.column_stack([X_v1, (tf_bucket == 2).astype(np.float64), (tf_bucket == 2) * q])
    X_u1 = np.column_stack(
        [X_v1, signed_body, signed_open_gap, signed_wick_asym, bar_range, signed_pos20, path_eff_16, mean_range_16]
    )

    # Future 32-bar coherent OHLC path (depends ONLY on baseline vol/drift + cluster shocks + P1 latent_state!)
    # Baseline vol & drift per environment
    if env_name == "G2_N0":
        fut_sig = np.full(n_obs, 0.22, dtype=np.float64)
        base_drift = np.zeros(n_obs, dtype=np.float64)
    elif env_name == "G2_N2":
        fut_sig = 0.22 * np.exp(0.22 * b + 0.28 * q + 0.10 * b * q + 0.08 * q * q)
        base_drift = 0.015 * b + 0.01 * q
    elif env_name == "G2_N2_step":
        step = ((q < -0.65) & (tf_bucket == 2)).astype(np.float64)
        fut_sig = 0.22 * np.exp(0.35 * step + 0.15 * q)
        base_drift = 0.03 * step
    elif env_name == "G2_N4":
        yr_shift = -0.025 + ((year - 2016).astype(np.float64) / 7.0) * 0.05
        fut_sig = 0.22 * np.exp(0.15 * b + 0.20 * q)
        base_drift = yr_shift
    elif env_name == "G2_P2_neg_ctrl":
        yr_shift = -0.03 + ((year - 2016).astype(np.float64) / 7.0) * 0.06
        fut_sig = 0.22 * np.exp(0.15 * b + 0.18 * q)
        base_drift = yr_shift
    else:
        fut_sig = 0.22 * np.exp(0.18 * b + 0.22 * q) * fut_vol_mod
        base_drift = 0.01 * b + fut_drift

    # Generate correlated Gaussian shocks for future sub-steps
    eps_i = rng.standard_normal((n_obs, n_fut, n_sub))
    if rho_w > 0.0 or rho_s > 0.0:
        ew = rng.standard_normal((total_waves, n_fut, n_sub))
        es = rng.standard_normal((n_years * 12, n_fut, n_sub))
        eps = (
            math.sqrt(rho_w) * ew[wave_id]
            + math.sqrt(rho_s) * es[sync30]
            + math.sqrt(max(1e-6, 1.0 - rho_w - rho_s)) * eps_i
        )
    else:
        eps = eps_i

    # Discrete open gaps + fine sub-step increments
    fut_gaps = rng.standard_normal((n_obs, n_fut)) * (0.12 * fut_sig[:, None])
    sub_inc = (base_drift[:, None, None] / float(n_sub)) + eps * (fut_sig[:, None, None] / math.sqrt(n_sub))
    # Add occasional intrabar spike volatility for realistic same-substep dual touch (~0.3% AMBIGUOUS_SAME_BAR)
    sub_spread = np.abs(rng.standard_normal((n_obs, n_fut, n_sub))) * (0.20 * fut_sig[:, None, None])

    # Cumulative relative price from C_t = 0.0
    bar_net = fut_gaps + np.sum(sub_inc, axis=2)
    C_fut_rel = np.cumsum(bar_net, axis=1)
    O_fut_rel = np.empty_like(C_fut_rel)
    O_fut_rel[:, 0] = fut_gaps[:, 0]
    O_fut_rel[:, 1:] = C_fut_rel[:, :-1] + fut_gaps[:, 1:]

    sub_close = O_fut_rel[:, :, None] + np.cumsum(sub_inc, axis=2)
    sub_open = np.empty_like(sub_close)
    sub_open[:, :, 0] = O_fut_rel
    sub_open[:, :, 1:] = sub_close[:, :, :-1]
    sub_high = np.maximum(sub_open, sub_close) + sub_spread
    sub_low = np.minimum(sub_open, sub_close) - sub_spread

    # Exact 4-state first-passage over the 32 * 4 = 128 chronological sub-steps:
    # +1.5 vs -1.0 relative to C_t = 0.0
    sh_flat = sub_high.reshape(n_obs, n_fut * n_sub)
    sl_flat = sub_low.reshape(n_obs, n_fut * n_sub)
    hit_up = sh_flat >= 1.5
    hit_dn = sl_flat <= -1.0
    any_up = np.any(hit_up, axis=1)
    any_dn = np.any(hit_dn, axis=1)
    first_up = np.where(any_up, np.argmax(hit_up, axis=1), n_fut * n_sub + 1)
    first_dn = np.where(any_dn, np.argmax(hit_dn, axis=1), n_fut * n_sub + 1)

    y_4state = np.full(n_obs, FP_UNRESOLVED_DRIFT, dtype=np.int64)
    y_4state[first_up < first_dn] = FP_CLEAN_ADVANCE
    y_4state[first_dn < first_up] = FP_EARLY_BREAKDOWN
    y_4state[(first_up == first_dn) & any_up] = FP_AMBIGUOUS_SAME_BAR

    return {
        "year": year,
        "wave_id": wave_id,
        "sym30": sym30,
        "sync30": sync30,
        "w": w_obs,
        "X_v1": X_v1,
        "X_u1": X_u1,
        "y": y_4state,
    }


def _run_synthetic_g2_round(env_name: str, seed: int, gamma_drift: float = 0.0) -> Tuple[float, float, float, bool, bool]:
    rng = np.random.default_rng(seed)
    ds = _generate_coherent_ohlc_g2_dataset(env_name, rng, gamma_drift=gamma_drift)
    year = ds["year"]
    w = ds["w"]
    y = ds["y"]
    Xv = ds["X_v1"]
    Xu = ds["X_u1"]

    va_idxs = []
    pv_list = []
    pu_list = []

    for v_yr in (2020, 2021, 2022, 2023):
        tr_m = year < v_yr
        va_m = year == v_yr
        itr_m = year < (v_yr - 1)
        iva_m = year == (v_yr - 1)

        def _std(X: np.ndarray, m_fit: np.ndarray, m_ap: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
            wf = w[m_fit]
            ws = max(float(np.sum(wf)), 1e-15)
            mu = (wf @ X[m_fit]) / ws
            sd = np.sqrt(np.maximum((wf @ ((X[m_fit] - mu) ** 2)) / ws, 1e-24))
            return (X[m_fit] - mu) / sd, (X[m_ap] - mu) / sd

        Xv_tr, Xv_va = _std(Xv, tr_m, va_m)
        Xv_itr, Xv_iva = _std(Xv, itr_m, iva_m)
        Xu_tr, Xu_va = _std(Xu, tr_m, va_m)
        Xu_itr, Xu_iva = _std(Xu, itr_m, iva_m)

        pv, _ = _fit_select_g2_prestandardized(
            Xv_tr, y[tr_m], w[tr_m], Xv_itr, y[itr_m], w[itr_m], Xv_iva, y[iva_m], w[iva_m], Xv_va
        )
        pu, _ = _fit_select_g2_prestandardized(
            Xu_tr, y[tr_m], w[tr_m], Xu_itr, y[itr_m], w[itr_m], Xu_iva, y[iva_m], w[iva_m], Xu_va
        )
        va_idxs.append(np.flatnonzero(va_m))
        pv_list.append(pv)
        pu_list.append(pu)

    va_all = np.concatenate(va_idxs)
    pv_all = np.concatenate(pv_list, axis=0)
    pu_all = np.concatenate(pu_list, axis=0)
    schemes = {
        "block_32": ds["wave_id"][va_all],
        "symbol_x_30d": ds["sym30"][va_all],
        "sync_30d": ds["sync30"][va_all],
    }
    res = stratified_4yr_g2_test(
        year[va_all],
        y[va_all],
        pu_all,
        pv_all,
        w[va_all],
        schemes,
        val_years=(2020, 2021, 2022, 2023),
        active_ovr_classes=(0, 1, 2),
        m_bonf=FAMILY_M_U,
        n_classes=4,
    )
    dm = float(res["delta_macro_ovr_auc"])
    bs = float(res["brier_skill"])
    min_c = float(res["min_single_class_delta_auc"])
    # Joint intersection-union null rejection: max(p_macro, p_bs) <= alpha (and min_c >= -0.010)
    rej_nom = bool(res["max_p_joint_1s"] <= ALPHA_FAMILY and min_c >= G2_MIN_CLS_FLOOR)
    rej_promo = bool(
        dm >= G2_DELTA_AUC
        and bs >= G2_DELTA_BS
        and min_c >= G2_MIN_CLS_FLOOR
        and res["min_lb_macro_bonf"] > 0.0
        and res["min_lb_bs_bonf"] > 0.0
    )
    return dm, bs, min_c, rej_nom, rej_promo


def calibrate_g2_gamma(target_delta_auc: float, target_brier_skill: float, design_seed: int, max_workers: int = 4) -> Dict[str, Any]:
    """Calibrate coherent OHLC path drift gamma_drift via bisection on an independent fixed design set
    so BOTH delta_macro_ovr_auc >= target_delta_auc AND brier_skill >= target_brier_skill
    (matching the tighter binding threshold within <= 0.1 * delta).
    """
    lo, hi = 0.01, 0.25
    best_g = 0.08
    best_dm = 0.0
    best_bs = 0.0
    spawn_ctx = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=min(4, max_workers), mp_context=spawn_ctx) as ex:
        for _ in range(12):
            mid = 0.5 * (lo + hi)
            tasks = [("G2_P1_delta", k * 3, (k + 1) * 3, design_seed, mid) for k in range(4)]
            batches = list(ex.map(_worker_batch_g2, tasks))
            vals = [x for b in batches for x in b]
            mean_dm = float(np.mean([v[0] for v in vals]))
            mean_bs = float(np.mean([v[1] for v in vals]))
            best_g, best_dm, best_bs = mid, mean_dm, mean_bs
            binding_ratio = min(mean_dm / target_delta_auc, mean_bs / target_brier_skill)
            if abs(binding_ratio - 1.0) <= 0.05:
                break
            if binding_ratio < 1.0:
                lo = mid
            else:
                hi = mid
    return {
        "target_delta_auc": target_delta_auc,
        "target_brier_skill": target_brier_skill,
        "calibrated_gamma_drift": best_g,
        "design_mean_delta_macro_ovr_auc": best_dm,
        "design_mean_brier_skill": best_bs,
    }


# =============================================================================
# 4. Parallel Batch Worker Runners (max_workers <= 4)
# =============================================================================

def _worker_init_real(real_ctx: Dict[str, Any]) -> None:
    global _WORKER_REAL_CTX
    _WORKER_REAL_CTX = real_ctx


def _worker_batch_g1(args: Tuple[str, int, int, int, float]) -> List[Tuple[float, bool, bool]]:
    env_name, start_r, end_r, seed_base, gamma = args
    out: List[Tuple[float, bool, bool]] = []
    for r in range(start_r, end_r):
        seed = seed_base + r
        if env_name in ("G1_v3A", "G1_v3B"):
            out.append(_eval_real_v3_round(env_name, r, seed))
        else:
            out.append(_run_synthetic_g1_round(env_name, seed, gamma_signal=gamma))
    return out


def _worker_batch_g2(args: Tuple[str, int, int, int, float]) -> List[Tuple[float, float, float, bool, bool]]:
    env_name, start_r, end_r, seed_base, gamma = args
    out: List[Tuple[float, float, float, bool, bool]] = []
    for r in range(start_r, end_r):
        out.append(_run_synthetic_g2_round(env_name, seed_base + r, gamma_drift=gamma))
    return out


def run_environment_n_rounds(
    env_name: str,
    n_rounds: int,
    *,
    gamma: float = 0.0,
    real_ctx: Optional[Dict[str, Any]] = None,
    max_workers: int = 4,
    seed_root: int = SEED_ROOT,
    executor: Optional[ProcessPoolExecutor] = None,
) -> Dict[str, Any]:
    """Run `n_rounds` independent full-reselection rounds for `env_name` using `<= 4` workers."""
    seed_base = int(seed_root) + int(ENV_SEED_OFFSETS[env_name])
    is_g2 = env_name.startswith("G2_")
    is_p1_delta = env_name.endswith("P1_delta")
    is_p1_2delta = env_name.endswith("P1_2delta")

    # Split into deterministic chunks
    n_workers = min(max(1, int(max_workers)), 4)
    chunk_size = max(1, (n_rounds + n_workers * 4 - 1) // (n_workers * 4))
    tasks = []
    for s in range(0, n_rounds, chunk_size):
        tasks.append((env_name, s, min(n_rounds, s + chunk_size), seed_base, float(gamma)))

    if n_workers == 1 or n_rounds <= 4:
        if real_ctx is not None:
            _worker_init_real(real_ctx)
        raw_batches = [(_worker_batch_g2(t) if is_g2 else _worker_batch_g1(t)) for t in tasks]
    elif executor is not None:
        fn = _worker_batch_g2 if is_g2 else _worker_batch_g1
        raw_batches = list(executor.map(fn, tasks))
    else:
        init_fn = _worker_init_real if (real_ctx is not None and env_name in ("G1_v3A", "G1_v3B")) else None
        init_args = (real_ctx,) if init_fn is not None else ()
        spawn_ctx = mp.get_context("spawn")
        with ProcessPoolExecutor(
            max_workers=n_workers, mp_context=spawn_ctx, initializer=init_fn, initargs=init_args
        ) as ex:
            fn = _worker_batch_g2 if is_g2 else _worker_batch_g1
            raw_batches = list(ex.map(fn, tasks))

    rows = [item for batch in raw_batches for item in batch]
    if len(rows) != n_rounds:
        raise RuntimeError("Missing rounds in %s: %d != %d" % (env_name, len(rows), n_rounds))

    if not is_g2:
        d_vals = np.array([x[0] for x in rows], dtype=np.float64)
        k_nom = int(sum(1 for x in rows if x[1]))
        k_promo = int(sum(1 for x in rows if x[2]))
        if is_p1_delta:
            primary_gate = evaluate_power_gate_2000(k_nom, n_rounds)
            secondary_gate = evaluate_power_gate_2000(k_promo, n_rounds)
        elif is_p1_2delta:
            primary_gate = evaluate_power_gate_2000(k_promo, n_rounds)
            secondary_gate = evaluate_power_gate_2000(k_nom, n_rounds)
        else:
            primary_gate = evaluate_fp_gate_2000(k_nom, n_rounds)
            secondary_gate = evaluate_fp_gate_2000(k_promo, n_rounds)

        out: Dict[str, Any] = {
            "env_name": env_name,
            "task": "G1",
            "n_rounds": n_rounds,
            "seed_base": seed_base,
            "gamma": gamma,
            "mean_delta_auc": float(np.mean(d_vals)),
            "median_delta_auc": float(np.median(d_vals)),
            "std_delta_auc": float(np.std(d_vals, ddof=1)) if n_rounds > 1 else 0.0,
            "nominal_reject_count": k_nom,
            "full_promotion_count": k_promo,
            "primary_gate": primary_gate,
            "secondary_gate": secondary_gate,
            "verdict": primary_gate["verdict"],
        }
        if env_name == "G1_v3A" and real_ctx is not None:
            vw = float(real_ctx["valid_weight_ratio"])
            mean_ok = abs(out["mean_delta_auc"]) <= 0.003
            med_ok = abs(out["median_delta_auc"]) <= 0.003
            vw_ok = vw >= 0.80
            out["v3A_exchangeable_audit"] = {
                "valid_weight_ratio": vw,
                "singleton_blocks": int(real_ctx["singleton_blocks"]),
                "valid_weight_ge_80pct": vw_ok,
                "abs_mean_delta_auc_le_0p003": mean_ok,
                "abs_median_delta_auc_le_0p003": med_ok,
                "all_v3A_extra_checks_passed": bool(vw_ok and mean_ok and med_ok),
            }
            if n_rounds == P1_N_ROUNDS and not (vw_ok and mean_ok and med_ok):
                out["verdict"] = "HOLD" if out["verdict"] == "PASS" else out["verdict"]
        return out

    # G2 summary
    dm_vals = np.array([x[0] for x in rows], dtype=np.float64)
    bs_vals = np.array([x[1] for x in rows], dtype=np.float64)
    mc_vals = np.array([x[2] for x in rows], dtype=np.float64)
    k_nom = int(sum(1 for x in rows if x[3]))
    k_promo = int(sum(1 for x in rows if x[4]))
    if is_p1_delta:
        primary_gate = evaluate_power_gate_2000(k_nom, n_rounds)
        secondary_gate = evaluate_power_gate_2000(k_promo, n_rounds)
    elif is_p1_2delta:
        primary_gate = evaluate_power_gate_2000(k_promo, n_rounds)
        secondary_gate = evaluate_power_gate_2000(k_nom, n_rounds)
    else:
        primary_gate = evaluate_fp_gate_2000(k_nom, n_rounds)
        secondary_gate = evaluate_fp_gate_2000(k_promo, n_rounds)

    return {
        "env_name": env_name,
        "task": "G2",
        "n_rounds": n_rounds,
        "seed_base": seed_base,
        "gamma_drift": gamma,
        "mean_delta_macro_ovr_auc": float(np.mean(dm_vals)),
        "median_delta_macro_ovr_auc": float(np.median(dm_vals)),
        "mean_brier_skill": float(np.mean(bs_vals)),
        "median_brier_skill": float(np.median(bs_vals)),
        "mean_min_single_class_delta_auc": float(np.mean(mc_vals)),
        "nominal_reject_count": k_nom,
        "full_promotion_count": k_promo,
        "primary_gate": primary_gate,
        "secondary_gate": secondary_gate,
        "verdict": primary_gate["verdict"],
    }
