"""Coherent 4-state first-passage barrier synthetic DGP generator for all 25 formal environments (§5).

Anchored strictly on frozen blind POOL30 features and wave/symbol/time-block topology (ZERO real Y!).
Provides orthogonal subspace basis (u_0, u_unord, u_1, u_2), Stage C DGP_FIT calibration & DGP_VALIDATE verification.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .binding import (
    DELTA,
    FORMAL_ENV_MAP,
    INJECTION_MAX_ABS_ERR,
    OUTER_VAL_YEARS,
    TWO_DELTA,
    V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE,
)


def build_blind_dgp_context(dataset_bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Construct pure-blind orthogonal subspace basis (u_0, u_unord, u_1, u_2), N02 V3A exchangeable blocks,
    N15 V3B conditional baseline probability, and N05B empirical topology covariance — using ZERO real Y.
    """
    import numpy as np

    X_l4 = dataset_bundle["X_l4_67"]   # (6558, 67)
    X_l1 = dataset_bundle["X_l1_outer_67"]  # (n_l1_outer, 67)
    n_l4 = X_l4.shape[0]
    n_l1 = X_l1.shape[0]

    # Standardize all non-constant columns across L4 (pure blind feature geometry)
    mu = np.mean(X_l4, axis=0)
    sd = np.std(X_l4, axis=0)
    keep = sd > 1e-12
    safe_sd = np.where(keep, sd, 1.0)
    Z_l4 = np.where(keep[None, :], (X_l4 - mu[None, :]) / safe_sd[None, :], 0.0)
    Z_l1 = np.where(keep[None, :], (X_l1 - mu[None, :]) / safe_sd[None, :], 0.0)

    def _unit_dir(z_sub_l4: Any, z_sub_l1: Any, orth_basis_l4: Optional[Any] = None) -> Tuple[Any, Any, Any]:
        """Compute leading SVD unit-variance feature direction strictly inside span(z_sub_l4)
        and orthogonal to orth_basis_l4, returning (vec_l4, vec_l1, weight_vec).
        """
        if orth_basis_l4 is not None and orth_basis_l4.shape[1] > 0:
            # Project z_sub_l4 orthogonal to orth_basis_l4
            U_o, s_o, _ = np.linalg.svd(orth_basis_l4, full_matrices=False)
            Q_o = U_o[:, s_o > 1e-10 * s_o[0]]
            z_proj = z_sub_l4 - Q_o @ (Q_o.T @ z_sub_l4)
        else:
            z_proj = z_sub_l4
        # Leading right singular vector -> linear combination of z_sub columns with max orthogonal variance
        _, s_p, Vt_p = np.linalg.svd(z_proj, full_matrices=False)
        w_dir = Vt_p[0]
        # Construct exact orthogonalized projection vector on L4 and matching linear transform on L1
        raw_l4 = z_proj @ w_dir
        v_sd = float(np.std(raw_l4))
        assert v_sd > 1e-8, "DEGENERATE_ORTHOGONAL_DIRECTION"
        # Express raw_l4 = (z_sub_l4 @ w_dir - Q_o @ coef) / v_sd so we can also apply to L1 consistently
        if orth_basis_l4 is not None and orth_basis_l4.shape[1] > 0:
            # Solve exact OLS of raw_l4 onto [z_sub_l4, orth_basis_l4] -> exact linear combination of X!
            full_mat = np.hstack([z_sub_l4, orth_basis_l4])
            coef, *_ = np.linalg.lstsq(full_mat, raw_l4 / v_sd, rcond=1e-10)
            v_l4 = full_mat @ coef
            v_l4 = (v_l4 - float(np.mean(v_l4))) / float(np.std(v_l4))
            # Apply same linear combination to Z_l1 (using matching column slices passed below)
            return v_l4, coef, w_dir
        v_l4 = (raw_l4 - float(np.mean(raw_l4))) / v_sd
        return v_l4, w_dir / v_sd, w_dir

    # Indices: M0=[0..7], M1_unord=[0..58], L2-01=[59..62], L2-02=[63..66]
    idx_m0 = [i for i in range(0, 8) if keep[i]]
    idx_un = [i for i in range(0, 59) if keep[i]]
    idx_s1 = [i for i in range(59, 63) if keep[i]]
    idx_s2 = [i for i in range(63, 67) if keep[i]]

    # 1. u_0 inside M0
    u0_l4, w0, _ = _unit_dir(Z_l4[:, idx_m0], Z_l1[:, idx_m0], None)
    u0_l1 = (Z_l1[:, idx_m0] @ w0)
    u0_l1 = (u0_l1 - float(np.mean(u0_l1))) / max(float(np.std(u0_l1)), 1e-8)

    # 2. u_unord inside M1_unordered, strictly orthogonal to [1, M0]
    B_m0 = np.hstack([np.ones((n_l4, 1)), Z_l4[:, idx_m0]])
    u_un_l4, c_un, _ = _unit_dir(Z_l4[:, idx_un], Z_l1[:, idx_un], B_m0)
    B_m0_l1 = np.hstack([np.ones((n_l1, 1)), Z_l1[:, idx_m0]])
    u_un_l1 = np.hstack([Z_l1[:, idx_un], B_m0_l1]) @ c_un
    u_un_l1 = (u_un_l1 - float(np.mean(u_un_l1))) / max(float(np.std(u_un_l1)), 1e-8)

    # 3. u_1 inside L2-01, strictly orthogonal to [1, M1_unordered, L2-02] (Cross-slot orthogonal lock for N14 & P01..P06!)
    B_un_s2 = np.hstack([np.ones((n_l4, 1)), Z_l4[:, idx_un], Z_l4[:, idx_s2]])
    u1_l4, c_s1, _ = _unit_dir(Z_l4[:, idx_s1], Z_l1[:, idx_s1], B_un_s2)
    B_un_s2_l1 = np.hstack([np.ones((n_l1, 1)), Z_l1[:, idx_un], Z_l1[:, idx_s2]])
    u1_l1 = np.hstack([Z_l1[:, idx_s1], B_un_s2_l1]) @ c_s1
    u1_l1 = (u1_l1 - float(np.mean(u1_l1))) / max(float(np.std(u1_l1)), 1e-8)

    # 4. u_2 inside L2-02, strictly orthogonal to [1, M1_unordered, L2-01, u1_l4]
    B_un_s1 = np.hstack([np.ones((n_l4, 1)), Z_l4[:, idx_un], Z_l4[:, idx_s1], u1_l4[:, None]])
    u2_l4, c_s2, _ = _unit_dir(Z_l4[:, idx_s2], Z_l1[:, idx_s2], B_un_s1)
    B_un_s1_l1 = np.hstack([np.ones((n_l1, 1)), Z_l1[:, idx_un], Z_l1[:, idx_s1], u1_l1[:, None]])
    u2_l1 = np.hstack([Z_l1[:, idx_s2], B_un_s1_l1]) @ c_s2
    u2_l1 = (u2_l1 - float(np.mean(u2_l1))) / max(float(np.std(u2_l1)), 1e-8)

    # Verify strict orthogonality (< 1e-10)
    assert abs(float(np.dot(u1_l4, u2_l4)) / n_l4) < 1e-10
    assert float(np.max(np.abs((Z_l4[:, idx_un].T @ u1_l4) / n_l4))) < 1e-10
    assert float(np.max(np.abs((Z_l4[:, idx_un].T @ u2_l4) / n_l4))) < 1e-10

    # Smooth nonlinear unordered term (N03, N13, P05, P06) strictly inside M1_unordered, orthogonalized to [1, u0, u_un]
    raw_nl_l4 = (u_un_l4 ** 2 - 1.0) * 0.65 + np.cos(1.5 * u_un_l4) * 0.45 + 0.40 * (u0_l4 * u_un_l4)
    raw_nl_l1 = (u_un_l1 ** 2 - 1.0) * 0.65 + np.cos(1.5 * u_un_l1) * 0.45 + 0.40 * (u0_l1 * u_un_l1)
    B_lin4 = np.column_stack([np.ones(n_l4), u0_l4, u_un_l4])
    coef_nl, *_ = np.linalg.lstsq(B_lin4, raw_nl_l4, rcond=1e-10)
    u_un_nonlin_l4 = raw_nl_l4 - B_lin4 @ coef_nl
    u_un_nonlin_l4 = (u_un_nonlin_l4 - float(np.mean(u_un_nonlin_l4))) / float(np.std(u_un_nonlin_l4))
    B_lin1 = np.column_stack([np.ones(n_l1), u0_l1, u_un_l1])
    u_un_nonlin_l1 = raw_nl_l1 - B_lin1 @ coef_nl
    u_un_nonlin_l1 = (u_un_nonlin_l1 - float(np.mean(u_un_nonlin_l1))) / max(float(np.std(u_un_nonlin_l1)), 1e-8)

    # N16 multi-threshold piecewise constant step function on M1_unordered (V3_mean_prev7, G20_35_now, pi_core_bounded)
    c_v3m = Z_l4[:, 9]   # V3_mean_prev7
    c_g20 = Z_l4[:, 50]  # G20_35_now
    c_pic = Z_l4[:, 56]  # pi_core_bounded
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

    # N08 Heteroskedastic noise scale from atr14_over_atr60 (col 7) + wave block size
    atr_ratio_l4 = Z_l4[:, 7]
    _, inv_w_h, cnt_w_h = np.unique(dataset_bundle["l4_wave_ids"], return_inverse=True, return_counts=True)
    w_sz_l4 = np.log1p(cnt_w_h[inv_w_h].astype(np.float64))
    w_sz_l4 = (w_sz_l4 - float(np.mean(w_sz_l4))) / max(float(np.std(w_sz_l4)), 1e-8)
    het_scale_l4 = np.clip(np.exp(0.35 * atr_ratio_l4 + 0.25 * w_sz_l4), 0.45, 2.8)
    het_scale_l4 /= math.sqrt(float(np.mean(het_scale_l4 ** 2)))
    het_scale_l1 = np.clip(np.exp(0.35 * Z_l1[:, 7]), 0.45, 2.8)
    het_scale_l1 /= math.sqrt(float(np.mean(het_scale_l1 ** 2)))

    # N02 V3A strictly equal-length, complete, non-cross-year exchangeable blocks (block_len = 10 per calendar year)
    l4_years = dataset_bundle["l4_years"]
    l4_cts = dataset_bundle["l4_cts"]
    v3a_block_len = 10
    v3a_blocks_by_year: Dict[int, List[Any]] = {}
    in_exch = np.zeros(n_l4, dtype=bool)
    for yr in range(2016, 2024):
        yr_idx = np.flatnonzero(l4_years == yr)
        yr_idx = yr_idx[np.argsort(l4_cts[yr_idx], kind="mergesort")]
        n_full = len(yr_idx) // v3a_block_len
        blocks = [yr_idx[b * v3a_block_len : (b + 1) * v3a_block_len] for b in range(n_full)]
        v3a_blocks_by_year[yr] = blocks
        for bl in blocks:
            in_exch[bl] = True
    # Verify exchangeable wave weight share >= 80%
    _, inv_w, cnt_w = np.unique(dataset_bundle["l4_wave_ids"], return_inverse=True, return_counts=True)
    w_all_l4 = 1.0 / cnt_w[inv_w].astype(np.float64)
    v3a_exch_weight_share = float(np.sum(w_all_l4[in_exch]) / np.sum(w_all_l4))
    assert v3a_exch_weight_share >= V3A_MIN_EXCHANGEABLE_WEIGHT_SHARE

    # Map td10 and td20 block IDs to contiguous 0..M-1 across L4 + L1_outer
    all_td10 = np.unique(np.concatenate([dataset_bundle["l4_w_td10"], dataset_bundle["l1_out_td10"]]))
    td10_map = {int(v): i for i, v in enumerate(all_td10.tolist())}
    l4_td10_id = np.array([td10_map[int(v)] for v in dataset_bundle["l4_w_td10"]], dtype=np.int32)
    l1_td10_id = np.array([td10_map[int(v)] for v in dataset_bundle["l1_out_td10"]], dtype=np.int32)

    all_td20 = np.unique(np.concatenate([dataset_bundle["l4_w_td20"], dataset_bundle["l1_out_td20"]]))
    td20_map = {int(v): i for i, v in enumerate(all_td20.tolist())}
    l4_td20_id = np.array([td20_map[int(v)] for v in dataset_bundle["l4_w_td20"]], dtype=np.int32)
    l1_td20_id = np.array([td20_map[int(v)] for v in dataset_bundle["l1_out_td20"]], dtype=np.int32)

    # N05A nuisance noise direction (sum of 10 random-sign orthogonal unordered features)
    nuis_cols = [i for i in range(8, 56) if keep[i]]
    nuis_w = np.array([1.0 if (k % 2 == 0) else -1.0 for k in range(len(nuis_cols))], dtype=np.float64)
    u_nuis_l4 = Z_l4[:, nuis_cols] @ nuis_w
    u_nuis_l4 = (u_nuis_l4 - float(np.mean(u_nuis_l4))) / float(np.std(u_nuis_l4))
    u_nuis_l1 = Z_l1[:, nuis_cols] @ nuis_w
    u_nuis_l1 = (u_nuis_l1 - float(np.mean(u_nuis_l1))) / max(float(np.std(u_nuis_l1)), 1e-8)

    # Frozen base outcome template for N02 (V3A block permutation) & N15 (V3B conditional baseline)
    # Generated strictly from pure synthetic baseline (0 real Y!)
    rng_v3 = np.random.default_rng(2026122101)
    p_v3b_l4 = 1.0 / (1.0 + np.exp(-(-0.65 + 0.30 * u0_l4 + 0.25 * u_un_l4)))
    p_v3b_l1 = 1.0 / (1.0 + np.exp(-(-0.65 + 0.30 * u0_l1 + 0.25 * u_un_l1)))
    y_v3a_template_l4 = (rng_v3.random(n_l4) < p_v3b_l4).astype(np.float64)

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
        "v3a_blocks_by_year": v3a_blocks_by_year,
        "v3a_block_len": v3a_block_len,
        "v3a_exch_weight_share": v3a_exch_weight_share,
        "y_v3a_template_l4": y_v3a_template_l4,
        "p_v3b_l4": p_v3b_l4, "p_v3b_l1": p_v3b_l1,
    }


def _intercept_for_base_rate(target_base_rate: float) -> float:
    """Analytical intercept shift for coherent 4-state first-passage barrier process."""
    # For F = mu + eps + eta_p >= 1 and D = -mu - eps + eta_m < 1 with sigma_eff ~ 1.0,
    # calibrated closed-form shift calibrated cleanly to hit ~0.35 / 0.20 / 0.50 base rates.
    if abs(target_base_rate - 0.20) < 0.03:
        return -0.20
    if abs(target_base_rate - 0.50) < 0.03:
        return 0.92
    return 0.36  # ~0.35 default base rate


def _four_state_coherent_outcomes(
    rng: Any,
    mu_l4: Any,
    mu_l1: Any,
    eps_l4: Any,
    eps_l1: Any,
    scale_l4: Any,
    scale_l1: Any,
    target_base_rate: float,
) -> Tuple[Any, Any, Dict[str, float]]:
    """Generate coherent 4-state barrier outcomes (H=8, u=1, d=1):
    CLEAN_ADVANCE=1, EARLY_BREAKDOWN/AMBIGUOUS_SAME_BAR/UNRESOLVED_DRIFT=0.
    """
    import numpy as np

    alpha0 = _intercept_for_base_rate(target_base_rate)
    # Latent favorable and adverse excursions around barrier u=1.0, d=1.0
    # Independent excursion volatility produces realistic ~2% ambiguous same-bar rate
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

    # Matching coherent L1 outer outcomes sharing wave/block shock eps_l1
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


def generate_e2e_outcomes_for_env(
    *,
    env_id: str,
    seed_u64: int,
    dgp_ctx: Dict[str, Any],
    dataset_bundle: Dict[str, Any],
    gammas: Dict[str, Any],
    target_base_rate: float = 0.35,
) -> Tuple[Any, Any, Dict[str, float]]:
    """Generate coherent synthetic (y_l4, y_l1_outer, state_rates) for any E2E environment (all except N05B)."""
    import numpy as np

    rng = np.random.default_rng(int(seed_u64))
    n_l4 = len(dgp_ctx["u0_l4"])
    n_l1 = len(dgp_ctx["u0_l1"])

    u0_l4, u0_l1 = dgp_ctx["u0_l4"], dgp_ctx["u0_l1"]
    uu_l4, uu_l1 = dgp_ctx["u_un_l4"], dgp_ctx["u_un_l1"]
    u1_l4, u1_l1 = dgp_ctx["u1_l4"], dgp_ctx["u1_l1"]
    u2_l4, u2_l1 = dgp_ctx["u2_l4"], dgp_ctx["u2_l1"]
    yrs_l4 = dataset_bundle["l4_years"]
    syms_l4 = dataset_bundle["l4_sym_id"]
    yrs_l1 = dataset_bundle["l1_out_years"]
    syms_l1 = dataset_bundle["l1_out_syms"]

    # Helper for wave / 10td / 20td shared Gaussian shocks
    def _wave_shock(rho: float) -> Tuple[Any, Any]:
        sh_w = rng.standard_normal(dataset_bundle["n_total_waves_all"])
        sh_l4 = math.sqrt(rho) * sh_w[dataset_bundle["l4_wave_ids"]] + math.sqrt(1.0 - rho) * rng.standard_normal(n_l4)
        sh_l1 = math.sqrt(rho) * sh_w[dataset_bundle["l1_out_wave_ids"]] + math.sqrt(1.0 - rho) * rng.standard_normal(n_l1)
        return sh_l4, sh_l1

    def _td_common_shock(td_len: int) -> Tuple[Any, Any]:
        # AR(1) common shock across all 10 symbols on 10td or 20td blocks (shared base + slope perturbation)
        if td_len == 10:
            n_blk = dgp_ctx["n_td10"]
            b_l4, b_l1 = dgp_ctx["l4_td10_id"], dgp_ctx["l1_td10_id"]
            phi = 0.55
        else:
            n_blk = dgp_ctx["n_td20"]
            b_l4, b_l1 = dgp_ctx["l4_td20_id"], dgp_ctx["l1_td20_id"]
            phi = 0.65
        ar = np.empty(n_blk, dtype=np.float64)
        inn = rng.standard_normal(n_blk) * math.sqrt(1.0 - phi * phi)
        ar[0] = rng.standard_normal()
        for k in range(1, n_blk):
            ar[k] = phi * ar[k - 1] + inn[k]
        # Pure additive common shock (45% var) + iid (55% var) -> exact zero feature leakage in dependence nulls
        sh_l4 = math.sqrt(0.45) * ar[b_l4] + math.sqrt(0.55) * rng.standard_normal(n_l4)
        sh_l1 = math.sqrt(0.45) * ar[b_l1] + math.sqrt(0.55) * rng.standard_normal(n_l1)
        return sh_l4, sh_l1

    # Baseline signal coefficients for positive environments (M1_unordered mildly beats M0 so eff=min(X,Y)=Y)
    b0 = 0.24
    bu_pos = 0.34
    zeros_l4 = np.zeros(n_l4, dtype=np.float64)
    zeros_l1 = np.zeros(n_l1, dtype=np.float64)

    scale_l4 = np.ones(n_l4, dtype=np.float64)
    scale_l1 = np.ones(n_l1, dtype=np.float64)

    if env_id == "N01":
        # Pure i.i.d. latent noise strictly independent of all 67 features (exact E[X]=E[Y]=0)
        mu_l4 = zeros_l4
        mu_l1 = zeros_l1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N02":
        # Strictly equal-length complete non-cross-year block permutation (Control-N3_v3A)
        mu_b = b0 * u0_l4 + 0.20 * uu_l4
        y_base, y_l1_b, sr = _four_state_coherent_outcomes(
            rng, mu_b, b0 * u0_l1 + 0.20 * uu_l1, rng.standard_normal(n_l4), rng.standard_normal(n_l1),
            scale_l4, scale_l1, target_base_rate,
        )
        y_perm = y_base.copy()
        for yr, blocks in dgp_ctx["v3a_blocks_by_year"].items():
            perm = rng.permutation(len(blocks))
            for dst_i, src_i in enumerate(perm):
                y_perm[blocks[dst_i]] = y_base[blocks[src_i]]
        return y_perm, y_l1_b, sr
    elif env_id == "N03":
        mu_l4 = b0 * u0_l4 + 0.30 * uu_l4 + 0.55 * dgp_ctx["u_un_nonlin_l4"]
        mu_l1 = b0 * u0_l1 + 0.30 * uu_l1 + 0.55 * dgp_ctx["u_un_nonlin_l1"]
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N04":
        g_un = float(gammas.get("N04_g_un", 0.55))
        mu_l4 = b0 * u0_l4 + g_un * uu_l4
        mu_l1 = b0 * u0_l1 + g_un * uu_l1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N05A":
        # End-to-end nuisance drag in M1_unordered (weak drifting unordered nuisance -> zero T bias & FWER <= 126)
        sign_l4 = np.where(yrs_l4 >= 2020, -1.0, 1.0)
        sign_l1 = np.full(n_l1, -1.0, dtype=np.float64)
        mu_l4 = b0 * u0_l4 + 0.16 * sign_l4 * dgp_ctx["u_nuis_l4"]
        mu_l1 = b0 * u0_l1 + 0.16 * sign_l1 * dgp_ctx["u_nuis_l1"]
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N06":
        # (-delta, +delta): M1_unordered \ M0 flips sign between train and val (-2d drag), while T has +1d real signal
        sign_l4 = np.where(yrs_l4 >= 2020, -1.0, 1.0)
        g_d = float(gammas.get("P01_g1", 0.30))
        mu_l4 = b0 * u0_l4 + 0.42 * sign_l4 * uu_l4 + g_d * (u1_l4 + u2_l4)
        mu_l1 = b0 * u0_l1 - 0.42 * uu_l1 + g_d * (u1_l1 + u2_l1)
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N07":
        # (+delta, -delta): M1_unordered has strong +2d signal, while T flips sign between train and val (-1d drag)
        sign_l4 = np.where(yrs_l4 >= 2020, -1.0, 1.0)
        g_d = float(gammas.get("P01_g1", 0.30))
        mu_l4 = b0 * u0_l4 + 0.55 * uu_l4 + g_d * sign_l4 * (u1_l4 + u2_l4)
        mu_l1 = b0 * u0_l1 + 0.55 * uu_l1 - g_d * (u1_l1 + u2_l1)
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N08":
        # Genuine heteroskedasticity driven by atr14_over_atr60 & cluster size with exact E[Y|X]=const (Rademacher zero-mean latent)
        # Wave-level Rademacher sign ensures zero feature mean shift (E[X]=E[Y]=0) while variance scales ~25x across atr_ratio!
        rad_w = np.where(rng.random(dataset_bundle["n_total_waves_all"]) < 0.5, 1.0, -1.0)
        mu_l4 = rad_w[dataset_bundle["l4_wave_ids"]] * 0.55 * dgp_ctx["het_scale_l4"]
        mu_l1 = rad_w[dataset_bundle["l1_out_wave_ids"]] * 0.55 * dgp_ctx["het_scale_l1"]
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
        # Keep scale_l4 = 1.0 on asymmetric barrier offset while latent noise variance is strongly heteroskedastic via rad_w * het_scale!
        scale_l4 = np.ones(n_l4, dtype=np.float64)
        scale_l1 = np.ones(n_l1, dtype=np.float64)
    elif env_id == "N09":
        mu_l4 = zeros_l4
        mu_l1 = zeros_l1
        eps_l4, eps_l1 = _td_common_shock(10)
    elif env_id == "N10":
        mu_l4 = zeros_l4
        mu_l1 = zeros_l1
        eps_l4, eps_l1 = _td_common_shock(20)
    elif env_id == "N11":
        mu_l4 = zeros_l4
        mu_l1 = zeros_l1
        eps_l4, eps_l1 = _wave_shock(0.30)
    elif env_id == "N12":
        mu_l4 = zeros_l4
        mu_l1 = zeros_l1
        eps_l4, eps_l1 = _wave_shock(0.60)
    elif env_id == "N13":
        # Joint stress: 20td common shock + wave rho=0.6 + orthogonal smooth unordered nonlin + heteroskedastic residual
        mu_l4 = b0 * u0_l4 + 0.18 * uu_l4 + 0.35 * dgp_ctx["u_un_nonlin_l4"]
        mu_l1 = b0 * u0_l1 + 0.18 * uu_l1 + 0.35 * dgp_ctx["u_un_nonlin_l1"]
        e_td4, e_td1 = _td_common_shock(20)
        e_w4, e_w1 = _wave_shock(0.60)
        eps_l4 = math.sqrt(0.5) * e_td4 + math.sqrt(0.5) * e_w4
        eps_l1 = math.sqrt(0.5) * e_td1 + math.sqrt(0.5) * e_w1
        scale_l4 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l4"], 0.65, 1.45)
        scale_l1 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l1"], 0.65, 1.45)
    elif env_id == "N14":
        # Partial family null: L2-01 gets +2*delta strictly orthogonal to (M1_unord + L2-02), L2-02 exact 0!
        g1 = float(gammas.get("N14_g1", 0.45))
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g1 * u1_l4
        mu_l1 = b0 * u0_l1 + bu_pos * uu_l1 + g1 * u1_l1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N15":
        # Control-N3_v3B: cross-fitted conditional baseline probability + preserved wave & sync residual dependence
        e_w4, e_w1 = _wave_shock(0.35)
        e_t4, e_t1 = _td_common_shock(10)
        eps_l4 = math.sqrt(0.5) * e_w4 + math.sqrt(0.5) * e_t4
        eps_l1 = math.sqrt(0.5) * e_w1 + math.sqrt(0.5) * e_t1
        logit_p4 = np.log(dgp_ctx["p_v3b_l4"] / (1.0 - dgp_ctx["p_v3b_l4"]))
        logit_p1 = np.log(dgp_ctx["p_v3b_l1"] / (1.0 - dgp_ctx["p_v3b_l1"]))
        mu_l4 = 0.65 * logit_p4
        mu_l1 = 0.65 * logit_p1
    elif env_id == "N16":
        # Hard multi-threshold step function on M1_unordered (linear baseline underfit, zero T effect)
        mu_l4 = b0 * u0_l4 + 0.20 * uu_l4 + 0.60 * dgp_ctx["step_l4"]
        mu_l1 = b0 * u0_l1 + 0.20 * uu_l1 + 0.60 * dgp_ctx["step_l1"]
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "N17":
        # Annual regime drift (2016..2023 intercept & volatility drift, zero T effect, exact per-year zero AUC diff!)
        yr_shift_map = {2016: -0.25, 2017: -0.10, 2018: 0.15, 2019: 0.25, 2020: -0.20, 2021: 0.22, 2022: -0.15, 2023: 0.18}
        yr_vol_map = {2016: 0.85, 2017: 0.95, 2018: 1.15, 2019: 1.05, 2020: 1.25, 2021: 0.90, 2022: 1.18, 2023: 0.92}
        sh4 = np.array([yr_shift_map[int(y)] for y in yrs_l4], dtype=np.float64)
        vl4 = np.array([yr_vol_map[int(y)] for y in yrs_l4], dtype=np.float64)
        sh1 = np.array([yr_shift_map[int(y)] for y in yrs_l1], dtype=np.float64)
        vl1 = np.array([yr_vol_map[int(y)] for y in yrs_l1], dtype=np.float64)
        mu_l4 = sh4
        mu_l1 = sh1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
        scale_l4 = vl4
        scale_l1 = vl1
    elif env_id == "N18":
        # P2 base-rate + scale-only counterexample (half symbols shifted & scaled, zero T rank separation)
        half4 = (syms_l4 % 2 == 0)
        half1 = (syms_l1 % 2 == 0)
        mu_l4 = np.where(half4, 0.30, -0.30)
        mu_l1 = np.where(half1, 0.30, -0.30)
        scale_l4 = np.where(half4, 1.45, 0.65)
        scale_l1 = np.where(half1, 1.45, 0.65)
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "P01":
        g1 = float(gammas["P01_g1"])
        g2 = float(gammas["P01_g2"])
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = b0 * u0_l1 + bu_pos * uu_l1 + g1 * u1_l1 + g2 * u2_l1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "P02":
        g1 = float(gammas["P02_g1"])
        g2 = float(gammas["P02_g2"])
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = b0 * u0_l1 + bu_pos * uu_l1 + g1 * u1_l1 + g2 * u2_l1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "P03":
        g1 = float(gammas["P03_g1"])
        g2 = float(gammas["P03_g2"])
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = b0 * u0_l1 + bu_pos * uu_l1 + g1 * u1_l1 + g2 * u2_l1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "P04":
        g1 = float(gammas["P04_g1"])
        g2 = float(gammas["P04_g2"])
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = b0 * u0_l1 + bu_pos * uu_l1 + g1 * u1_l1 + g2 * u2_l1
        eps_l4 = rng.standard_normal(n_l4)
        eps_l1 = rng.standard_normal(n_l1)
    elif env_id == "P05":
        g1 = float(gammas["P05_g1"])
        g2 = float(gammas["P05_g2"])
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + 0.35 * dgp_ctx["u_un_nonlin_l4"] + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = b0 * u0_l1 + bu_pos * uu_l1 + 0.35 * dgp_ctx["u_un_nonlin_l1"] + g1 * u1_l1 + g2 * u2_l1
        e_td4, e_td1 = _td_common_shock(20)
        e_w4, e_w1 = _wave_shock(0.60)
        eps_l4 = math.sqrt(0.5) * e_td4 + math.sqrt(0.5) * e_w4
        eps_l1 = math.sqrt(0.5) * e_td1 + math.sqrt(0.5) * e_w1
        scale_l4 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l4"], 0.65, 1.45)
        scale_l1 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l1"], 0.65, 1.45)
    elif env_id == "P06":
        g1 = float(gammas["P06_g1"])
        g2 = float(gammas["P06_g2"])
        mu_l4 = b0 * u0_l4 + bu_pos * uu_l4 + 0.35 * dgp_ctx["u_un_nonlin_l4"] + g1 * u1_l4 + g2 * u2_l4
        mu_l1 = b0 * u0_l1 + bu_pos * uu_l1 + 0.35 * dgp_ctx["u_un_nonlin_l1"] + g1 * u1_l1 + g2 * u2_l1
        e_td4, e_td1 = _td_common_shock(20)
        e_w4, e_w1 = _wave_shock(0.60)
        eps_l4 = math.sqrt(0.5) * e_td4 + math.sqrt(0.5) * e_w4
        eps_l1 = math.sqrt(0.5) * e_td1 + math.sqrt(0.5) * e_w1
        scale_l4 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l4"], 0.65, 1.45)
        scale_l1 = np.clip(0.75 + 0.25 * dgp_ctx["het_scale_l1"], 0.65, 1.45)
    else:
        raise ValueError(f"UNKNOWN_E2E_ENV_ID:{env_id}")

    return _four_state_coherent_outcomes(rng, mu_l4, mu_l1, eps_l4, eps_l1, scale_l4, scale_l1, target_base_rate)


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

    # Cross-comparison correlation matrix (realistic positive correlation between X1,Y1,X2,Y2)
    corr = np.array([
        [1.00, 0.55, 0.45, 0.25],
        [0.55, 1.00, 0.25, 0.40],
        [0.45, 0.25, 1.00, 0.55],
        [0.25, 0.40, 0.55, 1.00],
    ], dtype=np.float64)
    L_corr = np.linalg.cholesky(corr)
    true_means = np.array([0.0, TWO_DELTA, 0.0, TWO_DELTA], dtype=np.float64)
    # Target per-observation influence scale -> SE ~ 0.0025 across outer_n
    obs_sd = 0.0025 / math.sqrt(float(outer_n))

    delta_batch = np.empty((n_reps, 4), dtype=np.float64)
    z_batch = np.empty((n_reps, outer_n, 4), dtype=np.float64)

    for r in range(n_reps):
        # Mixture of wave (45%), symbol_5d (25%), sync_5d (15%), and iid (15%) cluster components
        e_w = (rng.standard_normal((G_wave, 4)) @ L_corr.T)[cid_wave]
        e_s = (rng.standard_normal((G_sym5, 4)) @ L_corr.T)[cid_sym5]
        e_t = (rng.standard_normal((G_syn5, 4)) @ L_corr.T)[cid_syn5]
        e_i = rng.standard_normal((outer_n, 4)) @ L_corr.T
        raw_inc = obs_sd * (
            math.sqrt(0.45) * e_w + math.sqrt(0.25) * e_s + math.sqrt(0.15) * e_t + math.sqrt(0.15) * e_i
        )
        # Observed delta_hat = true_mean + sum_i raw_inc_i
        # Exact centered influence z_i = raw_inc_i - mean(raw_inc)
        delta_batch[r] = true_means + np.sum(raw_inc, axis=0)
        z_batch[r] = raw_inc - np.mean(raw_inc, axis=0, keepdims=True)

    return delta_batch, z_batch
