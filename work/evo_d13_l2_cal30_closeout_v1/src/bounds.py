"""Pure-stdlib exact G0 support decomposition and Fréchet-Boole conditional safety bounds (§4)."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from .wilson import wilson_ci_95, wilson_ci_95_rounded

FWER_COND_PASS_UPPER = 0.0650
COV_COND_PASS_LOWER = 0.9350
COV_COND_HOLD_LOWER = 0.9100


def compute_support_decomposition(
    *,
    n: int,
    k_s: int,
    k_s1_nom_in_s: int,
    k_s2_nom_in_s: int,
    k_s1_full: int,
    k_s2_full: int,
    k_s1_pass_without_g0: int,
    k_s2_pass_without_g0: int,
) -> Dict[str, Any]:
    """Compute exact 3-metric G0 decomposition and verify multiplicative identity <= 1e-12."""
    if n <= 0 or k_s <= 0 or k_s > n:
        raise ValueError(f"INVALID_SUPPORT_COUNTS:k_s={k_s},n={n}")
    if not (0 <= k_s1_full <= k_s1_nom_in_s <= k_s and 0 <= k_s2_full <= k_s2_nom_in_s <= k_s):
        raise ValueError("MONOTONICITY_VIOLATION_IN_SUPPORT_DOMAIN")
    if not (k_s1_full <= k_s1_pass_without_g0 <= n and k_s2_full <= k_s2_pass_without_g0 <= n):
        raise ValueError("PASS_WITHOUT_G0_BOUND_VIOLATION")

    p_sup = float(k_s) / float(n)
    p_s1_e2e = float(k_s1_full) / float(n)
    p_s2_e2e = float(k_s2_full) / float(n)
    p_s1_cond = float(k_s1_full) / float(k_s)
    p_s2_cond = float(k_s2_full) / float(k_s)
    p_s1_nom_cond = float(k_s1_nom_in_s) / float(k_s)
    p_s2_nom_cond = float(k_s2_nom_in_s) / float(k_s)
    p_s1_no_g0 = float(k_s1_pass_without_g0) / float(n)
    p_s2_no_g0 = float(k_s2_pass_without_g0) / float(n)

    err_s1 = abs(p_sup * p_s1_cond - p_s1_e2e)
    err_s2 = abs(p_sup * p_s2_cond - p_s2_e2e)
    if max(err_s1, err_s2) > 1e-12:
        raise ValueError(f"MULTIPLICATIVE_IDENTITY_FAILED:err1={err_s1},err2={err_s2}")

    return {
        "n_replicates": n,
        "g0_support_pass_count": k_s,
        "g0_support_fail_count": n - k_s,
        "support_probability": round(p_sup, 8),
        "support_probability_wilson_95": wilson_ci_95_rounded(k_s, n),
        "slot1": {
            "end_to_end_full_count": k_s1_full,
            "end_to_end_research_power": round(p_s1_e2e, 8),
            "end_to_end_research_power_wilson_95": wilson_ci_95_rounded(k_s1_full, n),
            "conditional_full_numerator": k_s1_full,
            "conditional_full_denominator": k_s,
            "conditional_inference_power": round(p_s1_cond, 8),
            "conditional_inference_power_wilson_95": wilson_ci_95_rounded(k_s1_full, k_s),
            "conditional_nominal_numerator": k_s1_nom_in_s,
            "conditional_nominal_rate": round(p_s1_nom_cond, 8),
            "conditional_nominal_rate_wilson_95": wilson_ci_95_rounded(k_s1_nom_in_s, k_s),
            "pass_without_g0_count": k_s1_pass_without_g0,
            "pass_without_g0_diagnostic": round(p_s1_no_g0, 8),
            "pass_without_g0_wilson_95": wilson_ci_95_rounded(k_s1_pass_without_g0, n),
            "multiplicative_identity_abs_err": round(err_s1, 12),
        },
        "slot2": {
            "end_to_end_full_count": k_s2_full,
            "end_to_end_research_power": round(p_s2_e2e, 8),
            "end_to_end_research_power_wilson_95": wilson_ci_95_rounded(k_s2_full, n),
            "conditional_full_numerator": k_s2_full,
            "conditional_full_denominator": k_s,
            "conditional_inference_power": round(p_s2_cond, 8),
            "conditional_inference_power_wilson_95": wilson_ci_95_rounded(k_s2_full, k_s),
            "conditional_nominal_numerator": k_s2_nom_in_s,
            "conditional_nominal_rate": round(p_s2_nom_cond, 8),
            "conditional_nominal_rate_wilson_95": wilson_ci_95_rounded(k_s2_nom_in_s, k_s),
            "pass_without_g0_count": k_s2_pass_without_g0,
            "pass_without_g0_diagnostic": round(p_s2_no_g0, 8),
            "pass_without_g0_wilson_95": wilson_ci_95_rounded(k_s2_pass_without_g0, n),
            "multiplicative_identity_abs_err": round(err_s2, 12),
        },
    }


def compute_frechet_boole_family_fwer_bounds(
    *,
    n: int,
    k_s: int,
    k_fam_marginal: int,
    k_s1_nom_in_s: int,
    k_s2_nom_in_s: int,
) -> Dict[str, Any]:
    """Tightest Fréchet-Boole bounds on family nominal FP count inside G0=1 support domain (§4.3)."""
    l_cnt = max(0, k_fam_marginal + k_s - n, k_s1_nom_in_s, k_s2_nom_in_s)
    u_cnt = min(k_s, k_fam_marginal, k_s1_nom_in_s + k_s2_nom_in_s)
    if l_cnt > u_cnt:
        raise ValueError(f"FRECHET_BOOLE_INCONSISTENT:L={l_cnt}>U={u_cnt}")

    l_lo, l_hi = wilson_ci_95(l_cnt, k_s)
    u_lo, u_hi = wilson_ci_95(u_cnt, k_s)

    if l_cnt == u_cnt:
        if u_hi <= FWER_COND_PASS_UPPER:
            status = "EXACT_RECONSTRUCTED_AND_PASS"
        else:
            status = "EXACT_RECONSTRUCTED_EXCEEDS_PASS_UPPER"
    elif u_hi <= FWER_COND_PASS_UPPER:
        status = "PROVABLY_PASS_FROM_EXISTING_BOUNDS"
    else:
        status = "BOUNDS_INCONCLUSIVE_NEEDS_PER_REP_IF_CONDITIONAL_CONTRACT_ADOPTED"

    return {
        "n_replicates": n,
        "g0_support_count": k_s,
        "marginal_family_nominal_count": k_fam_marginal,
        "slot1_nominal_in_s_exact": k_s1_nom_in_s,
        "slot2_nominal_in_s_exact": k_s2_nom_in_s,
        "lower_count": l_cnt,
        "upper_count": u_cnt,
        "exact_reconstructed": l_cnt == u_cnt,
        "lower_rate": round(float(l_cnt) / float(k_s), 8),
        "upper_rate": round(float(u_cnt) / float(k_s), 8),
        "lower_count_wilson_95": [round(l_lo, 8), round(l_hi, 8)],
        "upper_count_wilson_95": [round(u_lo, 8), round(u_hi, 8)],
        "worst_case_wilson_upper": round(u_hi, 8),
        "status": status,
    }


def compute_frechet_coverage_bounds(
    *,
    n: int,
    k_s: int,
    cond_cov_counts_4arm: Sequence[int],
) -> Dict[str, Any]:
    """Tightest Fréchet bounds on 4-arm conditional coverage inside G0=1 support domain (§4.3)."""
    if len(cond_cov_counts_4arm) != 4:
        raise ValueError("EXPECTED_4_ARM_COVERAGE_COUNTS")
    l_arms = [max(0, int(c) + k_s - n) for c in cond_cov_counts_4arm]
    u_arms = [min(k_s, int(c)) for c in cond_cov_counts_4arm]
    for la, ua in zip(l_arms, u_arms):
        if la > ua:
            raise ValueError(f"FRECHET_COV_INCONSISTENT:L={la}>U={ua}")

    min_l = min(l_arms)
    min_u = min(u_arms)
    l_lo, l_hi = wilson_ci_95(min_l, k_s)
    u_lo, u_hi = wilson_ci_95(min_u, k_s)
    exact = all(la == ua for la, ua in zip(l_arms, u_arms))

    if exact and l_lo >= COV_COND_PASS_LOWER:
        status = "EXACT_RECONSTRUCTED_AND_PASS"
    elif l_lo >= COV_COND_PASS_LOWER:
        status = "PROVABLY_PASS_FROM_EXISTING_BOUNDS"
    elif u_lo < COV_COND_HOLD_LOWER:
        status = "PROVABLY_FAIL_FROM_EXISTING_BOUNDS"
    else:
        status = "BOUNDS_INCONCLUSIVE_NEEDS_PER_REP_IF_CONDITIONAL_CONTRACT_ADOPTED"

    return {
        "n_replicates": n,
        "g0_support_count": k_s,
        "marginal_4arm_counts": [int(c) for c in cond_cov_counts_4arm],
        "lower_4arm_counts": l_arms,
        "upper_4arm_counts": u_arms,
        "exact_reconstructed": exact,
        "worst_arm_lower_count": min_l,
        "worst_arm_upper_count": min_u,
        "worst_arm_lower_rate": round(float(min_l) / float(k_s), 8),
        "worst_arm_upper_rate": round(float(min_u) / float(k_s), 8),
        "worst_arm_lower_wilson_95": [round(l_lo, 8), round(l_hi, 8)],
        "worst_arm_upper_wilson_95": [round(u_lo, 8), round(u_hi, 8)],
        "status": status,
    }
