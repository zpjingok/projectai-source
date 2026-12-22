"""V2 Coherent 4-state synthetic DGP generator for 27 formal environments + 4 MDE diagnostics,
independent per-(env, base_rate) calibration (R7), N08B exact binary null (R8-A),
N14B symmetric partial null (R8-B), N02 wave-preserving superblock permutation (R8-C),
realized dependence auditor (R8-D), and exact B2-A conditional oracle label generator (§6.7).

Anchored strictly on frozen blind POOL30 features and wave/symbol/time-block topology (ZERO real Y!).
All numpy/scipy imports are strictly lazy inside functions so pure-stdlib offline verification never loads them.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import OUTER_VAL_YEARS, TWO_DELTA


def _base_env_id(env_id: str) -> str:
    if env_id.startswith("P01_MDE"):
        return "P01"
    if env_id.startswith("P05_MDE"):
        return "P05"
    return env_id


def build_blind_dgp_context(dataset_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Construct pure-blind orthogonal subspace basis (u0, u_unord, u1, u2), N02 V3A wave-closed superblocks,
    N15 V3B conditional baseline probability, and exact AR(1) train-val boundary block indices — ZERO real Y.
    """
    import numpy as np

    X_l4 = dataset_bundle["X_l4_67"]        # (6558, 67)
    X_l1 = dataset_bundle["X_l1_outer_67"]  # (n_l1_outer, 67)
    n_l4 = X_l4.shape[0]
    n_l1 = X_l1.shape[0]

    mu = np.mean(X_l4, axis=0)
    sd = np.std(X_l4, axis=0)
    keep = sd > 1e-12
    safe_sd = np.where(keep, sd, 1.0)
    Z_l4 = np.where(keep[None, :], (X_l4 - mu[None, :]) / safe_sd[None, :], 0.0)
    Z_l1 = np.where(keep[None, :], (X_l1 - mu[None, :]) / safe_sd[None, :], 0.0)

    def _unit_dir(z_sub_l4: Any, orth_basis_l4: Optional[Any] = None) -> Tuple[Any, Any]:
        if orth_basis_l4 is not None and orth_basis_l4.shape[1] > 0:
            U_o, s_o, _ = np.linalg.svd(orth_basis_l4, full_matrices=False)
            Q_o = U_o[:, s_o > 1e-10 * s_o[0]]
            z_proj = z_sub_l4 - Q_o @ (Q_o.T @ z_sub_l4)
        else:
            z_proj = z_sub_l4
        _, _, Vt_p = np.linalg.svd(z_proj, full_matrices=False)
        w_dir = Vt_p[0]
        raw_l4 = z_proj @ w_dir
        v_sd = float(np.std(raw_l4))
        assert v_sd > 1e-8, "DEGENERATE_ORTHOGONAL_DIRECTION"
        if orth_basis_l4 is not None and orth_basis_l4.shape[1] > 0:
            full_mat = np.hstack([z_sub_l4, orth_basis_l4])
            coef, *_ = np.linalg.lstsq(full_mat, raw_l4 / v_sd, rcond=1e-10)
            v_l4 = full_mat @ coef
            v_l4 = (v_l4 - float(np.mean(v_l4))) / float(np.std(v_l4))
            return v_l4, coef
        v_l4 = (raw_l4 - float(np.mean(raw_l4))) / v_sd
        return v_l4, w_dir / v_sd

    idx_m0 = [i for i in range(0, 8) if keep[i]]
    idx_un = [i for i in range(0, 59) if keep[i]]
    idx_s1 = [i for i in range(59, 63) if keep[i]]
    idx_s2 = [i for i in range(63, 67) if keep[i]]

    # 1. u_0 inside M0
    u0_l4, w0 = _unit_dir(Z_l4[:, idx_m0], None)
    u0_l1 = Z_l1[:, idx_m0] @ w0
    u0_l1 = (u0_l1 - float(np.mean(u0_l1))) / max(float(np.std(u0_l1)), 1e-8)

    # 2. u_unord inside M1_unordered, strictly orthogonal to [1, M0]
    B_m0 = np.hstack([np.ones((n_l4, 1)), Z_l4[:, idx_m0]])
    u_un_l4, c_un = _unit_dir(Z_l4[:, idx_un], B_m0)
    B_m0_l1 = np.hstack([np.ones((n_l1, 1)), Z_l1[:, idx_m0]])
    u_un_l1 = np.hstack([Z_l1[:, idx_un], B_m0_l1]) @ c_un
    u_un_l1 = (u_un_l1 - float(np.mean(u_un_l1))) / max(float(np.std(u_un_l1)), 1e-8)

    # 3. u_1 inside L2-01, strictly orthogonal to [1, M1_unordered, L2-02] (N14 & P01..P06)
    B_un_s2 = np.hstack([np.ones((n_l4, 1)), Z_l4[:, idx_un], Z_l4[:, idx_s2]])
    u1_l4, c_s1 = _unit_dir(Z_l4[:, idx_s1], B_un_s2)
    B_un_s2_l1 = np.hstack([np.ones((n_l1, 1)), Z_l1[:, idx_un], Z_l1[:, idx_s2]])
    u1_l1 = np.hstack([Z_l1[:, idx_s1], B_un_s2_l1]) @ c_s1
    u1_l1 = (u1_l1 - float(np.mean(u1_l1))) / max(float(np.std(u1_l1)), 1e-8)

    # 4. u_2 inside L2-02, strictly orthogonal to [1, M1_unordered, L2-01, u1_l4] (N14B & P01..P06)
    B_un_s1 = np.hstack([np.ones((n_l4, 1)), Z_l4[:, idx_un], Z_l4[:, idx_s1], u1_l4[:, None]])
    u2_l4, c_s2 = _unit_dir(Z_l4[:, idx_s2], B_un_s1)
    B_un_s1_l1 = np.hstack([np.ones((n_l1, 1)), Z_l1[:, idx_un], Z_l1[:, idx_s1], u1_l1[:, None]])
    u2_l1 = np.hstack([Z_l1[:, idx_s2], B_un_s1_l1]) @ c_s2
    u2_l1 = (u2_l1 - float(np.mean(u2_l1))) / max(float(np.std(u2_l1)), 1e-8)

    # Verify strict orthogonality (< 1e-10)
    orth_u1_u2 = abs(float(np.dot(u1_l4, u2_l4)) / n_l4)
    orth_u1_un = float(np.max(np.abs((Z_l4[:, idx_un].T @ u1_l4) / n_l4)))
    orth_u2_un = float(np.max(np.abs((Z_l4[:, idx_un].T @ u2_l4) / n_l4)))
    orth_u1_s2 = float(np.max(np.abs((Z_l4[:, idx_s2].T @ u1_l4) / n_l4)))
    orth_u2_s1 = float(np.max(np.abs((Z_l4[:, idx_s1].T @ u2_l4) / n_l4)))
    assert max(orth_u1_u2, orth_u1_un, orth_u2_un, orth_u1_s2, orth_u2_s1) < 1e-10

    # Smooth nonlinear unordered term strictly orthogonalized to [1, u0, u_un]
    raw_nl_l4 = (u_un_l4 ** 2 - 1.0) * 0.65 + np.cos(1.5 * u_un_l4) * 0.45 + 0.40 * (u0_l4 * u_un_l4)
    raw_nl_l1 = (u_un_l1 ** 2 - 1.0) * 0.65 + np.cos(1.5 * u_un_l1) * 0.45 + 0.40 * (u0_l1 * u_un_l1)
    B_lin4 = np.column_stack([np.ones(n_l4), u0_l4, u_un_l4])
    coef_nl, *_ = np.linalg.lstsq(B_lin4, raw_nl_l4, rcond=1e-10)
    u_un_nonlin_l4 = raw_nl_l4 - B_lin4 @ coef_nl
    u_un_nonlin_l4 = (u_un_nonlin_l4 - float(np.mean(u_un_nonlin_l4))) / float(np.std(u_un_nonlin_l4))
    B_lin1 = np.column_stack([np.ones(n_l1), u0_l1, u_un_l1])
    u_un_nonlin_l1 = raw_nl_l1 - B_lin1 @ coef_nl
    u_un_nonlin_l1 = (u_un_nonlin_l1 - float(np.mean(u_un_nonlin_l1))) / max(float(np.std(u_un_nonlin_l1)), 1e-8)

    # N16 multi-threshold piecewise constant step function on M1_unordered
    c_v3m, c_g20, c_pic = Z_l4[:, 9], Z_l4[:, 50], Z_l4[:, 56]
    step_raw_l4 = (
        1.2 * ((c_v3m > 0.3) & (c_g20 > 0.0)).astype(np.float64)
        - 1.1 * ((c_v3m < -0.5) & (c_pic > 0.2)).astype(np.float64)
        + 0.8 * ((c_g20 > 0.7) ^ (c_pic < -0.3)).astype(np.float64)
    )
    step_l4 = (step_raw_l4 - float(np.mean(step_raw_l4))) / float(np.std(step_raw_l4))
    step_raw_l1 = (
        1.2 * ((Z_l1[:, 9] > 0.3) & (Z_l1[:, 50] > 0.0)).astype(np.float64)
        - 1.1 * ((Z_l1[:, 9] < -0.5) & (Z_l1[:, 56] > 0.2)).astype(np.float64)
        + 0.8 * ((Z_l1[:, 50] > 0.7) ^ (Z_l1[:, 56] < -0.3)).astype(np.float64)
    )
    step_l1 = (step_raw_l1 - float(np.mean(step_raw_l1))) / max(float(np.std(step_raw_l1)), 1e-8)

    # Heteroskedastic positive scale sigma(X) > 0 (used in N08, N08B, N13, P05, P06)
    atr_ratio_l4 = Z_l4[:, 7]
    _, inv_w_h, cnt_w_h = np.unique(dataset_bundle["l4_wave_ids"], return_inverse=True, return_counts=True)
    w_sz_l4 = np.log1p(cnt_w_h[inv_w_h].astype(np.float64))
    w_sz_l4 = (w_sz_l4 - float(np.mean(w_sz_l4))) / max(float(np.std(w_sz_l4)), 1e-8)
    het_scale_l4 = np.clip(np.exp(0.35 * atr_ratio_l4 + 0.25 * w_sz_l4), 0.45, 2.8)
    het_scale_l4 /= math.sqrt(float(np.mean(het_scale_l4 ** 2)))
    het_scale_l1 = np.clip(np.exp(0.35 * Z_l1[:, 7]), 0.45, 2.8)
    het_scale_l1 /= math.sqrt(float(np.mean(het_scale_l1 ** 2)))

    # Map td10, td20, cal5 block IDs to contiguous 0..M-1 across L4 + L1_outer
    all_td10 = np.unique(np.concatenate([dataset_bundle["l4_w_td10"], dataset_bundle["l1_out_td10"]]))
    td10_map = {int(v): i for i, v in enumerate(all_td10.tolist())}
    l4_td10_id = np.array([td10_map[int(v)] for v in dataset_bundle["l4_w_td10"]], dtype=np.int32)
    l1_td10_id = np.array([td10_map[int(v)] for v in dataset_bundle["l1_out_td10"]], dtype=np.int32)

    all_td20 = np.unique(np.concatenate([dataset_bundle["l4_w_td20"], dataset_bundle["l1_out_td20"]]))
    td20_map = {int(v): i for i, v in enumerate(all_td20.tolist())}
    l4_td20_id = np.array([td20_map[int(v)] for v in dataset_bundle["l4_w_td20"]], dtype=np.int32)
    l1_td20_id = np.array([td20_map[int(v)] for v in dataset_bundle["l1_out_td20"]], dtype=np.int32)

    all_cal5 = np.unique(dataset_bundle["l4_w_cal5"])
    cal5_map = {int(v): i for i, v in enumerate(all_cal5.tolist())}
    l4_cal5_id = np.array([cal5_map[int(v)] for v in dataset_bundle["l4_w_cal5"]], dtype=np.int32)

    # Exact train-val boundary block indices for causal AR(1) conditional oracle (§6.7.1)
    folds = dataset_bundle["folds_data"]
    td10_boundary_by_yr: Dict[int, Dict[str, Any]] = {}
    td20_boundary_by_yr: Dict[int, Dict[str, Any]] = {}
    for yr in OUTER_VAL_YEARS:
        tr_i = folds[yr]["train_idx"]
        va_i = folds[yr]["val_idx"]
        for arr_id, out_map in ((l4_td10_id, td10_boundary_by_yr), (l4_td20_id, td20_boundary_by_yr)):
            max_tr_blk = int(np.max(arr_id[tr_i]))
            va_blks = arr_id[va_i]
            min_va_blk = int(np.min(va_blks))
            max_va_blk = int(np.max(va_blks))
            out_map[yr] = {
                "max_train_block": max_tr_blk,
                "min_val_block": min_va_blk,
                "max_val_block": max_va_blk,
                "val_block_ids": va_blks,
                "overlaps_boundary": (min_va_blk <= max_tr_blk),
            }

    # N05A nuisance noise direction (unordered features)
    nuis_cols = [i for i in range(8, 56) if keep[i]]
    nuis_w = np.array([1.0 if (k % 2 == 0) else -1.0 for k in range(len(nuis_cols))], dtype=np.float64)
    u_nuis_l4 = Z_l4[:, nuis_cols] @ nuis_w
    u_nuis_l4 = (u_nuis_l4 - float(np.mean(u_nuis_l4))) / float(np.std(u_nuis_l4))
    u_nuis_l1 = Z_l1[:, nuis_cols] @ nuis_w
    u_nuis_l1 = (u_nuis_l1 - float(np.mean(u_nuis_l1))) / max(float(np.std(u_nuis_l1)), 1e-8)

    # Precompute within-year wave index compression for fast vectorized oracle draws
    val_wave_local: Dict[int, Tuple[Any, int]] = {}
    for yr in OUTER_VAL_YEARS:
        va_i = folds[yr]["val_idx"]
        w_va = dataset_bundle["l4_wave_ids"][va_i]
        uniq_w, inv_w = np.unique(w_va, return_inverse=True)
        val_wave_local[yr] = (inv_w.astype(np.int32), len(uniq_w))

    # Precompute N02 local index mapping for fast year-level conditional oracle permutation
    v3a_buckets = dataset_bundle["v3a_runtime"]["buckets_by_year"]
    v3a_local_buckets_by_yr: Dict[int, Tuple[Dict[int, List[Any]], Any, int]] = {}
    for yr in OUTER_VAL_YEARS:
        va_i = folds[yr]["val_idx"]
        pos_map = {int(g_i): loc_i for loc_i, g_i in enumerate(va_i.tolist())}
        # Keep only buckets whose units lie completely inside va_i (or map full year then slice va_i)
        yr_full_idx = np.flatnonzero(dataset_bundle["l4_years"] == yr)
        yr_pos_map = {int(g_i): loc_i for loc_i, g_i in enumerate(yr_full_idx.tolist())}
        loc_b: Dict[int, List[Any]] = {}
        for sz, ulist in v3a_buckets[yr].items():
            loc_b[sz] = [np.array([yr_pos_map[int(g)] for g in arr], dtype=np.int64) for arr in ulist]
        va_in_yr = np.array([yr_pos_map[int(g)] for g in va_i.tolist()], dtype=np.int64)
        yr_w_ids = dataset_bundle["l4_wave_ids"][yr_full_idx]
        u_yw, inv_yw = np.unique(yr_w_ids, return_inverse=True)
        yr_c5_ids = l4_cal5_id[yr_full_idx]
        u_yc5, inv_yc5 = np.unique(yr_c5_ids, return_inverse=True)
        v3a_local_buckets_by_yr[yr] = (loc_b, va_in_yr, len(yr_full_idx), inv_yw.astype(np.int32), len(u_yw), inv_yc5.astype(np.int32), len(u_yc5))

    return {
        "u0_l4": u0_l4, "u0_l1": u0_l1,
        "u_un_l4": u_un_l4, "u_un_l1": u_un_l1,
        "u1_l4": u1_l4, "u1_l1": u1_l1,
        "u2_l4": u2_l4, "u2_l1": u2_l1,
        "u_un_nonlin_l4": u_un_nonlin_l4, "u_un_nonlin_l1": u_un_nonlin_l1,
        "step_l4": step_l4, "step_l1": step_l1,
        "u_nuis_l4": u_nuis_l4, "u_nuis_l1": u_nuis_l1,
        "het_scale_l4": het_scale_l4, "het_scale_l1": het_scale_l1,
        "l4_td10_id": l4_td10_id, "l1_td10_id": l1_td10_id, "n_td10": len(all_td10),
        "l4_td20_id": l4_td20_id, "l1_td20_id": l1_td20_id, "n_td20": len(all_td20),
        "l4_cal5_id": l4_cal5_id, "n_cal5": len(all_cal5),
        "td10_boundary_by_yr": td10_boundary_by_yr,
        "td20_boundary_by_yr": td20_boundary_by_yr,
        "val_wave_local": val_wave_local,
        "v3a_buckets_by_year": v3a_buckets,
        "v3a_local_buckets_by_yr": v3a_local_buckets_by_yr,
        "orthogonality_audit": {
            "abs_dot_u1_u2": round(orth_u1_u2, 14),
            "max_abs_dot_u1_unord": round(orth_u1_un, 14),
            "max_abs_dot_u2_unord": round(orth_u2_un, 14),
            "max_abs_dot_u1_slot2": round(orth_u1_s2, 14),
            "max_abs_dot_u2_slot1": round(orth_u2_s1, 14),
        },
    }


def default_alpha0_for_base_rate(target_base_rate: float) -> float:
    if abs(target_base_rate - 0.20) < 0.03:
        return -0.20
    if abs(target_base_rate - 0.50) < 0.03:
        return 0.92
    return 0.36


def _four_state_coherent_outcomes(
    rng: Any,
    mu_l4: Any,
    mu_l1: Optional[Any],
    eps_l4: Any,
    eps_l1: Optional[Any],
    scale_l4: Any,
    scale_l1: Optional[Any],
    alpha0: float,
) -> Tuple[Any, Optional[Any], Dict[str, float]]:
    """Coherent 4-state first-passage barrier outcomes (H=8, u=1, d=1):
    CLEAN_ADVANCE=1, EARLY_BREAKDOWN/AMBIGUOUS_SAME_BAR/UNRESOLVED_DRIFT=0.
    """
    import numpy as np

    z_lat_l4 = mu_l4 + eps_l4 * scale_l4
    eta_p_l4 = rng.normal(0.0, 0.35, size=len(mu_l4)) * scale_l4
    eta_m_l4 = rng.normal(0.0, 0.35, size=len(mu_l4)) * scale_l4
    F_l4 = alpha0 + z_lat_l4 + eta_p_l4
    D_l4 = -alpha0 * 0.4 - z_lat_l4 + eta_m_l4

    hit_u = F_l4 >= 1.0
    hit_d = D_l4 >= 1.0
    clean_adv = hit_u & (~hit_d)
    ambig = hit_u & hit_d
    early_brk = (~hit_u) & hit_d
    unres = (~hit_u) & (~hit_d)
    y_l4 = clean_adv.astype(np.float64)

    y_l1 = None
    if mu_l1 is not None and eps_l1 is not None and scale_l1 is not None:
        z_lat_l1 = mu_l1 + eps_l1 * scale_l1
        F_l1 = alpha0 + z_lat_l1 + rng.normal(0.0, 0.35, size=len(mu_l1)) * scale_l1
        D_l1 = -alpha0 * 0.4 - z_lat_l1 + rng.normal(0.0, 0.35, size=len(mu_l1)) * scale_l1
        y_l1 = ((F_l1 >= 1.0) & (D_l1 < 1.0)).astype(np.float64)

    n = float(len(mu_l4))
    state_rates = {
        "clean_advance_rate": float(np.sum(clean_adv)) / n,
        "early_breakdown_rate": float(np.sum(early_brk)) / n,
        "ambiguous_same_bar_rate": float(np.sum(ambig)) / n,
        "unresolved_drift_rate": float(np.sum(unres)) / n,
    }
    return y_l4, y_l1, state_rates


def _env_mu_and_scale(
    *,
    env_id: str,
    dgp_ctx: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    env_params: Dict[str, float],
    need_l1: bool,
) -> Tuple[Any, Optional[Any], Any, Optional[Any]]:
    """Deterministic feature mean mu(X) & scale(X) for any E2E environment (except N08 wave Rademacher / N08B / N15)."""
    import numpy as np

    base_eid = _base_env_id(env_id)
    n_l4 = len(dgp_ctx["u0_l4"])
    n_l1 = len(dgp_ctx["u0_l1"])
    u0_l4, u0_l1 = dgp_ctx["u0_l4"], dgp_ctx["u0_l1"]
    uu_l4, uu_l1 = dgp_ctx["u_un_l4"], dgp_ctx["u_un_l1"]
    u1_l4, u1_l1 = dgp_ctx["u1_l4"], dgp_ctx["u1_l1"]
    u2_l4, u2_l1 = dgp_ctx["u2_l4"], dgp_ctx["u2_l1"]
    yrs_l4 = dataset_bundle["l4_years"]
    syms_l4 = dataset_bundle["l4_sym_id"]
    syms_l1 = dataset_bundle["l1_out_syms"]
    yrs_l1 = dataset_bundle["l1_out_years"]

    b0 = 0.24
    bu_pos = 0.34
    scale_l4 = np.ones(n_l4, dtype=np.float64)
    scale_l1 = np.ones(n_l1, dtype=np.float64) if need_l1 else None

    if base_eid in ("N01", "N02", "N09", "N10", "N11", "N12"):
        mu_l4 = np.zeros(n_l4, dtype=np.float64)
        mu_l1 = np.zeros(n_l1, dtype=np.float64) if need_l1 else None
    elif base_eid == "N03":
        mu_l4 = b0 * u0_l4 + 0.30 * uu_l4 + 0.55 * dgp_ctx["u_un_nonlin_l4"]
        mu_l1 = (b0 * u0_l1 + 0.30 * uu_l1 + 0.55 * dgp_ctx["u_un_nonlin_l1"]) if need_l1 else None
    elif base_eid == "N04":
        g_un = float(env_params.get("g_un", 0.171))
        mu_l4 = b0 * u0_l4 + g_un * uu_l4
        mu_l1 = (b0 * u0_l1 + g_un * uu_l1) if need_l1 else None
    elif base_eid == "N05A":
        sign_l4 = np.where(yrs_l4 >= 2020, -1.0, 1.0)
        mu_l4 = b0 * u0_l4 + 0.16 * sign_l4 * dgp_ctx["u_nuis_l4"]
        mu_l1 = (b0 * u0_l1 - 0.16 * dgp_ctx["u_nuis_l1"]) if need_l1 else None
    elif base_eid == "N06":
        sign_l4 = np.where(yrs_l4 >= 2020, -1.0, 1.0)
        g_d = float(env_params.get("g1", 0.145))
        mu_l4 = b0 * u0_l4 + 0.42 * sign_l4 * uu_l4 + g_d * (u1_l4 + u2_l4)
        mu_l1 = (b0 * u0_l1 - 0.42 * uu_l1 + g_d * (u1_l1 + u2_l1)) if need_l1 else None
    elif base_eid == "N07":
        sign_l4 = np.where(yrs_l4 >= 2020, -1.0, 1.0)
        g_d = float(env_params.get("g1", 0.145))
        mu_l4 = b0 * u0_l4 + 0.55 * uu_l4 + g_d * sign_l4 * (u1_l4 + u2_l4)
        mu_l1 = (b0 * u0_l1 + 0.55 * uu_l1 - g_d * (u1_l1 + u2_l1)) if need_l1 else None
    elif base_eid == "N13":
        mu_l4 = b0 * u0_l4 + 0.18 * uu_l4 + 0.35 * dgp_ctx["u_un_nonlin_l4"]
        mu_l1 = (b0 * u0_l1 + 0.18 * uu_l1 + 0.35 * dgp_ctx["u_un_nonlin_l1"]) if need_l1 else None
        scale_l4 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l4"], 0.65, 1.45)
        scale_l1 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l1"], 0.65, 1.45) if need_l1 else None
    elif base_eid == "N14":
        g1 = float(env_params.get("g1", 0.206))
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g1 * u1_l4
        mu_l1 = (b0 * u0_l1 + bu_pos * uu_l1 + g1 * u1_l1) if need_l1 else None
    elif base_eid == "N14B":
        g2 = float(env_params.get("g2", 0.230))
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g2 * u2_l4
        mu_l1 = (b0 * u0_l1 + bu_pos * uu_l1 + g2 * u2_l1) if need_l1 else None
    elif base_eid == "N16":
        mu_l4 = b0 * u0_l4 + 0.20 * uu_l4 + 0.60 * dgp_ctx["step_l4"]
        mu_l1 = (b0 * u0_l1 + 0.20 * uu_l1 + 0.60 * dgp_ctx["step_l1"]) if need_l1 else None
    elif base_eid == "N17":
        yr_shift_map = {2016: -0.25, 2017: -0.10, 2018: 0.15, 2019: 0.25, 2020: -0.20, 2021: 0.22, 2022: -0.15, 2023: 0.18}
        yr_vol_map = {2016: 0.85, 2017: 0.95, 2018: 1.15, 2019: 1.05, 2020: 1.25, 2021: 0.90, 2022: 1.18, 2023: 0.92}
        mu_l4 = np.array([yr_shift_map[int(y)] for y in yrs_l4], dtype=np.float64)
        scale_l4 = np.array([yr_vol_map[int(y)] for y in yrs_l4], dtype=np.float64)
        if need_l1:
            mu_l1 = np.array([yr_shift_map[int(y)] for y in yrs_l1], dtype=np.float64)
            scale_l1 = np.array([yr_vol_map[int(y)] for y in yrs_l1], dtype=np.float64)
        else:
            mu_l1 = None
    elif base_eid == "N18":
        half4 = (syms_l4 % 2 == 0)
        mu_l4 = np.where(half4, 0.30, -0.30)
        scale_l4 = np.where(half4, 1.45, 0.65)
        if need_l1:
            half1 = (syms_l1 % 2 == 0)
            mu_l1 = np.where(half1, 0.30, -0.30)
            scale_l1 = np.where(half1, 1.45, 0.65)
        else:
            mu_l1 = None
    elif base_eid in ("P01", "P02", "P03", "P04"):
        g1 = float(env_params.get("g1", 0.145))
        g2 = float(env_params.get("g2", 0.157))
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = (b0 * u0_l1 + bu_pos * uu_l1 + g1 * u1_l1 + g2 * u2_l1) if need_l1 else None
    elif base_eid in ("P05", "P06"):
        g1 = float(env_params.get("g1", 0.132))
        g2 = float(env_params.get("g2", 0.158))
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + 0.35 * dgp_ctx["u_un_nonlin_l4"] + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = (b0 * u0_l1 + bu_pos * uu_l1 + 0.35 * dgp_ctx["u_un_nonlin_l1"] + g1 * u1_l1 + g2 * u2_l1) if need_l1 else None
        scale_l4 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l4"], 0.65, 1.45)
        scale_l1 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l1"], 0.65, 1.45) if need_l1 else None
    else:
        raise ValueError(f"UNSUPPORTED_MU_ENV:{env_id}")
    return mu_l4, mu_l1, scale_l4, scale_l1


def generate_e2e_outcomes_for_env(
    *,
    env_id: str,
    seed_u64: int,
    dgp_ctx: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    env_params: Dict[str, float],
    target_base_rate: float = 0.35,
    need_l1: bool = True,
) -> Tuple[Any, Optional[Any], Dict[str, float], Dict[str, Any]]:
    """Generate coherent synthetic (y_l4, y_l1_outer, state_rates, boundary_state) for any E2E environment.

    `boundary_state` records the exact realized AR(1) macro shock at the last training block before each
    outer fold (2020..2023) so the B2-A conditional oracle conditions strictly on past history H_{r,y}.
    """
    import numpy as np
    from scipy.special import ndtr

    rng = np.random.default_rng(int(seed_u64))
    base_eid = _base_env_id(env_id)
    n_l4 = len(dgp_ctx["u0_l4"])
    n_l1 = len(dgp_ctx["u0_l1"])
    alpha0 = float(env_params.get("alpha0", default_alpha0_for_base_rate(target_base_rate)))
    boundary_state: Dict[str, Any] = {}

    def _wave_shock(rho: float) -> Tuple[Any, Optional[Any]]:
        sh_w = rng.standard_normal(dataset_bundle["n_total_waves_all"])
        sh_l4 = math.sqrt(rho) * sh_w[dataset_bundle["l4_wave_ids"]] + math.sqrt(1.0 - rho) * rng.standard_normal(n_l4)
        sh_l1 = (math.sqrt(rho) * sh_w[dataset_bundle["l1_out_wave_ids"]] + math.sqrt(1.0 - rho) * rng.standard_normal(n_l1)) if need_l1 else None
        return sh_l4, sh_l1

    def _td_common_shock(td_len: int) -> Tuple[Any, Optional[Any], Any]:
        if td_len == 10:
            n_blk = dgp_ctx["n_td10"]
            b_l4, b_l1 = dgp_ctx["l4_td10_id"], dgp_ctx["l1_td10_id"]
            phi = 0.55
            b_map = dgp_ctx["td10_boundary_by_yr"]
        else:
            n_blk = dgp_ctx["n_td20"]
            b_l4, b_l1 = dgp_ctx["l4_td20_id"], dgp_ctx["l1_td20_id"]
            phi = 0.65
            b_map = dgp_ctx["td20_boundary_by_yr"]
        ar = np.empty(n_blk, dtype=np.float64)
        inn = rng.standard_normal(n_blk) * math.sqrt(1.0 - phi * phi)
        ar[0] = rng.standard_normal()
        for k in range(1, n_blk):
            ar[k] = phi * ar[k - 1] + inn[k]
        # Record exact realized AR(1) value at each outer fold's max training block (strictly in H_{r,y}!)
        boundary_state[f"ar_td{td_len}_by_yr"] = {
            yr: float(ar[b_map[yr]["max_train_block"]]) for yr in OUTER_VAL_YEARS
        }
        sh_l4 = math.sqrt(0.45) * ar[b_l4] + math.sqrt(0.55) * rng.standard_normal(n_l4)
        sh_l1 = (math.sqrt(0.45) * ar[b_l1] + math.sqrt(0.55) * rng.standard_normal(n_l1)) if need_l1 else None
        return sh_l4, sh_l1, ar

    # --- R8-A: N08B exact binary conditional null P(Y_syn=1 | X) = p_0 ---
    if base_eid == "N08B":
        sigma_l4 = dgp_ctx["het_scale_l4"]
        eps_l4 = rng.standard_normal(n_l4)
        z_het_l4 = sigma_l4 * eps_l4
        u_l4 = ndtr(z_het_l4 / sigma_l4)
        y_l4 = (u_l4 < float(target_base_rate)).astype(np.float64)
        y_l1 = None
        if need_l1:
            sigma_l1 = dgp_ctx["het_scale_l1"]
            z_het_l1 = sigma_l1 * rng.standard_normal(n_l1)
            y_l1 = (ndtr(z_het_l1 / sigma_l1) < float(target_base_rate)).astype(np.float64)
        p_real = float(np.mean(y_l4))
        return y_l4, y_l1, {
            "clean_advance_rate": p_real, "early_breakdown_rate": 1.0 - p_real,
            "ambiguous_same_bar_rate": 0.0, "unresolved_drift_rate": 0.0,
        }, boundary_state

    # --- N08 original wave-Rademacher heteroskedastic null ---
    if base_eid == "N08":
        rad_w = np.where(rng.random(dataset_bundle["n_total_waves_all"]) < 0.5, 1.0, -1.0)
        mu_l4 = rad_w[dataset_bundle["l4_wave_ids"]] * 0.55 * dgp_ctx["het_scale_l4"]
        mu_l1 = (rad_w[dataset_bundle["l1_out_wave_ids"]] * 0.55 * dgp_ctx["het_scale_l1"]) if need_l1 else None
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1) if need_l1 else None
        ones4 = np.ones(n_l4, dtype=np.float64)
        ones1 = np.ones(n_l1, dtype=np.float64) if need_l1 else None
        y4, y1, sr = _four_state_coherent_outcomes(rng, mu_l4, mu_l1, eps_l4, eps_l1, ones4, ones1, alpha0)
        return y4, y1, sr, boundary_state

    # --- N15 Control-N3_v3B: known conditional baseline prob + Gaussian copula wave + 10td dependence (BLUEPRINT:267) ---
    if base_eid == "N15":
        sh_w = rng.standard_normal(dataset_bundle["n_total_waves_all"])
        n_blk10 = dgp_ctx["n_td10"]
        phi10 = 0.55
        ar10 = np.empty(n_blk10, dtype=np.float64)
        inn10 = rng.standard_normal(n_blk10) * math.sqrt(1.0 - phi10 * phi10)
        ar10[0] = rng.standard_normal()
        for k in range(1, n_blk10):
            ar10[k] = phi10 * ar10[k - 1] + inn10[k]
        b_map10 = dgp_ctx["td10_boundary_by_yr"]
        boundary_state["ar_td10_by_yr"] = {yr: float(ar10[b_map10[yr]["max_train_block"]]) for yr in OUTER_VAL_YEARS}

        z_cop_l4 = (
            math.sqrt(0.35) * sh_w[dataset_bundle["l4_wave_ids"]]
            + math.sqrt(0.30) * ar10[dgp_ctx["l4_td10_id"]]
            + math.sqrt(0.35) * rng.standard_normal(n_l4)
        )
        lin_l4 = alpha0 + 0.30 * dgp_ctx["u0_l4"] + 0.25 * dgp_ctx["u_un_l4"]
        p_l4 = 1.0 / (1.0 + np.exp(-np.clip(lin_l4, -30.0, 30.0)))
        y_l4 = (ndtr(z_cop_l4) < p_l4).astype(np.float64)

        y_l1 = None
        if need_l1:
            z_cop_l1 = (
                math.sqrt(0.35) * sh_w[dataset_bundle["l1_out_wave_ids"]]
                + math.sqrt(0.30) * ar10[dgp_ctx["l1_td10_id"]]
                + math.sqrt(0.35) * rng.standard_normal(n_l1)
            )
            lin_l1 = alpha0 + 0.30 * dgp_ctx["u0_l1"] + 0.25 * dgp_ctx["u_un_l1"]
            p_l1 = 1.0 / (1.0 + np.exp(-np.clip(lin_l1, -30.0, 30.0)))
            y_l1 = (ndtr(z_cop_l1) < p_l1).astype(np.float64)

        p_real = float(np.mean(y_l4))
        return y_l4, y_l1, {
            "clean_advance_rate": p_real, "early_breakdown_rate": 1.0 - p_real,
            "ambiguous_same_bar_rate": 0.0, "unresolved_drift_rate": 0.0,
        }, boundary_state

    # --- N02 Control-N3_v3A: wave-preserving within-year exact-length superblock permutation (§6.5, §16.1) ---
    if base_eid == "N02":
        sh_w = rng.standard_normal(dataset_bundle["n_total_waves_all"])
        sh_c5 = rng.standard_normal(dgp_ctx["n_cal5"])
        eps_l4 = (
            math.sqrt(0.35) * sh_w[dataset_bundle["l4_wave_ids"]]
            + math.sqrt(0.20) * sh_c5[dgp_ctx["l4_cal5_id"]]
            + math.sqrt(0.45) * rng.standard_normal(n_l4)
        )
        eps_l1 = (math.sqrt(0.35) * sh_w[dataset_bundle["l1_out_wave_ids"]] + math.sqrt(0.65) * rng.standard_normal(n_l1)) if need_l1 else None
        zeros4 = np.zeros(n_l4, dtype=np.float64)
        zeros1 = np.zeros(n_l1, dtype=np.float64) if need_l1 else None
        ones4 = np.ones(n_l4, dtype=np.float64)
        ones1 = np.ones(n_l1, dtype=np.float64) if need_l1 else None
        y_base, y_l1_b, sr = _four_state_coherent_outcomes(rng, zeros4, zeros1, eps_l4, eps_l1, ones4, ones1, alpha0)
        y_perm = y_base.copy()
        for yr, bmap in dgp_ctx["v3a_buckets_by_year"].items():
            for sz, ulist in bmap.items():
                perm = rng.permutation(len(ulist))
                for dst_i, src_i in enumerate(perm.tolist()):
                    y_perm[ulist[dst_i]] = y_base[ulist[src_i]]
        return y_perm, y_l1_b, sr, boundary_state

    # --- All remaining E2E environments ---
    mu_l4, mu_l1, scale_l4, scale_l1 = _env_mu_and_scale(
        env_id=env_id, dgp_ctx=dgp_ctx, dataset_bundle=dataset_bundle,
        env_params=env_params, need_l1=need_l1,
    )
    if base_eid == "N09":
        eps_l4, eps_l1, _ = _td_common_shock(10)
    elif base_eid == "N10":
        eps_l4, eps_l1, _ = _td_common_shock(20)
    elif base_eid == "N11":
        eps_l4, eps_l1 = _wave_shock(0.30)
    elif base_eid == "N12":
        eps_l4, eps_l1 = _wave_shock(0.60)
    elif base_eid in ("N13", "P05", "P06"):
        e_td4, e_td1, _ = _td_common_shock(20)
        e_w4, e_w1 = _wave_shock(0.60)
        eps_l4 = math.sqrt(0.5) * e_td4 + math.sqrt(0.5) * e_w4
        eps_l1 = (math.sqrt(0.5) * e_td1 + math.sqrt(0.5) * e_w1) if (need_l1 and e_td1 is not None and e_w1 is not None) else None
    else:
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1) if need_l1 else None

    y4, y1, sr = _four_state_coherent_outcomes(rng, mu_l4, mu_l1, eps_l4, eps_l1, scale_l4, scale_l1, alpha0)
    return y4, y1, sr, boundary_state


def generate_conditional_oracle_y_fold(
    *,
    env_id: str,
    val_yr: int,
    M: int,
    seed_u64: int,
    dgp_ctx: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    env_params: Dict[str, float],
    target_base_rate: float,
    boundary_state: Dict[str, Any],
) -> Any:
    """Generate M independent realizations of Y^*_{val_yr} | H_{r, val_yr}, X_{val_yr} (shape n_y x M) (§6.7.1).

    Strictly conditions on past AR(1) boundary state in H_{r, val_yr}, preserves within-fold wave/AR(1)/exchangeable
    dependence, NEVER replaces AR(1) shocks with white noise, and NEVER looks into future folds.
    """
    import numpy as np
    from scipy.special import ndtr

    rng = np.random.default_rng(int(seed_u64))
    base_eid = _base_env_id(env_id)
    va_idx = dataset_bundle["folds_data"][val_yr]["val_idx"]
    n_y = len(va_idx)
    alpha0 = float(env_params.get("alpha0", default_alpha0_for_base_rate(target_base_rate)))

    if base_eid == "N08B":
        sigma_y = dgp_ctx["het_scale_l4"][va_idx][:, None]
        z_het = sigma_y * rng.standard_normal((n_y, M))
        u = ndtr(z_het / sigma_y)
        return (u < float(target_base_rate)).astype(np.float64)

    if base_eid == "N08":
        inv_w, n_w = dgp_ctx["val_wave_local"][val_yr]
        rad_w = np.where(rng.random((n_w, M)) < 0.5, 1.0, -1.0)
        mu_y = rad_w[inv_w, :] * (0.55 * dgp_ctx["het_scale_l4"][va_idx])[:, None]
        z_lat = mu_y + rng.standard_normal((n_y, M))
        F = alpha0 + z_lat + rng.normal(0.0, 0.35, size=(n_y, M))
        D = -alpha0 * 0.4 - z_lat + rng.normal(0.0, 0.35, size=(n_y, M))
        return ((F >= 1.0) & (D < 1.0)).astype(np.float64)

    def _sim_ar_fold(td_len: int) -> Any:
        phi = 0.55 if td_len == 10 else 0.65
        b_info = (dgp_ctx["td10_boundary_by_yr"] if td_len == 10 else dgp_ctx["td20_boundary_by_yr"])[val_yr]
        max_tr = int(b_info["max_train_block"])
        max_va = int(b_info["max_val_block"])
        va_blks = b_info["val_block_ids"]
        ar_prev = float(boundary_state[f"ar_td{td_len}_by_yr"][val_yr])
        # Simulate blocks max_tr .. max_va for all M replicas simultaneously
        n_steps = max_va - max_tr + 1
        ar_mat = np.empty((n_steps, M), dtype=np.float64)
        ar_mat[0, :] = ar_prev  # exact realized past state in H_{r, val_yr}
        sig_inn = math.sqrt(1.0 - phi * phi)
        for s in range(1, n_steps):
            ar_mat[s, :] = phi * ar_mat[s - 1, :] + sig_inn * rng.standard_normal(M)
        rel_idx = va_blks - max_tr
        return ar_mat[rel_idx, :]

    if base_eid == "N15":
        inv_w, n_w = dgp_ctx["val_wave_local"][val_yr]
        sh_w = rng.standard_normal((n_w, M))[inv_w, :]
        ar10_y = _sim_ar_fold(10)
        z_cop = math.sqrt(0.35) * sh_w + math.sqrt(0.30) * ar10_y + math.sqrt(0.35) * rng.standard_normal((n_y, M))
        lin_y = alpha0 + 0.30 * dgp_ctx["u0_l4"][va_idx] + 0.25 * dgp_ctx["u_un_l4"][va_idx]
        p_y = (1.0 / (1.0 + np.exp(-np.clip(lin_y, -30.0, 30.0))))[:, None]
        return (ndtr(z_cop) < p_y).astype(np.float64)

    if base_eid == "N02":
        loc_b, va_in_yr, n_yr, inv_yw, n_yw, inv_yc5, n_yc5 = dgp_ctx["v3a_local_buckets_by_yr"][val_yr]
        sh_w = rng.standard_normal((n_yw, M))[inv_yw, :]
        sh_c5 = rng.standard_normal((n_yc5, M))[inv_yc5, :]
        eps_yr = math.sqrt(0.35) * sh_w + math.sqrt(0.20) * sh_c5 + math.sqrt(0.45) * rng.standard_normal((n_yr, M))
        F = alpha0 + eps_yr + rng.normal(0.0, 0.35, size=(n_yr, M))
        D = -alpha0 * 0.4 - eps_yr + rng.normal(0.0, 0.35, size=(n_yr, M))
        y_yr = ((F >= 1.0) & (D < 1.0)).astype(np.float64)
        # Apply independent within-year superblock permutation per replica m
        y_perm = y_yr.copy()
        for sz, ulist in loc_b.items():
            k = len(ulist)
            # Vectorized permutation across M replicas: pick random permutation for each m
            u_stack = np.stack(ulist, axis=0)  # (k, sz)
            for m in range(M):
                perm = rng.permutation(k)
                y_perm[u_stack, m] = y_yr[u_stack[perm], m]
        return y_perm[va_in_yr, :]

    # Standard 4-state E2E envs
    mu_all, _, scale_all, _ = _env_mu_and_scale(
        env_id=env_id, dgp_ctx=dgp_ctx, dataset_bundle=dataset_bundle,
        env_params=env_params, need_l1=False,
    )
    mu_y = mu_all[va_idx][:, None]
    scale_y = scale_all[va_idx][:, None]

    if base_eid == "N09":
        ar_y = _sim_ar_fold(10)
        eps_y = math.sqrt(0.45) * ar_y + math.sqrt(0.55) * rng.standard_normal((n_y, M))
    elif base_eid == "N10":
        ar_y = _sim_ar_fold(20)
        eps_y = math.sqrt(0.45) * ar_y + math.sqrt(0.55) * rng.standard_normal((n_y, M))
    elif base_eid == "N11":
        inv_w, n_w = dgp_ctx["val_wave_local"][val_yr]
        eps_y = math.sqrt(0.30) * rng.standard_normal((n_w, M))[inv_w, :] + math.sqrt(0.70) * rng.standard_normal((n_y, M))
    elif base_eid == "N12":
        inv_w, n_w = dgp_ctx["val_wave_local"][val_yr]
        eps_y = math.sqrt(0.60) * rng.standard_normal((n_w, M))[inv_w, :] + math.sqrt(0.40) * rng.standard_normal((n_y, M))
    elif base_eid in ("N13", "P05", "P06"):
        ar_y = _sim_ar_fold(20)
        inv_w, n_w = dgp_ctx["val_wave_local"][val_yr]
        # Mathematically exact fusion of independent idio terms:
        # sqrt(0.5)*(sqrt(0.45)*ar + sqrt(0.55)*N1) + sqrt(0.5)*(sqrt(0.60)*w + sqrt(0.40)*N2)
        # = sqrt(0.225)*ar + sqrt(0.30)*w + sqrt(0.475)*N_idio
        eps_y = (
            math.sqrt(0.225) * ar_y
            + math.sqrt(0.30) * rng.standard_normal((n_w, M))[inv_w, :]
            + math.sqrt(0.475) * rng.standard_normal((n_y, M))
        )
    else:
        eps_y = rng.standard_normal((n_y, M))

    z_lat = mu_y + eps_y * scale_y
    F = alpha0 + z_lat + rng.normal(0.0, 0.35, size=(n_y, M)) * scale_y
    D = -alpha0 * 0.4 - z_lat + rng.normal(0.0, 0.35, size=(n_y, M)) * scale_y
    return ((F >= 1.0) & (D < 1.0)).astype(np.float64)


_GH_X_32 = None
_GH_P_32 = None


def compute_conditional_oracle_exact_p_fold(
    *,
    env_id: str,
    val_yr: int,
    dgp_ctx: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    env_params: Dict[str, float],
    target_base_rate: float,
    boundary_state: Dict[str, Any],
) -> Any:
    """Exact marginal conditional probability p_i = P(Y^*_i = 1 | H_{r, val_yr}, X_{val_yr}) (to ~1e-15).

    Used strictly to construct the exact ZERO-MEAN control variate g_m for B2-A conditional oracle variance
    reduction (E[g_m | H, X] === 0 identically regardless of wave / AR(1) / copula / permutation dependence,
    preserving the exact random-denominator conditional expectation E[AUC_diff(Y*) | H, X]).
    """
    import numpy as np
    from scipy.special import ndtr, ndtri

    global _GH_X_32, _GH_P_32
    if _GH_X_32 is None:
        gx, gw = np.polynomial.hermite.hermgauss(32)
        _GH_X_32 = math.sqrt(2.0) * gx
        _GH_P_32 = gw / math.sqrt(math.pi)

    base_eid = _base_env_id(env_id)
    va_idx = dataset_bundle["folds_data"][val_yr]["val_idx"]
    n_y = len(va_idx)
    alpha0 = float(env_params.get("alpha0", default_alpha0_for_base_rate(target_base_rate)))

    def _gh_barrier_prob(z_mean: Any, z_sd: Any, fd_sd: Any) -> Any:
        Z = z_mean[:, None] + z_sd[:, None] * _GH_X_32[None, :]
        s = fd_sd[:, None]
        p_c = ndtr((alpha0 + Z - 1.0) / s) * ndtr((1.0 + 0.4 * alpha0 + Z) / s)
        return p_c @ _GH_P_32

    if base_eid == "N08B":
        return np.full(n_y, float(target_base_rate), dtype=np.float64)

    if base_eid == "N02":
        z0 = np.zeros(1, dtype=np.float64)
        s1 = np.ones(1, dtype=np.float64)
        p_scalar = float(_gh_barrier_prob(z0, s1, np.full(1, 0.35, dtype=np.float64))[0])
        return np.full(n_y, p_scalar, dtype=np.float64)

    if base_eid == "N08":
        h_y = 0.55 * dgp_ctx["het_scale_l4"][va_idx]
        s1 = np.ones(n_y, dtype=np.float64)
        fd = np.full(n_y, 0.35, dtype=np.float64)
        return 0.5 * _gh_barrier_prob(h_y, s1, fd) + 0.5 * _gh_barrier_prob(-h_y, s1, fd)

    if base_eid == "N15":
        b_info = dgp_ctx["td10_boundary_by_yr"][val_yr]
        dk = b_info["val_block_ids"] - int(b_info["max_train_block"])
        ar_prev = float(boundary_state["ar_td10_by_yr"][val_yr])
        phi = 0.55
        m_ar = math.sqrt(0.30) * (phi ** dk) * ar_prev
        v_ar = 1.0 - 0.30 * (phi ** (2 * dk))
        lin_y = alpha0 + 0.30 * dgp_ctx["u0_l4"][va_idx] + 0.25 * dgp_ctx["u_un_l4"][va_idx]
        q_y = np.clip(1.0 / (1.0 + np.exp(-np.clip(lin_y, -30.0, 30.0))), 1e-12, 1.0 - 1e-12)
        return ndtr((ndtri(q_y) - m_ar) / np.sqrt(v_ar))

    mu_all, _, scale_all, _ = _env_mu_and_scale(
        env_id=env_id, dgp_ctx=dgp_ctx, dataset_bundle=dataset_bundle,
        env_params=env_params, need_l1=False,
    )
    mu_y = mu_all[va_idx]
    sc_y = scale_all[va_idx]

    if base_eid == "N09":
        b_info = dgp_ctx["td10_boundary_by_yr"][val_yr]
        dk = b_info["val_block_ids"] - int(b_info["max_train_block"])
        ar_prev = float(boundary_state["ar_td10_by_yr"][val_yr])
        phi = 0.55
        m_eps = math.sqrt(0.45) * (phi ** dk) * ar_prev
        v_eps = 1.0 - 0.45 * (phi ** (2 * dk))
    elif base_eid == "N10":
        b_info = dgp_ctx["td20_boundary_by_yr"][val_yr]
        dk = b_info["val_block_ids"] - int(b_info["max_train_block"])
        ar_prev = float(boundary_state["ar_td20_by_yr"][val_yr])
        phi = 0.65
        m_eps = math.sqrt(0.45) * (phi ** dk) * ar_prev
        v_eps = 1.0 - 0.45 * (phi ** (2 * dk))
    elif base_eid in ("N13", "P05", "P06"):
        b_info = dgp_ctx["td20_boundary_by_yr"][val_yr]
        dk = b_info["val_block_ids"] - int(b_info["max_train_block"])
        ar_prev = float(boundary_state["ar_td20_by_yr"][val_yr])
        phi = 0.65
        m_eps = math.sqrt(0.225) * (phi ** dk) * ar_prev
        v_eps = 1.0 - 0.225 * (phi ** (2 * dk))
    else:
        m_eps = np.zeros(n_y, dtype=np.float64)
        v_eps = np.ones(n_y, dtype=np.float64)

    return _gh_barrier_prob(mu_y + sc_y * m_eps, sc_y * np.sqrt(v_eps), 0.35 * sc_y)


def calibrate_alpha0_for_env(
    *,
    env_id: str,
    target_base_rate: float,
    env_params_init: Dict[str, float],
    dgp_ctx: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    seed_u64: int,
    n_draws: int = 40,
) -> float:
    """Fast 1D bisection solving exact generating intercept alpha0 so realized binary base rate matches target_base_rate."""
    import numpy as np

    base_eid = _base_env_id(env_id)
    if base_eid == "N08B":
        return 0.0  # Exact PIT uses target_base_rate directly

    lo, hi = -2.5, 2.5
    p_tmp = dict(env_params_init)
    outer_idx = dataset_bundle["outer_idx"]
    for _ in range(14):
        mid = 0.5 * (lo + hi)
        p_tmp["alpha0"] = mid
        rates: List[float] = []
        for k in range(n_draws):
            y4, _, _, _ = generate_e2e_outcomes_for_env(
                env_id=env_id, seed_u64=seed_u64 + k * 9973, dgp_ctx=dgp_ctx,
                dataset_bundle=dataset_bundle, env_params=p_tmp,
                target_base_rate=target_base_rate, need_l1=False,
            )
            rates.append(float(np.mean(y4[outer_idx])))
        r_mean = float(np.mean(rates))
        if abs(r_mean - target_base_rate) < 0.0015:
            return round(mid, 6)
        if r_mean < target_base_rate:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 6)


def generate_n05b_engine_boundary_batch(
    *,
    n_reps: int,
    seed_u64: int,
    dataset_bundle: Dict[str, Any],
) -> Tuple[Any, Any]:
    """N05B (ENGINE_BOUNDARY_ONLY): Directly generate paired (delta_batch[R,4], z_batch[R,outer_n,4])
    preserving real causal_wave, symbol x 5d, and sync_5d topology & cross-arm covariance with exact
    population margins E[X1]=0, E[Y1]=0.020, E[X2]=0, E[Y2]=0.020.
    """
    import numpy as np

    rng = np.random.default_rng(int(seed_u64))
    outer_n = len(dataset_bundle["outer_idx"])
    cid_wave, G_wave = dataset_bundle["cluster_ids_wave_anchor"]["causal_wave"]
    cid_sym5, G_sym5 = dataset_bundle["cluster_ids_wave_anchor"]["symbol_calendar_5d"]
    cid_syn5, G_syn5 = dataset_bundle["cluster_ids_wave_anchor"]["sync_calendar_5d"]

    corr = np.array([
        [1.00, 0.55, 0.45, 0.25],
        [0.55, 1.00, 0.25, 0.40],
        [0.45, 0.25, 1.00, 0.55],
        [0.25, 0.40, 0.55, 1.00],
    ], dtype=np.float64)
    L_corr = np.linalg.cholesky(corr)
    true_means = np.array([0.0, TWO_DELTA, 0.0, TWO_DELTA], dtype=np.float64)
    obs_sd = 0.0025 / math.sqrt(float(outer_n))

    delta_batch = np.empty((n_reps, 4), dtype=np.float64)
    z_batch = np.empty((n_reps, outer_n, 4), dtype=np.float64)

    for r in range(n_reps):
        e_w = (rng.standard_normal((G_wave, 4)) @ L_corr.T)[cid_wave]
        e_s = (rng.standard_normal((G_sym5, 4)) @ L_corr.T)[cid_sym5]
        e_t = (rng.standard_normal((G_syn5, 4)) @ L_corr.T)[cid_syn5]
        e_i = rng.standard_normal((outer_n, 4)) @ L_corr.T
        raw_inc = obs_sd * (
            math.sqrt(0.45) * e_w + math.sqrt(0.25) * e_s + math.sqrt(0.15) * e_t + math.sqrt(0.15) * e_i
        )
        delta_batch[r] = true_means + np.sum(raw_inc, axis=0)
        z_batch[r] = raw_inc - np.mean(raw_inc, axis=0, keepdims=True)

    return delta_batch, z_batch


def measure_realized_dependence_for_env(
    *,
    env_id: str,
    target_base_rate: float,
    env_params: Dict[str, float],
    dgp_ctx: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    seed_u64_list: Sequence[int],
) -> Dict[str, Any]:
    """Measure R8-D realized binary residual correlations (within-wave, cross-symbol 10td/20td),
    pair counts, cross-rep dispersion, stratified base rates, and consecutive run lengths (§6.6).
    """
    import numpy as np

    outer_idx = dataset_bundle["outer_idx"]
    n_out = len(outer_idx)
    n_reps = len(seed_u64_list)
    Y_mat = np.empty((n_out, n_reps), dtype=np.float64)
    for k, sd in enumerate(seed_u64_list):
        y4, _, _, _ = generate_e2e_outcomes_for_env(
            env_id=env_id, seed_u64=int(sd), dgp_ctx=dgp_ctx, dataset_bundle=dataset_bundle,
            env_params=env_params, target_base_rate=target_base_rate, need_l1=False,
        )
        Y_mat[:, k] = y4[outer_idx]

    # Estimate E[Y_i | X_i] via across-rep empirical mean per row i (strictly captures feature conditional mean!)
    p_hat_i = np.mean(Y_mat, axis=1, keepdims=True)
    R_mat = Y_mat - p_hat_i  # binary residuals

    waves = dataset_bundle["l4_wave_ids"][outer_idx]
    syms = dataset_bundle["outer_sym_id"]
    td10 = dgp_ctx["l4_td10_id"][outer_idx]
    td20 = dgp_ctx["l4_td20_id"][outer_idx]
    yrs = dataset_bundle["outer_fold_year"]

    def _pair_corr_by_group(grp_ids: Any, *, require_diff_symbol: bool) -> Tuple[float, float, int]:
        # Compute per-rep pairwise residual correlation across all pairs in same group (and different symbol if requested)
        idx_by_g: Dict[int, List[int]] = {}
        for pos, g in enumerate(grp_ids.tolist()):
            idx_by_g.setdefault(int(g), []).append(pos)
        ii_list: List[int] = []
        jj_list: List[int] = []
        for pos_list in idx_by_g.values():
            m = len(pos_list)
            if m < 2:
                continue
            for a in range(m):
                pa = pos_list[a]
                sa = int(syms[pa])
                for b in range(a + 1, m):
                    pb = pos_list[b]
                    if require_diff_symbol and sa == int(syms[pb]):
                        continue
                    ii_list.append(pa)
                    jj_list.append(pb)
        n_pairs = len(ii_list)
        if n_pairs == 0:
            return 0.0, 0.0, 0
        ii = np.array(ii_list, dtype=np.int32)
        jj = np.array(jj_list, dtype=np.int32)
        var_rep = np.var(R_mat, axis=0)
        cov_rep = np.mean(R_mat[ii, :] * R_mat[jj, :], axis=0)
        corrs = np.where(var_rep > 1e-12, cov_rep / np.where(var_rep > 1e-12, var_rep, 1.0), 0.0)
        return float(np.mean(corrs)), float(np.std(corrs)), n_pairs

    rho_wave, sd_wave, pairs_wave = _pair_corr_by_group(waves, require_diff_symbol=False)
    rho_10td, sd_10td, pairs_10td = _pair_corr_by_group(td10, require_diff_symbol=True)
    rho_20td, sd_20td, pairs_20td = _pair_corr_by_group(td20, require_diff_symbol=True)

    # Consecutive run length of identical binary outcomes along time-ordered outer events
    cts_out = dataset_bundle["l4_cts"][outer_idx]
    t_ord = np.argsort(cts_out, kind="mergesort")
    max_runs: List[int] = []
    mean_runs: List[float] = []
    for k in range(min(n_reps, 30)):
        seq = Y_mat[t_ord, k]
        changes = np.flatnonzero(seq[1:] != seq[:-1]) + 1
        starts = np.concatenate(([0], changes))
        ends = np.concatenate((changes, [len(seq)]))
        lens = ends - starts
        max_runs.append(int(np.max(lens)))
        mean_runs.append(float(np.mean(lens)))

    # Latent target metadata (explicitly separated from realized binary residual correlation!)
    base_eid = _base_env_id(env_id)
    latent_targets = {
        "N09": {"wave_latent": 0.0, "td10_ar_share": 0.45, "td10_phi": 0.55, "td20_ar_share": 0.0},
        "N10": {"wave_latent": 0.0, "td10_ar_share": 0.0, "td20_ar_share": 0.45, "td20_phi": 0.65},
        "N11": {"wave_latent": 0.30, "td10_ar_share": 0.0, "td20_ar_share": 0.0},
        "N12": {"wave_latent": 0.60, "td10_ar_share": 0.0, "td20_ar_share": 0.0},
        "N13": {"wave_latent": 0.30, "td10_ar_share": 0.0, "td20_ar_share": 0.225, "td20_phi": 0.65, "joint_mix": True},
        "N15": {"wave_latent": 0.35, "td10_ar_share": 0.30, "td10_phi": 0.55, "copula": "GAUSSIAN_V3B"},
        "P05": {"wave_latent": 0.30, "td10_ar_share": 0.0, "td20_ar_share": 0.225, "td20_phi": 0.65, "joint_mix": True},
        "P06": {"wave_latent": 0.30, "td10_ar_share": 0.0, "td20_ar_share": 0.225, "td20_phi": 0.65, "joint_mix": True},
    }
    by_yr_br = {str(y): round(float(np.mean(Y_mat[yrs == y, :])), 6) for y in OUTER_VAL_YEARS}

    # Primary headline binary residual correlation = max of active structural correlation channels
    primary_bin_rho = rho_wave if base_eid in ("N11", "N12") else (rho_10td if base_eid in ("N09", "N15") else max(rho_wave, rho_20td))

    return {
        "env_id": env_id,
        "target_base_rate": round(float(target_base_rate), 4),
        "n_replicates_measured": n_reps,
        "estimation_method": "EMPIRICAL_BINARY_RESIDUAL_PAIRWISE_CORRELATION_Y_MINUS_COND_MEAN",
        "rho_latent_target": latent_targets.get(base_eid, {}),
        "rho_binary_residual_realized": round(primary_bin_rho, 6),
        "rho_wave_conditional": round(rho_wave, 6),
        "rho_wave_rep_sd": round(sd_wave, 6),
        "wave_pair_count": pairs_wave,
        "rho_cross_symbol_10td": round(rho_10td, 6),
        "rho_cross_symbol_10td_rep_sd": round(sd_10td, 6),
        "cross_symbol_10td_pair_count": pairs_10td,
        "rho_cross_symbol_20td": round(rho_20td, 6),
        "rho_cross_symbol_20td_rep_sd": round(sd_20td, 6),
        "cross_symbol_20td_pair_count": pairs_20td,
        "realized_base_rate_overall": round(float(np.mean(Y_mat)), 6),
        "realized_base_rate_by_year": by_yr_br,
        "mean_consecutive_run_length": round(float(np.mean(mean_runs)), 4) if mean_runs else 0.0,
        "max_consecutive_run_length_mean": round(float(np.mean(max_runs)), 2) if max_runs else 0.0,
        "latent_vs_binary_note": "Binary residual correlation is strictly attenuated relative to Gaussian latent correlation by nonlinear thresholding & barrier excursions.",
    }
